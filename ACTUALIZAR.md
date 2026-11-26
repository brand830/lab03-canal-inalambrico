# Cómo actualizar desde la versión anterior

Esta guía es para quien ya tiene la **versión anterior** (solo scripts: `rx.py`, `tx.py`, `reporte.py`, …)
y quiere pasar a la versión con **panel web**.

> **Lo importante:** los scripts siguen funcionando igual, las capturas que ya tenga en `data/` se leen igual
> (no hay que volver a medir) y `config.yaml` mantiene el mismo formato.

---

## 1. Qué hay de nuevo

| Novedad | Detalle |
|---|---|
| **Panel web** | `panel.py` / `iniciar_panel.bat` → abre `http://localhost:8000`. Todo el laboratorio desde el navegador. |
| **4 grupos en la barra izquierda** | **Transmisión**, **Recepción** (con *Probar con un solo USRP*), **Transmisión simulada**, **Recepción simulada**. El grupo activo despliega sus apartados: Configuración, Calibrar, Medir, Espectro, Datos, Reporte. |
| **Simulación igual que el equipo real** | Recepción simulada puede escuchar a una Transmisión simulada en otra PC: si ese TX está apagado no llega señal, y si sube su ganancia sube la potencia recibida. |
| **TX remoto** | Desde el panel de Recepción se enciende, apaga y ajusta la ganancia del TX de la otra PC (opcional). |
| **Mediciones guiadas** | Lista de puntos con *Medir / Repetir / Saltar* (tecla espacio), gráfica en vivo y ajuste preliminar de *n*. Repetir un punto manda las capturas anteriores a `data_papelera/` (no se borran). |
| **Extras** | Escaneo de espectro con la ventana más limpia, explorador de datos, exportación `.zip` (resultados / código / todo), guía de cada sección 2.1–2.6, tema claro/oscuro, uso desde el celular. |
| **Código reorganizado** | Funciones compartidas nuevas en `lab/simulador.py`, `lab/espectro.py`, `lab/generar.py` y `lab/panel/`. Los scripts y el panel usan exactamente las mismas funciones. |

Lo que **no** cambia: los comandos de los scripts (`python rx.py distancia --d ...`, `python reporte.py`, …), los
resultados del análisis, el formato de `config.yaml` y el de las capturas.

---

## 2. Actualizar con git (recomendado)

En la carpeta del proyecto (la misma donde está `config.yaml`):

```
git status
```

**a) Si no aparece nada modificado** (lo normal):

```
git pull
```

**b) Si aparece `config.yaml` modificado** (por ejemplo, ya calibró y escribió sus ganancias). Guarde sus cambios,
actualice y vuelva a aplicarlos:

```
git stash
git pull
git stash pop
```

Si `git stash pop` avisa de un **conflicto** en `config.yaml`, abra el archivo, deje **sus** valores de ganancia,
frecuencia y direcciones, borre las líneas `<<<<<<<`, `=======` y `>>>>>>>`, y luego ejecute:

```
git add config.yaml
git stash drop
```

> Las carpetas `data/`, `data_sim/`, `reporte.html` e `informe/figs/` **no** están en git (`.gitignore`), así que
> `git pull` nunca las toca.

---

## 3. Actualizar sin git (descargando el ZIP)

1. En GitHub: **Code → Download ZIP** y descomprímalo.
2. Renombre su carpeta anterior (por ejemplo `LAB_03_anterior`) y ponga la nueva en su lugar.
3. Copie desde la carpeta anterior a la nueva:
   - `data/` (sus capturas reales) y, si la tiene, `data_sim/`;
   - **sus valores** de `config.yaml` (ganancias, frecuencia, direcciones): cópielos a mano al nuevo `config.yaml`
     o reemplace el archivo completo (el formato es el mismo).
4. Cuando compruebe que todo funciona, puede borrar la carpeta anterior.

---

## 4. Dependencias

No hay paquetes nuevos. Se usa el **Python de radioconda** (trae UHD 4.8, numpy, scipy, matplotlib, pyyaml).
Verifique:

```
C:\Users\<usuario>\radioconda\python.exe -c "import uhd, numpy, scipy, yaml, plotly; print('ok')"
```

Si falta `plotly` (lo usan el reporte y las gráficas del panel sin internet):

```
C:\Users\<usuario>\radioconda\python.exe -m pip install plotly
```

> El grupo **simulado** funciona en cualquier PC con Python + numpy, scipy y pyyaml (sin USRP ni UHD).

---

## 5. Primer arranque

- **Doble clic en `iniciar_panel.bat`** (busca radioconda automáticamente), o en una terminal:

  ```
  cd <carpeta del proyecto>
  C:\Users\<usuario>\radioconda\python.exe panel.py
  ```

- Se abre `http://localhost:8000`. Elija un **grupo en la barra izquierda**.
- Para cerrar: **Ctrl+C** en la terminal (cerrar la pestaña no detiene el servidor).
- Si ya tenía el panel abierto en el navegador: recargue con **Ctrl+F5**.

Opciones útiles:

```
python panel.py --red             # accesible desde el celular / la otra PC (misma red)
python panel.py --modo rx_sim     # entra directo en un grupo: tx, rx, lazo, tx_sim, rx_sim
python panel.py --puerto 8080     # si el 8000 está ocupado
```

---

## 6. PC del transmisor (compañero)

**Antes** bastaba copiar `tx.py`, `config.yaml` y `lab/`. **Ahora** conviene actualizar el repositorio completo
(sección 2 o 3) para tener también `panel.py` e `iniciar_panel.bat`.

- Opción con panel: `iniciar_panel.bat --red`, grupo **Transmisión**. En la PC de Recepción:
  *Recepción → Configuración → TX remoto* → escriba `IP-del-TX:8000`.
- Opción clásica: `python tx.py` sigue funcionando igual.
- Para la conexión entre PCs **no use WiFi de 2.4 GHz** (interfiere con la medición en 2.473 GHz): WiFi de 5 GHz o cable.

---

## 7. Cambios de nombres

| Antes | Ahora |
|---|---|
| modo `sim` | grupo **Recepción simulada** (`--modo rx_sim`; `--modo sim` sigue funcionando) |
| modo `rx` / `tx` | **Recepción** / **Transmisión** |
| modo `lazo` | dentro de Recepción: **Probar con un solo USRP** (`--modo lazo`) |
| — | nuevo: **Transmisión simulada** (`--modo tx_sim`) |

---

## 8. Archivos nuevos que aparecen al usar el panel

Todos están en `.gitignore` (no se suben a GitHub):

| Archivo / carpeta | Qué es |
|---|---|
| `data_papelera/`, `data_sim_papelera/` | capturas reemplazadas al repetir un punto o «borradas» desde Datos |
| `exportes/` | los `.zip` generados en *Reporte → Exportar* |
| `data*/panel_estado.json`, `panel_estado_tx.json` | progreso de la serie, bloqueo de ganancias y TX remoto |

---

## 9. Comprobación rápida (2 minutos, sin USRP)

```
python simular.py                 # datos sintéticos en data_sim/
python reporte.py --sim           # -> salida_sim/reporte_simulado.html  (n ≈ 2.35, verdad = 2.4)
python panel.py --modo rx_sim     # Recepción simulada -> Calibrar -> Encender TX -> Monitor en vivo
```

Si los tres funcionan, la actualización está completa.

---

## 10. USRP X300 / X310 (laboratorio, desde el 2026-11-26)

El código funciona igual con los X300/X310 (UBX-160, ranura A). Lo único nuevo es la **versión de UHD**: cada USRP
sólo funciona con la de su FPGA (X300 transmisor → UHD 4.8; X310 receptor → UHD 4.10).

**Qué hacer, UNA sola vez por PC** (después basta con `git pull`):

1. Actualizar el proyecto (sección 2 o 3).
2. Doble clic en **`instalar_uhd.bat`**: agrega UHD 4.10 en el entorno `lab03uhd` (unos minutos, requiere internet;
   no toca radioconda ni los USRP). Si ya estaba instalado, sólo lo informa.

Desde ahí **todo es automático**:
- `iniciar_panel.bat` prueba primero el UHD más nuevo; si el USRP necesita otro, el panel se reinicia solo con ese y
  vuelve al mismo grupo.
- Los scripts (`python rx.py ...`, `python tx.py`, ...) se relanzan solos con el UHD que sirve.
- Cada PC recuerda qué UHD sirve a cada USRP (`.lab03_uhd.json`, no va a git). Para verlo: `python -m lab.uhd_auto`.

Si ningún UHD instalado sirve para un USRP, el panel lo indica: consulte al docente. No reprograme el FPGA sin su permiso.

Otros cambios de esta actualización:
- `config.yaml` tiene la clave nueva **`equipo`** (texto del hardware que aparece en el reporte y en el informe LaTeX
  como `\Equipo`). Si conserva su `config.yaml` anterior, agréguela a mano.
- La "ventana más limpia" del escaneo ya no propone frecuencias fuera de la banda ISM (antes podía sugerir 2484.7 MHz).
- Hay que **recalibrar las ganancias** con los X300/X310 y **no mezclar** capturas de N210 y X300/X310 en una misma serie.

---

## 11. Volver a la versión anterior (si hiciera falta)

```
git log --oneline                 # la versión anterior es 7e4a693
git checkout 7e4a693              # ver/usar la versión anterior (sus datos no se tocan)
git switch main                   # regresar a la versión actual
```
