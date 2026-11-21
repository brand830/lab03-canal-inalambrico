"""Barrido de espectro (solo RX) para verificar que la frecuencia elegida está libre.

Ejecutar al inicio de cada sesión, con el TX APAGADO:
    python escanear.py                       # 2.400 - 2.4835 GHz con la antena RX de config.yaml
    python escanear.py --inicio 902 --fin 928 --antena TX/RX
"""
import argparse

import numpy as np
import uhd

from lab.config import cargar_config, consola_utf8


def main():
    consola_utf8()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--inicio", type=float, default=2400.0, help="MHz")
    ap.add_argument("--fin", type=float, default=2483.5, help="MHz")
    ap.add_argument("--antena", default=None)
    ap.add_argument("--promedios", type=int, default=400)
    ap.add_argument("--config", default=None)
    a = ap.parse_args()
    cfg = cargar_config(a.config)
    fs, nfft, bw = 20e6, 1024, float(cfg["senal"]["ancho_banda_hz"])

    u = uhd.usrp.MultiUSRP(cfg["rx"]["direccion"])
    u.set_rx_rate(fs)
    u.set_rx_gain(float(cfg["rx"]["ganancia_db"]))
    u.set_rx_antenna(a.antena or cfg["rx"]["antena"])
    F, P = [], []
    for fc in np.arange(a.inicio * 1e6 + 6e6, a.fin * 1e6 + 6e6, 12e6):
        x = u.recv_num_samps(nfft * a.promedios + 20000, fc, fs, [0], float(cfg["rx"]["ganancia_db"]))[0][20000:]
        x = x[: len(x) // nfft * nfft].reshape(-1, nfft) * np.hanning(nfft)
        p = 10 * np.log10(np.mean(np.abs(np.fft.fftshift(np.fft.fft(x, axis=1), axes=1)) ** 2, 0) + 1e-20)
        f = fc + np.fft.fftshift(np.fft.fftfreq(nfft, 1 / fs))
        m = (np.abs(f - fc) < 6e6) & (np.abs(f - fc) > 100e3)
        F.append(f[m]); P.append(p[m])
    F, P = np.concatenate(F), np.concatenate(P)
    o = np.argsort(F); F, P = F[o], P[o]
    m = (F >= a.inicio * 1e6) & (F <= a.fin * 1e6)
    F, P = F[m], P[m]
    piso = np.median(P)
    print(f"Piso (mediana): {piso:.1f} dB  | antena {u.get_rx_antenna()}")
    for e in np.arange(F.min(), F.max(), 2e6):
        s = (F >= e) & (F < e + 2e6)
        pk = P[s].max() - piso
        print(f"  {e/1e6:7.1f}-{(e+2e6)/1e6:7.1f} MHz  +{pk:5.1f} dB {'#' * int(max(0, min(pk, 40)) // 2)}")

    # mejor ventana de ancho BW (menor potencia máxima)
    paso = F[1] - F[0]
    w = int(bw / paso)
    mejor = min(range(0, len(F) - w), key=lambda i: np.percentile(P[i:i + w], 99))
    fc_opt = F[mejor + w // 2]
    print(f"\nVentana más limpia de {bw/1e6:.0f} MHz: centro {fc_opt/1e6:.1f} MHz "
          f"(pico p99 +{np.percentile(P[mejor:mejor+w], 99) - piso:.1f} dB). "
          f"Config actual: {cfg['frecuencia_hz']/1e6:.1f} MHz")


if __name__ == "__main__":
    main()
