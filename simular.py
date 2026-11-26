"""Genera capturas SINTÉTICAS (carpeta data_sim/) para probar el procesamiento y el
reporte sin hardware. Los parámetros del canal son conocidos, así se verifica que
el análisis los recupera. NO usar estos datos en el informe.

    python simular.py
    python reporte.py --sim
"""
import argparse
import shutil

import numpy as np

from lab.config import cargar_config, consola_utf8
from lab.datos import carpeta_datos, guardar_captura
from lab.senal import construir_senal
from lab.simulador import MULTI, OBSTACULOS_LOTE, TAPS_SALA, VERDAD, Canal, campo_pequena_escala

def main():
    consola_utf8()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--semilla", type=int, default=3)
    ap.add_argument("--duracion", type=float, default=0.02, help="s por captura")
    a = ap.parse_args()

    cfg = cargar_config()
    sen = construir_senal(cfg)
    rng = np.random.default_rng(a.semilla)
    ch = Canal(cfg, sen, rng, a.duracion)
    dest = carpeta_datos(cfg, simulado=True)
    if dest.exists():
        shutil.rmtree(dest)
    lam = cfg["lambda_m"]
    base = dict(simulado=True, frecuencia_hz=cfg["frecuencia_hz"], tasa_muestreo=sen.fs,
                rx_ganancia_db=cfg["rx"]["ganancia_db"], rx_antena=cfg["rx"]["antena"],
                tx_ganancia_db=cfg["tx"]["ganancia_db"], overflows=0, nota="SIMULADO",
                senal=cfg["senal"], verdad=VERDAD)
    taps_sala = TAPS_SALA
    total = 0

    def p_dist(d):
        return VERDAD["p0_dbfs"] - 10 * VERDAD["n"] * np.log10(d / cfg["analisis"]["d0_m"])

    def fases(taps):
        f = rng.uniform(0, 2 * np.pi, len(taps))
        f[0] = 0.0
        return f

    # 2.1 prueba
    iq = ch.generar(p_dist(1.0), taps_sala, fases(taps_sala))
    guardar_captura(dest, iq, dict(base, experimento="prueba", etiqueta="prueba", distancia_m=1.0, captura=0))
    total += 1

    # 2.2 distancia (la sombra y los ecos cambian de un punto a otro)
    for d in (0.5, 0.75, 1, 1.5, 2, 3, 4, 5, 6, 8):
        sombra = rng.normal(0, VERDAD["sigma_sombra_db"])
        fs_ = fases(taps_sala)
        for j in range(5):
            iq = ch.generar(p_dist(d) + sombra + rng.normal(0, 0.2), taps_sala, fs_)
            guardar_captura(dest, iq, dict(base, experimento="distancia", etiqueta=f"d{d:g}m",
                                           distancia_m=d, captura=j))
            total += 1

    # 2.3 obstrucciones (d = 3 m, mismo punto -> mismos ecos)
    fs_ = fases(taps_sala)
    for esc, at in OBSTACULOS_LOTE.items():
        for j in range(5):
            iq = ch.generar(p_dist(3) - at + rng.normal(0, 0.3), taps_sala, fs_)
            guardar_captura(dest, iq, dict(base, experimento="obstruccion", etiqueta=esc,
                                           escenario=esc, distancia_m=3.0, captura=j))
            total += 1

    # 2.4 pequeña escala (d = 2 m, 0..60 cm cada 1 cm ~ 5 lambda). El desvanecimiento
    # lo produce el campo espacial; el canal en retardo es de un solo trayecto.
    pos = np.arange(0, 61, 1.0)
    campo = campo_pequena_escala(pos / 100, lam, VERDAD["k_rice_peq"], rng)
    for x, c in zip(pos, campo):
        iq = ch.generar(p_dist(2) + 20 * np.log10(np.abs(c)), [(0, 1.0)], [0.0])
        guardar_captura(dest, iq, dict(base, experimento="pequena_escala", etiqueta=f"x{x:g}cm",
                                       posicion_cm=float(x), distancia_m=2.0, captura=0))
        total += 1

    # 2.5 multitrayecto
    for esc, taps in MULTI.items():
        fs_ = fases(taps)
        for j in range(5):
            iq = ch.generar(p_dist(3), taps, fs_)
            guardar_captura(dest, iq, dict(base, experimento="multitrayecto", etiqueta=esc,
                                           escenario=esc, distancia_m=3.0, captura=j))
            total += 1

    print(f"{total} capturas sintéticas en {dest}")
    print(f"Verdad: n={VERDAD['n']}, P(d0)={VERDAD['p0_dbfs']} dBFS, CFO={VERDAD['cfo_hz']} Hz, "
          f"obstáculos={OBSTACULOS_LOTE}, K_rice={VERDAD['k_rice_peq']}")


if __name__ == "__main__":
    main()
