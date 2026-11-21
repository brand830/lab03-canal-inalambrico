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
