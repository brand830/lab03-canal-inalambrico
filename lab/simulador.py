"""Canal SINTÉTICO con parámetros conocidos (para probar el código sin hardware).

Lo usan `simular.py` (genera un lote completo en data_sim/) y el panel web en modo
Simulación (genera cada captura según el punto que se esté midiendo).
"""
import hashlib

import numpy as np

# "verdad" del simulador (para comparar con lo que estima el análisis)
VERDAD = dict(n=2.4, p0_dbfs=-30.0, sigma_sombra_db=1.5, ruido_dbfs=-75.0, cfo_hz=3170.0,
              k_rice_peq=2.0)
OBSTACULOS = {"LOS": 0.0, "libro": 2.5, "mochila": 4.0, "puerta": 6.0, "persona": 7.0,
              "laptop": 9.0, "pared": 12.0, "metal": 16.0}
OBSTACULOS_LOTE = {k: OBSTACULOS[k] for k in ("LOS", "libro", "persona", "metal")}   # los de simular.py
MULTI = {
    "LOS": [(0e-9, 1.0), (60e-9, 0.12)],
    "multitrayecto": [(0e-9, 1.0), (170e-9, 0.75), (380e-9, 0.5), (650e-9, 0.32), (1000e-9, 0.18)],
}
TAPS_SALA = [(0, 1.0), (45e-9, 0.25), (110e-9, 0.12)]   # ecos típicos de un aula

# ganancias con las que se definió p0_dbfs (las de config.yaml por defecto)
GANANCIA_RX_REF, GANANCIA_TX_REF = 25.0, 10.0
PISO_ADC_DBFS = -95.0                                     # cuantización del ADC de 14 bits


class Canal:
    def __init__(self, cfg, sen, rng, duracion, cfo_hz=VERDAD["cfo_hz"]):
        self.cfg, self.sen, self.rng = cfg, sen, rng
        self.fs = sen.fs
        self.n = int(duracion * self.fs)
        self.f = np.fft.fftfreq(self.n, 1 / self.fs)
        self.cfo_hz = cfo_hz

    def generar(self, p_dbfs, taps, fases, interferencia=True, ruido_dbfs=VERDAD["ruido_dbfs"],
                transmitiendo=True):
        """fases: fase de cada eco; fija por punto (el montaje es estático)."""
        rng, n, P = self.rng, self.n, self.sen.largo_periodo
        y = np.zeros(n, complex)
        if transmitiendo:
            off = rng.integers(P)
            x = np.tile(self.sen.periodo, n // P + 2)[off:off + n].astype(complex)
            x /= np.sqrt(np.mean(np.abs(self.sen.preambulo) ** 2))       # potencia 1 en la trama
            H = sum(a * np.exp(1j * ph) * np.exp(-2j * np.pi * self.f * t) for (t, a), ph in zip(taps, fases))
            H /= np.sqrt(sum(a ** 2 for _, a in taps))
            y = np.fft.ifft(np.fft.fft(x) * H) * 10 ** (p_dbfs / 20)
            t = np.arange(n) / self.fs
            cfo = self.cfo_hz + rng.normal(0, 30)
            y *= np.exp(1j * (2 * np.pi * cfo * t + rng.uniform(0, 2 * np.pi)))
        s = 10 ** (ruido_dbfs / 20) / np.sqrt(2)
        y = y + s * (rng.standard_normal(n) + 1j * rng.standard_normal(n))
        if interferencia:                       # ráfagas tipo Bluetooth (1 MHz, ~0.4 ms)
            for _ in range(rng.poisson(1.0)):
                L = 4000
                a0 = rng.integers(0, max(n - L, 1))
                fb = rng.uniform(-4e6, 4e6)
                pw = 10 ** ((ruido_dbfs + rng.uniform(15, 40)) / 20) / np.sqrt(2)
                ruido = pw * (rng.standard_normal(L) + 1j * rng.standard_normal(L))
                ruido = np.convolve(ruido, np.ones(10) / np.sqrt(10), "same")
                y[a0:a0 + L] += (ruido * np.exp(2j * np.pi * fb * np.arange(L) / self.fs))[:n - a0]
        return np.clip(y.real, -1, 1) + 1j * np.clip(y.imag, -1, 1)


def campo_pequena_escala(x_m, lam, K, rng, M=40):
    """Campo complejo normalizado (E|.|^2 = 1): LOS + M ondas planas dispersas."""
    th = rng.uniform(0, 2 * np.pi, M)
    ph = rng.uniform(0, 2 * np.pi, M)
    disp = np.exp(1j * (2 * np.pi / lam * np.outer(x_m, np.cos(th)) + ph)).sum(1) / np.sqrt(M)
    los = np.exp(1j * 2 * np.pi / lam * x_m * np.cos(0.3))
    return np.sqrt(K / (K + 1)) * los + np.sqrt(1 / (K + 1)) * disp


def _semilla(*partes):
    """Semilla determinista a partir de texto/números (mismo punto -> mismo canal)."""
    return int(hashlib.md5(repr(partes).encode()).hexdigest()[:8], 16)


PARAMETROS_DEFECTO = dict(n=VERDAD["n"], p0_dbfs=VERDAD["p0_dbfs"], sigma_sombra_db=VERDAD["sigma_sombra_db"],
                          ruido_dbfs=VERDAD["ruido_dbfs"], cfo_hz=VERDAD["cfo_hz"], k_rice=VERDAD["k_rice_peq"],
                          obstaculos=dict(OBSTACULOS), semilla=3, interferencia=True)


class MundoSimulado:
    """Un laboratorio virtual: devuelve la captura que vería el RX en un punto de medida.

    El canal depende sólo del punto (distancia, escenario, posición), así que repetir una
    medida en el mismo punto da el mismo canal (salvo ruido), como en el laboratorio real.
    Las ganancias TX/RX desplazan la potencia (y pueden saturar el ADC)."""

    def __init__(self, cfg, sen, parametros=None):
        self.cfg, self.sen = cfg, sen
        self.p = dict(PARAMETROS_DEFECTO, **(parametros or {}))
        self.rng = np.random.default_rng()

    def _rng_punto(self, *clave):
        return np.random.default_rng(_semilla(self.p["semilla"], *clave))

    def canal(self, punto):
        """(potencia en dBFS con ganancias de referencia, taps, fases) para un punto."""
        p, d0 = self.p, float(self.cfg["analisis"]["d0_m"])
        exp = punto.get("experimento", "prueba")
        d = float(punto.get("distancia_m") or (2.0 if exp == "pequena_escala" else 3.0 if exp != "prueba" else 1.0))
        pot = p["p0_dbfs"] - 10 * p["n"] * np.log10(d / d0)
        r = self._rng_punto("sombra", round(d, 3))
        pot += r.normal(0, p["sigma_sombra_db"])
        taps = TAPS_SALA
        esc = str(punto.get("escenario") or "")
        if exp == "obstruccion" and esc:
            obs = p["obstaculos"]
            if esc in obs:
                pot -= float(obs[esc])
            elif esc.upper() != "LOS":
                pot -= 4.0 + _semilla(esc) % 9          # obstáculo desconocido: 4-12 dB
        if exp == "multitrayecto":
            taps = MULTI["LOS"] if esc.upper() == "LOS" else MULTI["multitrayecto"]
        if exp == "pequena_escala" and punto.get("posicion_cm") is not None:
            x = float(punto["posicion_cm"]) / 100
            c = campo_pequena_escala(np.array([x]), self.cfg["lambda_m"], p["k_rice"],
                                     self._rng_punto("campo", round(d, 3)))[0]
            pot += 20 * np.log10(np.abs(c) + 1e-6)
            taps = [(0, 1.0)]
        fases = self._rng_punto("fases", exp, esc, round(d, 3)).uniform(0, 2 * np.pi, len(taps))
        fases[0] = 0.0
        return pot, taps, fases

    def capturar(self, punto, n_muestras, ganancia_rx, ganancia_tx, transmitiendo=True):
        pot, taps, fases = self.canal(punto or {})
        dg_rx = float(ganancia_rx) - GANANCIA_RX_REF
        dg_tx = float(ganancia_tx) - GANANCIA_TX_REF
        pot += dg_rx + dg_tx + self.rng.normal(0, 0.2)
        # el ruido del receptor sube con la ganancia RX, pero no baja del piso del ADC
        ruido = 10 * np.log10(10 ** ((self.p["ruido_dbfs"] + dg_rx) / 10) + 10 ** (PISO_ADC_DBFS / 10))
        ch = Canal(self.cfg, self.sen, self.rng, n_muestras / self.sen.fs, cfo_hz=self.p["cfo_hz"])
        return ch.generar(pot, taps, fases, interferencia=self.p["interferencia"], ruido_dbfs=ruido,
                          transmitiendo=transmitiendo)

    def espectro(self, inicio_hz, fin_hz, ganancia_rx, tx_activo, frecuencia_tx_hz, paso_hz=19.53e3):
        """Espectro sintético de la banda ISM: WiFi 1/6/11, Bluetooth y (si transmite) nuestro TX."""
        rng = self.rng
        F = np.arange(inicio_hz, fin_hz, paso_hz)
        dg = float(ganancia_rx) - GANANCIA_RX_REF
        P = -100.0 + dg + rng.normal(0, 1.0, len(F))
        lin = 10 ** (P / 10)
        for fc, nivel in ((2412e6, 22), (2437e6, 28), (2462e6, 18)):     # canales WiFi 1, 6, 11
            m = np.abs(F - fc) < 9e6
            lin[m] += 10 ** ((-100 + dg + nivel + rng.normal(0, 2, m.sum())) / 10)
        for _ in range(25):                                                # saltos Bluetooth
            fb = rng.uniform(2402e6, 2480e6)
            m = np.abs(F - fb) < 0.5e6
            lin[m] += 10 ** ((-100 + dg + rng.uniform(5, 20)) / 10)
        if tx_activo:
            m = np.abs(F - frecuencia_tx_hz) < float(self.cfg["senal"]["ancho_banda_hz"]) / 2
            lin[m] += 10 ** ((-100 + dg + 45) / 10)
        return F, 10 * np.log10(lin)
