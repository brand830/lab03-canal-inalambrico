"""Equipos del panel: el USRP real y su versión simulada, con la MISMA interfaz.

    RX: capturar(n, descartar, punto) -> (iq, overflows) | estado() | fijar_ganancia(db) | escanear(...)
    TX: iniciar() | detener() | estado() | fijar_ganancia(db)

Así el resto del panel no sabe (ni le importa) si hay hardware o no.
"""
import queue
import threading
import time

import numpy as np

from .. import espectro, uhd_auto


def uhd_disponible():
    try:
        import uhd  # noqa: F401
        return True, ""
    except Exception as e:                    # no instalado (Python normal) o DLL faltante
        return False, str(e)


def uhd_version():
    try:
        import uhd
        return uhd.get_version_string().replace("-release", "")
    except Exception:
        return ""


def buscar_usrp():
    """Lista de USRP visibles en la red: [{'addr': ..., 'type': ..., 'name': ...}]."""
    ok, _ = uhd_disponible()
    if not ok:
        return []
    import uhd
    out = []
    for d in uhd.find(""):
        try:
            dd = dict(d.to_dict()) if hasattr(d, "to_dict") else {k: d.get(k) for k in d.keys()}
        except Exception:
            dd = {"texto": str(d)}
        out.append(dd)
    return out


# ---------------------------------------------------------------------------
#  Hardware real (USRP X300/X310 + UBX-160, o N210 + UBX-40)
# ---------------------------------------------------------------------------

def _abrir(fn, *args):
    """Abre el USRP traduciendo el error más común a algo accionable."""
    direccion = args[-1]
    try:
        return fn(*args[:-1])
    except uhd_auto.UhdIncompatible:
        raise                                  # lo resuelve el panel (reinicio con otro UHD)
    except RuntimeError as e:
        if "No devices found" in str(e):
            raise RuntimeError(f"No se encontró el USRP ({direccion}). Revise que esté encendido, el cable Ethernet "
                               "y que la PC tenga la IP 192.168.10.1 / 255.255.255.0. Use «Buscar USRP».") from e
        if "rfnoc_graph" in str(e) or "compat" in str(e).lower():
            # El FPGA del equipo fue grabado con otra versión de UHD (p. ej. el X310 del lab necesita UHD 4.10)
            raise RuntimeError(
                f"El USRP ({direccion}) respondió, pero no se pudo inicializar: casi siempre es porque su FPGA "
                f"corresponde a OTRA versión de UHD que la de este Python (UHD {uhd_version()}). "
                "Abra el panel con iniciar_panel.bat (elige el UHD solo) y, si en esta PC hay un único UHD, "
                "ejecute una vez instalar_uhd.bat. No reprograme el FPGA sin permiso del docente.") from e
        raise


class HiloUHD:
    """Ejecuta TODAS las llamadas a UHD de un equipo en un mismo hilo dedicado.

    El driver del N210 (usrp2) falla si el equipo se abre en un hilo y se recibe en otro
    ("recv buffer smaller than vrt packet offset" / "bad vrt header"); en el panel, "conectar" y
    "monitor"/"medir" son hilos distintos. Con un único hilo funciona con N210 y con X300/X310.
    """

    def __init__(self, nombre):
        self._cola = queue.Queue()
        threading.Thread(target=self._bucle, daemon=True, name=nombre).start()

    def _bucle(self):
        while True:
            fn, args, res = self._cola.get()
            if fn is None:
                return
            try:
                res["valor"] = fn(*args)
            except BaseException as e:            # se re-lanza en el hilo que pidió la llamada
                res["error"] = e
            finally:
                res["listo"].set()

    def llamar(self, fn, *args):
        res = {"listo": threading.Event()}
        self._cola.put((fn, args, res))
        res["listo"].wait()
        if "error" in res:
            raise res["error"]
        return res.get("valor")

    def terminar(self):
        self._cola.put((None, None, None))


class RxUsrp:
    simulado = False

    def __init__(self, cfg):
        from .. import usrp
        self._usrp = usrp
        self.cfg = cfg
        self.lock = threading.RLock()
        self.hilo = HiloUHD("uhd-rx")
        try:
            self.u, self.st = self.hilo.llamar(_abrir, usrp.abrir_rx, cfg, cfg["rx"]["direccion"])
        except Exception:
            self.hilo.terminar()
            raise

    def estado(self):
        with self.lock:
            return self.hilo.llamar(self._usrp.estado, self.u, "rx")

    def fijar_ganancia(self, db):
        with self.lock:
            self.hilo.llamar(self.u.set_rx_gain, float(db), 0)

    def capturar(self, n, descartar=0, punto=None):
        with self.lock:
            return self.hilo.llamar(self._usrp.capturar, self.st, n, descartar)

    def escanear(self, inicio_hz, fin_hz, al_avanzar=None, tx_activo=False):
        with self.lock:
            return self.hilo.llamar(lambda: self._usrp.escanear(self.u, self.st, self.cfg, inicio_hz, fin_hz,
                                                                promedios=200, al_avanzar=al_avanzar))

    def cerrar(self):
        def _soltar():                             # el equipo se libera en su propio hilo
            self.st = None
            self.u = None
        try:
            self.hilo.llamar(_soltar)
        finally:
            self.hilo.terminar()


class TxUsrp:
    simulado = False

    def __init__(self, cfg, sen, u=None, hilo=None):
        from .. import usrp
        self._usrp = usrp
        self.cfg, self.sen = cfg, sen
        if hilo is not None:                       # lazo: mismo equipo y mismo hilo UHD que el receptor
            self.u, self.st = hilo.llamar(_abrir, usrp.abrir_tx, cfg, u, cfg["tx"]["direccion"])
        else:
            self.u, self.st = _abrir(usrp.abrir_tx, cfg, u, cfg["tx"]["direccion"])
        self._hilo = None
        self._parar = threading.Event()
        self.contador = {"enviados": 0}
        self.t_inicio = None
        self.error = ""

    @property
    def activo(self):
        return self._hilo is not None and self._hilo.is_alive()

    def _bucle(self):
        try:
            self._usrp.transmitir_en_bucle(self.st, self.sen.periodo, self._parar.is_set,
                                           contador=self.contador)
        except Exception as e:
            self.error = f"TX detenido por error: {e}"

    def iniciar(self):
        if self.activo:
            return
        self._parar.clear()
        self.contador["enviados"] = 0
        self.error = ""
        self.t_inicio = time.time()
        self._hilo = threading.Thread(target=self._bucle, daemon=True, name="tx")
        self._hilo.start()

    def detener(self):
        self._parar.set()
        if self._hilo:
            self._hilo.join(timeout=3)
        self._hilo = None

    def fijar_ganancia(self, db):
        self.u.set_tx_gain(float(db), 0)

    def estado(self):
        e = self._usrp.estado(self.u, "tx")
        dt = (time.time() - self.t_inicio) if (self.activo and self.t_inicio) else 0
        e.update(activo=self.activo, segundos=dt, enviados=self.contador["enviados"],
                 tasa_efectiva=self.contador["enviados"] / dt if dt > 0.5 else 0.0, error=self.error)
        return e

    def cerrar(self):
        self.detener()
        self.st = None
        self.u = None


# ---------------------------------------------------------------------------
#  Simulación (cualquier PC, sólo numpy)
# ---------------------------------------------------------------------------

class TxSim:
    """TX virtual: sólo guarda si está encendido y con qué ganancia."""
    simulado = True

    def __init__(self, cfg, sen):
        self.cfg, self.sen = cfg, sen
        self.ganancia = float(cfg["tx"]["ganancia_db"])
        self.activo = False
        self.t_inicio = None

    def iniciar(self):
        if not self.activo:
            self.activo, self.t_inicio = True, time.time()

    def detener(self):
        self.activo = False

    def fijar_ganancia(self, db):
        self.ganancia = float(db)

    def estado(self):
        dt = (time.time() - self.t_inicio) if self.activo else 0
        return dict(frecuencia_real_hz=self.cfg["frecuencia_hz"], tasa_real=self.sen.fs,
                    ganancia_real_db=self.ganancia, antena=self.cfg["tx"]["antena"], activo=self.activo,
                    segundos=dt, enviados=int(dt * self.sen.fs), tasa_efectiva=self.sen.fs if dt else 0.0,
                    error="")

    def cerrar(self):
        self.detener()


class RxSim:
    """RX virtual: genera la captura que se vería en el punto que se está midiendo."""
    simulado = True

    def __init__(self, cfg, sen, mundo, tx):
        self.cfg, self.sen, self.mundo, self.tx = cfg, sen, mundo, tx
        self.ganancia = float(cfg["rx"]["ganancia_db"])
        self.lock = threading.RLock()

    def estado(self):
        return dict(frecuencia_real_hz=self.cfg["frecuencia_hz"], tasa_real=self.sen.fs,
                    ganancia_real_db=self.ganancia, antena=self.cfg["rx"]["antena"])

    def fijar_ganancia(self, db):
        self.ganancia = float(db)

    def capturar(self, n, descartar=0, punto=None):
        with self.lock:
            time.sleep(n / self.sen.fs)                    # el tiempo real de la captura
            iq = self.mundo.capturar(punto or {}, n, self.ganancia, self.tx.ganancia, self.tx.activo)
            return iq.astype(np.complex64), 0

    def escanear(self, inicio_hz, fin_hz, al_avanzar=None, tx_activo=False):
        centros = espectro.centros_barrido(inicio_hz, fin_hz)
        F, P = self.mundo.espectro(inicio_hz, fin_hz, self.ganancia, self.tx.activo, self.cfg["frecuencia_hz"])
        for i, fc in enumerate(centros):
            time.sleep(0.12)
            m = F <= fc + 6e6
            if al_avanzar:
                al_avanzar(i + 1, len(centros), F[m], P[m])
        return F, P

    def cerrar(self):
        pass
