"""Diseño de la señal conocida (sección 2.1a).

Trama = [ s | s | s | s ] + silencio
  * s: símbolo de N muestras definido en frecuencia. Las subportadoras usadas
    (|f| <= B/2, sin DC) llevan una secuencia Zadoff-Chu: amplitud constante en
    frecuencia -> espectro plano, ideal para estimar H(f) = Y(f)/X(f).
  * La repetición permite:
      - detección robusta al desfase de frecuencia (métrica de Schmidl-Cox),
      - estimar el CFO entre los dos USRP (rango +-fs/(2N) = +-19.5 kHz),
      - que la 1ra repetición actúe como prefijo cíclico (25.6 us >> retardos
        de interiores) para estimar el canal por división en frecuencia.
  * El silencio entre tramas sirve para medir el piso de ruido.
"""
from dataclasses import dataclass
from math import gcd

import numpy as np


@dataclass(frozen=True)
class Senal:
    fs: float
    N: int
    R: int
    k: np.ndarray          # índices de subportadora con signo (-K..-1, 1..K)
    bins: np.ndarray       # mismos índices en orden FFT (0..N-1)
    X: np.ndarray          # símbolo de referencia en las subportadoras usadas
    s: np.ndarray          # símbolo en el tiempo (N muestras)
    preambulo: np.ndarray  # R*N muestras
    periodo: np.ndarray    # trama + silencio (lo que transmite el USRP en bucle)

    @property
    def largo_preambulo(self):
        return self.N * self.R

    @property
    def largo_periodo(self):
        return len(self.periodo)

    @property
    def frecuencias(self):
        """Frecuencia (Hz, banda base) de cada subportadora usada."""
        return self.k * self.fs / self.N

    @property
    def ancho_banda(self):
        return (self.k.max() - self.k.min() + 1) * self.fs / self.N


def zadoff_chu(largo, raiz):
    nzc = largo if largo % 2 else largo + 1          # longitud impar
    while gcd(raiz, nzc) != 1:                        # raíz coprima con nzc
        raiz += 1
    n = np.arange(nzc)
    return np.exp(-1j * np.pi * raiz * n * (n + 1) / nzc)[:largo]


def construir_senal(cfg):
    p = cfg["senal"]
    fs = float(cfg["tasa_muestreo"])
    N, R = int(p["n_fft"]), int(p["repeticiones"])
    kmax = int(np.floor(float(p["ancho_banda_hz"]) / 2 / (fs / N)))
    k = np.r_[np.arange(-kmax, 0), np.arange(1, kmax + 1)]
    bins = np.mod(k, N)

    Xc = np.zeros(N, complex)
    Xc[bins] = zadoff_chu(len(k), int(p["zc_raiz"]))
    s = np.fft.ifft(Xc)
    pre = np.tile(s, R)
    escala = float(p["amplitud_pico"]) / np.max(np.abs(np.r_[pre.real, pre.imag]))
    s, pre = s * escala, pre * escala

    P = int(p["periodo_muestras"])
    if P < len(pre) + 1000:
        raise ValueError("periodo_muestras demasiado corto para trama + silencio")
    periodo = np.zeros(P, np.complex64)
    periodo[: len(pre)] = pre
    return Senal(fs=fs, N=N, R=R, k=k, bins=bins, X=np.fft.fft(s)[bins],
                 s=s, preambulo=pre, periodo=periodo)
