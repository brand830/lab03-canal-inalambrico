# Práctica 3: Caracterización de un canal inalámbrico con USRP N210

Python + API de UHD (sin bloques de GNU Radio). Dos PCs: **TX** (compañero) y **RX** (tú).
Resultado: `reporte.html` (interactivo, Plotly, funciona sin internet) y el informe en LaTeX (`informe/`).

## Estructura

| Archivo | Para qué | Sección |
|---|---|---|
| `config.yaml` | frecuencia, tasa, ganancias, antenas, IPs (**fijos en cada serie**) | todas |
| `tx.py` | transmite la trama conocida en bucle (PC del compañero) | 2.1b |
| `rx.py` | captura I/Q, detecta tramas, mide potencia y guarda en `data/` | 2.1c-d, 2.2-2.5 |
| `escanear.py` | barrido de espectro para verificar que la frecuencia está libre | — |
| `prueba_lazo.py` | prueba con **un solo** USRP (TX por TX/RX, RX por RX2) | — |
| `reporte.py` | procesa todo → `reporte.html` + `informe/figs/` + `informe/resultados.tex` | 2.1-2.6 |
| `simular.py` | genera datos sintéticos en `data_sim/` para probar el código | — |
| `lab/senal.py` | diseño de la señal (Zadoff-Chu ×4 + silencio) | 2.1a |
| `lab/procesamiento.py` | Schmidl-Cox, CFO, sincronismo, potencia, H(f), h(τ), τ_rms, B_c | 2.1d, 2.5 |
| `lab/analisis.py` | modelo log-distancia, obstrucciones, Rice/Rayleigh, multitrayecto, comparación | 2.2-2.6 |

## Instalación (en las dos PCs)

Usar el Python de **radioconda** (trae UHD 4.8): `C:\Users\<usuario>\radioconda\python.exe`.
```
python -m pip install plotly          # solo en la PC RX (reporte)
```
Red: tarjeta Ethernet en `192.168.10.1 / 255.255.255.0`; el USRP en `192.168.10.2`.
Verificar con `python -c "import uhd; print(uhd.find(''))"`. Si Windows pregunta, permitir Python en el firewall
(la red Ethernet queda como "Pública").

## Hardware

| | USRP TX (compañero) | USRP RX (tú) |
|---|---|---|
| Antena 2.4/5 GHz (3 dBi) | **RF1 = TX/RX** (único puerto que transmite) | **RF2 = RX2** |
| Puerto en `config.yaml` | `tx.antena: TX/RX` | `rx.antena: RX2` |

- Frecuencia: **2.473 GHz** (λ = 12.1 cm). Es el hueco más limpio que medimos en la banda ISM (2468-2478 MHz).
  Al inicio de cada sesión, con el TX apagado: `python escanear.py`.
- Antenas verticales, a la misma altura (~1 m), sin personas en el trayecto.
- Copiar a la PC del compañero: `tx.py`, `config.yaml` y la carpeta `lab/`.

## Protocolo de medición

**0. Calibrar las ganancias (una sola vez).** TX: `python tx.py`. RX, a la distancia **más corta** (0.5 m):
```
python rx.py prueba --continuo
```
Ajustar `rx.ganancia_db` (y si hace falta `tx.ganancia_db`) para que el **pico ADC sea < 0.5**. Luego, a la
distancia **más larga**, verificar que la **SNR sea > 15 dB**. Escribir los valores en `config.yaml` de **las dos
PCs** y no volver a cambiarlos (si cambian, las potencias no son comparables y el reporte lo advierte).

**2.1 Señal de prueba**
```
python rx.py prueba
```

**2.2 Pérdida de propagación.** 5 capturas por distancia (cada una de unas 100 tramas). El programa pide Enter entre puntos:
```
python rx.py distancia --d 0.5 0.75 1 1.5 2 3 4 5 6
```
Las distancias espaciadas en escala logarítmica mejoran el ajuste. Medir sobre una misma línea, por ejemplo un pasillo.

**2.3 Obstrucciones.** Misma distancia, primero LOS:
```
python rx.py obstruccion --d 3 --escenario LOS libro mochila persona laptop metal
```

**2.4 Pequeña escala.** TX fijo; el RX se mueve 1 cm por paso sobre 60 cm (~5 λ), con una regla pegada a la mesa.
Mover sólo la antena (cable de extensión SMA) o el USRP completo con cuidado:
```
python rx.py pequena_escala --d 2 --inicio 0 --paso 1 --puntos 61
```

**2.5 Multitrayectoria.** Un escenario LOS despejado y otro con mucha reflexión (cerca de armarios metálicos, NLOS
detrás de una esquina, pasillo):
```
python rx.py multitrayecto --d 3 --escenario LOS multitrayecto
```

**2.6 Reporte**
```
python reporte.py                 # -> reporte.html, informe/figs/*.pdf, informe/resultados.tex
cd informe && latexmk -pdf informe.tex
```

## Probar sin el segundo USRP
```
python prueba_lazo.py             # un USRP transmitiendo y recibiendo a la vez (CFO ≈ 0)
python simular.py                 # datos sintéticos con parámetros conocidos
python reporte.py --sim           # -> salida_sim/reporte_simulado.html (con banda roja "SIMULADO")
```
Los datos simulados son sólo para verificar el código: **no van en el informe**.

## Notas técnicas
- **Potencia en dBFS** (respecto a la escala completa del ADC). El N210 no está calibrado en dBm, pero para
  estimar *n*, atenuaciones y desvanecimientos sólo importan las diferencias.
- **CFO:** los dos N210 tienen osciladores independientes (±2.5 ppm → hasta unos ±12 kHz entre ambos). Se estima por
  trama (rango ±19.5 kHz) y se corrige antes de estimar el canal.
- **Resolución de h(τ):** ≈ 1/B = 125 ns (37 m de diferencia de recorrido). En interiores varios ecos se funden en uno;
  se compara el ensanchamiento (τ_rms frente al de un trayecto ideal, ~70 ns) y la selectividad de |H(f)|.
- **Robustez:** el ruido se estima con mediana(|r|²)/ln2 y se descartan tramas atípicas (ráfagas WiFi/Bluetooth).
- **Espacio:** cada captura de 50 ms ocupa unos 2 MB (I/Q en int16).
