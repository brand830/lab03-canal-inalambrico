"""Generación del reporte (la usan reporte.py y el panel web)."""
from .analisis import analizar_todo, cargar_todo
from .config import RAIZ
from .datos import carpeta_datos
from .latex import figuras, resultados_tex
from .reporte_html import generar_html
from .senal import construir_senal


def rutas_salida(simulado):
    salida = RAIZ / ("salida_sim" if simulado else "informe")
    html = (salida / "reporte_simulado.html") if simulado else (RAIZ / "reporte.html")
    return salida, html


def generar_reporte(cfg, simulado=False, latex=True, progreso=print):
    """Procesa todas las capturas y escribe el HTML (+ figuras y tablas LaTeX).

    Devuelve dict(html=ruta, figs=carpeta, lineas=[resumen de resultados], n_capturas)."""
    sen = construir_senal(cfg)
    carpeta = carpeta_datos(cfg, simulado)
    progreso(f"Leyendo capturas de {carpeta} ...")
    caps = cargar_todo(carpeta, cfg, sen, progreso=progreso)
    progreso(f"{len(caps)} capturas procesadas. Analizando ...")
    A = analizar_todo(caps, sen, cfg)

    salida, html_ruta = rutas_salida(simulado)
    html_ruta.parent.mkdir(parents=True, exist_ok=True)
    html_ruta.write_text(generar_html(A, sen, cfg, simulado, len(caps)), encoding="utf-8")
    progreso(f"Reporte HTML: {html_ruta}")

    if latex:
        hechas = figuras(A, sen, cfg, salida / "figs")
        resultados_tex(A, cfg, salida / "resultados.tex")
        progreso(f"Figuras ({len(hechas)}): {salida / 'figs'}  |  tablas: {salida / 'resultados.tex'}")

    lineas = []
    D = A["distancia"]
    if D and "n" in D:
        lineas.append(f"2.2  n = {D['n']:.2f} ± {D['n_ic95']:.2f}, P(d0) = {D['p0']:.2f} dBFS, σ = {D['sigma']:.2f} dB")
    if A["obstruccion"]:
        lineas.append("2.3  " + ", ".join(f"{f['escenario']}: {f['atenuacion']:.1f} dB"
                                          for f in A["obstruccion"]["filas"]))
    if A["pequena_escala"]:
        p = A["pequena_escala"]
        lineas.append(f"2.4  rango {p['rango_db']:.1f} dB, σ {p['std_db']:.1f} dB, K = {p['k']:.2f}")
    if A["multitrayecto"]:
        lineas.append("2.5  " + ", ".join(f"{e['escenario']}: τrms {e['tau_rms_s'] * 1e9:.0f} ns"
                                          for e in A["multitrayecto"]["escenarios"]))
    return dict(html=html_ruta, figs=salida / "figs", lineas=lineas, n_capturas=len(caps), caps=caps)
