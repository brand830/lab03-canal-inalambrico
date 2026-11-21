"""Receptor (tu PC): captura I/Q, detecta las tramas, mide potencia y guarda (2.1c,d).

Ejemplos:
  python rx.py prueba --continuo                 # calibrar ganancias / alinear (no guarda)
  python rx.py prueba                            # una captura de referencia (sección 2.1)
  python rx.py distancia --d 0.5 1 1.5 2 3 4 5   # pide mover el RX entre puntos
  python rx.py obstruccion --d 3 --escenario LOS libro persona metal
  python rx.py pequena_escala --d 2 --inicio 0 --paso 1 --puntos 61   # posiciones en cm
  python rx.py multitrayecto --escenario LOS multitrayecto

Opciones comunes: -n (capturas por punto), --sin-pausa, --nota "texto".
"""
import argparse
import sys
import time

import numpy as np

from lab import usrp
from lab.config import cargar_config, consola_utf8
from lab.datos import EXPERIMENTOS, carpeta_datos, guardar_captura
from lab.procesamiento import procesar_captura
from lab.senal import construir_senal


def puntos_de(a):
    """Lista de dicts con los metadatos de cada punto de medida."""
    base = {}
    if a.experimento == "distancia":
        if not a.d:
            sys.exit("distancia: indique --d 0.5 1 2 ...")
        return [{"distancia_m": d, "etiqueta": f"d{d:g}m"} for d in a.d]
    if a.d and len(a.d) == 1:
        base["distancia_m"] = a.d[0]
    if a.experimento in ("obstruccion", "multitrayecto"):
        if not a.escenario:
            sys.exit(f"{a.experimento}: indique --escenario LOS ...")
        return [{**base, "escenario": e, "etiqueta": e} for e in a.escenario]
    if a.experimento == "pequena_escala":
        pos = a.pos if a.pos else [a.inicio + i * a.paso for i in range(a.puntos)]
        if not pos:
            sys.exit("pequena_escala: indique --pos ... o --inicio/--paso/--puntos")
        return [{**base, "posicion_cm": round(p, 3), "etiqueta": f"x{p:g}cm"} for p in pos]
    return [{**base, "etiqueta": a.etiqueta or "prueba"}]


def linea(res, sen):
    if res["n_validas"] == 0:
        return (f"tramas {len(res['p_dbfs'])}/{res['tramas_esperadas']} | SIN TRAMAS VÁLIDAS "
                f"(pico ADC {res['pico_adc']:.2f})")
    return (f"tramas {res['n_validas']:3d}/{res['tramas_esperadas']} | "
            f"P {res['p_media_dbfs']:7.2f} dBFS (std {res['p_std_db']:.2f}) | "
            f"SNR {res['snr_media_db']:5.1f} dB | ruido {res['ruido_medio_dbfs']:6.1f} dBFS | "
            f"CFO {res['cfo_medio_hz']/1e3:+6.2f} kHz | pico ADC {res['pico_adc']:.2f}")


def avisos(res):
    out = []
    if res["pico_adc"] > 0.9 or res["saturadas"]:
        out.append("SATURACIÓN: baje la ganancia RX (o TX) y repita.")
    if res["n_validas"] and res["snr_media_db"] < 12:
        out.append("SNR baja: suba la ganancia (y manténgala fija en toda la serie).")
    if res["n_validas"] and res["n_validas"] < 0.7 * res["tramas_esperadas"]:
        out.append("Se perdieron tramas: ¿interferencia o TX detenido?")
    return out


def main():
    consola_utf8()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("experimento", choices=EXPERIMENTOS)
    ap.add_argument("--d", type=float, nargs="+", help="distancia(s) TX-RX en metros")
    ap.add_argument("--escenario", nargs="+", help="nombre(s) del escenario (LOS primero)")
    ap.add_argument("--pos", type=float, nargs="+", help="posiciones en cm (pequena_escala)")
    ap.add_argument("--inicio", type=float, default=0.0)
    ap.add_argument("--paso", type=float, default=1.0, help="cm entre posiciones")
    ap.add_argument("--puntos", type=int, default=0)
    ap.add_argument("-n", "--capturas", type=int, default=None)
    ap.add_argument("--etiqueta", default=None)
    ap.add_argument("--nota", default="")
    ap.add_argument("--sin-pausa", action="store_true", help="no esperar Enter entre puntos")
    ap.add_argument("--continuo", action="store_true", help="(prueba) medir en bucle sin guardar")
    ap.add_argument("--config", default=None)
    a = ap.parse_args()

    cfg = cargar_config(a.config)
    sen = construir_senal(cfg)
    cc = cfg["captura"]
    n_cap = a.capturas or (1 if a.experimento == "pequena_escala" else int(cc["capturas_por_punto"]))
    n_muestras = int(float(cc["duracion_s"]) * cfg["tasa_muestreo"])
    descartar = int(float(cc["descartar_s"]) * cfg["tasa_muestreo"])

    u, st = usrp.abrir_rx(cfg)
    e = usrp.estado(u, "rx")
    print(f"RX listo: {e['frecuencia_real_hz']/1e6:.3f} MHz | {e['tasa_real']/1e6:.2f} MS/s | "
          f"ganancia {e['ganancia_real_db']:.1f} dB | antena {e['antena']}")

    if a.continuo:
        print("Modo continuo (Ctrl+C para salir). No se guarda nada.")
        try:
            while True:
                iq, ovf = usrp.capturar(st, n_muestras, descartar)
                res = procesar_captura(iq, sen, cfg)
                print(linea(res, sen) + (f" | overflows {ovf}" if ovf else ""))
                for w in avisos(res):
                    print("   ! " + w)
                time.sleep(0.2)
        except KeyboardInterrupt:
            return

    carpeta = carpeta_datos(cfg)
    puntos = puntos_de(a)
    print(f"{a.experimento}: {len(puntos)} punto(s) x {n_cap} captura(s). Datos en {carpeta}")
    for i, pto in enumerate(puntos, 1):
        desc = ", ".join(f"{k}={v}" for k, v in pto.items() if k != "etiqueta")
        if not a.sin_pausa:
            r = input(f"\n[{i}/{len(puntos)}] Prepare: {desc or pto['etiqueta']}  "
                      f"-> Enter para medir (s = saltar, q = salir): ").strip().lower()
            if r == "q":
                break
            if r == "s":
                continue
        for j in range(n_cap):
            iq, ovf = usrp.capturar(st, n_muestras, descartar)
            res = procesar_captura(iq, sen, cfg)
            meta = dict(pto, experimento=a.experimento, captura=j, nota=a.nota, simulado=False,
                        frecuencia_hz=e["frecuencia_real_hz"], tasa_muestreo=e["tasa_real"],
                        rx_ganancia_db=e["ganancia_real_db"], rx_antena=e["antena"],
                        tx_ganancia_db=cfg["tx"]["ganancia_db"], overflows=ovf,
                        senal=cfg["senal"])
            ruta = guardar_captura(carpeta, iq, meta)
            print(f"  cap {j+1}/{n_cap}: " + linea(res, sen) + (f" | overflows {ovf}" if ovf else ""))
            for w in avisos(res):
                print("   ! " + w)
        print(f"  guardado en {ruta.parent}")
    print("\nListo. Genere el reporte con:  python reporte.py")


if __name__ == "__main__":
    main()
