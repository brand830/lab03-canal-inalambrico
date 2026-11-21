"""Prueba con UN solo USRP: transmite por TX/RX y recibe por RX2 al mismo tiempo.

Verifica toda la cadena (señal -> USRP -> detección -> potencia -> canal) sin el
segundo equipo. Como TX y RX comparten reloj, el CFO medido debe ser ~0 Hz.
Usa potencia TX baja (por defecto 0 dB) dentro de la banda ISM.

    python prueba_lazo.py
    python prueba_lazo.py --ganancia-tx 5 --capturas 5
"""
import argparse
import threading
import time

import numpy as np

from lab import usrp
from lab.config import cargar_config, consola_utf8
from lab.procesamiento import metricas_pdp, procesar_captura, respuesta_impulso
from lab.senal import construir_senal


def main():
    consola_utf8()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ganancia-tx", type=float, default=0.0)
    ap.add_argument("--capturas", type=int, default=3)
    a = ap.parse_args()

    cfg = cargar_config()
    cfg["tx"]["ganancia_db"] = a.ganancia_tx
    cfg["tx"]["direccion"] = cfg["rx"]["direccion"]
    sen = construir_senal(cfg)
    u, st_rx = usrp.abrir_rx(cfg)
    u, st_tx = usrp.abrir_tx(cfg, u)
    print(f"Un USRP: TX {u.get_tx_antenna()} @ {u.get_tx_gain():.1f} dB  ->  RX {u.get_rx_antenna()} @ "
          f"{u.get_rx_gain():.1f} dB, {u.get_rx_freq() / 1e6:.3f} MHz")

    parar = threading.Event()
    hilo = threading.Thread(target=usrp.transmitir_en_bucle, args=(st_tx, sen.periodo, parar.is_set), daemon=True)
    hilo.start()
    time.sleep(0.5)
    n = int(cfg["captura"]["duracion_s"] * sen.fs)
    try:
        for i in range(a.capturas):
            iq, ovf = usrp.capturar(st_rx, n, int(0.01 * sen.fs))
            r = procesar_captura(iq, sen, cfg)
            if r["n_validas"] == 0:
                print(f"  cap {i + 1}: sin tramas válidas (detectadas {len(r['p_dbfs'])}, pico ADC {r['pico_adc']:.3f})")
                continue
            tau, h = respuesta_impulso(r["H"][r["valida"]], sen, cfg)
            m = metricas_pdp(tau, np.mean(np.abs(h) ** 2, 0))
            print(f"  cap {i + 1}: tramas {r['n_validas']}/{r['tramas_esperadas']} | P {r['p_media_dbfs']:.2f} dBFS "
                  f"(std {r['p_std_db']:.2f}) | SNR {r['snr_media_db']:.1f} dB | CFO {r['cfo_medio_hz']:+.1f} Hz | "
                  f"τrms {m['tau_rms_s'] * 1e9:.0f} ns | pico ADC {r['pico_adc']:.3f}" + (f" | ovf {ovf}" if ovf else ""))
    finally:
        parar.set()
        hilo.join(timeout=3)
    print("Prueba terminada.")


if __name__ == "__main__":
    main()
