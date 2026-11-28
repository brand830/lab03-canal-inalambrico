"""Lógica del panel web (sin nada de HTTP): modo, equipos, trabajos y series de medición.

Un solo "trabajo" corre a la vez en un hilo aparte (monitor, medir, escanear, reporte, exportar);
la página web consulta /api/estado cada ~0.7 s para ver el progreso.
"""
import csv
import io
import json
import math
import os
import socket
import threading
import time
import traceback
import urllib.error
import urllib.request
import uuid
import zipfile
from collections import deque
from datetime import datetime
from pathlib import Path

import numpy as np

from ..config import RAIZ, cargar_config, guardar_valores
from ..datos import (EXPERIMENTOS, carpeta_datos, carpeta_papelera, cargar_captura, generar_puntos,
                     guardar_captura, leer_meta, listar_capturas, meta_captura, mover_a_papelera)
from ..procesamiento import avisos_captura, db, metricas_pdp, procesar_captura, respuesta_impulso
from ..senal import construir_senal
from ..simulador import PARAMETROS_DEFECTO, MundoSimulado
from .. import uhd_auto
from . import equipos

uhd_auto.EN_PANEL = True        # en el panel, el cambio de UHD lo hace el lanzador (reinicio del proceso)

# Cuatro grupos: rol (Transmisión / Recepción) x equipo (real / simulado).
# "lazo" es una variante de Recepción real: un solo USRP transmite y recibe.
MODOS = {
    "tx": "Transmisión",
    "rx": "Recepción",
    "lazo": "Recepción · prueba con un solo USRP",
    "tx_sim": "Transmisión simulada",
    "rx_sim": "Recepción simulada",
}
MODOS_SIM = ("tx_sim", "rx_sim")
MODOS_TX = ("tx", "tx_sim")
ALIAS_MODO = {"sim": "rx_sim"}          # nombre anterior (scripts / marcadores)
CARPETA_EXPORTES = RAIZ / "exportes"


class Ocupado(Exception):
    pass


class Reinicio(Exception):
    """El USRP necesita otro UHD: el panel se cierra con el código 75 y el lanzador lo reabre."""


class TxRemoto:
    """Lo que la Recepción simulada "ve" del TX simulado de la otra PC (leído de su /api/estado).

    Igual que en el laboratorio real: si el TX remoto está apagado o no responde, no llega señal.
    """
    simulado = True

    def __init__(self, panel):
        self.panel = panel

    def _t(self):
        r = self.panel.remoto
        return (r.get("estado") or {}).get("tx") if r.get("ok") else None

    @property
    def activo(self):
        t = self._t()
        return bool(t and t.get("activo"))

    @property
    def ganancia(self):
        t = self._t()
        return float(t["ganancia_real_db"]) if t else 0.0


class Cancelado(Exception):
    pass


def limpio(o):
    """Convierte numpy/NaN/Path a algo que JSON acepta (NaN/inf -> null)."""
    if isinstance(o, dict):
        return {str(k): limpio(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [limpio(v) for v in o]
    if isinstance(o, np.ndarray):
        return limpio(o.tolist())
    if isinstance(o, (bool, np.bool_)):
        return bool(o)
    if isinstance(o, (int, np.integer)):
        return int(o)
    if isinstance(o, (float, np.floating)):
        f = float(o)
        return float(f"{f:.6g}") if math.isfinite(f) else None
    if isinstance(o, Path):
        return str(o)
    return o


def ips_locales():
    ips = set()
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ips.add(info[4][0])
    except Exception:
        pass
    try:                                     # IP de la interfaz con ruta por defecto
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))
        ips.add(s.getsockname()[0])
        s.close()
    except Exception:
        pass
    return sorted(ip for ip in ips if not ip.startswith("127."))


def paquete_captura(iq, res, sen, cfg, overflows=0):
    """Lo que la página necesita para dibujar una captura (pocos KB)."""
    fs = sen.fs
    L = min(len(iq), 3 * sen.largo_periodo)                  # 3 periodos (1.5 ms)
    a = np.abs(iq[:L])
    dec = max(L // 1500, 1)
    env = a[: L // dec * dec].reshape(-1, dec).max(1)
    v = res["valida"]
    out = dict(
        resumen={k: res[k] for k in ("n_validas", "tramas_esperadas", "p_media_dbfs", "p_std_db", "snr_media_db",
                                     "ruido_medio_dbfs", "cfo_medio_hz", "pico_adc", "saturadas",
                                     "ganancia_canal_db")},
        avisos=avisos_captura(res) + ([f"{overflows} overflows (la PC no alcanzó a leer las muestras)"]
                                      if overflows else []),
        tiempo=dict(t_us=np.arange(len(env)) * dec / fs * 1e6, env=env),
        tramas=dict(t_ms=res["inicio"] / fs * 1e3, p=res["p_dbfs"], snr=res["snr_db"], valida=v),
    )
    out["resumen"]["overflows"] = overflows
    if v.any():
        H = res["H"][v]
        out["canal"] = dict(f_mhz=sen.frecuencias / 1e6, h_db=db(np.mean(np.abs(H) ** 2, 0)) - db(np.mean(np.abs(H) ** 2)))
        tau, h = respuesta_impulso(H, sen, cfg)
        pdp = np.mean(np.abs(h) ** 2, 0)
        m = metricas_pdp(tau, pdp, float(cfg["analisis"]["umbral_pdp_db"]))
        sel = (tau > -0.3e-6) & (tau < 1.5e-6)
        out["pdp"] = dict(tau_ns=tau[sel] * 1e9, p_db=db(pdp[sel] / pdp.max()), tau_rms_ns=m["tau_rms_s"] * 1e9,
                          componentes=[(t * 1e9, p) for t, p in m["componentes"]])
        out["iq"] = vista_iq(iq, res, sen, cfg)
    return out


def vista_iq(iq, res, sen, cfg, antes=200, despues=1200):
    """Sólo para graficar (apartado "Señal I/Q"); no cambia ningún resultado.

    Toma la trama válida de mayor SNR y devuelve: sus muestras I(t), Q(t) crudas; la nube I vs Q de la trama
    y del silencio; y los símbolos por subportadora Y(k) = H(k)·X(k) con el canal H ya estimado.
    """
    v = np.flatnonzero(res["valida"])
    LP, fs = sen.largo_preambulo, sen.fs
    G = int(cfg["procesamiento"]["guarda_muestras"])
    ini = res["inicio"].astype(int)
    cands = [i for i in v if ini[i] - antes >= 0 and ini[i] + LP + max(despues, G + 512) <= len(iq)]
    if not cands:
        return None
    k = max(cands, key=lambda i: res["snr_db"][i])
    s = int(ini[k])
    seg = np.asarray(iq[s - antes:s + LP + despues])
    trama = np.asarray(iq[s:s + LP:2])                       # nube: 1 de cada 2 muestras basta
    silencio = np.asarray(iq[s + LP + G:s + LP + G + 512:2])
    Y = res["H"][k] * sen.X                                  # símbolos recibidos por subportadora
    Y = Y / np.mean(np.abs(Y))
    X = sen.X / np.mean(np.abs(sen.X))
    return dict(
        trama=dict(numero=int(np.searchsorted(v, k)) + 1, de=int(len(v)), snr_db=float(res["snr_db"][k]),
                   t_ms=s / fs * 1e3, n_us=sen.N / fs * 1e6, rep=int(sen.R), largo_us=LP / fs * 1e6),
        tiempo=dict(t0_us=-antes / fs * 1e6, dt_us=1e6 / fs, i=seg.real.astype(np.float32),
                    q=seg.imag.astype(np.float32)),
        nube=dict(tr_i=trama.real.astype(np.float32), tr_q=trama.imag.astype(np.float32),
                  si_i=silencio.real.astype(np.float32), si_q=silencio.imag.astype(np.float32)),
        sub=dict(y_re=Y.real, y_im=Y.imag, x_re=X.real, x_im=X.imag, n=int(len(X))),
    )


class Panel:
    def __init__(self, ruta_config=None, red=False, puerto=8000):
        self.ruta_config = ruta_config
        self.red, self.puerto = red, puerto
        self.lock = threading.RLock()
        self.modo = None
        self.rx = self.tx = None
        self.mundo = None
        self._cargar_cfg()
        self.uhd_ok, self.uhd_error = equipos.uhd_disponible()
        self.uhd_version = equipos.uhd_version() if self.uhd_ok else ""
        self.con_lanzador = bool(os.environ.get("LAB03_LANZADOR"))
        try:
            self.uhd_lista = [v for _, v in json.loads(os.environ.get("LAB03_UHD_LISTA", "[]"))]
        except Exception:
            self.uhd_lista = []
        self.reinicio = None
        self.dispositivos, self.buscando = [], False
        self._log, self._log_id = deque(maxlen=500), 0
        self.trabajo = dict(tipo=None, activo=False, texto="", progreso=0, total=0, error="")
        self._hilo, self._cancelar = None, threading.Event()
        self.ultima, self.ver_ultima = None, 0
        self.escaneo, self.ver_escaneo = None, 0
        self.ver_serie = 0
        self.persist = {}
        self.remoto = dict(ok=False, estado=None, error="", t=0)
        self.ultimo_reporte = None
        self.ultimo_export = None
        self._cache_meta = {}
        self.log(f"Panel iniciado. UHD {self.uhd_version if self.uhd_ok else 'NO disponible: sólo simulación'}.")
        threading.Thread(target=self._vigilar_remoto, daemon=True, name="remoto").start()

    # ------------------------------------------------------------------ util
    def _cargar_cfg(self):
        self.cfg = cargar_config(self.ruta_config)
        self.sen = construir_senal(self.cfg)

    def log(self, texto, nivel="info"):
        with self.lock:
            self._log_id += 1
            self._log.append(dict(id=self._log_id, t=datetime.now().strftime("%H:%M:%S"), nivel=nivel, texto=texto))

    @property
    def simulado(self):
        return self.modo in MODOS_SIM

    def carpeta(self):
        return carpeta_datos(self.cfg, self.simulado)

    def _ruta_persist(self):
        # El TX guarda aparte: si TX y RX (simulados) corren en la misma PC no se pisan la serie
        return self.carpeta() / ("panel_estado_tx.json" if self.modo in MODOS_TX else "panel_estado.json")

    def _cargar_persist(self):
        try:
            self.persist = json.loads(self._ruta_persist().read_text(encoding="utf-8"))
        except Exception:
            self.persist = {}
        self.persist.setdefault("sim", dict(PARAMETROS_DEFECTO, d_monitor=1.0))

    def _guardar_persist(self):
        try:
            p = self._ruta_persist()
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(json.dumps(limpio(self.persist), ensure_ascii=False, indent=1), encoding="utf-8")
        except Exception as e:
            self.log(f"No se pudo guardar el estado del panel: {e}", "aviso")

    # ------------------------------------------------------------------ modo
    def buscar_dispositivos(self):
        if not self.uhd_ok or self.buscando:
            return
        self.buscando = True

        def _buscar():
            try:
                self.dispositivos = equipos.buscar_usrp()
                self.log(f"USRP encontrados: {len(self.dispositivos)}"
                         + "".join(f" | {d.get('type', '?')} {d.get('addr', '')}" for d in self.dispositivos))
            except Exception as e:
                self.log(f"Error buscando USRP: {e}", "error")
            finally:
                self.buscando = False
        threading.Thread(target=_buscar, daemon=True).start()

    def cerrar_modo(self):
        self.cancelar(esperar=True)
        for eq in (self.tx, self.rx):
            try:
                if eq:
                    eq.cerrar()
            except Exception:
                pass
        self.rx = self.tx = self.mundo = None
        self.modo = None

    def elegir_modo(self, modo):
        modo = ALIAS_MODO.get(modo, modo)
        if modo not in MODOS:
            raise ValueError(f"Modo desconocido: {modo}")
        if modo not in MODOS_SIM and not self.uhd_ok:
            raise ValueError("Esta PC no tiene UHD (use el Python de radioconda). Sólo está disponible la simulación.")
        self.cerrar_modo()
        self._cargar_cfg()

        def _abrir():
            cfg, sen = self.cfg, self.sen
            self.modo = modo
            self._cargar_persist()
            if modo == "rx_sim":
                time.sleep(0.6)                             # como abrir el USRP (pero más rápido)
                self.mundo = MundoSimulado(cfg, sen, self.persist["sim"])
                self.rx = equipos.RxSim(cfg, sen, self.mundo, None)
                self._conectar_tx_sim()
            elif modo == "tx_sim":
                time.sleep(0.6)
                self.tx = equipos.TxSim(cfg, sen)
            else:
                try:
                    if modo == "rx":
                        self.rx = equipos.RxUsrp(cfg)
                    elif modo == "tx":
                        self.tx = equipos.TxUsrp(cfg, sen)
                    elif modo == "lazo":
                        cfg_l = json.loads(json.dumps(cfg))
                        cfg_l["tx"]["direccion"] = cfg_l["rx"]["direccion"]
                        cfg_l["tx"]["ganancia_db"] = 0.0   # potencia baja: TX y RX están a centímetros
                        self.rx = equipos.RxUsrp(cfg_l)
                        self.tx = equipos.TxUsrp(cfg_l, sen, u=self.rx.u, hilo=self.rx.hilo)
                except uhd_auto.UhdIncompatible as e:
                    self._cambiar_uhd(modo, e)
            b = self.persist.get("bloqueo")
            if b:                                           # al reabrir, respetar las ganancias bloqueadas
                if self.rx and b.get("rx_ganancia") is not None:
                    self.rx.fijar_ganancia(b["rx_ganancia"])
                if self.tx and b.get("tx_ganancia") is not None and modo != "lazo":
                    self.tx.fijar_ganancia(b["tx_ganancia"])
            self.ver_serie += 1
            self.log(f"Modo: {MODOS[modo]}. Datos en {self.carpeta()}")

        try:
            self._lanzar("conectar", f"Conectando ({MODOS[modo]}) ...", _abrir)
        except Exception:
            self.modo = None
            raise

    def _cambiar_uhd(self, modo, e):
        """El USRP necesita otro UHD: pedir al lanzador que reinicie el panel con ese Python."""
        if not (self.con_lanzador and e.siguiente):
            extra = "" if self.con_lanzador else (" Abra el panel con iniciar_panel.bat para que cambie de UHD "
                                                  "automáticamente.")
            raise RuntimeError(str(e) + extra)
        py, ver = e.siguiente
        motivo = f"{e} Cambiando a UHD {ver}: el panel se reinicia solo (unos segundos)."
        uhd_auto.REINICIO.write_text(json.dumps(dict(modo=modo, python=py, uhd=ver, motivo=str(e)),
                                                ensure_ascii=False), encoding="utf-8")
        self.reinicio = dict(uhd=ver, motivo=str(e))

        def _salir():
            time.sleep(2.0)                           # deja que la página vea el aviso
            os._exit(uhd_auto.CODIGO_REINICIO)
        threading.Thread(target=_salir, daemon=True).start()
        raise Reinicio(motivo)

    # ------------------------------------------------------------------ trabajos
    def _conectar_tx_sim(self):
        """Recepción simulada: con TX remoto configurado escucha al TX simulado de la otra PC
        (como en el laboratorio real); sin él, usa un TX virtual en esta misma PC."""
        if self.persist.get("tx_remoto"):
            if self.tx:
                self.tx.cerrar()
            self.tx = None
            self.rx.tx = TxRemoto(self)
        else:
            if not isinstance(self.tx, equipos.TxSim):
                self.tx = equipos.TxSim(self.cfg, self.sen)
                b = self.persist.get("bloqueo")
                if b and b.get("tx_ganancia") is not None:
                    self.tx.fijar_ganancia(b["tx_ganancia"])
            self.rx.tx = self.tx

    def _lanzar(self, tipo, texto, fn, *args):
        with self.lock:
            if self.trabajo["activo"]:
                if self.trabajo["tipo"] == "monitor" and tipo != "monitor":
                    self.cancelar(esperar=True)
                else:
                    raise Ocupado(f"Hay un trabajo en curso: {self.trabajo['texto']}")
            self._cancelar.clear()
            self.trabajo = dict(tipo=tipo, activo=True, texto=texto, progreso=0, total=0, error="",
                                inicio=time.time())

        def _correr():
            try:
                fn(*args)
            except Cancelado:
                self.log(f"{texto} cancelado.", "aviso")
            except Reinicio as e:
                self.trabajo["texto"] = str(e)
                self.log(str(e))
                if tipo == "conectar":
                    self.modo = None
            except Exception as e:
                self.trabajo["error"] = str(e)
                self.log(f"Error en '{tipo}': {e}", "error")
                traceback.print_exc()
                if tipo == "conectar":
                    self.modo = None
            finally:
                self.trabajo["activo"] = False
        self._hilo = threading.Thread(target=_correr, daemon=True, name=tipo)
        self._hilo.start()

    def cancelar(self, esperar=False):
        self._cancelar.set()
        if esperar and self._hilo and self._hilo.is_alive() and self._hilo is not threading.current_thread():
            self._hilo.join(timeout=10)

    def _revisar_cancelar(self):
        if self._cancelar.is_set():
            raise Cancelado()

    def _avance(self, i, n, texto=None):
        self.trabajo["progreso"], self.trabajo["total"] = i, n
        if texto:
            self.trabajo["texto"] = texto

    def _necesita(self, rx=False, tx=False):
        if self.trabajo["tipo"] == "conectar" and self.trabajo["activo"]:
            raise Ocupado("Todavía conectando con el equipo...")
        if rx and not self.rx:
            raise ValueError("Este modo no tiene receptor.")
        if tx and not self.tx:
            raise ValueError("Este modo no tiene transmisor local.")

    # ------------------------------------------------------------------ capturas
    def _n_muestras(self):
        cc = self.cfg["captura"]
        return int(float(cc["duracion_s"]) * self.sen.fs), int(float(cc["descartar_s"]) * self.sen.fs)

    def _publicar(self, iq, res, ovf, contexto):
        paq = paquete_captura(iq, res, self.sen, self.cfg, ovf)
        paq["contexto"] = contexto
        paq["hora"] = datetime.now().strftime("%H:%M:%S")
        with self.lock:
            self.ultima = paq
            self.ver_ultima += 1

    def _punto_monitor(self):
        s = self.persist.get("serie")
        if s:
            pend = [p for p in s["puntos"] if p["estado"] == "pendiente"]
            if pend:
                return dict(pend[0]["punto"], experimento=s["experimento"])
        return dict(experimento="prueba", distancia_m=float(self.persist.get("sim", {}).get("d_monitor", 1.0)))

    def iniciar_monitor(self):
        self._necesita(rx=True)
        n, desc = self._n_muestras()

        def _bucle():
            k = 0
            while not self._cancelar.is_set():
                iq, ovf = self.rx.capturar(n, desc, punto=self._punto_monitor())
                res = procesar_captura(iq, self.sen, self.cfg)
                k += 1
                self._publicar(iq, res, ovf, dict(tipo="monitor", n=k))
                self.trabajo["progreso"] = k
                time.sleep(0.1)
        self._lanzar("monitor", "Monitor en vivo (no guarda)", _bucle)

    def _tx_ganancia_meta(self):
        if self.tx:
            return self.tx.estado()["ganancia_real_db"]
        r = self.remoto.get("estado")
        if self.remoto.get("ok") and r and r.get("tx"):
            return r["tx"]["ganancia_real_db"]
        return None

    def _tx_activo(self):
        if self.tx:
            return self.tx.estado()["activo"]
        r = self.remoto.get("estado")
        if self.remoto.get("ok") and r and r.get("tx"):
            return r["tx"]["activo"]
        return None

    # ------------------------------------------------------------------ series
    def crear_serie(self, d):
        exp = d.get("experimento")
        if exp not in EXPERIMENTOS:
            raise ValueError("Experimento desconocido")

        def nums(x):
            if x in (None, ""):
                return []
            if isinstance(x, (int, float)):
                return [float(x)]
            return [float(v) for v in str(x).replace(",", " ").split()]
        esc = [e for e in str(d.get("escenarios") or "").replace(",", " ").split() if e]
        pos = nums(d.get("posiciones"))
        puntos = generar_puntos(exp, d=nums(d.get("distancias")), escenarios=esc, pos=pos,
                                inicio=float(d.get("inicio") or 0), paso=float(d.get("paso") or 1),
                                puntos=int(float(d.get("puntos") or 0)), etiqueta=d.get("etiqueta") or None)
        n_cap = int(d.get("capturas") or (1 if exp == "pequena_escala" else self.cfg["captura"]["capturas_por_punto"]))
        with self.lock:
            self.persist["serie"] = dict(
                id=uuid.uuid4().hex[:8], experimento=exp, nota=d.get("nota", ""), capturas=n_cap,
                creada=datetime.now().isoformat(timespec="seconds"),
                puntos=[dict(id=i, punto=p, estado="pendiente", capturas=[]) for i, p in enumerate(puntos)])
            self.ver_serie += 1
            self._guardar_persist()
        self.log(f"Serie '{exp}' creada: {len(puntos)} punto(s) x {n_cap} captura(s).")

    def borrar_serie(self):
        with self.lock:
            self.persist.pop("serie", None)
            self.ver_serie += 1
            self._guardar_persist()

    def _punto(self, pid):
        s = self.persist.get("serie")
        if not s:
            raise ValueError("No hay una serie creada.")
        if pid in (None, "", "siguiente"):
            pend = [p for p in s["puntos"] if p["estado"] == "pendiente"]
            if not pend:
                raise ValueError("No quedan puntos pendientes.")
            return s, pend[0]
        for p in s["puntos"]:
            if p["id"] == int(pid):
                return s, p
        raise ValueError("Punto no encontrado.")

    def saltar_punto(self, pid):
        s, p = self._punto(pid)
        with self.lock:
            p["estado"] = "saltado" if p["estado"] == "pendiente" else "pendiente"
            self.ver_serie += 1
            self._guardar_persist()

    def medir(self, pid=None, todos=False):
        self._necesita(rx=True)
        s, primero = self._punto(pid)
        if self._tx_activo() is False:
            self.log("Atención: el TX figura APAGADO; la captura sólo tendrá ruido.", "aviso")

        def _medir_uno(p):
            n, desc = self._n_muestras()
            if p["capturas"]:                              # repetir: las anteriores van a la papelera
                for c in p["capturas"]:
                    try:
                        mover_a_papelera(self.carpeta(), c["archivo"])
                    except FileNotFoundError:
                        pass
                p["capturas"] = []
            p["estado"] = "midiendo"
            self.ver_serie += 1
            e_rx = self.rx.estado()
            g_tx = self._tx_ganancia_meta()
            for j in range(s["capturas"]):
                self._revisar_cancelar()
                self._avance(j, s["capturas"], f"Midiendo {p['punto']['etiqueta']} ({j + 1}/{s['capturas']})")
                iq, ovf = self.rx.capturar(n, desc, punto=dict(p["punto"], experimento=s["experimento"]))
                res = procesar_captura(iq, self.sen, self.cfg)
                meta = meta_captura(p["punto"], s["experimento"], j, self.cfg, e_rx, overflows=ovf,
                                    nota=s.get("nota", ""), simulado=self.simulado, tx_ganancia_db=g_tx)
                ruta = guardar_captura(self.carpeta(), iq, meta)
                p["capturas"].append(dict(
                    archivo=str(ruta), p=res["p_media_dbfs"], snr=res["snr_media_db"], cfo=res["cfo_medio_hz"],
                    validas=res["n_validas"], esperadas=res["tramas_esperadas"], pico=res["pico_adc"],
                    avisos=avisos_captura(res)))
                self._publicar(iq, res, ovf, dict(tipo="medida", punto=p["punto"]["etiqueta"], captura=j + 1,
                                                 de=s["capturas"], experimento=s["experimento"]))
                self.ver_serie += 1
            ok = [c for c in p["capturas"] if c["validas"]]
            p["estado"] = "medido" if ok else "error"
            p["hora"] = datetime.now().strftime("%H:%M:%S")
            P = [c["p"] for c in ok]
            txt = (f"P = {db(np.mean(10 ** (np.array(P) / 10))):.2f} dBFS, SNR {np.mean([c['snr'] for c in ok]):.1f} dB"
                   if ok else "SIN TRAMAS VÁLIDAS")
            self.log(f"{s['experimento']} · {p['punto']['etiqueta']}: {txt}", "info" if ok else "error")
            self.ver_serie += 1
            self._guardar_persist()

        def _trabajo():
            if todos:
                for p in [q for q in s["puntos"] if q["estado"] == "pendiente"]:
                    self._revisar_cancelar()
                    _medir_uno(p)
            else:
                _medir_uno(primero)
        try:
            self._lanzar("medir", f"Midiendo {primero['punto']['etiqueta']}", _trabajo)
        except Ocupado:
            raise

    # ------------------------------------------------------------------ espectro
    def escanear(self, inicio_mhz, fin_mhz):
        self._necesita(rx=True)
        ini, fin = float(inicio_mhz) * 1e6, float(fin_mhz) * 1e6
        if not (fin > ini + 12e6):
            raise ValueError("El rango debe ser mayor a 12 MHz.")
        from .. import espectro as esp

        def _publicar(F, P, final=False):
            piso = float(np.percentile(P, 10)) if len(P) else 0.0     # piso de ruido (la mediana cae sobre el WiFi)
            d = dict(f_mhz=F / 1e6, p_db=P, piso=piso, final=final, frecuencia_cfg_mhz=self.cfg["frecuencia_hz"] / 1e6,
                     bw_mhz=float(self.cfg["senal"]["ancho_banda_hz"]) / 1e6)
            if final and len(F) > 10:
                fc, p99 = esp.ventana_mas_limpia(F, P, float(self.cfg["senal"]["ancho_banda_hz"]))
                d.update(mejor_mhz=fc / 1e6, mejor_p99=p99 - piso)
                d["bandas"] = [(a / 1e6, b / 1e6, pk) for a, b, pk in esp.bandas(F, P)[1]]
            with self.lock:
                self.escaneo = d
                self.ver_escaneo += 1

        def _avance(i, n, F, P):
            self._revisar_cancelar()
            self._avance(i, n, f"Escaneando {i}/{n}")
            _publicar(F, P)

        def _trabajo():
            if self._tx_activo():
                self.log("El TX está encendido: verá su propia señal en el espectro.", "aviso")
            F, P = self.rx.escanear(ini, fin, al_avanzar=_avance)
            _publicar(F, P, final=True)
            self.log(f"Escaneo listo. Ventana más limpia: {self.escaneo.get('mejor_mhz', 0):.1f} MHz")
        self._lanzar("escaneo", "Escaneando espectro", _trabajo)

    # ------------------------------------------------------------------ TX / ganancias / config
    def tx_encender(self, encender):
        self._necesita(tx=True)
        if encender:
            self.tx.iniciar()
            self.log("TX transmitiendo.")
        else:
            self.tx.detener()
            self.log("TX detenido.")

    def fijar_ganancia(self, lado, valor):
        b = self.persist.get("bloqueo")
        if b:
            raise ValueError("La configuración está BLOQUEADA (serie en curso). Desbloquee para cambiar ganancias.")
        lim = {"rx": (0, 38), "tx": (0, 31.5)}[lado]
        v = min(max(float(valor), lim[0]), lim[1])
        eq = self.rx if lado == "rx" else self.tx
        if not eq:
            raise ValueError(f"No hay {lado.upper()} local en este modo.")
        eq.fijar_ganancia(v)
        self.log(f"Ganancia {lado.upper()} = {v:.1f} dB")

    def guardar_config(self, d):
        if self.persist.get("bloqueo"):
            raise ValueError("La configuración está bloqueada.")
        cambios = {}
        if d.get("usar_ganancias_actuales"):
            if self.rx:
                cambios["rx.ganancia_db"] = float(self.rx.estado()["ganancia_real_db"])
            if self.tx and self.modo != "lazo":
                cambios["tx.ganancia_db"] = float(self.tx.estado()["ganancia_real_db"])
        for k in ("rx.ganancia_db", "tx.ganancia_db", "frecuencia_hz"):
            if d.get(k) not in (None, ""):
                cambios[k] = float(d[k])
        for k in ("rx.direccion", "tx.direccion", "rx.antena", "tx.antena"):
            if d.get(k):
                cambios[k] = str(d[k])
        if not cambios:
            raise ValueError("Nada que guardar.")
        guardar_valores(cambios, self.ruta_config)
        self.log("config.yaml actualizado: " + ", ".join(f"{k} = {v}" for k, v in cambios.items()))
        frec_cambio = "frecuencia_hz" in cambios and float(cambios["frecuencia_hz"]) != self.cfg["frecuencia_hz"]
        self._cargar_cfg()
        if self.modo and (frec_cambio or any(k.endswith(("direccion", "antena")) for k in cambios)):
            self.log("Reabriendo el equipo con la nueva configuración ...")
            self.elegir_modo(self.modo)
        return cambios

    def bloquear(self, bloquear):
        with self.lock:
            if bloquear:
                self.persist["bloqueo"] = dict(
                    rx_ganancia=self.rx.estado()["ganancia_real_db"] if self.rx else None,
                    tx_ganancia=self._tx_ganancia_meta(), frecuencia_mhz=self.cfg["frecuencia_hz"] / 1e6,
                    fecha=datetime.now().isoformat(timespec="seconds"))
                self.log("Configuración BLOQUEADA: las ganancias no se pueden cambiar hasta desbloquear.")
            else:
                self.persist.pop("bloqueo", None)
                self.log("Configuración desbloqueada.", "aviso")
            self._guardar_persist()

    def fijar_sim(self, d):
        if not self.mundo:
            raise ValueError("Sólo en Recepción simulada.")
        p = self.persist["sim"]
        for k in ("n", "p0_dbfs", "sigma_sombra_db", "ruido_dbfs", "cfo_hz", "k_rice", "d_monitor"):
            if d.get(k) not in (None, ""):
                p[k] = float(d[k])
        if d.get("semilla") not in (None, ""):
            p["semilla"] = int(float(d["semilla"]))
        if "interferencia" in d:
            p["interferencia"] = bool(d["interferencia"])
        if isinstance(d.get("obstaculos"), dict):
            p["obstaculos"] = {str(k): float(v) for k, v in d["obstaculos"].items()}
        self.mundo.p.update({k: v for k, v in p.items() if k != "d_monitor"})
        self._guardar_persist()
        self.log("Parámetros de la simulación actualizados.")

    # ------------------------------------------------------------------ TX remoto (opción B)
    def fijar_remoto(self, url):
        url = (url or "").strip().rstrip("/")
        if url and not url.startswith("http"):
            url = "http://" + url
        if url and ":" not in url.split("//", 1)[1]:
            url += ":8000"
        self.persist["tx_remoto"] = url
        self.remoto = dict(ok=False, estado=None, error="", t=0)
        self._guardar_persist()
        if self.modo == "rx_sim" and self.rx:
            with self.lock:
                self._conectar_tx_sim()
        self.log(f"TX remoto: {url or '(ninguno)'}"
                 + (" — se usa el TX virtual de esta PC" if self.modo == "rx_sim" and not url else ""))

    def _pedir_remoto(self, ruta, datos=None, timeout=2.0):
        url = self.persist.get("tx_remoto")
        if not url:
            raise ValueError("No hay TX remoto configurado.")
        body = json.dumps(datos).encode() if datos is not None else None
        req = urllib.request.Request(url + ruta, data=body, method="POST" if body is not None else "GET",
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode())

    def _vigilar_remoto(self):
        while True:
            if self.persist.get("tx_remoto") and self.modo in ("rx", "rx_sim"):
                try:
                    e = self._pedir_remoto("/api/estado?log_desde=999999999", timeout=1.5)
                    self.remoto = dict(ok=True, estado=dict(modo=e.get("modo"), tx=e.get("tx")), error="", t=time.time())
                except Exception as ex:
                    self.remoto = dict(ok=False, estado=None, error=str(getattr(ex, "reason", ex)) or type(ex).__name__, t=time.time())
            time.sleep(2.0)

    def remoto_accion(self, accion, datos=None):
        rutas = {"encender": "/api/tx/encender", "apagar": "/api/tx/apagar", "ganancia": "/api/ganancia"}
        if accion not in rutas:
            raise ValueError("Acción remota desconocida")
        d = dict(datos or {})
        if accion == "ganancia":
            if self.persist.get("bloqueo"):
                raise ValueError("Configuración bloqueada.")
            d["lado"] = "tx"
        try:
            r = self._pedir_remoto(rutas[accion], d)
        except urllib.error.HTTPError as e:
            raise ValueError(f"El panel TX respondió: {e.read().decode(errors='replace')[:200]}")
        except Exception as e:
            raise ValueError(f"No se pudo contactar al TX remoto: {getattr(e, 'reason', e)}")
        self.log(f"TX remoto: {accion} {d.get('valor', '')}".strip())
        return r

    # ------------------------------------------------------------------ datos
    def listar_datos(self):
        carpeta = self.carpeta()
        filas = []
        for r in listar_capturas(carpeta):
            try:
                st = r.stat()
                c = self._cache_meta.get(str(r))
                if not c or c[0] != st.st_mtime:
                    c = (st.st_mtime, leer_meta(r))
                    self._cache_meta[str(r)] = c
                m = c[1]
                filas.append(dict(ruta=str(r.relative_to(carpeta)).replace("\\", "/"), experimento=m.get("experimento"),
                                  etiqueta=m.get("etiqueta"), captura=m.get("captura"), fecha=m.get("fecha"),
                                  distancia_m=m.get("distancia_m"), escenario=m.get("escenario"),
                                  posicion_cm=m.get("posicion_cm"), rx_g=m.get("rx_ganancia_db"),
                                  tx_g=m.get("tx_ganancia_db"), simulado=m.get("simulado"), nota=m.get("nota"),
                                  mb=st.st_size / 1e6))
            except Exception as e:
                filas.append(dict(ruta=str(r.relative_to(carpeta)), experimento="?", error=str(e)))
        resumen = {}
        for f in filas:
            e = resumen.setdefault(f["experimento"], dict(capturas=0, puntos=set(), ganancias=set()))
            e["capturas"] += 1
            e["puntos"].add(f.get("etiqueta"))
            e["ganancias"].add((f.get("rx_g"), f.get("tx_g")))
        resumen = {k: dict(capturas=v["capturas"], puntos=len(v["puntos"]),
                           ganancias=sorted([list(g) for g in v["ganancias"]], key=str)) for k, v in resumen.items()}
        pap = carpeta_papelera(carpeta)
        n_pap = len(list(pap.glob("*/*.npz"))) if pap.exists() else 0
        return dict(carpeta=str(carpeta), filas=filas, resumen=resumen, papelera=n_pap, simulado=self.simulado)

    def _ruta_dato(self, rel):
        carpeta = self.carpeta().resolve()
        r = (carpeta / rel).resolve()
        if carpeta not in r.parents or r.suffix != ".npz":
            raise ValueError("Ruta no válida")
        return r

    def ver_captura(self, rel):
        iq, meta = cargar_captura(self._ruta_dato(rel))
        res = procesar_captura(iq, self.sen, self.cfg)
        paq = paquete_captura(iq, res, self.sen, self.cfg, meta.get("overflows", 0))
        paq["meta"] = {k: v for k, v in meta.items() if k != "senal"}
        return paq

    def borrar_datos(self, rutas):
        n = 0
        for rel in rutas:
            mover_a_papelera(self.carpeta(), self._ruta_dato(rel))
            n += 1
        self.log(f"{n} captura(s) movidas a {carpeta_papelera(self.carpeta()).name}/")
        return n

    def progreso_practica(self):
        carpeta = self.carpeta()
        out = {}
        for e in EXPERIMENTOS:
            out[e] = len(list((carpeta / e).glob("*.npz"))) if (carpeta / e).exists() else 0
        return out

    # ------------------------------------------------------------------ reporte y exportar
    def generar_reporte(self, latex=True):
        from ..generar import generar_reporte

        def _trabajo():
            t0 = time.time()
            r = generar_reporte(self.cfg, simulado=self.simulado, latex=latex, progreso=lambda s: self.log(s.strip()))
            self.ultimo_reporte = dict(lineas=r["lineas"], n=r["n_capturas"], segundos=time.time() - t0,
                                       hora=datetime.now().strftime("%H:%M:%S"), simulado=self.simulado)
            for ln in r["lineas"]:
                self.log(ln)
            self.log(f"Reporte listo en {time.time() - t0:.1f} s.")
        self._lanzar("reporte", "Generando reporte", _trabajo)

    def ruta_reporte(self):
        from ..generar import rutas_salida
        return rutas_salida(self.simulado)[1]

    def exportar(self, tipo):
        if tipo not in ("resultados", "codigo", "todo"):
            raise ValueError("Tipo de exportación desconocido")

        def _trabajo():
            CARPETA_EXPORTES.mkdir(exist_ok=True)
            sello = datetime.now().strftime("%Y%m%d_%H%M%S")
            nombre = f"LAB03_{tipo}{'_SIMULADO' if self.simulado and tipo != 'codigo' else ''}_{sello}.zip"
            destino = CARPETA_EXPORTES / nombre
            archivos = []
            if tipo in ("codigo", "todo"):
                for patron in ("*.py", "lab/*.py", "lab/panel/*.py", "lab/panel/web/*", "config.yaml", "README.md",
                               "requirements.txt", "iniciar_panel.bat", "informe/informe.tex"):
                    archivos += [p for p in RAIZ.glob(patron) if p.is_file()]
            if tipo in ("resultados", "todo"):
                from ..generar import rutas_salida
                salida, html = rutas_salida(self.simulado)
                archivos += [p for p in (html, salida / "resultados.tex", RAIZ / "informe" / "informe.tex",
                                         RAIZ / "config.yaml") if p.exists()]
                archivos += sorted((salida / "figs").glob("*")) if (salida / "figs").exists() else []
            if tipo == "todo":
                archivos += listar_capturas(self.carpeta())
            archivos = list(dict.fromkeys(archivos))
            with zipfile.ZipFile(destino, "w", zipfile.ZIP_DEFLATED) as z:
                for i, p in enumerate(archivos):
                    self._revisar_cancelar()
                    self._avance(i, len(archivos), f"Exportando {i + 1}/{len(archivos)}")
                    comp = zipfile.ZIP_STORED if p.suffix == ".npz" else zipfile.ZIP_DEFLATED
                    z.write(p, p.relative_to(RAIZ).as_posix(), compress_type=comp)
                if tipo in ("resultados", "todo"):
                    z.writestr("resumen_capturas.csv", self._csv_resumen())
            self.ultimo_export = dict(nombre=nombre, mb=destino.stat().st_size / 1e6, archivos=len(archivos))
            self.log(f"Exportado: exportes/{nombre} ({self.ultimo_export['mb']:.1f} MB, {len(archivos)} archivos)")
        self._lanzar("exportar", f"Exportando ({tipo})", _trabajo)

    def _csv_resumen(self):
        from ..analisis import cargar_todo
        caps = cargar_todo(self.carpeta(), self.cfg, self.sen, progreso=None)
        f = io.StringIO()
        w = csv.writer(f)
        cols = ["experimento", "etiqueta", "captura", "distancia_m", "escenario", "posicion_cm",
                "rx_ganancia_db", "tx_ganancia_db", "fecha"]
        w.writerow(["archivo"] + cols + ["tramas_validas", "tramas_esperadas", "p_media_dbfs", "p_std_db",
                                         "snr_db", "ruido_dbfs", "cfo_hz", "pico_adc"])
        for c in caps:
            m, r = c["meta"], c["res"]
            w.writerow([Path(c["ruta"]).name] + [m.get(k, "") for k in cols] +
                       [r["n_validas"], r["tramas_esperadas"]] +
                       [f"{r[k]:.3f}" if np.isfinite(r[k]) else "" for k in
                        ("p_media_dbfs", "p_std_db", "snr_media_db", "ruido_medio_dbfs", "cfo_medio_hz", "pico_adc")])
        return f.getvalue()

    def senal(self):
        """La trama que transmite el TX (sección 2.1a): forma de onda y espectro."""
        sen = self.sen
        n = sen.largo_preambulo + 600
        x = sen.periodo[:n]
        X = np.fft.fftshift(np.fft.fft(sen.s, 8 * sen.N))
        f = np.fft.fftshift(np.fft.fftfreq(8 * sen.N, 1 / sen.fs))
        return limpio(dict(t_us=np.arange(n) / sen.fs * 1e6, re=x.real, im=x.imag, f_mhz=f / 1e6,
                           psd_db=db(np.abs(X) ** 2 / np.max(np.abs(X) ** 2)), N=sen.N, R=sen.R,
                           subportadoras=len(sen.k), trama_us=sen.largo_preambulo / sen.fs * 1e6,
                           periodo_ms=sen.largo_periodo / sen.fs * 1e3, bw_mhz=sen.ancho_banda / 1e6))

    # ------------------------------------------------------------------ estado (lo que consulta la página)
    def estado(self, log_desde=0):
        with self.lock:
            logs = [x for x in self._log if x["id"] > log_desde]
        e = dict(
            modo=self.modo, modos=MODOS, uhd_ok=self.uhd_ok, uhd_error=self.uhd_error, uhd_version=self.uhd_version,
            uhd_lista=self.uhd_lista, con_lanzador=self.con_lanzador, reinicio=self.reinicio,
            dispositivos=self.dispositivos, buscando=self.buscando,
            trabajo={k: v for k, v in self.trabajo.items()}, log=logs,
            ver=dict(ultima=self.ver_ultima, escaneo=self.ver_escaneo, serie=self.ver_serie),
            red=dict(activa=self.red, puerto=self.puerto, ips=ips_locales() if self.red else []),
            cfg=dict(frecuencia_mhz=self.cfg["frecuencia_hz"] / 1e6, tasa_msps=self.sen.fs / 1e6,
                     lambda_cm=self.cfg["lambda_m"] * 100, rx=self.cfg["rx"], tx=self.cfg["tx"],
                     ancho_banda_mhz=self.sen.ancho_banda / 1e6, capturas_por_punto=self.cfg["captura"]["capturas_por_punto"],
                     duracion_ms=float(self.cfg["captura"]["duracion_s"]) * 1e3, d0_m=float(self.cfg["analisis"]["d0_m"]),
                     trama_us=self.sen.largo_preambulo / self.sen.fs * 1e6,
                     periodo_ms=self.sen.largo_periodo / self.sen.fs * 1e3),
            bloqueo=self.persist.get("bloqueo"), tx_remoto=self.persist.get("tx_remoto", ""),
            remoto=self.remoto, sim=self.persist.get("sim") if self.mundo else None,
            reporte=self.ultimo_reporte, export=self.ultimo_export,
            reporte_existe=bool(self.modo) and self.ruta_reporte().exists(),
        )
        try:
            e["rx"] = self.rx.estado() if self.rx else None
            e["tx"] = self.tx.estado() if self.tx else None
        except Exception as ex:
            e["rx"] = e["tx"] = None
            e["error_equipo"] = str(ex)
        if self.modo:
            e["progreso"] = self.progreso_practica()
        return limpio(e)

    def serie(self):
        return limpio(dict(serie=self.persist.get("serie"), ver=self.ver_serie))
