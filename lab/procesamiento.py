"""Procesamiento de las muestras I/Q recibidas.

Por cada captura:
  1. Detección gruesa (Schmidl-Cox): M(d) = |P(d)|^2 / (E1(d) E2(d)),
     P(d) = sum r*[d+m] r[d+m+N]. Es insensible al CFO y vale ~1 sobre la trama.
  2. CFO: ángulo de P / (2*pi*N) -> se corrige la trama.
  3. Sincronismo fino: correlación cruzada con el preámbulo conocido.
  4. Potencia: media de |r|^2 sobre la trama menos el ruido (medido en el
     silencio con un estimador robusto: mediana(|r|^2)/ln2).
  5. Canal: H(f) = Y(f)/X(f) en las subportadoras usadas, promediando las
     repeticiones 2..R (la 1ra hace de prefijo cíclico).
"""
import numpy as np
from scipy.signal import fftconvolve, find_peaks

EPS = 1e-20


def _suma_movil(x, W):
    c = np.concatenate(([0], np.cumsum(x)))
    return c[W:] - c[:-W]


def metrica_schmidl_cox(r, N, W):
    """Devuelve M(d) en [0,1] y P(d) (complejo) para retardo N y ventana W."""
    prod = np.conj(r[:-N]) * r[N:]
    P = _suma_movil(prod, W)
    e = np.abs(r) ** 2
    E1 = _suma_movil(e[:-N], W)
    E2 = _suma_movil(e[N:], W)
    M = np.abs(P) ** 2 / (E1 * E2 + EPS)
    return M, P


def potencia_ruido(x):
    """Estimador robusto de la potencia de ruido complejo gaussiano.

    |x|^2 ~ exponencial -> mediana = sigma^2 ln 2. Robusto a ráfagas (WiFi)."""
    return float(np.median(np.abs(x) ** 2) / np.log(2)) if len(x) else np.nan


def db(x):
    return 10 * np.log10(np.maximum(x, EPS))


def procesar_captura(iq, sen, cfg, devolver_metrica=False):
    """Procesa una captura completa. Devuelve un dict con arrays por trama."""
    pc = cfg["procesamiento"]
    r = np.asarray(iq, dtype=np.complex128)
    N, R, LP, Pm = sen.N, sen.R, sen.largo_preambulo, sen.largo_periodo
    W = max((R - 2) * N, N)
    G = int(pc["guarda_muestras"])
    off = int(pc["adelanto_muestras"])
    fs = sen.fs

    M, P = metrica_schmidl_cox(r, N, W)

    # --- regiones sobre el umbral ---------------------------------------
    arriba = (M > float(pc["umbral_deteccion"])).astype(np.int8)
    bordes = np.diff(np.r_[0, arriba, 0])
    ini, fin = np.flatnonzero(bordes == 1), np.flatnonzero(bordes == -1)

    tramas = []
    ultimo = -Pm
    busq = N // 2
    plantilla = np.conj(sen.preambulo[::-1])
    norma_pre = np.linalg.norm(sen.preambulo)
    for a, b in zip(ini, fin):
        if b - a < N // 4:
            continue
        centro = (a + b) // 2
        # la meseta de M(d) va de d = s a d = s + (LP - W - N): su centro da s
        s_grueso = centro - (LP - W - N) // 2
        eps = np.angle(P[centro]) / (2 * np.pi * N)           # ciclos/muestra
        i0 = s_grueso - busq
        i1 = s_grueso + busq + LP
        if i0 < 0 or i1 > len(r):
            continue
        n = np.arange(i0, i1)
        seg = r[i0:i1] * np.exp(-2j * np.pi * eps * n)
        c = fftconvolve(seg, plantilla, mode="valid")
        kpk = int(np.argmax(np.abs(c)))
        inicio = i0 + kpk
        if inicio - ultimo < Pm // 2:                          # duplicado
            continue
        y = r[inicio:inicio + LP]
        if len(y) < LP:
            continue
        rho = np.abs(c[kpk]) / (norma_pre * np.linalg.norm(seg[kpk:kpk + LP]) + EPS)
        if rho < float(pc["correlacion_minima"]):
            continue

        # CFO fino usando las R-1 repeticiones exactas
        eps = np.angle(np.sum(np.conj(y[:-N]) * y[N:])) / (2 * np.pi * N)

        # ruido en el silencio posterior (o anterior si no hay)
        g0, g1 = inicio + LP + G, inicio + Pm - G
        if g1 > len(r):
            g0, g1 = max(0, inicio - Pm + LP + G), max(0, inicio - G)
        ruido = potencia_ruido(r[g0:g1])

        ptot = float(np.mean(np.abs(y) ** 2))
        psig = ptot - ruido
        satur = bool(np.max(np.abs(np.r_[y.real, y.imag])) > 0.98)

        # canal
        yc = y * np.exp(-2j * np.pi * eps * np.arange(LP))
        Ys = np.array([np.fft.fft(yc[q * N - off:q * N - off + N]) for q in range(1, R)])
        H = Ys.mean(axis=0)[sen.bins] / sen.X
        var_H = (Ys[:, sen.bins] / sen.X).var(axis=0).mean() / max(R - 1, 1)

        tramas.append(dict(
            inicio=inicio, cfo_hz=eps * fs, rho=rho,
            p_dbfs=db(psig) if psig > 0 else -np.inf,
            ruido_dbfs=db(ruido), snr_db=db(psig / ruido) if psig > 0 else -np.inf,
            saturado=satur, H=H, snr_canal_db=db(np.mean(np.abs(H) ** 2) / (var_H + EPS)),
        ))
        ultimo = inicio

    res = _empaquetar(tramas, sen, cfg)
    res["n_muestras"] = len(r)
    res["tramas_esperadas"] = int(len(r) // Pm)
    res["pico_adc"] = float(np.max(np.abs(np.r_[r.real, r.imag]))) if len(r) else 0.0
    if devolver_metrica:
        res["metrica"] = M
    return res


def _empaquetar(tramas, sen, cfg):
    pc = cfg["procesamiento"]
    K = len(sen.bins)
    if not tramas:
        vacio = np.zeros(0)
        return dict(inicio=vacio.astype(int), cfo_hz=vacio, rho=vacio, p_dbfs=vacio,
                    ruido_dbfs=vacio, snr_db=vacio, saturado=vacio.astype(bool),
                    H=np.zeros((0, K), complex), snr_canal_db=vacio,
                    valida=vacio.astype(bool), **resumen_vacio())
    out = {k: np.array([t[k] for t in tramas]) for k in tramas[0]}
    valida = (out["snr_db"] >= float(pc["snr_minimo_db"])) & np.isfinite(out["p_dbfs"])
    # descarta atípicos (p. ej. colisión con una ráfaga WiFi)
    if valida.sum() >= 5:
        p = out["p_dbfs"][valida]
        med = np.median(p)
        mad = 1.4826 * np.median(np.abs(p - med))
        valida &= np.abs(out["p_dbfs"] - med) <= max(3 * mad, 1.5)
    out["valida"] = valida
    out.update(resumir(out))
    return out


def resumen_vacio():
    return dict(n_validas=0, p_media_dbfs=np.nan, p_std_db=np.nan, snr_media_db=np.nan,
                ruido_medio_dbfs=np.nan, cfo_medio_hz=np.nan, ganancia_canal_db=np.nan,
                saturadas=0)


def resumir(out):
    v = out["valida"]
    if not v.any():
        r = resumen_vacio()
        r["saturadas"] = int(out["saturado"].sum())
        return r
    p = out["p_dbfs"][v]
    return dict(
        n_validas=int(v.sum()),
        p_media_dbfs=float(db(np.mean(10 ** (p / 10)))),
        p_std_db=float(np.std(p)),
        snr_media_db=float(np.mean(out["snr_db"][v])),
        ruido_medio_dbfs=float(db(np.mean(10 ** (out["ruido_dbfs"][v] / 10)))),
        cfo_medio_hz=float(np.mean(out["cfo_hz"][v])),
        ganancia_canal_db=float(db(np.mean(np.abs(out["H"][v]) ** 2))),
        saturadas=int(out["saturado"].sum()),
    )


# ---------------------------------------------------------------------------
#  Respuesta al impulso y métricas de multitrayecto (sección 2.5)
# ---------------------------------------------------------------------------

def respuesta_impulso(H, sen, cfg, sobremuestreo=8, ventana=True):
    """h(tau) limitada en banda a partir de H(f) en las subportadoras usadas.

    Se aplica ventana de Hann en frecuencia (lóbulos laterales -31 dB) para no
    confundir lóbulos con trayectos. Normalizado: un trayecto de ganancia g da
    un pico |h| = |g|. tau = 0 corresponde al trayecto más fuerte (sincronismo)."""
    H = np.atleast_2d(H)
    Nz = sen.N * sobremuestreo
    w = np.hanning(len(sen.k) + 2)[1:-1] if ventana else np.ones(len(sen.k))
    Hz = np.zeros((H.shape[0], Nz), complex)
    Hz[:, np.mod(sen.k, Nz)] = H * w
    h = np.fft.ifft(Hz, axis=1) * Nz / w.sum()
    off = int(cfg["procesamiento"]["adelanto_muestras"])
    tau = np.arange(Nz) / (sen.fs * sobremuestreo) - off / sen.fs
    return tau, h


def metricas_pdp(tau, pdp, umbral_db=20.0):
    """Retardo medio, dispersión RMS y componentes a partir de un PDP lineal."""
    pdp = np.asarray(pdp, float)
    pico = pdp.max()
    paso = max(int(round((1 / (tau[1] - tau[0])) / 1e7)), 1)  # ~100 ns entre picos
    pk, _ = find_peaks(10 * np.log10(pdp / pico + EPS), height=-umbral_db, distance=paso)
    if len(pk) == 0:
        pk = np.array([int(np.argmax(pdp))])
    t0 = float(tau[pk].min())                                  # primer arribo = 1er pico
    sel = pdp >= pico * 10 ** (-umbral_db / 10)
    t, p = tau[sel], pdp[sel]
    tm = np.sum((t - t0) * p) / p.sum()                        # retardo medio de exceso
    trms = np.sqrt(max(np.sum((t - t0) ** 2 * p) / p.sum() - tm ** 2, 0.0))
    comps = sorted(((float(tau[i] - t0), float(10 * np.log10(pdp[i] / pico))) for i in pk),
                   key=lambda c: -c[1])[:8]
    return dict(primer_arribo_s=t0, retardo_medio_s=float(tm),
                tau_rms_s=float(trms), componentes=sorted(comps))


def ancho_banda_coherencia(H, sen):
    """B_c al 90% y 50% de la correlación en frecuencia |R(df)|."""
    H = np.atleast_2d(H)
    K = H.shape[1]
    R = np.array([np.mean(np.sum(H[:, :K - d] * np.conj(H[:, d:]), axis=1)) for d in range(K)])
    R = np.abs(R) / np.abs(R[0])
    df = sen.fs / sen.N
    out = {}
    for nivel in (0.9, 0.5):
        idx = np.flatnonzero(R < nivel)
        out[f"bc{int(nivel * 100)}_hz"] = float(idx[0] * df) if len(idx) else np.inf
    out["correlacion"] = R
    out["df"] = np.arange(K) * df
    return out


def avisos_captura(res):
    """Advertencias para el operador a partir del resultado de una captura."""
    out = []
    if res["pico_adc"] > 0.9 or res["saturadas"]:
        out.append("SATURACIÓN: baje la ganancia RX (o TX) y repita.")
    if res["n_validas"] and res["snr_media_db"] < 12:
        out.append("SNR baja: suba la ganancia (y manténgala fija en toda la serie).")
    if res["n_validas"] and res["n_validas"] < 0.7 * res["tramas_esperadas"]:
        out.append("Se perdieron tramas: ¿interferencia o TX detenido?")
    if res["n_validas"] == 0:
        out.append("No se detectó la señal: ¿el TX está transmitiendo en la misma frecuencia?")
    return out
