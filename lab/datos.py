"""Guardado y carga de capturas: cada captura es un .npz con las I/Q y metadatos."""
import json
import re
from datetime import datetime
from pathlib import Path

import numpy as np

from .config import RAIZ

EXPERIMENTOS = ("prueba", "distancia", "obstruccion", "pequena_escala", "multitrayecto")


def carpeta_datos(cfg, simulado=False):
    nombre = cfg["datos"]["carpeta_simulada" if simulado else "carpeta"]
    p = Path(nombre)
    return p if p.is_absolute() else RAIZ / p


def _limpio(texto):
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", str(texto)).strip("_") or "x"


def guardar_captura(carpeta, iq, meta):
    carpeta = Path(carpeta) / meta["experimento"]
    carpeta.mkdir(parents=True, exist_ok=True)
    meta = dict(meta)
    meta.setdefault("fecha", datetime.now().isoformat(timespec="seconds"))
    sello = datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:-3]
    ruta = carpeta / f"{sello}_{_limpio(meta.get('etiqueta', ''))}_{meta.get('captura', 0):02d}.npz"
    # int16 = misma resolución que el formato sc16 del USRP, la mitad de espacio
    iq = np.asarray(iq, np.complex64)
    q = np.clip(np.round(np.column_stack((iq.real, iq.imag)) * 32767), -32768, 32767)
    np.savez(ruta, iq16=q.astype(np.int16), meta=json.dumps(meta, ensure_ascii=False))
    return ruta


def cargar_captura(ruta):
    with np.load(ruta) as z:
        q = z["iq16"].astype(np.float32) / 32767
        return (q[:, 0] + 1j * q[:, 1]).astype(np.complex64), json.loads(str(z["meta"]))


def listar_capturas(carpeta, experimento=None):
    carpeta = Path(carpeta)
    if not carpeta.exists():
        return []
    patron = f"{experimento}/*.npz" if experimento else "*/*.npz"
    return sorted(carpeta.glob(patron))
