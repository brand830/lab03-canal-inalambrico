"""Procesa todas las capturas y genera el reporte HTML + figuras/tablas para LaTeX.

    python reporte.py            # datos reales (data/)  -> reporte.html, informe/figs, informe/resultados.tex
    python reporte.py --sim      # datos simulados        -> salida_sim/reporte_simulado.html (+ figs)
"""
import argparse
import time

from lab.analisis import analizar_todo, cargar_todo
from lab.config import RAIZ, cargar_config, consola_utf8
from lab.datos import carpeta_datos
from lab.latex import figuras, resultados_tex
from lab.reporte_html import generar_html
from lab.senal import construir_senal


def main():
    consola_utf8()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sim", action="store_true", help="usar data_sim/ (datos sintéticos)")
    ap.add_argument("--sin-latex", action="store_true")
    ap.add_argument("--config", default=None)
    a = ap.parse_args()

    t0 = time.time()
    cfg = cargar_config(a.config)
    sen = construir_senal(cfg)
    carpeta = carpeta_datos(cfg, a.sim)
    print(f"Leyendo capturas de {carpeta} ...")
    caps = cargar_todo(carpeta, cfg, sen)
    print(f"{len(caps)} capturas procesadas. Analizando ...")
    A = analizar_todo(caps, sen, cfg)

    salida = RAIZ / ("salida_sim" if a.sim else "informe")
    html_ruta = (salida / "reporte_simulado.html") if a.sim else (RAIZ / "reporte.html")
    html_ruta.parent.mkdir(parents=True, exist_ok=True)
    html_ruta.write_text(generar_html(A, sen, cfg, a.sim, len(caps)), encoding="utf-8")
    print(f"Reporte HTML: {html_ruta}")

    if not a.sin_latex:
        hechas = figuras(A, sen, cfg, salida / "figs")
        resultados_tex(A, cfg, salida / "resultados.tex")
        print(f"Figuras ({len(hechas)}): {salida / 'figs'}  |  tablas: {salida / 'resultados.tex'}")

    D = A["distancia"]
    if D and "n" in D:
        print(f"  2.2  n = {D['n']:.2f} ± {D['n_ic95']:.2f}, P(d0) = {D['p0']:.2f} dBFS, σ = {D['sigma']:.2f} dB")
    if A["obstruccion"]:
        print("  2.3  " + ", ".join(f"{f['escenario']}: {f['atenuacion']:.1f} dB" for f in A["obstruccion"]["filas"]))
    if A["pequena_escala"]:
        p = A["pequena_escala"]
        print(f"  2.4  rango {p['rango_db']:.1f} dB, σ {p['std_db']:.1f} dB, K = {p['k']:.2f}")
    if A["multitrayecto"]:
        print("  2.5  " + ", ".join(f"{e['escenario']}: τrms {e['tau_rms_s'] * 1e9:.0f} ns"
                                  for e in A["multitrayecto"]["escenarios"]))
    print(f"Listo en {time.time() - t0:.1f} s")


if __name__ == "__main__":
    main()
