"""Barrido de espectro (solo RX) para verificar que la frecuencia elegida está libre.

Ejecutar al inicio de cada sesión, con el TX APAGADO:
    python escanear.py                       # 2.400 - 2.4835 GHz con la antena RX de config.yaml
    python escanear.py --inicio 902 --fin 928 --antena TX/RX
(El panel web hace lo mismo en la pestaña "Espectro", con gráfica.)
"""
import argparse

from lab import espectro, usrp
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
    bw = float(cfg["senal"]["ancho_banda_hz"])

    u, st = usrp.abrir_rx(cfg)
    F, P = usrp.escanear(u, st, cfg, a.inicio * 1e6, a.fin * 1e6, a.promedios, a.antena)
    piso, filas = espectro.bandas(F, P)
    print(f"Piso (mediana): {piso:.1f} dB  | antena {a.antena or u.get_rx_antenna()}")
    for f0, f1, pk in filas:
        print(f"  {f0/1e6:7.1f}-{f1/1e6:7.1f} MHz  +{pk:5.1f} dB {'#' * int(max(0, min(pk, 40)) // 2)}")

    fc_opt, p99 = espectro.ventana_mas_limpia(F, P, bw)
    print(f"\nVentana más limpia de {bw/1e6:.0f} MHz dentro de la banda ISM: centro {fc_opt/1e6:.1f} MHz "
          f"(pico p99 +{p99 - piso:.1f} dB). Config actual: {cfg['frecuencia_hz']/1e6:.1f} MHz")


if __name__ == "__main__":
    main()
