"""Reporte HTML interactivo (un solo archivo, Plotly embebido, funciona sin internet)."""
import html
from datetime import datetime

import numpy as np
import plotly.graph_objects as go
import plotly.io as pio
from plotly.offline import get_plotlyjs
from plotly.subplots import make_subplots

COL = ["#2563eb", "#dc2626", "#059669", "#d97706", "#7c3aed", "#0891b2", "#db2777", "#4b5563"]
CONF = {"displaylogo": False, "responsive": True,
        "toImageButtonOptions": {"format": "png", "scale": 2}}


def _fig(fig, alto=420):
    fig.update_layout(template="plotly_white", height=alto, margin=dict(l=60, r=20, t=50, b=50),
                      font=dict(family="Inter, Segoe UI, sans-serif", size=13),
                      legend=dict(orientation="h", yanchor="bottom", y=1.02, x=0))
    return f'<div class="fig">{pio.to_html(fig, full_html=False, include_plotlyjs=False, config=CONF)}</div>'


def _e(x):
    return html.escape(str(x))


def _tabla(cab, filas, clase=""):
    th = "".join(f"<th>{_e(c)}</th>" for c in cab)
    tr = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in f) + "</tr>" for f in filas)
    return f'<div class="tabla-wrap"><table class="{clase}"><thead><tr>{th}</tr></thead><tbody>{tr}</tbody></table></div>'


def _n(x, d=2, u=""):
    if x is None or (isinstance(x, float) and not np.isfinite(x)):
        return "—"
    return f"{x:.{d}f}{u}"


def _avisos(lst):
    return "".join(f'<div class="aviso">⚠ {_e(a)}</div>' for a in lst or [])


def _kpis(items):
    return '<div class="kpis">' + "".join(
        f'<div class="kpi"><div class="kv">{v}</div><div class="kl">{_e(k)}</div></div>' for k, v in items) + "</div>"


def _vacio(cmd):
    return f'<div class="vacio">Sin capturas para esta sección todavía. Medir con:<pre>{_e(cmd)}</pre></div>'


# ---------------------------------------------------------------------------

def sec_senal(S, sen, cfg):
    p = cfg["senal"]
    txt = f"""
<p><b>Diseño (2.1a).</b> La trama son <b>{sen.R} repeticiones</b> de un símbolo de <b>{sen.N} muestras</b>
({sen.N / sen.fs * 1e6:.1f} µs) seguidas de silencio hasta completar {sen.largo_periodo} muestras
({sen.largo_periodo / sen.fs * 1e3:.2f} ms). El símbolo se define en frecuencia: las {len(sen.k)} subportadoras con
|f| ≤ {sen.ancho_banda / 2e6:.2f} MHz (sin DC) llevan una secuencia <b>Zadoff-Chu</b> (raíz {p['zc_raiz']}), de
amplitud constante → espectro plano, ideal para estimar H(f) = Y(f)/X(f).</p>
<ul>
<li><b>Detección:</b> métrica de Schmidl-Cox M(d) = |Σ r*[d+m] r[d+m+N]|² / (E₁E₂), insensible al desfase de
frecuencia (CFO) entre los dos USRP; vale ≈1 sobre la trama y ≈0 con ruido.</li>
<li><b>CFO:</b> ∠P/(2πN) · f<sub>s</sub>, rango ±{sen.fs / (2 * sen.N) / 1e3:.1f} kHz (los osciladores del N210 son de ±2.5 ppm).</li>
<li><b>Sincronismo fino:</b> correlación cruzada con el preámbulo conocido tras corregir el CFO.</li>
<li><b>Potencia (2.1d):</b> P = media(|r|²) en la trama − ruido; el ruido se mide en el silencio con
mediana(|r|²)/ln 2 (robusto a ráfagas WiFi/Bluetooth). Se descartan tramas con SNR &lt; {cfg['procesamiento']['snr_minimo_db']} dB o atípicas (&gt; 3·MAD).</li>
<li><b>Canal:</b> la 1ª repetición actúa como prefijo cíclico ({sen.N / sen.fs * 1e6:.1f} µs ≫ retardos en interiores),
las otras {sen.R - 1} se promedian en frecuencia.</li>
</ul>
<p class="nota">Unidades: dBFS = dB respecto a la escala completa del ADC (el N210 no está calibrado en potencia
absoluta); sirve para comparar mientras las ganancias se mantengan fijas.</p>"""
    if not S:
        return txt + _vacio("python rx.py prueba")
    d = S["demo"]
    tx = S["tx"]
    f1 = make_subplots(rows=1, cols=2, subplot_titles=("Trama transmitida |x(t)| (un periodo)",
                                                        "Espectro: transmitido vs recibido"))
    f1.add_trace(go.Scatter(x=tx["t"] * 1e6, y=np.abs(tx["x"]), name="|x(t)|", line=dict(color=COL[0], width=1)), 1, 1)
    f1.add_trace(go.Scatter(x=tx["f"] / 1e6, y=tx["p"], name="TX", line=dict(color=COL[0])), 1, 2)
    f1.add_trace(go.Scatter(x=S["rx_psd"]["f"] / 1e6, y=S["rx_psd"]["p"], name="RX (captura demo)",
                            line=dict(color=COL[1])), 1, 2)
    f1.update_xaxes(title_text="t (µs)", row=1, col=1)
    f1.update_xaxes(title_text="f - f<sub>c</sub> (MHz)", row=1, col=2)
    f1.update_yaxes(title_text="amplitud", row=1, col=1)
    f1.update_yaxes(title_text="dB (normalizado)", range=[-60, 3], row=1, col=2)

    t = d["t"] * 1e3
    f2 = make_subplots(rows=3, cols=1, shared_xaxes=True, vertical_spacing=0.06,
                       subplot_titles=("|r(t)| recibido", "Métrica de Schmidl-Cox M(d)",
                                       "Correlación con el preámbulo (tras corregir CFO)"))
    f2.add_trace(go.Scattergl(x=t, y=d["abs_r"], name="|r|", line=dict(color=COL[7], width=1)), 1, 1)
    f2.add_trace(go.Scattergl(x=t[:len(d["M"])], y=d["M"], name="M(d)", line=dict(color=COL[0])), 2, 1)
    f2.add_hline(y=cfg["procesamiento"]["umbral_deteccion"], line=dict(dash="dash", color=COL[1]), row=2, col=1)
    f2.add_trace(go.Scattergl(x=t[:len(d["xc"])], y=d["xc"], name="correlación", line=dict(color=COL[2])), 3, 1)
    for i in d["inicios"]:
        f2.add_vline(x=i / sen.fs * 1e3, line=dict(color=COL[1], width=1, dash="dot"))
    f2.update_xaxes(title_text="t (ms)", row=3, col=1)
    f2.update_layout(showlegend=False)

    de = S["deteccion"]
    r = d["res"]
    meta = d["meta"]
    kp = _kpis([("tramas detectadas / esperadas (todas las capturas)", f"{de['tramas_det']} / {de['tramas_esp']}"),
                ("tramas válidas", f"{de['tramas_val']}"),
                ("CFO medio entre USRPs", f"{_n(de['cfo_media'] / 1e3, 2)} kHz"),
                ("desv. estándar del CFO", f"{_n(de['cfo_std'], 0)} Hz")])
    filas = []
    v = r["valida"]
    for k in range(min(8, len(r["inicio"]))):
        filas.append([r["inicio"][k], f"{r['inicio'][k] / sen.fs * 1e3:.3f}", _n(r["cfo_hz"][k], 0),
                      _n(r["p_dbfs"][k]), _n(r["ruido_dbfs"][k]), _n(r["snr_db"][k], 1), _n(r["rho"][k], 3),
                      "✔" if v[k] else "✘"])
    return (txt + kp + _fig(f1, 380) +
            f"<h4>Detección automática — captura «{_e(meta.get('experimento'))} / {_e(meta.get('etiqueta'))}»</h4>"
            + _fig(f2, 620) +
            _tabla(["muestra", "t (ms)", "CFO (Hz)", "P (dBFS)", "ruido (dBFS)", "SNR (dB)", "ρ", "válida"], filas))


def sec_distancia(D, cfg):
    if not D:
        return _vacio("python rx.py distancia --d 0.5 0.75 1 1.5 2 3 4 5 6 8")
    out = _avisos(D["avisos"])
    fig = go.Figure()
    sel = np.random.default_rng(0).permutation(len(D["tramas_p"]))[:3000]
    fig.add_trace(go.Scattergl(x=D["tramas_d"][sel] * np.exp(np.random.default_rng(1).normal(0, 0.015, len(sel))),
                               y=D["tramas_p"][sel], mode="markers", name="tramas individuales",
                               marker=dict(size=3, color=COL[7], opacity=0.25)))
    fig.add_trace(go.Scatter(x=D["d"], y=D["P"], mode="markers", name="media por captura",
                             marker=dict(size=7, color=COL[0], symbol="circle-open")))
    tb = D["tabla"]
    fig.add_trace(go.Scatter(x=[f["d"] for f in tb], y=[f["p_media"] for f in tb], mode="markers",
                             name="media por distancia", marker=dict(size=11, color=COL[1], symbol="diamond"),
                             error_y=dict(type="data", array=[f["std_capturas"] for f in tb], visible=True)))
    if "n" in D:
        fig.add_trace(go.Scatter(x=D["modelo_d"], y=D["modelo_p"], name=f"modelo: n = {D['n']:.2f}",
                                 line=dict(color=COL[2], width=3)))
        fig.add_trace(go.Scatter(x=D["modelo_d"], y=D["libre_p"], name="referencia n = 2 (espacio libre)",
                                 line=dict(color=COL[3], dash="dash")))
    fig.update_xaxes(type="log", title_text="distancia d (m) — escala log")
    fig.update_yaxes(title_text="potencia recibida (dBFS)")
    fig.update_layout(title="Potencia recibida vs distancia")
    out += _fig(fig, 480)
    if "n" in D:
        out += _kpis([("exponente de pérdida n", f"{D['n']:.2f} ± {D['n_ic95']:.2f}"),
                      (f"P(d₀ = {D['d0']:g} m)", f"{D['p0']:.2f} dBFS"),
                      ("desv. sombra σ (residuos)", f"{D['sigma']:.2f} dB"),
                      ("R²", f"{D['r2']:.3f}")])
        out += (f"<p><b>Modelo log-distancia (2.2d):</b> P<sub>r</sub>(d) = P<sub>r</sub>(d₀) − 10·n·log₁₀(d/d₀) + X<sub>σ</sub>, "
                f"ajustado por mínimos cuadrados sobre {len(D['P'])} capturas. Equivalente: PL(d) = PL(d₀) + 10·n·log₁₀(d/d₀) "
                f"con PL(d₀) en espacio libre = 20·log₁₀(4πd₀/λ) = {D['fspl_d0']:.1f} dB. El intervalo de n es al 95 %.</p>")
        fr = go.Figure(go.Scatter(x=D["d"], y=D["resid"], mode="markers", marker=dict(color=COL[0], size=8)))
        fr.add_hline(y=0, line=dict(color=COL[7]))
        fr.update_xaxes(type="log", title_text="d (m)")
        fr.update_yaxes(title_text="medido − modelo (dB)")
        fr.update_layout(title="Residuos del ajuste (2.2e)")
        out += _fig(fr, 300)
    filas = [[_n(f["d"], 2), f["capturas"], f["tramas"], _n(f["p_media"]), _n(f["std_capturas"]),
              _n(f.get("modelo")), _n(f.get("error")), _n(f["snr"], 1)] for f in tb]
    out += _tabla(["d (m)", "capturas", "tramas", "P media (dBFS)", "σ entre capturas (dB)",
                   "modelo (dBFS)", "error (dB)", "SNR (dB)"], filas)
    return out


def sec_obstruccion(O):
    if not O:
        return _vacio("python rx.py obstruccion --d 3 --escenario LOS libro persona metal")
    out = _avisos(O["avisos"])
    fl = O["filas"]
    fig = make_subplots(rows=1, cols=2, subplot_titles=(f"Atenuación respecto a {O['referencia']}",
                                                        "Distribución de potencia por trama"))
    fig.add_trace(go.Bar(x=[f["escenario"] for f in fl], y=[f["atenuacion"] for f in fl],
                         error_y=dict(type="data", array=[f["std"] for f in fl]),
                         marker_color=[COL[i % len(COL)] for i in range(len(fl))],
                         text=[f"{f['atenuacion']:.1f} dB" for f in fl], textposition="outside"), 1, 1)
    for i, f in enumerate(fl):
        fig.add_trace(go.Box(y=f["tramas"], name=f["escenario"], marker_color=COL[i % len(COL)],
                             boxpoints=False), 1, 2)
    fig.update_yaxes(title_text="atenuación (dB)", row=1, col=1)
    fig.update_yaxes(title_text="P (dBFS)", row=1, col=2)
    fig.update_layout(showlegend=False)
    out += _fig(fig, 430)
    filas = [[_e(f["escenario"]), f["capturas"], len(f["tramas"]), _n(f["p_media"]), _n(f["std"]),
              f"<b>{_n(f['atenuacion'])}</b>", _n(f["snr"], 1),
              ", ".join(f"{x:g}" for x in f["distancias"]) or "—"] for f in fl]
    out += _tabla(["escenario", "capturas", "tramas", "P media (dBFS)", "σ (dB)", "atenuación (dB)",
                   "SNR (dB)", "d (m)"], filas)
    return out


def sec_pequena(P, D):
    if not P:
        return _vacio("python rx.py pequena_escala --d 2 --inicio 0 --paso 1 --puntos 61")
    out = _avisos(P["avisos"])
    lam = P["lam_cm"]
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=P["pos"], y=P["pn_db"], mode="lines+markers", name="potencia normalizada",
                             line=dict(color=COL[0]), marker=dict(size=5),
                             customdata=P["pos"] / lam,
                             hovertemplate="x = %{x:.1f} cm (%{customdata:.2f} λ)<br>%{y:.1f} dB<extra></extra>"))
    fig.add_hline(y=0, line=dict(color=COL[7], dash="dash"), annotation_text="media local")
    fig.add_hline(y=-10, line=dict(color=COL[1], dash="dot"), annotation_text="−10 dB")
    for k in range(1, int(P["span_lambda"]) + 1):
        fig.add_vline(x=P["pos"].min() + k * lam, line=dict(color="#cbd5e1", width=1))
    fig.update_xaxes(title_text=f"posición del receptor (cm) — líneas verticales cada λ = {lam:.2f} cm")
    fig.update_yaxes(title_text="P − media (dB)")
    fig.update_layout(title="Potencia recibida vs posición (2.4d)")
    out += _fig(fig, 420)
    out += _kpis([("recorrido", f"{P['span_cm']:.0f} cm = {P['span_lambda']:.1f} λ"),
                  ("rango máx − mín", f"{P['rango_db']:.1f} dB"),
                  ("desv. estándar", f"{P['std_db']:.1f} dB"),
                  ("factor K de Rice", f"{P['k']:.2f} ({_n(P['k_db'], 1)} dB)")])

    c = P["cdf"]
    f2 = make_subplots(rows=1, cols=2, subplot_titles=("CDF de la envolvente normalizada",
                                                       "Autocorrelación espacial de la envolvente"))
    f2.add_trace(go.Scatter(x=c["x"], y=c["F"], mode="markers", name="medido", marker=dict(color=COL[0], size=6)), 1, 1)
    f2.add_trace(go.Scatter(x=c["xg"], y=c["rayleigh"], name="Rayleigh (K = 0)", line=dict(color=COL[1], dash="dash")), 1, 1)
    f2.add_trace(go.Scatter(x=c["xg"], y=c["rice"], name=f"Rice (K = {P['k']:.2f})", line=dict(color=COL[2])), 1, 1)
    f2.update_yaxes(type="log", range=[-2.3, 0.05], title_text="Prob(P < x)", row=1, col=1)
    f2.update_xaxes(title_text="x: P − media (dB)", row=1, col=1)
    if "autocorr" in P:
        a = P["autocorr"]
        f2.add_trace(go.Scatter(x=a["dx_lambda"], y=a["rho"], mode="lines+markers", name="medida",
                                line=dict(color=COL[0]), showlegend=False), 1, 2)
        f2.add_trace(go.Scatter(x=a["teoria_dx"], y=a["teoria"], name="J₀²(2πΔx/λ) (Clarke)",
                                line=dict(color=COL[3], dash="dash")), 1, 2)
        f2.add_hline(y=0.5, line=dict(color=COL[7], dash="dot"), row=1, col=2)
        f2.update_xaxes(title_text="Δx / λ", row=1, col=2)
        f2.update_yaxes(title_text="ρ(Δx)", row=1, col=2)
    out += _fig(f2, 420)

    comp = ""
    if "pl_gran_escala_db" in P:
        comp = (f" Con el n = {D['n']:.2f} medido en 2.2, alejarse {P['span_cm']:.0f} cm desde {P['d_base']:g} m sólo "
                f"cambiaría la pérdida media en <b>{P['pl_gran_escala_db']:.1f} dB</b>, frente a {P['rango_db']:.1f} dB de "
                "variación observada.")
    dcoh = P.get("autocorr", {}).get("d_coh_cm", np.nan)
    out += (f"<p><b>Lectura (2.4e).</b> En sólo {P['span_lambda']:.1f} λ la potencia varía {P['rango_db']:.1f} dB y cae "
            f"{abs(P['desv_max_db']):.1f} dB bajo la media en el peor punto; {P['p_10db'] * 100:.0f} % de las posiciones "
            f"están más de 10 dB por debajo. La tendencia lineal dentro del barrido es de {P['tendencia_db']:.1f} dB, "
            f"es decir, la variación no se debe a la distancia sino a la <b>interferencia entre trayectos</b> que cambia "
            f"de fase cada fracción de λ (correlación &lt; 0.5 a Δx ≈ {_n(dcoh, 1)} cm = {_n(dcoh / lam, 2)} λ).{comp}</p>")
    return out


def sec_multi(M):
    if not M:
        return _vacio("python rx.py multitrayecto --escenario LOS multitrayecto")
    out = _avisos(M["avisos"])
    out += (f"<p><b>Estimación (2.5a).</b> Ĥ(f<sub>k</sub>) = Y(f<sub>k</sub>)/X(f<sub>k</sub>) en las subportadoras "
            f"usadas, promediando repeticiones; ĥ(τ) = IFFT con ventana de Hann (lóbulos laterales −31 dB) e interpolación ×8. "
            f"τ = 0 es el trayecto más fuerte. <b>Resolución</b> ≈ 1/B = {M['resolucion_s'] * 1e9:.0f} ns "
            f"(≈ {M['resolucion_s'] * 3e8:.0f} m de diferencia de recorrido): ecos más cercanos se funden. "
            f"Un único trayecto ideal ya da τ<sub>rms</sub> = {M['ideal']['tau_rms_s'] * 1e9:.0f} ns por el ancho "
            f"del lóbulo principal (piso del sistema).</p>")
    E = M["escenarios"]
    f1 = go.Figure()
    for i, e in enumerate(E):
        m = (e["tau"] > -0.6e-6) & (e["tau"] < 2.5e-6)
        f1.add_trace(go.Scatter(x=e["tau"][m] * 1e9, y=e["pdp_db"][m], name=f"{e['escenario']} (Hann)",
                                line=dict(color=COL[i % len(COL)], width=2.5)))
        f1.add_trace(go.Scatter(x=e["tau"][m] * 1e9, y=e["pdp_rect_db"][m], name=f"{e['escenario']} (sin ventana)",
                                line=dict(color=COL[i % len(COL)], width=1, dash="dot"), visible="legendonly"))
        if e["componentes"]:
            f1.add_trace(go.Scatter(x=[(t + e["primer_arribo_s"]) * 1e9 for t, _ in e["componentes"]],
                                    y=[p for _, p in e["componentes"]], mode="markers",
                                    marker=dict(symbol="triangle-down", size=11, color=COL[i % len(COL)]),
                                    name=f"componentes {e['escenario']}"))
    f1.add_hline(y=-M["umbral_db"], line=dict(color=COL[7], dash="dot"))
    f1.update_xaxes(title_text="retardo τ (ns)")
    f1.update_yaxes(title_text="|h(τ)|² normalizado (dB)", range=[-40, 2])
    f1.update_layout(title="Perfil potencia-retardo (respuesta al impulso estimada)")
    out += _fig(f1, 450)

    f2 = make_subplots(rows=1, cols=2, subplot_titles=("|H(f)| (promedio de tramas)", "Correlación en frecuencia |R(Δf)|"))
    for i, e in enumerate(E):
        f2.add_trace(go.Scatter(x=e["f"] / 1e6, y=e["H_db"], name=e["escenario"], line=dict(color=COL[i % len(COL)])), 1, 1)
        f2.add_trace(go.Scatter(x=e["corr_df"] / 1e6, y=e["corr_f"], name=e["escenario"], showlegend=False,
                                line=dict(color=COL[i % len(COL)])), 1, 2)
    f2.add_hline(y=0.5, line=dict(color=COL[7], dash="dot"), row=1, col=2)
    f2.add_hline(y=0.9, line=dict(color=COL[7], dash="dot"), row=1, col=2)
    f2.update_xaxes(title_text="f − f<sub>c</sub> (MHz)", row=1, col=1)
    f2.update_xaxes(title_text="Δf (MHz)", row=1, col=2)
    f2.update_yaxes(title_text="dB (respecto a la media)", row=1, col=1)
    out += _fig(f2, 400)

    def bc(x):
        return "&gt; B" if not np.isfinite(x) else f"{x / 1e6:.2f}"
    filas = [[f"<b>{_e(e['escenario'])}</b>", e["tramas"], _n(e["retardo_medio_s"] * 1e9, 0),
              _n(e["tau_rms_s"] * 1e9, 0), bc(e["bc90_hz"]), bc(e["bc50_hz"]), _n(e["selectividad_db"], 1),
              "<br>".join(f"{t * 1e9:.0f} ns: {p:.1f} dB" for t, p in e["componentes"])] for e in E]
    filas.append(["<i>1 trayecto ideal (sistema)</i>", "—", _n(M["ideal"]["retardo_medio_s"] * 1e9, 0),
                  _n(M["ideal"]["tau_rms_s"] * 1e9, 0), "—", "—", "0.0", "0 ns: 0.0 dB"])
    out += _tabla(["escenario", "tramas", "τ medio (ns)", "τ_rms (ns)", "B_c 0.9 (MHz)", "B_c 0.5 (MHz)",
                   "selectividad |H| máx−mín (dB)", "componentes (retardo: potencia relativa)"], filas)
    out += ("<p class='nota'>Componentes: picos del PDP por encima de −"
            f"{M['umbral_db']:.0f} dB, retardo relativo al primer arribo. B<sub>c</sub>: separación en frecuencia a la que "
            "la correlación cae a 0.9 / 0.5 (≈ 1/(50 τ<sub>rms</sub>) y 1/(5 τ<sub>rms</sub>)).</p>")
    return out


def sec_comparacion(F):
    if not F:
        return _vacio("Complete al menos una de las secciones 2.2 - 2.5")
    color = {"Sí": COL[2], "Sí (en promedio)": COL[2], "No eficientemente": COL[3], "No": COL[1]}
    fig = go.Figure(go.Bar(x=[f["efecto"] for f in F], y=[f["variacion_db"] for f in F],
                           marker_color=[color.get(f["compensable"], COL[7]) for f in F],
                           text=[f"{f['variacion_db']:.1f} dB<br>{f['escala']}" for f in F], textposition="outside"))
    fig.update_yaxes(title_text="variación de potencia observada (dB)")
    fig.update_layout(title="Magnitud de cada efecto (verde: compensable con potencia/ganancia)")
    out = _fig(fig, 420)
    out += _tabla(["efecto", "escala espacial", "variación (dB)", "detalle medido",
                   "¿compensable con potencia/ganancia?", "técnica necesaria"],
                  [[f"<b>{_e(f['efecto'])}</b>", _e(f["escala"]), _n(f["variacion_db"], 1), _e(f["detalle"]),
                    f"<b>{_e(f['compensable'])}</b>", _e(f["tecnica"])] for f in F])
    out += """
<p><b>Criterio (2.6b).</b> La distancia y las obstrucciones reducen la potencia <i>media</i> de forma lenta y casi
igual en toda la banda: subir la potencia de transmisión o la ganancia del receptor desplaza toda la curva y lo
compensa (es el presupuesto de enlace). El desvanecimiento a pequeña escala cambia decenas de dB en fracciones de
longitud de onda y de forma aleatoria: compensarlo con potencia exigiría un margen enorme permanente, por eso se usa
diversidad (dos antenas separadas ≥ λ/2 rara vez están en un nulo a la vez), codificación y entrelazado. La
multitrayectoria además distorsiona la señal (ISI / selectividad en frecuencia, nulos en |H(f)|): la ganancia
amplifica señal, ecos y ruido por igual, así que se necesita estimar el canal y ecualizar (u OFDM con prefijo cíclico).</p>"""
    return out


CSS = """
:root{--bg:#f8fafc;--card:#fff;--tx:#0f172a;--mu:#64748b;--bd:#e2e8f0;--ac:#2563eb}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--tx);font:15px/1.6 Inter,"Segoe UI",system-ui,sans-serif}
header{background:linear-gradient(135deg,#1e3a8a,#2563eb);color:#fff;padding:28px 16px}
header .in,main{max-width:1180px;margin:0 auto}h1{margin:0 0 6px;font-size:26px}header p{margin:0;opacity:.9}
nav{position:sticky;top:0;z-index:9;background:#fff;border-bottom:1px solid var(--bd);overflow-x:auto;white-space:nowrap}
nav .in{max-width:1180px;margin:0 auto;padding:0 16px}nav a{display:inline-block;padding:11px 12px;color:var(--mu);text-decoration:none;font-weight:600;font-size:14px}
nav a:hover{color:var(--ac)}main{padding:20px 16px 60px}
section{background:var(--card);border:1px solid var(--bd);border-radius:12px;padding:20px 22px;margin:18px 0;box-shadow:0 1px 2px #0000000a}
h2{margin:0 0 12px;font-size:21px;color:#1e3a8a}h4{margin:18px 0 6px}
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(190px,1fr));gap:10px;margin:14px 0}
.kpi{border:1px solid var(--bd);border-radius:10px;padding:10px 14px;background:#f8fafc}.kv{font-size:20px;font-weight:700;color:#1e3a8a}.kl{font-size:12.5px;color:var(--mu)}
.tabla-wrap{overflow-x:auto;margin:12px 0}table{border-collapse:collapse;width:100%;font-size:13.5px}
th,td{border-bottom:1px solid var(--bd);padding:7px 9px;text-align:left;vertical-align:top}th{background:#f1f5f9;font-weight:600}
.fig{width:100%;margin:6px 0}.aviso{background:#fff7ed;border:1px solid #fdba74;color:#9a3412;padding:8px 12px;border-radius:8px;margin:8px 0}
.vacio{background:#f1f5f9;border:1px dashed #94a3b8;padding:14px;border-radius:8px;color:var(--mu)}
.vacio pre,pre{background:#0f172a;color:#e2e8f0;padding:10px 12px;border-radius:8px;overflow-x:auto;font-size:13px}
.nota{color:var(--mu);font-size:13.5px}.sim{background:#dc2626;color:#fff;text-align:center;font-weight:700;padding:8px;letter-spacing:.5px}
@media (max-width:640px){section{padding:14px}h1{font-size:21px}}
"""


def generar_html(A, sen, cfg, simulado, n_caps):
    conf = _tabla(["parámetro", "valor"], [
        ["frecuencia portadora", f"{cfg['frecuencia_hz'] / 1e6:.3f} MHz (λ = {cfg['lambda_m'] * 100:.2f} cm)"],
        ["tasa de muestreo / ancho de banda", f"{sen.fs / 1e6:.1f} MS/s / {sen.ancho_banda / 1e6:.2f} MHz"],
        ["ganancias TX / RX", f"{cfg['tx']['ganancia_db']} dB / {cfg['rx']['ganancia_db']} dB"],
        ["antenas TX / RX", f"{cfg['tx']['antena']} (RF1) / {cfg['rx']['antena']} (RF2) — 3 dBi, 2.4/5 GHz"],
        ["hardware", "2 × USRP N210 r4 + UBX-40 (10 MHz – 6 GHz), relojes independientes"],
        ["capturas procesadas", str(n_caps)],
    ])
    secciones = [
        ("s21", "2.1 Señal de prueba y detección", sec_senal(A["senal"], sen, cfg)),
        ("s22", "2.2 Pérdida de propagación", sec_distancia(A["distancia"], cfg)),
        ("s23", "2.3 Efecto de las obstrucciones", sec_obstruccion(A["obstruccion"])),
        ("s24", "2.4 Desvanecimiento a pequeña escala", sec_pequena(A["pequena_escala"], A["distancia"])),
        ("s25", "2.5 Multitrayectoria y estimación del canal", sec_multi(A["multitrayecto"])),
        ("s26", "2.6 Análisis experimental", sec_comparacion(A["comparacion"])),
    ]
    nav = "".join(f'<a href="#{i}">{_e(t.split(" ", 1)[0])} {_e(t.split(" ", 1)[1].split(" ")[0])}</a>' for i, t, _ in secciones)
    cuerpo = "".join(f'<section id="{i}"><h2>{_e(t)}</h2>{c}</section>' for i, t, c in secciones)
    banda = '<div class="sim">DATOS SIMULADOS (simular.py) — sólo para verificar el código, NO usar en el informe</div>' if simulado else ""
    return f"""<!doctype html><html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Práctica 3 — Canal inalámbrico</title>
<style>{CSS}</style><script>{get_plotlyjs()}</script></head><body>{banda}
<header><div class="in"><h1>Práctica 3 — Caracterización experimental de un canal inalámbrico</h1>
<p>Redes Inalámbricas · USRP N210 + Python (UHD) · generado {datetime.now():%Y-%m-%d %H:%M}</p></div></header>
<nav><div class="in"><a href="#conf">Config</a>{nav}</div></nav>
<main><section id="conf"><h2>Configuración del sistema</h2>{conf}
<p class="nota">Todos los parámetros se mantuvieron fijos dentro de cada serie de medidas.</p></section>
{cuerpo}</main></body></html>"""
