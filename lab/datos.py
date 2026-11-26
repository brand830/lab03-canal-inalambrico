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


def leer_meta(ruta):
    """Sólo los metadatos (no carga las I/Q: el .npz se lee por partes)."""
    with np.load(ruta) as z:
        return json.loads(str(z["meta"]))


def carpeta_papelera(carpeta):
    """Las capturas descartadas se mueven aquí (fuera de data/, el análisis no las ve)."""
    carpeta = Path(carpeta)
    return carpeta.parent / f"{carpeta.name}_papelera"


def mover_a_papelera(carpeta, ruta):
    ruta = Path(ruta)
    destino = carpeta_papelera(carpeta) / ruta.parent.name
    destino.mkdir(parents=True, exist_ok=True)
    nuevo = destino / ruta.name
    ruta.replace(nuevo)
    return nuevo


def generar_puntos(experimento, d=None, escenarios=None, pos=None, inicio=0.0, paso=1.0, puntos=0,
                   etiqueta=None):
    """Lista de dicts con los metadatos de cada punto de medida (la usan rx.py y el panel)."""
    base = {}
    d = list(d or [])
    if experimento == "distancia":
        if not d:
            raise ValueError("distancia: indique las distancias (p. ej. 0.5 1 2 ...)")
        return [{"distancia_m": float(x), "etiqueta": f"d{float(x):g}m"} for x in d]
    if len(d) == 1:
        base["distancia_m"] = float(d[0])
    if experimento in ("obstruccion", "multitrayecto"):
        if not escenarios:
            raise ValueError(f"{experimento}: indique los escenarios (LOS primero)")
        return [{**base, "escenario": e, "etiqueta": e} for e in escenarios]
    if experimento == "pequena_escala":
        pos = list(pos) if pos else [inicio + i * paso for i in range(int(puntos))]
        if not pos:
            raise ValueError("pequena_escala: indique las posiciones o inicio/paso/puntos")
        return [{**base, "posicion_cm": round(float(p), 3), "etiqueta": f"x{float(p):g}cm"} for p in pos]
    return [{**base, "etiqueta": etiqueta or "prueba"}]


def meta_captura(punto, experimento, captura, cfg, estado_rx, overflows=0, nota="", simulado=False,
                 tx_ganancia_db=None):
    """Metadatos que se guardan junto a cada captura."""
    return dict(punto, experimento=experimento, captura=captura, nota=nota, simulado=simulado,
                frecuencia_hz=estado_rx["frecuencia_real_hz"], tasa_muestreo=estado_rx["tasa_real"],
                rx_ganancia_db=estado_rx["ganancia_real_db"], rx_antena=estado_rx["antena"],
                tx_ganancia_db=cfg["tx"]["ganancia_db"] if tx_ganancia_db is None else tx_ganancia_db,
                overflows=overflows, senal=cfg["senal"])
