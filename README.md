# Práctica 3: Caracterización de un canal inalámbrico con USRP (X300/X310 o N210)

Python + API de UHD (sin bloques de GNU Radio). Dos PCs: **TX** (compañero) y **RX** (tú).
Resultado: `reporte.html` (interactivo, Plotly, funciona sin internet) y el informe en LaTeX (`informe/`).

> ¿Tiene la versión anterior (solo scripts)? Vea **[ACTUALIZAR.md](ACTUALIZAR.md)** para pasar a esta versión.

## Panel web (recomendado)

Todo el laboratorio desde el navegador, en 4 grupos: **rol** (Transmisión / Recepción) × **equipo** (real / simulado).
La versión simulada se usa igual que la real, para ensayar el mismo flujo sin hardware.
```
python panel.py                 # o doble clic en iniciar_panel.bat  ->  http://localhost:8000
python panel.py --red           # además accesible desde el celular / la otra PC (misma red)
python panel.py --modo rx_sim   # arranca directo en un grupo: tx, rx, lazo, tx_sim, rx_sim
```
| Grupo | Para qué | Necesita |
|---|---|---|
| **Transmisión** | encender/apagar la trama y su ganancia (controlable desde el panel de Recepción) | radioconda + USRP (ver *Versión de UHD*) |
| **Recepción** | calibrar en vivo, series 2.1-2.5, espectro, datos, reporte. Incluye *Probar con un solo USRP* (lazo) | radioconda + USRP (ver *Versión de UHD*) |
| **Transmisión simulada** | TX virtual: en la otra PC, para ensayar la coordinación entre las dos PCs | cualquier Python con numpy |
| **Recepción simulada** | canal virtual con "verdad" conocida y editable; usa un TX virtual propio o la Transmisión simulada de otra PC | cualquier Python con numpy, scipy, pyyaml |

El selector **☀ Claro · Auto · ☾ Oscuro** está al pie de la barra lateral.

Pestañas: **Calibrar** (pico ADC, SNR, CFO, |r(t)|, |H(f)|, PDP en vivo; guardar y bloquear ganancias) ·
**Medir** (lista de puntos con Medir/Repetir/Saltar, tecla espacio, gráfica en vivo con ajuste de *n*) ·
**Espectro** (barrido con la ventana más limpia) · **Datos** (ver capturas, mover a la papelera, avisa si se
mezclaron ganancias) · **Reporte** (genera reporte + figuras LaTeX; exporta `.zip` de resultados, código o todo) ·
**Guía** (lo que pide cada sección del enunciado y cómo hacerlo).

- **TX remoto (opcional):** en la PC del TX `python panel.py --red` en Transmisión (o Transmisión simulada); en el
  panel de Recepción, *Recepción → Configuración → TX remoto* con `IP:8000`. Si el TX remoto está apagado, no llega señal, igual que con el
  equipo real. No usar WiFi de 2.4 GHz para esa conexión (interfiere con la medición).
- **Celular:** con `--red`, abrir `http://IP-de-la-PC:8000` y medir la sección 2.4 tocando «Medir».
- Repetir un punto manda sus capturas anteriores a `data_papelera/` (no se borran).
- Los scripts de abajo siguen funcionando igual; el panel usa exactamente las mismas funciones de `lab/`.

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
| `lab/usrp.py` | control del USRP (abrir, capturar, transmitir en bucle, barrido de espectro) | 2.1b-c |
| `lab/simulador.py` | canal sintético con parámetros conocidos (lo usan `simular.py` y el panel) | — |
| `lab/generar.py`, `lab/espectro.py` | generación del reporte y cálculo del espectro (scripts y panel) | 2.6 |
| `panel.py`, `lab/panel/` | panel web: `servidor.py` (HTTP), `nucleo.py` (lógica), `equipos.py` (USRP real/simulado), `web/` | todas |
| `lab/uhd_auto.py`, `lab/lanzador.py` | elige solo la versión de UHD que sirve a cada USRP (panel y scripts) | — |
| `iniciar_panel.bat`, `instalar_uhd.bat` | abrir el panel · instalar UNA vez el segundo UHD (4.10) en cada PC | — |

## Instalación (en las dos PCs)

Usar el Python de **radioconda** (trae UHD 4.8): `C:\Users\<usuario>\radioconda\python.exe`.
```
python -m pip install plotly          # solo en la PC RX (reporte)
```

### Versión de UHD: automática (importante con los X300/X310 del laboratorio)

Cada USRP sólo funciona con la versión de UHD que corresponde al FPGA grabado en él, y en el laboratorio hay
equipos con FPGA de distintas versiones:

| USRP | FPGA | UHD que funciona |
|---|---|---|
| X300 (serie 310EE5F), transmisor | 39.2 | 4.8 (radioconda) |
| X310 (serie 3110BD8), receptor | 39.3 | 4.10 |

**El programa elige solo el UHD correcto.** Lo único que hay que hacer, **una sola vez por PC**, es doble clic en
**`instalar_uhd.bat`**: agrega UHD 4.10 en un entorno aparte (`lab03uhd`) sin tocar radioconda ni los USRP. Después:

- **Panel:** `iniciar_panel.bat` arranca con el UHD más nuevo; si el USRP elegido necesita otro, el panel se reinicia
  solo con ese UHD (unos segundos) y vuelve al mismo grupo. La página se reconecta sola.
- **Scripts** (`rx.py`, `tx.py`, `escanear.py`, `prueba_lazo.py`): se usan igual que siempre con el Python de radioconda;
  si el USRP necesita otro UHD, el script se relanza solo con ese.
- La PC **recuerda** qué UHD sirve a cada USRP (por número de serie, en `.lab03_uhd.json`, que no va a git): la
  próxima vez arranca directo con el correcto. Ver lo que sabe: `python -m lab.uhd_auto`.

Con un USRP nuevo (por ejemplo un N210) funciona igual: se prueba el UHD más nuevo y, si no sirve, el otro.
Si ninguno sirve, el panel lo dice: hay que preguntar al docente qué versión de UHD tiene ese FPGA.
**No reprogramar el FPGA** (`uhd_image_loader`) sin permiso del docente: afecta a todos los que usan ese equipo.

**X300/X310:** el programa usa la **ranura A** (canal 0, tarjeta UBX-160): conectar las antenas a los puertos
**TX/RX** y **RX2 de la ranura A**. Abrir un X300/X310 tarda unos 15 s (el panel queda en pausa mientras tanto).
Red: tarjeta Ethernet en `192.168.10.1 / 255.255.255.0`; el USRP en `192.168.10.2`.
Verificar con `python -c "import uhd; print(uhd.find(''))"`. Si Windows pregunta, permitir Python en el firewall
(la red Ethernet queda como "Pública").

## Hardware

| | USRP TX (compañero) | USRP RX (tú) |
|---|---|---|
| Antena 2.4/5 GHz (3 dBi) | **TX/RX** (único puerto que transmite; RF1 en el N210, ranura A en el X300/X310) | **RX2** (RF2 en el N210, ranura A en el X300/X310) |
| Puerto en `config.yaml` | `tx.antena: TX/RX` | `rx.antena: RX2` |

- Frecuencia: **2.473 GHz** (λ = 12.1 cm). Es el hueco más limpio que medimos en la banda ISM (2468-2478 MHz).
  Al inicio de cada sesión, con el TX apagado: `python escanear.py` (o *Recepción → Espectro*). La "ventana más
  limpia" sólo se busca **dentro de la banda ISM** (2400–2483.5 MHz). El 2026-11-26, con el X310, 2473 MHz siguió
  siendo la mejor opción (el WiFi canal 11 llega hasta ~2473 MHz y hay ráfagas de Bluetooth en toda la banda).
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
- **Potencia en dBFS** (respecto a la escala completa del ADC). El USRP no está calibrado en dBm, pero para
  estimar *n*, atenuaciones y desvanecimientos sólo importan las diferencias.
- **CFO:** los dos USRP tienen osciladores independientes (±2.5 ppm → hasta unos ±12 kHz entre ambos). Se estima por
  trama (rango ±19.5 kHz) y se corrige antes de estimar el canal.
- **Resolución de h(τ):** ≈ 1/B = 125 ns (37 m de diferencia de recorrido). En interiores varios ecos se funden en uno;
  se compara el ensanchamiento (τ_rms frente al de un trayecto ideal, ~70 ns) y la selectividad de |H(f)|.
- **Robustez:** el ruido se estima con mediana(|r|²)/ln2 y se descartan tramas atípicas (ráfagas WiFi/Bluetooth).
- **Espacio:** cada captura de 50 ms ocupa unos 2 MB (I/Q en int16).
