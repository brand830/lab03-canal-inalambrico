"""Transmisor (PC del compañero): envía la trama conocida de forma periódica (2.1b).

Uso:
    python tx.py                  # usa config.yaml
    python tx.py --ganancia 12    # solo para la calibración inicial; luego fijarla en config.yaml
Ctrl+C para detener.
"""
import argparse
import signal
import time

from lab import usrp
from lab.config import cargar_config, consola_utf8
from lab.senal import construir_senal


def main():
    consola_utf8()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", default=None)
    ap.add_argument("--ganancia", type=float, default=None, help="sobrescribe tx.ganancia_db")
    ap.add_argument("--direccion", default=None, help="p.ej. addr=192.168.10.2")
    a = ap.parse_args()

    cfg = cargar_config(a.config)
    if a.ganancia is not None:
        cfg["tx"]["ganancia_db"] = a.ganancia
    if a.direccion:
        cfg["tx"]["direccion"] = a.direccion
    sen = construir_senal(cfg)

    u, st = usrp.abrir_tx(cfg)
    e = usrp.estado(u, "tx")
    print(f"TX listo: {e['frecuencia_real_hz']/1e6:.3f} MHz | {e['tasa_real']/1e6:.2f} MS/s | "
          f"ganancia {e['ganancia_real_db']:.1f} dB | antena {e['antena']}")
    print(f"Trama: {sen.R} x {sen.N} muestras ({sen.largo_preambulo/sen.fs*1e6:.1f} us), "
          f"periodo {sen.largo_periodo/sen.fs*1e3:.2f} ms, BW {sen.ancho_banda/1e6:.2f} MHz")
    print("Transmitiendo... (Ctrl+C para detener)")

    parar = {"v": False}
    signal.signal(signal.SIGINT, lambda *_: parar.__setitem__("v", True))
    t0 = time.time()
    n = usrp.transmitir_en_bucle(st, sen.periodo, lambda: parar["v"])
    dt = time.time() - t0
    print(f"\nDetenido. {n/1e6:.1f} M muestras en {dt:.1f} s ({n/dt/1e6:.2f} MS/s efectivos)")


if __name__ == "__main__":
    main()
