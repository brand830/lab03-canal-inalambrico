"""Procesa todas las capturas y genera el reporte HTML + figuras/tablas para LaTeX.

    python reporte.py            # datos reales (data/)  -> reporte.html, informe/figs, informe/resultados.tex
    python reporte.py --sim      # datos simulados        -> salida_sim/reporte_simulado.html (+ figs)
(El panel web hace lo mismo con el botón "Generar reporte".)
"""
import argparse
import time

from lab.config import cargar_config, consola_utf8
from lab.generar import generar_reporte


def main():
    consola_utf8()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sim", action="store_true", help="usar data_sim/ (datos sintéticos)")
    ap.add_argument("--sin-latex", action="store_true")
    ap.add_argument("--config", default=None)
    a = ap.parse_args()

    t0 = time.time()
    r = generar_reporte(cargar_config(a.config), simulado=a.sim, latex=not a.sin_latex)
    for ln in r["lineas"]:
        print("  " + ln)
    print(f"Listo en {time.time() - t0:.1f} s")


if __name__ == "__main__":
    main()
