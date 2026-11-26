"""Selección automática de la versión de UHD según el USRP conectado.

Cada USRP sólo funciona con la versión de UHD que corresponde al FPGA grabado en él (en el laboratorio:
X300 -> UHD 4.8, X310 -> UHD 4.10). Una PC puede tener varias instalaciones (radioconda con UHD 4.8 y el
entorno "lab03uhd" con UHD 4.10, ver instalar_uhd.bat). Este módulo:

  * encuentra los Python de la PC que tienen UHD (con numpy, scipy y pyyaml),
  * recuerda qué UHD le sirvió a cada USRP (por número de serie) en .lab03_uhd.json (local, no va a git),
  * si un USRP no abre por incompatibilidad, elige otro Python con el que reintentar:
      - los scripts (rx.py, tx.py, ...) se relanzan solos con ese Python,
      - el panel pide al lanzador (lab/lanzador.py) que lo reinicie con ese Python.

Al importarse sólo usa la biblioteca estándar: el lanzador lo usa con cualquier Python.

    python -m lab.uhd_auto --refrescar      # lista los UHD de esta PC y lo que recuerda de cada USRP
"""
import json
import os
import re
import subprocess
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
ARCHIVO = RAIZ / ".lab03_uhd.json"          # memoria local (en .gitignore)
REINICIO = RAIZ / ".lab03_reinicio.json"    # pedido del panel al lanzador
CODIGO_REINICIO = 75                        # código de salida del panel: "reiníciame con otro UHD"
ENTORNO = "lab03uhd"                        # entorno que crea instalar_uhd.bat (UHD 4.10)
EN_PANEL = False                            # el panel lo pone en True: allí el cambio lo hace el lanzador


class UhdIncompatible(RuntimeError):
    """El USRP no funciona con el UHD de este Python. `siguiente` = (python, versión) con el que reintentar."""

    def __init__(self, mensaje, serial=None, siguiente=None):
        super().__init__(mensaje)
        self.serial, self.siguiente = serial, siguiente


# ---------------------------------------------------------------------------- memoria local
def _cargar():
    try:
        return json.loads(ARCHIVO.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _guardar(d):
    try:
        tmp = ARCHIVO.with_suffix(".tmp")
        tmp.write_text(json.dumps(d, indent=1, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, ARCHIVO)
    except Exception:
        pass                                 # sin permiso de escritura: sólo se pierde la memoria


def _clave(py):
    return os.path.normcase(os.path.abspath(str(py)))


def _ver_tupla(v):
    return tuple(int(x) for x in re.findall(r"\d+", v or "")[:4]) or (0,)


# ---------------------------------------------------------------------------- Python con UHD en esta PC
def _rutas_posibles():
    home = Path(os.environ.get("USERPROFILE") or Path.home())
    bases = [home / n for n in ("radioconda", "miniforge3", "mambaforge", "miniconda3", "anaconda3")]
    bases += [Path(r"C:\radioconda"), Path(r"C:\ProgramData\radioconda")]
    rutas = []
    for b in bases:
        for patron in ("python.exe", "envs/*/python.exe", "bin/python", "envs/*/bin/python"):
            rutas += sorted(b.glob(patron))
    rutas.append(Path(sys.executable))
    vistas, out = set(), []
    for r in rutas:
        if r.exists() and _clave(r) not in vistas:
            vistas.add(_clave(r))
            out.append(r)
    return out


def _probar(py):
    """Versión de UHD de ese Python (None si no tiene uhd + numpy + scipy + yaml)."""
    try:
        r = subprocess.run([str(py), "-c", "import uhd, numpy, scipy, yaml; print(uhd.get_version_string())"],
                           capture_output=True, text=True, timeout=120,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        lineas = [x.strip() for x in r.stdout.splitlines() if x.strip()]
        return lineas[-1].replace("-release", "") if r.returncode == 0 and lineas else None
    except Exception:
        return None


def candidatos(refrescar=False):
    """[(python, versión_uhd)] de esta PC, del UHD más nuevo al más antiguo (con caché por fecha del ejecutable)."""
    d = _cargar()
    cache = d.setdefault("pythons", {})
    out, cambio = [], False
    for py in _rutas_posibles():
        k, mt = _clave(py), py.stat().st_mtime
        c = cache.get(k)
        if refrescar or not c or c.get("mtime") != mt:
            c = cache[k] = dict(mtime=mt, uhd=_probar(py))
            cambio = True
        if c.get("uhd"):
            out.append((str(py), c["uhd"]))
    if cambio:
        _guardar(d)
    return sorted(out, key=lambda x: _ver_tupla(x[1]), reverse=True)


def version_actual():
    try:
        import uhd
        return uhd.get_version_string().replace("-release", "")
    except Exception:
        return "?"


# ---------------------------------------------------------------------------- qué UHD sirve a cada USRP
def identificar(direccion):
    """(serial, producto) del USRP en esa dirección, o (None, None). uhd.find no depende del FPGA."""
    try:
        import uhd
        for dev in uhd.find(direccion):
            dd = dict(dev.to_dict()) if hasattr(dev, "to_dict") else {k: dev.get(k) for k in dev.keys()}
            if dd.get("serial"):
                return dd["serial"], dd.get("product") or dd.get("type") or "USRP"
    except Exception:
        pass
    return None, None


def es_incompatible(exc):
    s = str(exc).lower()
    return "rfnoc_graph" in s or "compat" in s or "fpga image" in s


def registrar(serial, producto, ok):
    d = _cargar()
    e = d.setdefault("equipos", {}).setdefault(serial, {})
    e["producto"] = producto
    fallos = set(e.get("fallos", []))
    if ok:
        e["python"], e["uhd"] = sys.executable, version_actual()
        fallos.discard(_clave(sys.executable))
    else:
        fallos.add(_clave(sys.executable))
    e["fallos"] = sorted(fallos)
    _guardar(d)


def python_recordado(serial):
    """(python, versión) que ya funcionó con este USRP, si es OTRO Python y sigue instalado."""
    e = _cargar().get("equipos", {}).get(serial or "", {})
    py = e.get("python")
    if py and Path(py).exists() and _clave(py) != _clave(sys.executable):
        return py, e.get("uhd", "?")
    return None


def siguiente(serial):
    """Otro (python, versión) que todavía no falló con este USRP (el UHD más nuevo primero)."""
    malos = set(_cargar().get("equipos", {}).get(serial or "", {}).get("fallos", [])) | {_clave(sys.executable)}
    for py, v in candidatos():
        if _clave(py) not in malos:
            return py, v
    return None


def relanzar_script(py, motivo):
    """Scripts: vuelve a ejecutar el mismo comando con otro Python y termina con su código de salida."""
    saltos = int(os.environ.get("LAB03_SALTOS", "0"))
    if saltos >= 4:
        return
    print(f"\n>>> {motivo}\n>>> Reintentando automáticamente con UHD de: {py}\n", flush=True)
    sys.exit(subprocess.call([str(py)] + sys.argv, env=dict(os.environ, LAB03_SALTOS=str(saltos + 1))))


def abrir_multiusrp(direccion):
    """uhd.usrp.MultiUSRP(direccion) eligiendo solo el UHD que sirve para ese USRP."""
    import uhd
    serial, producto = identificar(direccion)
    if serial:
        rec = python_recordado(serial)
        if rec:
            msg = (f"El {producto} (serie {serial}) funciona con UHD {rec[1]}; este Python tiene UHD "
                   f"{version_actual()}.")
            if EN_PANEL:
                raise UhdIncompatible(msg, serial, rec)
            relanzar_script(rec[0], msg)
    try:
        u = uhd.usrp.MultiUSRP(direccion)
    except RuntimeError as e:
        if not (serial and es_incompatible(e)):
            raise
        registrar(serial, producto, ok=False)
        sig = siguiente(serial)
        msg = (f"El {producto} (serie {serial}) no funciona con UHD {version_actual()}: su FPGA corresponde a "
               "otra versión de UHD.")
        if sig is None:
            raise UhdIncompatible(msg + " Ningún otro UHD instalado en esta PC sirve: ejecute instalar_uhd.bat "
                                  "(una sola vez) o consulte al docente qué versión tiene ese FPGA.", serial) from e
        if not EN_PANEL:
            relanzar_script(sig[0], msg)
        raise UhdIncompatible(msg, serial, sig) from e
    if serial:
        registrar(serial, producto, ok=True)
    return u


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    lista = candidatos(refrescar="--refrescar" in sys.argv)
    print("UHD disponibles en esta PC (el panel prueba primero el más nuevo):")
    for py, v in lista:
        print(f"  UHD {v:10s}  {py}")
    if not lista:
        print("  (ninguno: sólo funcionará la simulación; instale radioconda)")
    eq = _cargar().get("equipos", {})
    if eq:
        print("USRP recordados en esta PC:")
        for s, e in eq.items():
            print(f"  {e.get('producto', '?'):6s} serie {s}: funciona con UHD {e.get('uhd', '?')}")
