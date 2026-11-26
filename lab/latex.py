"""Figuras PDF (matplotlib) y tablas/macros LaTeX para el informe."""
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

plt.rcParams.update({"font.size": 10, "axes.grid": True, "grid.alpha": 0.3, "figure.dpi": 150,
                     "savefig.bbox": "tight", "axes.spines.top": False, "axes.spines.right": False})
COL = ["#2563eb", "#dc2626", "#059669", "#d97706", "#7c3aed", "#0891b2", "#db2777", "#4b5563"]


def _tex(s):
    return (str(s).replace("\\", r"\textbackslash{}").replace("_", r"\_").replace("%", r"\%")
            .replace("&", r"\&").replace("#", r"\#").replace("σ", r"$\sigma$").replace("λ", r"$\lambda$")
            .replace("τ", r"$\tau$").replace("≥", r"$\geq$").replace("≈", r"$\approx$").replace("−", "-"))


def _guardar(fig, carpeta, nombre):
    fig.savefig(carpeta / f"{nombre}.pdf")
    fig.savefig(carpeta / f"{nombre}.png")
    plt.close(fig)


def figuras(A, sen, cfg, carpeta):
    carpeta = Path(carpeta)
    carpeta.mkdir(parents=True, exist_ok=True)
    hechas = []
    S = A["senal"]
    if S:
        fig, ax = plt.subplots(1, 2, figsize=(9, 3))
        ax[0].plot(S["tx"]["t"] * 1e6, np.abs(S["tx"]["x"]), lw=0.7, color=COL[0])
        ax[0].set(xlabel="t (µs)", ylabel="|x(t)|", title="Trama transmitida (un periodo)")
        ax[1].plot(S["tx"]["f"] / 1e6, S["tx"]["p"], color=COL[0], label="TX")
        ax[1].plot(S["rx_psd"]["f"] / 1e6, S["rx_psd"]["p"], color=COL[1], label="RX", lw=0.8)
        ax[1].set(xlabel="f - fc (MHz)", ylabel="dB", ylim=(-60, 3), title="Espectro")
        ax[1].legend()
        _guardar(fig, carpeta, "senal"); hechas.append("senal")

        d = S["demo"]
        t = d["t"] * 1e3
        fig, ax = plt.subplots(3, 1, figsize=(9, 5.5), sharex=True)
        ax[0].plot(t, d["abs_r"], lw=0.5, color=COL[7]); ax[0].set_ylabel("|r(t)|")
        ax[1].plot(t[:len(d["M"])], d["M"], color=COL[0]); ax[1].set_ylabel("M(d)")
        ax[1].axhline(cfg["procesamiento"]["umbral_deteccion"], color=COL[1], ls="--")
        ax[2].plot(t[:len(d["xc"])], d["xc"], color=COL[2]); ax[2].set_ylabel("correlación")
        for i in d["inicios"]:
            for a in ax:
                a.axvline(i / sen.fs * 1e3, color=COL[1], ls=":", lw=0.8)
        ax[2].set_xlabel("t (ms)")
        _guardar(fig, carpeta, "deteccion"); hechas.append("deteccion")

    D = A["distancia"]
    if D:
        fig, ax = plt.subplots(figsize=(6.5, 4))
        ax.scatter(D["tramas_d"], D["tramas_p"], s=2, color=COL[7], alpha=0.15, label="tramas")
        ax.scatter(D["d"], D["P"], s=18, facecolors="none", edgecolors=COL[0], label="media por captura")
        tb = D["tabla"]
        ax.errorbar([f["d"] for f in tb], [f["p_media"] for f in tb], yerr=[f["std_capturas"] for f in tb],
                    fmt="D", color=COL[1], ms=6, capsize=3, label="media por distancia")
        if "n" in D:
            ax.plot(D["modelo_d"], D["modelo_p"], color=COL[2], lw=2, label=f"modelo n = {D['n']:.2f}")
            ax.plot(D["modelo_d"], D["libre_p"], color=COL[3], ls="--", label="n = 2")
        ax.set_xscale("log")
        ax.set(xlabel="distancia (m)", ylabel="potencia recibida (dBFS)")
        ax.legend(fontsize=8)
        _guardar(fig, carpeta, "perdida_distancia"); hechas.append("perdida_distancia")

    O = A["obstruccion"]
    if O:
        fl = O["filas"]
        fig, ax = plt.subplots(1, 2, figsize=(9, 3.4))
        ax[0].bar([f["escenario"] for f in fl], [f["atenuacion"] for f in fl], yerr=[f["std"] for f in fl],
                  color=[COL[i % len(COL)] for i in range(len(fl))], capsize=3)
        ax[0].set(ylabel=f"atenuación vs {O['referencia']} (dB)")
        ax[1].boxplot([f["tramas"] for f in fl], showfliers=False)
        ax[1].set_xticks(range(1, len(fl) + 1), [f["escenario"] for f in fl])
        ax[1].set(ylabel="P por trama (dBFS)")
        _guardar(fig, carpeta, "obstrucciones"); hechas.append("obstrucciones")

    P = A["pequena_escala"]
    if P:
        fig, ax = plt.subplots(figsize=(8, 3.2))
        ax.plot(P["pos"], P["pn_db"], "-o", ms=3, color=COL[0])
        ax.axhline(0, color=COL[7], ls="--"); ax.axhline(-10, color=COL[1], ls=":")
        sec = ax.secondary_xaxis("top", functions=(lambda x: x / P["lam_cm"], lambda x: x * P["lam_cm"]))
        sec.set_xlabel("posición / λ")
        ax.set(xlabel="posición (cm)", ylabel="P - media (dB)")
        _guardar(fig, carpeta, "pequena_escala"); hechas.append("pequena_escala")

        c = P["cdf"]
        fig, ax = plt.subplots(1, 2, figsize=(9, 3.4))
        ax[0].semilogy(c["x"], c["F"], "o", ms=3, color=COL[0], label="medido")
        ax[0].semilogy(c["xg"], c["rayleigh"], "--", color=COL[1], label="Rayleigh")
        ax[0].semilogy(c["xg"], c["rice"], color=COL[2], label=f"Rice K={P['k']:.2f}")
        ax[0].set(xlabel="P - media (dB)", ylabel="CDF", ylim=(5e-3, 1.1)); ax[0].legend(fontsize=8)
        if "autocorr" in P:
            a = P["autocorr"]
            ax[1].plot(a["dx_lambda"], a["rho"], "-o", ms=3, color=COL[0], label="medida")
            ax[1].plot(a["teoria_dx"], a["teoria"], "--", color=COL[3], label=r"$J_0^2(2\pi\Delta x/\lambda)$")
            ax[1].set(xlabel=r"$\Delta x/\lambda$", ylabel=r"$\rho$"); ax[1].legend(fontsize=8)
        _guardar(fig, carpeta, "pequena_escala_estadistica"); hechas.append("pequena_escala_estadistica")

    M = A["multitrayecto"]
    if M:
        fig, ax = plt.subplots(1, 2, figsize=(9.5, 3.4))
        for i, e in enumerate(M["escenarios"]):
            m = (e["tau"] > -0.6e-6) & (e["tau"] < 2.5e-6)
            ax[0].plot(e["tau"][m] * 1e9, e["pdp_db"][m], color=COL[i % len(COL)], label=e["escenario"])
            ax[1].plot(e["f"] / 1e6, e["H_db"], color=COL[i % len(COL)], label=e["escenario"])
        ax[0].axhline(-M["umbral_db"], color=COL[7], ls=":")
        ax[0].set(xlabel=r"$\tau$ (ns)", ylabel=r"$|h(\tau)|^2$ (dB)", ylim=(-40, 2)); ax[0].legend(fontsize=8)
        ax[1].set(xlabel="f - fc (MHz)", ylabel="|H(f)| (dB)"); ax[1].legend(fontsize=8)
        _guardar(fig, carpeta, "canal"); hechas.append("canal")

    F = A["comparacion"]
    if F:
        fig, ax = plt.subplots(figsize=(7, 3.2))
        col = {"Sí": COL[2], "Sí (en promedio)": COL[2], "No eficientemente": COL[3], "No": COL[1]}
        ax.bar([f["efecto"] for f in F], [f["variacion_db"] for f in F],
               color=[col.get(f["compensable"], COL[7]) for f in F])
        ax.set(ylabel="variación (dB)")
        plt.setp(ax.get_xticklabels(), rotation=10)
        _guardar(fig, carpeta, "comparacion"); hechas.append("comparacion")
    return hechas


def resultados_tex(A, cfg, ruta):
    L = ["% Archivo generado por reporte.py -- no editar a mano", ""]

    def mac(nombre, valor):
        L.append(rf"\newcommand{{\{nombre}}}{{{valor}}}")

    mac("frecMHz", f"{cfg['frecuencia_hz'] / 1e6:.1f}")
    eq = str(cfg.get("equipo", "USRP + UBX"))
    for a, b in (("\\", ""), ("&", r"\&"), ("%", r"\%"), ("#", r"\#"), ("_", r"\_"), ("–", "--")):
        eq = eq.replace(a, b)
    mac("Equipo", eq)
    mac("lambdacm", f"{cfg['lambda_m'] * 100:.2f}")
    D = A["distancia"]
    if D and "n" in D:
        mac("nExp", f"{D['n']:.2f}"); mac("nIC", f"{D['n_ic95']:.2f}"); mac("Pcero", f"{D['p0']:.2f}")
        mac("sigmaSombra", f"{D['sigma']:.2f}"); mac("Rdos", f"{D['r2']:.3f}")
        L += ["", r"\newcommand{\tablaDistancia}{%", r"\begin{tabular}{rrrrrr}\toprule",
              r"$d$ (m) & capturas & $\bar P$ (dBFS) & $\sigma$ (dB) & modelo (dBFS) & error (dB)\\\midrule"]
        L += [rf"{f['d']:g} & {f['capturas']} & {f['p_media']:.2f} & {f['std_capturas']:.2f} & "
              rf"{f.get('modelo', np.nan):.2f} & {f.get('error', np.nan):+.2f}\\" for f in D["tabla"]]
        L += [r"\bottomrule\end{tabular}}"]
    O = A["obstruccion"]
    if O:
        L += ["", r"\newcommand{\tablaObstruccion}{%", r"\begin{tabular}{lrrrr}\toprule",
              r"Escenario & capturas & $\bar P$ (dBFS) & $\sigma$ (dB) & atenuación (dB)\\\midrule"]
        L += [rf"{_tex(f['escenario'])} & {f['capturas']} & {f['p_media']:.2f} & {f['std']:.2f} & {f['atenuacion']:.2f}\\"
              for f in O["filas"]]
        L += [r"\bottomrule\end{tabular}}"]
    P = A["pequena_escala"]
    if P:
        mac("peqRango", f"{P['rango_db']:.1f}"); mac("peqStd", f"{P['std_db']:.1f}")
        mac("peqMin", f"{P['desv_max_db']:.1f}"); mac("peqK", f"{P['k']:.2f}")
        mac("peqSpan", f"{P['span_cm']:.0f}"); mac("peqSpanLambda", f"{P['span_lambda']:.1f}")
    M = A["multitrayecto"]
    if M:
        mac("resolucionNs", f"{M['resolucion_s'] * 1e9:.0f}")
        mac("trmsIdealNs", f"{M['ideal']['tau_rms_s'] * 1e9:.0f}")
        L += ["", r"\newcommand{\tablaCanal}{%", r"\begin{tabular}{lrrrrl}\toprule",
              r"Escenario & $\bar\tau$ (ns) & $\tau_{rms}$ (ns) & $B_{c,0.5}$ (MHz) & sel. (dB) & componentes (ns / dB)\\\midrule"]
        for e in M["escenarios"]:
            bc = f"{e['bc50_hz'] / 1e6:.2f}" if np.isfinite(e["bc50_hz"]) else r"$>B$"
            comps = "; ".join(f"{t * 1e9:.0f}/{p:.1f}" for t, p in e["componentes"])
            L.append(rf"{_tex(e['escenario'])} & {e['retardo_medio_s'] * 1e9:.0f} & {e['tau_rms_s'] * 1e9:.0f} & "
                     rf"{bc} & {e['selectividad_db']:.1f} & {comps}\\")
        L += [r"\bottomrule\end{tabular}}"]
    F = A["comparacion"]
    if F:
        L += ["", r"\newcommand{\tablaComparacion}{%", r"\begin{tabular}{p{2.6cm}rp{2.4cm}p{6.2cm}}\toprule",
              r"Efecto & var. (dB) & ¿Compensable con potencia? & Técnica\\\midrule"]
        L += [rf"{_tex(f['efecto'])} & {f['variacion_db']:.1f} & {_tex(f['compensable'])} & {_tex(f['tecnica'])}\\" for f in F]
        L += [r"\bottomrule\end{tabular}}"]
    Path(ruta).write_text("\n".join(L) + "\n", encoding="utf-8")
