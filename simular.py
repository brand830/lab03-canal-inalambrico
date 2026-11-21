"""Genera capturas SINTÉTICAS (carpeta data_sim/) para probar el procesamiento y el
reporte sin hardware. Los parámetros del canal son conocidos, así se verifica que
el análisis los recupera. NO usar estos datos en el informe.

    python simular.py
    python reporte.py --sim
"""
import argparse
import shutil

import numpy as np

from lab.config import cargar_config, consola_utf8
from lab.datos import carpeta_datos, guardar_captura
from lab.senal import construir_senal

# "verdad" del simulador (para comparar con lo que estima el análisis)
VERDAD = dict(n=2.4, p0_dbfs=-30.0, sigma_sombra_db=1.5, ruido_dbfs=-75.0, cfo_hz=3170.0,
              k_rice_peq=2.0)
OBSTACULOS = {"LOS": 0.0, "libro": 2.5, "persona": 7.0, "metal": 16.0}
MULTI = {
    "LOS": [(0e-9, 1.0), (60e-9, 0.12)],
    "multitrayecto": [(0e-9, 1.0), (170e-9, 0.75), (380e-9, 0.5), (650e-9, 0.32), (1000e-9, 0.18)],
}


class Canal:
    def __init__(self, cfg, sen, rng, duracion):
        self.cfg, self.sen, self.rng = cfg, sen, rng
        self.fs = sen.fs
        self.n = int(duracion * self.fs)
        self.f = np.fft.fftfreq(self.n, 1 / self.fs)

    def generar(self, p_dbfs, taps, fases, interferencia=True):
        """fases: fase de cada eco; fija por punto (el montaje es estático)."""
        rng, n, P = self.rng, self.n, self.sen.largo_periodo
        off = rng.integers(P)
        x = np.tile(self.sen.periodo, n // P + 2)[off:off + n].astype(complex)
        x /= np.sqrt(np.mean(np.abs(self.sen.preambulo) ** 2))       # potencia 1 en la trama
        H = sum(a * np.exp(1j * ph) * np.exp(-2j * np.pi * self.f * t) for (t, a), ph in zip(taps, fases))
        H /= np.sqrt(sum(a ** 2 for _, a in taps))
        y = np.fft.ifft(np.fft.fft(x) * H) * 10 ** (p_dbfs / 20)
        t = np.arange(n) / self.fs
        cfo = VERDAD["cfo_hz"] + rng.normal(0, 30)
        y *= np.exp(1j * (2 * np.pi * cfo * t + rng.uniform(0, 2 * np.pi)))
        s = 10 ** (VERDAD["ruido_dbfs"] / 20) / np.sqrt(2)
        y += s * (rng.standard_normal(n) + 1j * rng.standard_normal(n))
        if interferencia:                       # ráfagas tipo Bluetooth (1 MHz, ~0.4 ms)
            for _ in range(rng.poisson(1.0)):
                a0 = rng.integers(0, n - 4000)
                L = 4000
                fb = rng.uniform(-4e6, 4e6)
                pw = 10 ** ((VERDAD["ruido_dbfs"] + rng.uniform(15, 40)) / 20) / np.sqrt(2)
                ruido = pw * (rng.standard_normal(L) + 1j * rng.standard_normal(L))
                ruido = np.convolve(ruido, np.ones(10) / np.sqrt(10), "same")
                y[a0:a0 + L] += ruido * np.exp(2j * np.pi * fb * np.arange(L) / self.fs)
        return np.clip(y.real, -1, 1) + 1j * np.clip(y.imag, -1, 1)


def campo_pequena_escala(x_m, lam, K, rng, M=40):
    """Campo complejo normalizado (E|.|^2 = 1): LOS + M ondas planas dispersas."""
    th = rng.uniform(0, 2 * np.pi, M)
    ph = rng.uniform(0, 2 * np.pi, M)
    disp = np.exp(1j * (2 * np.pi / lam * np.outer(x_m, np.cos(th)) + ph)).sum(1) / np.sqrt(M)
    los = np.exp(1j * 2 * np.pi / lam * x_m * np.cos(0.3))
    return np.sqrt(K / (K + 1)) * los + np.sqrt(1 / (K + 1)) * disp


def main():
    consola_utf8()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--semilla", type=int, default=3)
    ap.add_argument("--duracion", type=float, default=0.02, help="s por captura")
    a = ap.parse_args()

    cfg = cargar_config()
    sen = construir_senal(cfg)
    rng = np.random.default_rng(a.semilla)
    ch = Canal(cfg, sen, rng, a.duracion)
    dest = carpeta_datos(cfg, simulado=True)
    if dest.exists():
        shutil.rmtree(dest)
    lam = cfg["lambda_m"]
    base = dict(simulado=True, frecuencia_hz=cfg["frecuencia_hz"], tasa_muestreo=sen.fs,
                rx_ganancia_db=cfg["rx"]["ganancia_db"], rx_antena=cfg["rx"]["antena"],
                tx_ganancia_db=cfg["tx"]["ganancia_db"], overflows=0, nota="SIMULADO",
                senal=cfg["senal"], verdad=VERDAD)
    taps_sala = [(0, 1.0), (45e-9, 0.25), (110e-9, 0.12)]
    total = 0

    def p_dist(d):
        return VERDAD["p0_dbfs"] - 10 * VERDAD["n"] * np.log10(d / cfg["analisis"]["d0_m"])

    def fases(taps):
        f = rng.uniform(0, 2 * np.pi, len(taps))
        f[0] = 0.0
        return f

    # 2.1 prueba
    iq = ch.generar(p_dist(1.0), taps_sala, fases(taps_sala))
    guardar_captura(dest, iq, dict(base, experimento="prueba", etiqueta="prueba", distancia_m=1.0, captura=0))
    total += 1

    # 2.2 distancia (la sombra y los ecos cambian de un punto a otro)
    for d in (0.5, 0.75, 1, 1.5, 2, 3, 4, 5, 6, 8):
        sombra = rng.normal(0, VERDAD["sigma_sombra_db"])
        fs_ = fases(taps_sala)
        for j in range(5):
            iq = ch.generar(p_dist(d) + sombra + rng.normal(0, 0.2), taps_sala, fs_)
            guardar_captura(dest, iq, dict(base, experimento="distancia", etiqueta=f"d{d:g}m",
                                           distancia_m=d, captura=j))
            total += 1

    # 2.3 obstrucciones (d = 3 m, mismo punto -> mismos ecos)
    fs_ = fases(taps_sala)
    for esc, at in OBSTACULOS.items():
        for j in range(5):
            iq = ch.generar(p_dist(3) - at + rng.normal(0, 0.3), taps_sala, fs_)
            guardar_captura(dest, iq, dict(base, experimento="obstruccion", etiqueta=esc,
                                           escenario=esc, distancia_m=3.0, captura=j))
            total += 1

    # 2.4 pequeña escala (d = 2 m, 0..60 cm cada 1 cm ~ 5 lambda). El desvanecimiento
    # lo produce el campo espacial; el canal en retardo es de un solo trayecto.
    pos = np.arange(0, 61, 1.0)
    campo = campo_pequena_escala(pos / 100, lam, VERDAD["k_rice_peq"], rng)
    for x, c in zip(pos, campo):
        iq = ch.generar(p_dist(2) + 20 * np.log10(np.abs(c)), [(0, 1.0)], [0.0])
        guardar_captura(dest, iq, dict(base, experimento="pequena_escala", etiqueta=f"x{x:g}cm",
                                       posicion_cm=float(x), distancia_m=2.0, captura=0))
        total += 1

    # 2.5 multitrayecto
    for esc, taps in MULTI.items():
        fs_ = fases(taps)
        for j in range(5):
            iq = ch.generar(p_dist(3), taps, fs_)
            guardar_captura(dest, iq, dict(base, experimento="multitrayecto", etiqueta=esc,
                                           escenario=esc, distancia_m=3.0, captura=j))
            total += 1

    print(f"{total} capturas sintéticas en {dest}")
    print(f"Verdad: n={VERDAD['n']}, P(d0)={VERDAD['p0_dbfs']} dBFS, CFO={VERDAD['cfo_hz']} Hz, "
          f"obstáculos={OBSTACULOS}, K_rice={VERDAD['k_rice_peq']}")


if __name__ == "__main__":
    main()
