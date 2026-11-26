"""Carga de config.yaml y utilidades comunes."""
import sys
from pathlib import Path

import yaml

RAIZ = Path(__file__).resolve().parent.parent
C = 299_792_458.0


def cargar_config(ruta=None):
    ruta = Path(ruta) if ruta else RAIZ / "config.yaml"
    with open(ruta, encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    cfg["frecuencia_hz"] = float(cfg["frecuencia_hz"])
    cfg["tasa_muestreo"] = float(cfg["tasa_muestreo"])
    cfg["lambda_m"] = C / cfg["frecuencia_hz"]
    return cfg


def consola_utf8():
    """La consola de Windows usa cp1252; evita errores al imprimir símbolos."""
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


def guardar_valores(cambios, ruta=None):
    """Cambia valores de config.yaml SIN perder los comentarios.

    cambios: {"rx.ganancia_db": 25, "frecuencia_hz": 2.473e9, ...} (sección.clave o clave)."""
    import re
    ruta = Path(ruta) if ruta else RAIZ / "config.yaml"
    with open(ruta, encoding="utf-8", newline="") as f:     # conserva los saltos de línea originales
        lineas = f.read().splitlines(keepends=True)
    pendientes = dict(cambios)
    seccion = None
    for i, completa in enumerate(lineas):
        ln = completa.rstrip("\r\n")
        salto = completa[len(ln):]
        m = re.match(r"(\s*)([A-Za-z_]\w*):(.*)", ln)
        if not m:
            continue
        sangria, clave, resto = m.groups()
        valor, _, comentario = resto.partition("#")       # (no hay '#' dentro de los valores)
        if not sangria:
            seccion = clave if not valor.strip() else None
            nombre = clave
        else:
            nombre = f"{seccion}.{clave}" if seccion else clave
        if nombre in pendientes:
            v = pendientes.pop(nombre)
            if isinstance(v, str):
                texto = f'"{v}"'
            elif isinstance(v, float) and abs(v) >= 1e5:
                texto = f"{v:.7g}".replace("e+0", "e").replace("e+", "e")     # 2.4725e09 -> 2.4725e9
            else:
                texto = f"{v:g}" if isinstance(v, float) else str(v)
            nuevo = f"{sangria}{clave}: {texto}"
            if comentario:                                 # mantener el comentario en su columna
                columna = len(sangria) + len(clave) + 1 + len(valor)
                nuevo = nuevo.ljust(max(columna, len(nuevo) + 1)) + "#" + comentario
            lineas[i] = nuevo + salto
    if pendientes:
        raise KeyError(f"No se encontraron en config.yaml: {', '.join(pendientes)}")
    with open(ruta, "w", encoding="utf-8", newline="") as f:
        f.write("".join(lineas))
