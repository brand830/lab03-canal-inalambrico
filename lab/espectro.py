"""Barrido de espectro: utilidades compartidas por escanear.py y el panel web."""
import numpy as np


def psd_db(x, fs, nfft=1024):
    """Periodograma promediado (ventana de Hann). Devuelve (f relativa en Hz, P en dB)."""
    x = np.asarray(x)
    x = x[: len(x) // nfft * nfft].reshape(-1, nfft) * np.hanning(nfft)
    p = 10 * np.log10(np.mean(np.abs(np.fft.fftshift(np.fft.fft(x, axis=1), axes=1)) ** 2, 0) + 1e-20)
    return np.fft.fftshift(np.fft.fftfreq(nfft, 1 / fs)), p


def centros_barrido(inicio_hz, fin_hz, util_hz=12e6):
    """Frecuencias centrales para cubrir [inicio, fin] con trozos útiles de util_hz."""
    return np.arange(inicio_hz + util_hz / 2, fin_hz + util_hz / 2, util_hz)


def trozo_util(fc, f_rel, p, util_hz=12e6, dc_hz=100e3):
    """Se queda con la parte central del espectro (sin bordes del filtro ni la DC)."""
    m = (np.abs(f_rel) < util_hz / 2) & (np.abs(f_rel) > dc_hz)
    return fc + f_rel[m], p[m]


def unir(trozos, inicio_hz, fin_hz):
    F = np.concatenate([t[0] for t in trozos])
    P = np.concatenate([t[1] for t in trozos])
    o = np.argsort(F)
    F, P = F[o], P[o]
    m = (F >= inicio_hz) & (F <= fin_hz)
    return F[m], P[m]


def bandas(F, P, ancho_hz=2e6):
    """Pico sobre el piso (mediana) en bandas de ancho_hz: lista de (f0, f1, dB)."""
    piso = float(np.median(P))
    out = []
    for e in np.arange(F.min(), F.max(), ancho_hz):
        s = (F >= e) & (F < e + ancho_hz)
        if s.any():
            out.append((float(e), float(e + ancho_hz), float(P[s].max() - piso)))
    return piso, out


# Bandas ISM donde se puede transmitir sin licencia (Hz)
BANDAS_ISM = ((2.400e9, 2.4835e9), (5.725e9, 5.875e9))


def ventana_mas_limpia(F, P, bw_hz, bandas_permitidas=BANDAS_ISM):
    """Centro de la ventana de ancho bw_hz con menor potencia (percentil 99).

    Sólo considera ventanas que caen COMPLETAS dentro de una banda permitida (ISM): proponer, por ejemplo,
    2484.7 MHz sería transmitir fuera de la banda de 2.4 GHz. Si el barrido no toca ninguna banda
    permitida, no se restringe.
    """
    paso = F[1] - F[0]
    w = max(int(bw_hz / paso), 1)
    if len(F) <= w:
        return float(np.mean(F)), float(np.percentile(P, 99))
    # percentil 99 móvil (submuestreado para que sea rápido)
    idx = list(range(0, len(F) - w, max(w // 20, 1)))
    if bandas_permitidas:
        dentro = [i for i in idx if any(a <= F[i] and F[i + w] <= b for a, b in bandas_permitidas)]
        if dentro:
            idx = dentro
    mejor = min(idx, key=lambda i: np.percentile(P[i:i + w], 99))
    return float(F[mejor + w // 2]), float(np.percentile(P[mejor:mejor + w], 99))
