"""Análisis de las secciones 2.1 - 2.6 a partir de las capturas procesadas."""
import hashlib
import json
import pickle
import re
from collections import OrderedDict

import numpy as np
from scipy import stats
from scipy.special import j0

from .datos import cargar_captura, listar_capturas
from .procesamiento import (ancho_banda_coherencia, db, metricas_pdp, procesar_captura,
                            respuesta_impulso)


# ---------------------------------------------------------------------------
#  Carga + procesamiento (con caché para no reprocesar cada vez)
# ---------------------------------------------------------------------------

def _hash_cfg(cfg):
    clave = {k: cfg[k] for k in ("senal", "procesamiento", "tasa_muestreo")}
    return hashlib.md5(json.dumps(clave, sort_keys=True).encode()).hexdigest()


def cargar_todo(carpeta, cfg, sen, progreso=print):
    rutas = listar_capturas(carpeta)
    cache_f = carpeta / ".cache_proc.pkl"
    try:
        cache = pickle.loads(cache_f.read_bytes())
    except Exception:
        cache = {}
    h = _hash_cfg(cfg)
    caps, nuevo = [], {}
    for i, r in enumerate(rutas):
        clave = str(r.relative_to(carpeta))
        mt = r.stat().st_mtime
        c = cache.get(clave)
        if c and c[0] == mt and c[1] == h:
            meta, res = c[2], c[3]
        else:
            iq, meta = cargar_captura(r)
            res = procesar_captura(iq, sen, cfg)
            if progreso and (i % 10 == 0):
                progreso(f"  procesando {i + 1}/{len(rutas)}: {clave}")
        nuevo[clave] = (mt, h, meta, res)
        caps.append(dict(ruta=r, meta=meta, res=res))
    try:
        cache_f.write_bytes(pickle.dumps(nuevo))
    except Exception:
        pass
    return caps


def agrupar(caps):
    g = OrderedDict()
    for c in caps:
        g.setdefault(c["meta"]["experimento"], []).append(c)
    return g


def _validas(caps):
    return [c for c in caps if c["res"]["n_validas"] > 0]


def _media_db(p_db):
    p_db = np.asarray(p_db, float)
    return float(db(np.mean(10 ** (p_db / 10)))) if len(p_db) else np.nan


def _avisos_ganancia(caps):
    g = {(c["meta"].get("rx_ganancia_db"), c["meta"].get("tx_ganancia_db")) for c in caps}
    if len(g) > 1:
        return [f"Las capturas usan ganancias distintas (RX, TX) = {sorted(g)}: "
                "la potencia NO es comparable entre ellas."]
    return []


def _orden_escenarios(nombres):
    nombres = list(OrderedDict.fromkeys(nombres))
    los = [n for n in nombres if re.fullmatch(r"(?i)los|linea.?de.?vista", n)]
    return los + [n for n in nombres if n not in los]


# ---------------------------------------------------------------------------
#  2.1 Señal de prueba y detección
# ---------------------------------------------------------------------------

def analizar_senal(grupos, sen, cfg):
    todas = [c for cs in grupos.values() for c in cs]
    if not todas:
        return None
    # captura de ejemplo: la última CON tramas válidas (las vacías o sin señal, p. ej. si el USRP dejó de
    # entregar muestras, se ignoran aquí sin borrarlas)
    cand = (_validas(grupos.get("prueba", [])) or _validas(grupos.get("distancia", [])) or _validas(todas)
            or [c for c in todas if c["res"]["n_muestras"] >= sen.largo_periodo + sen.largo_preambulo])
    if not cand:
        return None
    demo = cand[-1]
    iq, meta = cargar_captura(demo["ruta"])
    res = procesar_captura(iq, sen, cfg, devolver_metrica=True)

    n_vent = min(len(iq), 3 * sen.largo_periodo)
    t = np.arange(n_vent) / sen.fs
    eps = res["cfo_medio_hz"] / sen.fs if np.isfinite(res["cfo_medio_hz"]) else 0.0
    rc = iq[:n_vent + sen.largo_preambulo] * np.exp(-2j * np.pi * eps * np.arange(n_vent + sen.largo_preambulo))
    xc = np.abs(np.correlate(rc, sen.preambulo, mode="valid"))[:n_vent]
    xc /= np.linalg.norm(sen.preambulo) ** 2

    # espectros (Welch)
    def psd(x, nfft=1024):
        x = x[: len(x) // nfft * nfft].reshape(-1, nfft) * np.hanning(nfft)
        p = np.mean(np.abs(np.fft.fftshift(np.fft.fft(x, axis=1), axes=1)) ** 2, 0)
        f = np.fft.fftshift(np.fft.fftfreq(nfft, 1 / sen.fs))
        return f, db(p / p.max())

    f_tx, p_tx = psd(np.tile(sen.periodo, 40))
    f_rx, p_rx = psd(iq)

    # estadística de detección de todas las capturas
    filas = []
    for c in todas:
        r = c["res"]
        filas.append(dict(exp=c["meta"]["experimento"], etiqueta=c["meta"].get("etiqueta", ""),
                          detectadas=len(r["p_dbfs"]), validas=r["n_validas"],
                          esperadas=r["tramas_esperadas"], snr=r["snr_media_db"],
                          cfo=r["cfo_medio_hz"]))
    det = np.array([f["detectadas"] for f in filas]); esp = np.array([f["esperadas"] for f in filas])
    val = np.array([f["validas"] for f in filas])
    cfos = np.concatenate([c["res"]["cfo_hz"][c["res"]["valida"]] for c in todas])
    return dict(
        demo=dict(meta=meta, t=t, abs_r=np.abs(iq[:n_vent]), M=res["metrica"][:n_vent], xc=xc,
                  inicios=res["inicio"][res["inicio"] < n_vent], res=res),
        tx=dict(t=np.arange(len(sen.periodo)) / sen.fs, x=sen.periodo, f=f_tx, p=p_tx),
        rx_psd=dict(f=f_rx, p=p_rx),
        constelacion=sen.X,
        deteccion=dict(capturas=len(filas), tramas_det=int(det.sum()), tramas_esp=int(esp.sum()),
                       tramas_val=int(val.sum()), cfo_media=float(np.mean(cfos)) if len(cfos) else np.nan,
                       cfo_std=float(np.std(cfos)) if len(cfos) else np.nan),
    )


# ---------------------------------------------------------------------------
#  2.2 Pérdida de propagación (modelo log-distancia)
# ---------------------------------------------------------------------------

def analizar_distancia(caps, cfg):
    caps = [c for c in _validas(caps) if c["meta"].get("distancia_m")]
    if not caps:
        return None
    d0 = float(cfg["analisis"]["d0_m"])
    d = np.array([c["meta"]["distancia_m"] for c in caps], float)
    P = np.array([c["res"]["p_media_dbfs"] for c in caps])
    avisos = _avisos_ganancia(caps)

    tabla = []
    for du in np.unique(d):
        s = d == du
        tramas = np.concatenate([c["res"]["p_dbfs"][c["res"]["valida"]] for c, m in zip(caps, s) if m])
        tabla.append(dict(d=float(du), p_media=_media_db(P[s]), std_capturas=float(np.std(P[s])),
                          capturas=int(s.sum()), tramas=len(tramas),
                          snr=float(np.mean([c["res"]["snr_media_db"] for c, m in zip(caps, s) if m]))))

    out = dict(tabla=tabla, d=d, P=P, avisos=avisos, d0=d0)
    tramas_d, tramas_p = [], []
    for c in caps:
        p = c["res"]["p_dbfs"][c["res"]["valida"]]
        tramas_d.append(np.full(len(p), c["meta"]["distancia_m"])); tramas_p.append(p)
    out["tramas_d"], out["tramas_p"] = np.concatenate(tramas_d), np.concatenate(tramas_p)

    if len(np.unique(d)) < 3:
        out["avisos"].append("Se necesitan al menos 3 distancias distintas para ajustar el modelo.")
        return out

    x = 10 * np.log10(d / d0)
    A = np.column_stack((np.ones_like(x), x))
    coef, *_ = np.linalg.lstsq(A, P, rcond=None)
    pred = A @ coef
    resid = P - pred
    gl = len(P) - 2
    sigma = float(np.sqrt(np.sum(resid ** 2) / gl))
    cov = sigma ** 2 * np.linalg.inv(A.T @ A)
    tcrit = stats.t.ppf(0.975, gl)
    lam = cfg["lambda_m"]
    fspl_d0 = 20 * np.log10(4 * np.pi * d0 / lam)
    out.update(
        p0=float(coef[0]), n=float(-coef[1]), n_ic95=float(tcrit * np.sqrt(cov[1, 1])),
        p0_ic95=float(tcrit * np.sqrt(cov[0, 0])), sigma=sigma,
        r2=float(1 - np.sum(resid ** 2) / np.sum((P - P.mean()) ** 2)),
        resid=resid, fspl_d0=float(fspl_d0),
    )
    dg = np.logspace(np.log10(d.min() * 0.8), np.log10(d.max() * 1.25), 100)
    out["modelo_d"] = dg
    out["modelo_p"] = out["p0"] - 10 * out["n"] * np.log10(dg / d0)
    out["libre_p"] = out["p0"] - 20 * np.log10(dg / d0)
    for f in tabla:
        f["modelo"] = out["p0"] - 10 * out["n"] * np.log10(f["d"] / d0)
        f["error"] = f["p_media"] - f["modelo"]
    return out


# ---------------------------------------------------------------------------
#  2.3 Obstrucciones
# ---------------------------------------------------------------------------

def analizar_obstruccion(caps):
    caps = [c for c in _validas(caps) if c["meta"].get("escenario")]
    if not caps:
        return None
    orden = _orden_escenarios(c["meta"]["escenario"] for c in caps)
    filas = []
    for e in orden:
        cs = [c for c in caps if c["meta"]["escenario"] == e]
        P = [c["res"]["p_media_dbfs"] for c in cs]
        tramas = np.concatenate([c["res"]["p_dbfs"][c["res"]["valida"]] for c in cs])
        dist = sorted({c["meta"].get("distancia_m") for c in cs if c["meta"].get("distancia_m")})
        filas.append(dict(escenario=e, p_media=_media_db(P), std=float(np.std(P)), capturas=len(cs),
                          tramas=tramas, snr=float(np.mean([c["res"]["snr_media_db"] for c in cs])),
                          distancias=dist))
    ref = filas[0]["p_media"]
    for f in filas:
        f["atenuacion"] = ref - f["p_media"]
    avisos = _avisos_ganancia(caps)
    ds = {x for f in filas for x in f["distancias"]}
    if len(ds) > 1:
        avisos.append(f"Las distancias no coinciden entre escenarios ({sorted(ds)} m).")
    return dict(filas=filas, referencia=filas[0]["escenario"], avisos=avisos)


# ---------------------------------------------------------------------------
#  2.4 Desvanecimiento a pequeña escala
# ---------------------------------------------------------------------------

def k_rice_momentos(p_norm):
    """Estimador de K por momentos (Greenwood-Hanzo) a partir de potencia normalizada."""
    g = np.var(p_norm) / np.mean(p_norm) ** 2
    if g >= 1:
        return 0.0
    s = np.sqrt(1 - g)
    return float(s / (1 - s))


def analizar_pequena_escala(caps, cfg, n_exp=None):
    caps = [c for c in _validas(caps) if c["meta"].get("posicion_cm") is not None]
    if len(caps) < 5:
        return None
    lam_cm = cfg["lambda_m"] * 100
    pos_u = np.unique([c["meta"]["posicion_cm"] for c in caps])
    P = np.array([_media_db([c["res"]["p_media_dbfs"] for c in caps if c["meta"]["posicion_cm"] == x])
                  for x in pos_u])
    plin = 10 ** (P / 10)
    pn = plin / plin.mean()
    pn_db = 10 * np.log10(pn)
    K = k_rice_momentos(pn)

    # CDF empírica vs Rayleigh / Rice
    xs = np.sort(pn_db)
    F = np.arange(1, len(xs) + 1) / len(xs)
    xg = np.linspace(min(-30, xs.min() - 2), max(8, xs.max() + 1), 300)
    r = 10 ** (xg / 20)
    cdf_ray = 1 - np.exp(-r ** 2)
    cdf_rice = stats.rice.cdf(r, b=np.sqrt(2 * K), scale=np.sqrt(1 / (2 * K + 2))) if K > 0 else cdf_ray

    out = dict(pos=pos_u, P=P, pn_db=pn_db, lam_cm=lam_cm, k=K, k_db=float(10 * np.log10(K)) if K > 0 else -np.inf,
               std_db=float(np.std(pn_db)), rango_db=float(pn_db.max() - pn_db.min()),
               desv_max_db=float(pn_db.min()), span_cm=float(pos_u.max() - pos_u.min()),
               cdf=dict(x=xs, F=F, xg=xg, rayleigh=cdf_ray, rice=cdf_rice),
               avisos=_avisos_ganancia(caps))
    out["span_lambda"] = out["span_cm"] / lam_cm
    # probabilidad de caer >10 dB bajo la media
    out["p_10db"] = float(np.mean(pn_db < -10))

    # autocorrelación espacial de la envolvente (paso uniforme)
    dx = np.diff(pos_u)
    if len(dx) and np.ptp(dx) <= 0.1 * np.median(dx):
        paso = float(np.median(dx))
        env = np.sqrt(pn) - np.sqrt(pn).mean()
        L = len(env) // 2
        rho = np.array([np.sum(env[:len(env) - k] * env[k:]) for k in range(L)]) / np.sum(env ** 2)
        lag = np.arange(L) * paso
        idx = np.flatnonzero(rho < 0.5)
        out["autocorr"] = dict(dx_lambda=lag / lam_cm, rho=rho,
                               teoria=j0(2 * np.pi * np.linspace(0, lag.max(), 200) / lam_cm) ** 2,
                               teoria_dx=np.linspace(0, lag.max(), 200) / lam_cm,
                               d_coh_cm=float(lag[idx[0]]) if len(idx) else np.nan)
        out["paso_cm"] = paso
    # tendencia de gran escala dentro del barrido
    pend = np.polyfit(pos_u, P, 1)[0]
    out["tendencia_db"] = float(pend * out["span_cm"])
    dists = {c["meta"].get("distancia_m") for c in caps}
    d = next(iter(dists)) if len(dists) == 1 else None
    if d and n_exp is not None:
        out["d_base"] = d
        out["pl_gran_escala_db"] = float(10 * n_exp * np.log10((d + out["span_cm"] / 100) / d))
    return out


# ---------------------------------------------------------------------------
#  2.5 Multitrayecto y estimación del canal
# ---------------------------------------------------------------------------

def analizar_multitrayecto(caps, sen, cfg):
    caps = [c for c in _validas(caps) if c["meta"].get("escenario")]
    if not caps:
        return None
    um = float(cfg["analisis"]["umbral_pdp_db"])
    # referencia: un único trayecto ideal (mide el ensanchamiento propio del sistema)
    off = int(cfg["procesamiento"]["adelanto_muestras"])
    H_ideal = np.exp(-2j * np.pi * sen.k * off / sen.N)[None, :]
    ideal = metricas_pdp(*_pdp(H_ideal, sen, cfg), um)
    esc = []
    for e in _orden_escenarios(c["meta"]["escenario"] for c in caps):
        cs = [c for c in caps if c["meta"]["escenario"] == e]
        H = np.concatenate([c["res"]["H"][c["res"]["valida"]] for c in cs])
        tau, pdp = _pdp(H, sen, cfg)
        _, pdp_rect = _pdp(H, sen, cfg, ventana=False)
        m = metricas_pdp(tau, pdp, um)
        bc = ancho_banda_coherencia(H, sen)
        Hm = db(np.mean(np.abs(H) ** 2, 0))
        Hm -= Hm.mean()
        H1 = db(np.abs(H[0]) ** 2)
        H1 -= H1.mean()
        orden = np.argsort(sen.k)
        esc.append(dict(escenario=e, tramas=len(H), capturas=len(cs), tau=tau,
                        pdp_db=db(pdp / pdp.max()), pdp_rect_db=db(pdp_rect / pdp_rect.max()),
                        f=sen.frecuencias[orden], H_db=Hm[orden], H1_db=H1[orden],
                        selectividad_db=float(Hm.max() - Hm.min()), **m,
                        bc90_hz=bc["bc90_hz"], bc50_hz=bc["bc50_hz"], corr_f=bc["correlacion"],
                        corr_df=bc["df"]))
    return dict(escenarios=esc, ideal=ideal, resolucion_s=1 / sen.ancho_banda,
                muestreo_s=1 / sen.fs, ancho_banda=sen.ancho_banda, umbral_db=um,
                avisos=_avisos_ganancia(caps))


def _pdp(H, sen, cfg, ventana=True):
    tau, h = respuesta_impulso(H, sen, cfg, ventana=ventana)
    return tau, np.mean(np.abs(h) ** 2, axis=0)


# ---------------------------------------------------------------------------
#  2.6 Comparación
# ---------------------------------------------------------------------------

def comparar(A):
    filas = []
    d, o, p, m = A.get("distancia"), A.get("obstruccion"), A.get("pequena_escala"), A.get("multitrayecto")
    if d and "n" in d:
        dmin, dmax = d["d"].min(), d["d"].max()
        filas.append(dict(
            efecto="Distancia", escala=f"{dmin:g} - {dmax:g} m",
            variacion_db=float(10 * d["n"] * np.log10(dmax / dmin)),
            detalle=f"n = {d['n']:.2f}; cae {10 * d['n']:.1f} dB por década; sombra σ = {d['sigma']:.1f} dB",
            compensable="Sí",
            tecnica="Aumentar potencia TX / ganancia RX según el presupuesto de enlace; control de potencia."))
    if o and len(o["filas"]) > 1:
        peor = max(o["filas"][1:], key=lambda f: f["atenuacion"])
        filas.append(dict(
            efecto="Obstrucciones", escala="misma distancia",
            variacion_db=float(peor["atenuacion"]),
            detalle=f"mayor atenuación: {peor['escenario']} ({peor['atenuacion']:.1f} dB vs {o['referencia']})",
            compensable="Sí (en promedio)",
            tecnica="Margen de enlace / más potencia; si es severa: reubicar, relés o diversidad."))
    if p:
        filas.append(dict(
            efecto="Desplazamientos pequeños", escala=f"{p['span_cm']:.0f} cm (~{p['span_lambda']:.1f} λ)",
            variacion_db=float(p["rango_db"]),
            detalle=(f"σ = {p['std_db']:.1f} dB, desvanecimiento más profundo {p['desv_max_db']:.1f} dB, "
                     f"K ≈ {p['k']:.2f}"),
            compensable="No eficientemente",
            tecnica=("Diversidad espacial (antenas separadas ≥ λ/2), de frecuencia o temporal; "
                     "codificación + entrelazado. Subir potencia solo añade margen de desvanecimiento.")))
    if m and m["escenarios"]:
        peor = max(m["escenarios"], key=lambda e: e["tau_rms_s"])
        plano = peor["bc50_hz"] > m["ancho_banda"]
        filas.append(dict(
            efecto="Multitrayectoria", escala=f"retardos ~{peor['tau_rms_s'] * 1e9:.0f} ns rms",
            variacion_db=float(peor["selectividad_db"]),
            detalle=(f"{peor['escenario']}: τ_rms = {peor['tau_rms_s'] * 1e9:.0f} ns, "
                     f"B_c50 = {_fmt_hz(peor['bc50_hz'])} "
                     f"({'canal plano' if plano else 'selectivo'} para B = {m['ancho_banda'] / 1e6:.1f} MHz)"),
            compensable="No",
            tecnica=("Ecualización (estimación de canal + ZF/MMSE), OFDM con prefijo cíclico, "
                     "receptor RAKE; la ganancia escala todo el espectro por igual y no elimina la ISI.")))
    return filas


def _fmt_hz(x):
    if not np.isfinite(x):
        return "> ancho de banda medido"
    return f"{x / 1e6:.2f} MHz" if x >= 1e6 else f"{x / 1e3:.0f} kHz"


def analizar_todo(caps, sen, cfg):
    g = agrupar(caps)
    A = dict(grupos=g)
    A["senal"] = analizar_senal(g, sen, cfg)
    A["distancia"] = analizar_distancia(g.get("distancia", []), cfg)
    A["obstruccion"] = analizar_obstruccion(g.get("obstruccion", []))
    n_exp = A["distancia"].get("n") if A["distancia"] else None
    A["pequena_escala"] = analizar_pequena_escala(g.get("pequena_escala", []), cfg, n_exp)
    A["multitrayecto"] = analizar_multitrayecto(g.get("multitrayecto", []), sen, cfg)
    A["comparacion"] = comparar(A)
    return A
