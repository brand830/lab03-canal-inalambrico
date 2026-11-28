/* Panel LAB 03 — lógica de la página. Consulta /api/estado cada 0.7 s y dibuja con Plotly. */
"use strict";

const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const f = (x, d = 1) => (x === null || x === undefined || Number.isNaN(x) ? "–" : Number(x).toFixed(d));

const S = {
  e: null, logId: 0, tab: "inicio", ver: { ultima: -1, escaneo: -1, serie: -1 },
  ultima: null, serie: null, escaneo: null, datos: null, senal: null,
  claveModo: null, claveCfg: null, claveSim: null, claveTx: null, ultimoError: null, fallos: 0,
};

const TABS = { inicio: "Inicio", senal: "Señal I/Q", calibrar: "Calibrar", medir: "Medir", espectro: "Espectro", datos: "Datos",
               reporte: "Reporte", transmisor: "Transmisor", guia: "Guía" };
// Apartados de cada grupo (en la barra izquierda, debajo del grupo activo). "guia" es general.
const POR_MODO = {
  null: ["inicio", "guia"],
  rx: ["inicio", "senal", "calibrar", "medir", "espectro", "datos", "reporte", "guia"],
  lazo: ["inicio", "senal", "calibrar", "medir", "espectro", "datos", "reporte", "guia"],
  rx_sim: ["inicio", "senal", "calibrar", "medir", "espectro", "datos", "reporte", "guia"],
  tx: ["transmisor", "inicio", "guia"],
  tx_sim: ["transmisor", "inicio", "guia"],
};
const ICONO_TAB = { inicio: "⚙", senal: "〰", calibrar: "🎚", medir: "📏", espectro: "📊", datos: "🗂", reporte: "📄", transmisor: "📶", guia: "📘" };
const etiquetaTab = (t) => (t === "inicio" ? (S.e?.modo ? "Configuración" : "Inicio") : TABS[t]);
// Cuatro grupos: rol (Transmisión / Recepción) x equipo (real / simulado)
const esSim = (m) => m === "rx_sim" || m === "tx_sim";
const esTx = (m) => m === "tx" || m === "tx_sim";
const esRxCon = (m) => m === "rx" || m === "rx_sim";        // recepción que puede escuchar a un TX remoto
const EXP_NOMBRE = { prueba: "2.1 · Señal de prueba", distancia: "2.2 · Pérdida por distancia", obstruccion: "2.3 · Obstrucciones",
                     pequena_escala: "2.4 · Pequeña escala", multitrayecto: "2.5 · Multitrayectoria" };

// ------------------------------------------------------------------ API
async function api(ruta, datos) {
  const op = datos === undefined ? {} : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(datos) };
  const r = await fetch(ruta, op);
  let j = {};
  try { j = await r.json(); } catch (_) { /* vacío */ }
  if (!r.ok) throw new Error(j.error || `HTTP ${r.status}`);
  return j;
}
async function accion(ruta, datos = {}, okTexto) {
  try {
    const r = await api("/api/" + ruta, datos);
    if (okTexto) toast(okTexto);
    tick(true);
    return r;
  } catch (err) { toast(err.message, true); throw err; }
}
let toastT;
function toast(txt, error = false) {
  const t = $("#toast");
  t.textContent = txt;
  t.className = "toast ver" + (error ? " error" : "");
  clearTimeout(toastT);
  toastT = setTimeout(() => (t.className = "toast"), error ? 6000 : 2800);
}

// ------------------------------------------------------------------ gráficas
const css = (v) => getComputedStyle(document.documentElement).getPropertyValue(v).trim();
function eje(o = {}) {
  const r = Object.assign({ gridcolor: css("--grid"), zerolinecolor: css("--borde"), linecolor: css("--borde"), automargin: true }, o);
  if (typeof r.title === "string") r.title = { text: r.title, font: { size: 12, color: css("--suave") } };   // Plotly 3 exige objeto
  return r;
}
function plot(id, trazas, lay = {}) {
  const el = document.getElementById(id);
  if (!el) return;
  if (!window.Plotly) { el.innerHTML = '<div class="sin-graf" style="height:100%">Gráficas no disponibles: instale <code>plotly</code> (pip install plotly)</div>'; return; }
  const base = { margin: { l: 50, r: 12, t: 8, b: 40 }, paper_bgcolor: "rgba(0,0,0,0)", plot_bgcolor: "rgba(0,0,0,0)",
                 font: { family: "Inter, Segoe UI, sans-serif", size: 12, color: css("--texto") }, showlegend: false,
                 hoverlabel: { font: { family: "ui-monospace, Consolas, monospace" } } };
  const l = Object.assign(base, lay);
  l.xaxis = eje(lay.xaxis); l.yaxis = eje(lay.yaxis);
  Plotly.react(el, trazas, l, { displaylogo: false, responsive: true, modeBarButtonsToRemove: ["lasso2d", "select2d", "autoScale2d"] });
}
function vacio(id, txt) {
  const el = document.getElementById(id);
  if (!el) return;
  if (window.Plotly) Plotly.purge(el);
  el.innerHTML = `<div class="sin-graf" style="height:100%">${esc(txt)}</div>`;
}
// ------------------------------------------------------------------ tema claro / oscuro
function temaActual() { return document.documentElement.dataset.theme || "auto"; }
function pintarTema() { $$("#tema button").forEach((b) => b.classList.toggle("activo", b.dataset.tema === temaActual())); }
function recolorearGraficas() {
  if (!window.Plotly) return;
  $$(".js-plotly-plot").forEach((g) => {
    const cambios = { "font.color": css("--texto") };
    Object.keys(g.layout || {}).filter((k) => /^[xy]axis\d*$/.test(k)).forEach((k) => {
      cambios[k + ".gridcolor"] = css("--grid"); cambios[k + ".zerolinecolor"] = css("--borde"); cambios[k + ".linecolor"] = css("--borde");
      if (g.layout[k].title) cambios[k + ".title.font.color"] = css("--suave");
    });
    Plotly.relayout(g, cambios);
  });
}
$("#tema").addEventListener("click", (ev) => {
  const b = ev.target.closest("button[data-tema]");
  if (!b) return;
  if (b.dataset.tema === "auto") delete document.documentElement.dataset.theme;
  else document.documentElement.dataset.theme = b.dataset.tema;
  try { localStorage.setItem("lab03-tema", b.dataset.tema); } catch (_) { /* sin almacenamiento */ }
  pintarTema();
  recolorearGraficas();
});
matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => { if (temaActual() === "auto") recolorearGraficas(); });
pintarTema();

function redimensionar(raiz) {
  if (!window.Plotly) return;
  $$(".js-plotly-plot", raiz).forEach((g) => Plotly.Plots.resize(g));
}

// ------------------------------------------------------------------ componentes de captura
function claseSemaforo(v, ok, aviso, mayorEsMejor = true) {
  if (v === null || v === undefined) return "";
  return mayorEsMejor ? (v >= ok ? "ok" : v >= aviso ? "aviso" : "error") : (v < ok ? "ok" : v < aviso ? "aviso" : "error");
}
function kpi(etq, v, u = "", clase = "", det = "", medidor = null) {
  return `<div class="kpi ${clase}"><span class="etq">${etq}</span><span class="v">${v}</span><span class="u">${u}</span>
    ${det ? `<div class="det">${det}</div>` : ""}${medidor !== null ? `<div class="medidor"><i style="width:${Math.min(100, Math.max(0, medidor * 100))}%"></i></div>` : ""}</div>`;
}
function kpisCaptura(id, r) {
  const el = document.getElementById(id);
  if (!el) return;
  if (!r) { el.innerHTML = '<div class="suave chico">Sin capturas todavía.</div>'; return; }
  const frac = r.tramas_esperadas ? r.n_validas / r.tramas_esperadas : 0;
  el.innerHTML = [
    kpi("Pico ADC", f(r.pico_adc, 2), "", claseSemaforo(r.pico_adc, 0.5, 0.9, false), "objetivo &lt; 0.5", r.pico_adc),
    kpi("SNR", f(r.snr_media_db, 1), "dB", claseSemaforo(r.snr_media_db, 15, 8), "objetivo &gt; 15 dB", r.snr_media_db === null ? 0 : r.snr_media_db / 40),
    kpi("Potencia", f(r.p_media_dbfs, 2), "dBFS", "", `σ entre tramas ${f(r.p_std_db, 2)} dB`),
    kpi("Ruido", f(r.ruido_medio_dbfs, 1), "dBFS"),
    kpi("CFO", r.cfo_medio_hz === null ? "–" : (r.cfo_medio_hz / 1e3).toFixed(2), "kHz", "", "desfase entre osciladores"),
    kpi("Tramas válidas", `${r.n_validas}/${r.tramas_esperadas}`, "", claseSemaforo(frac, 0.9, 0.7), r.saturadas ? `${r.saturadas} saturadas` : ""),
  ].join("");
}
function avisosLista(id, lista) {
  const el = document.getElementById(id);
  if (!el) return;
  el.innerHTML = (lista || []).map((a) => `<li class="${/SATURA|No se detect/.test(a) ? "error" : ""}">${esc(a)}</li>`).join("");
}
function graficasCaptura(p, c, cuales = ["tiempo", "tramas", "canal", "pdp"]) {
  const A = css("--acento"), E = css("--error");
  if (cuales.includes("tiempo")) {
    plot(`${p}-tiempo`, [{ x: c.tiempo.t_us, y: c.tiempo.env, type: "scattergl", mode: "lines", line: { color: A, width: 1 }, hovertemplate: "%{x:.1f} µs<br>|r| = %{y:.3f}<extra></extra>" }],
      { xaxis: { title: "tiempo (µs)" }, yaxis: { title: "|r(t)|", range: [0, Math.max(1e-4, Math.max(...c.tiempo.env) * 1.15)] } });
  }
  if (cuales.includes("tramas")) {
    const t = c.tramas, ok = t.valida.map((v, i) => (v ? i : -1)).filter((i) => i >= 0), no = t.valida.map((v, i) => (!v ? i : -1)).filter((i) => i >= 0);
    plot(`${p}-tramas`, [
      { x: ok.map((i) => t.t_ms[i]), y: ok.map((i) => t.p[i]), mode: "markers", marker: { color: A, size: 5 }, name: "válidas", hovertemplate: "%{x:.2f} ms<br>%{y:.2f} dBFS<extra></extra>" },
      { x: no.map((i) => t.t_ms[i]), y: no.map((i) => t.p[i]), mode: "markers", marker: { color: E, size: 6, symbol: "x" }, name: "descartadas", hovertemplate: "%{x:.2f} ms<br>%{y:.2f} dBFS<extra>descartada</extra>" },
    ], { xaxis: { title: "tiempo (ms)" }, yaxis: { title: "P (dBFS)" } });
  }
  if (cuales.includes("canal")) {
    if (c.canal) plot(`${p}-canal`, [{ x: c.canal.f_mhz, y: c.canal.h_db, mode: "lines", line: { color: A, width: 2 }, hovertemplate: "%{x:.2f} MHz<br>%{y:.2f} dB<extra></extra>" }],
      { xaxis: { title: "frecuencia (MHz, banda base)" }, yaxis: { title: "|H(f)| (dB rel.)", range: [Math.min(-6, Math.min(...c.canal.h_db) - 1), Math.max(3, Math.max(...c.canal.h_db) + 1)] } });
    else vacio(`${p}-canal`, "Sin tramas válidas");
  }
  if (cuales.includes("pdp")) {
    if (c.pdp) plot(`${p}-pdp`, [{ x: c.pdp.tau_ns, y: c.pdp.p_db, mode: "lines", line: { color: css("--ok"), width: 2 }, hovertemplate: "%{x:.0f} ns<br>%{y:.1f} dB<extra></extra>" }],
      { xaxis: { title: "retardo τ (ns)" }, yaxis: { title: "PDP (dB)", range: [-35, 2] },
        annotations: [{ xref: "paper", yref: "paper", x: 0.98, y: 0.95, xanchor: "right", showarrow: false, text: `τ<sub>rms</sub> = ${f(c.pdp.tau_rms_ns, 0)} ns`, font: { size: 13 } }] });
    else vacio(`${p}-pdp`, "Sin tramas válidas");
  }
}

// ------------------------------------------------------------------ pestañas
// Barra izquierda: los 4 grupos; el activo despliega sus apartados.
function grupoDe(modo) { return modo === "lazo" ? "rx" : modo; }
function infoGrupo(k) { for (const g of GRUPOS) for (const m of g.modos) if (m.k === k) return { g, m }; return null; }
function pintarPestanas() {
  const e = S.e || {}, modo = e.modo ?? null;
  const lista = POR_MODO[modo] || POR_MODO.null;
  if (S.e && !lista.includes(S.tab)) S.tab = lista[0];
  const conectando = e.trabajo?.activo && e.trabajo.tipo === "conectar";
  const sub = (t) => `<button data-tab="${t}" class="${t === S.tab ? "activa" : ""}"><span class="ic">${ICONO_TAB[t]}</span>${etiquetaTab(t)}</button>`;
  let h = modo ? "" : `<div class="nav-solo">${sub("inicio")}</div>`;
  for (const g of GRUPOS) {
    h += `<div class="nav-sec ${g.clase}">${g.titulo}</div>`;
    for (const m of g.modos) {
      const activo = grupoDe(modo) === m.k, puede = esSim(m.k) || e.uhd_ok !== false;
      const marca = activo ? (conectando ? '<span class="giro"></span>' : '<span class="punto-on"></span>') : puede ? "" : '<span title="Requiere radioconda + USRP">🔒</span>';
      h += `<div class="nav-grupo ${g.clase} ${activo ? "activo" : ""}">
        <button class="nav-cab" data-grupo="${m.k}" ${puede ? "" : "disabled"} title="${esc(m.txt)}">
          <span class="ic">${m.ic}</span><span class="nom">${esc(m.nombre)}${activo && modo === "lazo" ? "<small>un solo USRP</small>" : ""}</span>${marca}</button>
        ${activo ? `<div class="nav-sub">${lista.filter((t) => t !== "guia").map(sub).join("")}</div>` : ""}</div>`;
    }
  }
  h += `<div class="nav-sec">General</div><div class="nav-solo">${sub("guia")}</div>`;
  $("#nav").innerHTML = h;
  $$(".vista").forEach((v) => v.classList.toggle("activa", v.id === "v-" + S.tab));
  $("#vista-titulo").textContent = etiquetaTab(S.tab);
  const ig = modo && infoGrupo(grupoDe(modo));
  $("#vista-sub").textContent = (ig && S.tab !== "guia" ? (modo === "lazo" ? e.modos.lazo : ig.m.nombre) + " · " : "")
    + (S.tab === "inicio" && !modo ? "Elige qué hace esta PC" : SUBTITULOS[S.tab] || "");
}
function elegirGrupo(k) {
  const modo = S.e?.modo;
  if (grupoDe(modo) === k) return irA((POR_MODO[modo] || POR_MODO.null)[0]);
  if (modo) {
    const t = S.e.trabajo;
    const enCurso = t?.activo && t.tipo !== "monitor" ? ` y detiene «${t.texto}»` : "";
    if (!confirm(`Cambiar a «${infoGrupo(k).m.nombre}» cierra «${S.e.modos[modo]}»${enCurso}.\n\nLas capturas guardadas y la serie no se pierden. ¿Continuar?`)) return;
  }
  S.tabPendiente = POR_MODO[k][0];
  // UHD bloquea Python mientras abre el equipo (un X300/X310 tarda ~15 s): la página espera y luego sigue sola
  if (!esSim(k)) toast("Conectando con el USRP… un X300/X310 tarda unos 15 s; la página queda en pausa mientras tanto.");
  accion("modo", { modo: k });
}
const SUBTITULOS = { inicio: "Equipo, red y parámetros de config.yaml", senal: "Las muestras I/Q recibidas y sus constelaciones", calibrar: "Ajusta las ganancias con la señal en vivo",
                     medir: "Captura y revisa cada punto de la serie", espectro: "Busca la ventana más limpia de la banda",
                     datos: "Revisa y ordena las capturas guardadas", reporte: "Procesa todo y exporta los resultados",
                     transmisor: "Enciende la trama y controla su ganancia", guia: "Qué pide cada sección y cómo hacerlo" };
function irA(tab) {
  S.tab = tab;
  try { localStorage.setItem("lab03-tab", tab); } catch (_) { /* sin almacenamiento */ }
  history.replaceState(null, "", "#" + tab);
  pintarPestanas();
  const v = document.getElementById("v-" + tab);
  setTimeout(() => redimensionar(v), 30);
  if (tab === "datos") cargarDatos();
  if (tab === "senal") pintarSenal();
  if (tab === "transmisor" || tab === "guia") cargarSenal();
}
$("#nav").addEventListener("click", (ev) => {
  const b = ev.target.closest("button[data-tab]");
  if (b) return irA(b.dataset.tab);
  const g = ev.target.closest("button[data-grupo]");
  if (g) elegirGrupo(g.dataset.grupo);
});

// ------------------------------------------------------------------ ciclo principal
let tickT, enTick = false;
async function tick(inmediato = false) {
  clearTimeout(tickT);
  if (enTick && !inmediato) { tickT = setTimeout(tick, 700); return; }
  enTick = true;
  try {
    const e = await api(`/api/estado?log_desde=${S.logId}`);
    S.fallos = 0;
    const cambioModo = S.claveModo !== `${e.modo}|${e.uhd_ok}`;
    S.e = e;
    if (cambioModo) { S.claveModo = `${e.modo}|${e.uhd_ok}`; S.ver = { ultima: -1, escaneo: -1, serie: -1 }; S.claveTx = null; S.datos = null;
      if (S.tabPendiente && e.modo) { S.tab = S.tabPendiente; S.tabPendiente = null; history.replaceState(null, "", "#" + S.tab); }
      pintarPestanas(); if (S.tab === "datos") cargarDatos(); if (S.tab === "transmisor") cargarSenal(); }
    pintarCabecera(e);
    pintarRegistro(e.log);
    pintarInicio(e, cambioModo);
    if (e.modo && !esTx(e.modo)) { pintarControlesRx(e); pintarReporte(e); }
    if (e.tx) pintarTx(e);
    pintarGuiaProgreso(e);
    if (e.ver.ultima !== S.ver.ultima) { S.ver.ultima = e.ver.ultima; cargarUltima(); }
    if (e.ver.serie !== S.ver.serie) { S.ver.serie = e.ver.serie; cargarSerie(); }
    if (e.ver.escaneo !== S.ver.escaneo) { S.ver.escaneo = e.ver.escaneo; cargarEscaneo(); }
    $("#chip-conexion").className = "chip ok oculto";
  } catch (err) {
    S.fallos++;
    if (S.fallos > 1) {
      const c = $("#chip-conexion");
      if (S.e?.reinicio) { c.className = "chip aviso vivo"; c.lastElementChild.textContent = `Reiniciando con UHD ${S.e.reinicio.uhd}…`; }
      else { c.className = "chip error"; c.lastElementChild.textContent = "Sin conexión con el panel"; }
    }
  } finally {
    enTick = false;
    tickT = setTimeout(tick, S.e?.trabajo?.activo ? 500 : 900);
  }
}

function pintarCabecera(e) {
  const m = $("#chip-modo");
  m.className = "chip " + (esSim(e.modo) ? "sim" : e.modo ? "acento" : "");
  m.lastElementChild.textContent = e.modo ? e.modos[e.modo] : "Sin modo";
  $("#banda-sim").classList.toggle("oculto", !esSim(e.modo));
  $("#banda-sim").textContent = e.modo === "tx_sim" ? "TRANSMISIÓN SIMULADA · transmisor virtual (no emite radio)"
    : "RECEPCIÓN SIMULADA · datos sintéticos (no van en el informe)";
  $("#chip-bloqueo").classList.toggle("oculto", !e.bloqueo);
  // estado del TX (local o remoto)
  const c = $("#chip-tx");
  let txt = null, cl = "";
  if (e.tx) { txt = e.tx.activo ? "TX transmitiendo" : "TX apagado"; cl = e.tx.activo ? "ok vivo" : "aviso"; }
  else if (esRxCon(e.modo) && e.tx_remoto) {
    if (e.remoto.ok && e.remoto.estado?.tx) { const t = e.remoto.estado.tx; txt = `TX remoto ${t.activo ? "transmitiendo" : "apagado"}`; cl = t.activo ? "ok vivo" : "aviso"; }
    else if (e.remoto.t) { txt = "TX remoto sin respuesta"; cl = "error"; }
  }
  c.classList.toggle("oculto", !txt);
  if (txt) { c.className = "chip " + cl; c.lastElementChild.textContent = txt; }
  // trabajo en curso
  const t = e.trabajo, caja = $("#trabajo");
  caja.classList.toggle("oculto", !t.activo);
  if (t.activo) {
    $("#trabajo-texto").textContent = t.texto + (t.tipo === "monitor" ? ` · ${t.progreso} capturas` : "");
    $("#trabajo-barra").style.width = t.total ? `${(100 * t.progreso) / t.total}%` : t.tipo === "monitor" ? "100%" : "15%";
    $("#trabajo-cancelar").classList.toggle("oculto", t.tipo === "conectar" || t.tipo === "reporte");
  }
  if (!t.activo && t.error && S.ultimoError !== t.inicio) { S.ultimoError = t.inicio; toast(t.error, true); }
}
$("#trabajo-cancelar").onclick = () => accion("cancelar");

function pintarRegistro(lineas) {
  if (!lineas.length) return;
  const cuerpo = $("#registro-cuerpo");
  const abajo = cuerpo.scrollTop + cuerpo.clientHeight >= cuerpo.scrollHeight - 5;
  for (const l of lineas) {
    S.logId = Math.max(S.logId, l.id);
    const d = document.createElement("div");
    d.className = "ln " + l.nivel;
    d.innerHTML = `<span class="h">${esc(l.t)}</span>${esc(l.texto)}`;
    cuerpo.appendChild(d);
  }
  while (cuerpo.children.length > 400) cuerpo.firstChild.remove();
  const u = lineas[lineas.length - 1];
  $("#registro-ult").textContent = `${u.t}  ${u.texto}`;
  $("#registro-ult").style.color = u.nivel === "error" ? css("--error") : u.nivel === "aviso" ? css("--aviso") : "";
  if (abajo) cuerpo.scrollTop = cuerpo.scrollHeight;
}
$("#registro-cab").onclick = () => $("#registro").classList.toggle("abierto");

// ------------------------------------------------------------------ INICIO
const GRUPOS = [
  { titulo: "Equipo real", sub: "USRP · lo que va al informe", clase: "real", modos: [
    { k: "tx", nombre: "Transmisión", ic: "📶", txt: "Transmite la trama conocida en bucle (PC del compañero). El panel de Recepción puede controlarlo por la red.", req: "radioconda + USRP" },
    { k: "rx", nombre: "Recepción", ic: "📡", txt: "Captura I/Q, calibración en vivo, series 2.1–2.5, espectro, datos y reporte. Es la PC donde se analiza.", req: "radioconda + USRP",
      extra: { k: "lazo", txt: "🔁 Probar con un solo USRP" } },
  ] },
  { titulo: "Simulado", sub: "sin hardware · para practicar el mismo flujo", clase: "sim", modos: [
    { k: "tx_sim", nombre: "Transmisión simulada", ic: "🛰", txt: "Igual que Transmisión, pero virtual. Úselo en la otra PC para ensayar la coordinación entre las dos PCs.", req: "cualquier Python con numpy" },
    { k: "rx_sim", nombre: "Recepción simulada", ic: "🧪", txt: "Igual que Recepción: canal virtual con «verdad» conocida. Usa un TX virtual propio o el de Transmisión simulada en otra PC.", req: "cualquier Python con numpy" },
  ] },
];
function enFoco(el) { return el && document.activeElement === el; }
function poner(sel, v) { const el = typeof sel === "string" ? $(sel) : sel; if (el && !enFoco(el)) el.value = v ?? ""; }

function pintarInicio(e, forzar) {
  const otros = (e.uhd_lista || []).filter((v) => v !== e.uhd_version);
  $("#uhd-info").textContent = e.uhd_ok ? `UHD ${e.uhd_version || ""} en uso${otros.length ? ` · también ${otros.join(", ")} (cambio automático)` : ""}` : "Sin UHD: sólo simulación (use el Python de radioconda para los USRP)";
  const conectando = e.trabajo.activo && e.trabajo.tipo === "conectar";
  $("#tarjeta-bienvenida").classList.toggle("oculto", !!e.modo);
  $("#tarjeta-equipo").classList.toggle("oculto", !e.modo);
  if (e.modo) {
    const ig = infoGrupo(grupoDe(e.modo));
    $("#equipo-titulo").textContent = `${ig.m.ic} ${e.modos[e.modo]}`;
    $("#equipo-req").textContent = `Requiere: ${ig.m.req}`;
    $("#equipo-desc").textContent = e.modo === "lazo" ? "Un solo USRP transmite (TX/RX) y recibe (RX2): prueba toda la cadena sin el segundo equipo." : ig.m.txt;
    const claveEq = `${e.modo}|${conectando}`;
    if ($("#equipo-acciones").dataset.clave !== claveEq) {
      $("#equipo-acciones").dataset.clave = claveEq;
      $("#equipo-acciones").innerHTML = (e.modo === "rx" ? `<button class="b" data-modo="lazo" ${conectando ? "disabled" : ""}>🔁 Probar con un solo USRP</button>` : "")
        + (e.modo === "lazo" ? `<button class="b" data-modo="rx" ${conectando ? "disabled" : ""}>📡 Volver a Recepción con 2 USRP</button>` : "")
        + `<button class="b peligro" data-salir>⏏ Salir del grupo</button>`;
    }
  }
  const clave = `${e.modo}|${e.uhd_ok}|${conectando}`;
  if (forzar || $("#modos").dataset.clave !== clave) {
    $("#modos").dataset.clave = clave;
    $("#modos").innerHTML = GRUPOS.map((g) => `<div class="grupo-modos ${g.clase}">
      <div class="grupo-cab"><b>${g.titulo}</b><span>${g.sub}</span></div>
      <div class="grupo-tarjetas">${g.modos.map((m) => {
        const activoExtra = m.extra && e.modo === m.extra.k;
        const activo = e.modo === m.k || activoExtra, puede = esSim(m.k) || e.uhd_ok;
        const nombre = activoExtra ? e.modos[m.extra.k] : e.modos[m.k];
        const botones = activo
          ? `<span class="chip ok">✓ Activo</span><button class="b chico" data-salir>Salir</button>`
          : `<button class="b ${esSim(m.k) && !e.uhd_ok ? "prim" : ""}" data-modo="${m.k}" ${puede && !conectando ? "" : "disabled"}>Usar este modo</button>`
            + (m.extra ? `<button class="b chico" data-modo="${m.extra.k}" ${puede && !conectando ? "" : "disabled"} title="Un USRP transmite por TX/RX y recibe por RX2">${m.extra.txt}</button>` : "");
        return `<div class="modo ${activo ? "activo" : ""}"><div class="fila"><span class="ic">${m.ic}</span><h3>${esc(nombre)}</h3></div>
          <p>${m.txt}</p><div class="req ${puede ? "suave" : ""}" style="${puede ? "" : "color:var(--error)"}">Requiere: ${m.req}</div>
          <div class="fila">${botones}</div></div>`;
      }).join("")}</div></div>`).join("");
  }
  const disp = e.dispositivos || [];
  $("#dispositivos").innerHTML = e.uhd_ok && e.modo && !esSim(e.modo)
    ? `<span>USRP en la red: ${disp.length ? disp.map((d) => `<b>${esc(d.type || "?")}</b> ${esc(d.addr || "")}`).join(", ") : e.buscando ? "buscando…" : "ninguno encontrado"}</span>
       <button class="b chico" id="buscar" ${e.buscando ? "disabled" : ""}>Buscar USRP</button>` : "";
  // configuración
  const c = e.cfg, clCfg = JSON.stringify(c);
  if (clCfg !== S.claveCfg) {
    S.claveCfg = clCfg;
    $("#cfg-kpis").innerHTML = [
      kpi("Frecuencia", f(c.frecuencia_mhz, 1), "MHz", "", `λ = ${f(c.lambda_cm, 2)} cm`),
      kpi("Muestreo", f(c.tasa_msps, 1), "MS/s", "", `BW señal ${f(c.ancho_banda_mhz, 1)} MHz`),
      kpi("RX", f(c.rx.ganancia_db, 1), "dB", "", `${esc(c.rx.antena)} · ${esc(c.rx.direccion)}`),
      kpi("TX", f(c.tx.ganancia_db, 1), "dB", "", `${esc(c.tx.antena)} · ${esc(c.tx.direccion)}`),
      kpi("Trama", f(c.trama_us, 1), "µs", "", `cada ${f(c.periodo_ms, 2)} ms`),
      kpi("Captura", f(c.duracion_ms, 0), "ms", "", `${c.capturas_por_punto} por punto`),
    ].join("");
    poner("#cfg-frec", c.frecuencia_mhz); poner("#cfg-rx-dir", c.rx.direccion); poner("#cfg-rx-ant", c.rx.antena); poner("#cfg-rx-g", c.rx.ganancia_db);
    poner("#cfg-tx-dir", c.tx.direccion); poner("#cfg-tx-ant", c.tx.antena); poner("#cfg-tx-g", c.tx.ganancia_db);
  }
  $("#cfg-guardar").disabled = !!e.bloqueo;
  // red
  $("#red-info").innerHTML = e.red.activa
    ? `<p class="chico">Abra este panel desde el celular u otra PC (misma red):</p>${(e.red.ips.length ? e.red.ips : ["(sin IP de red)"])
        .map((ip) => `<div class="mono">http://${esc(ip)}:${e.red.puerto}</div>`).join("")}
       <p class="chico suave">Útil en la sección 2.4: mueva la antena y toque "Medir" en el celular.</p>`
    : `<p class="chico">Sólo accesible desde esta PC. Para usarlo desde el celular o para que el panel RX controle este TX,
       inicie con <code>python panel.py --red</code> (o <code>iniciar_panel.bat --red</code>).</p>`;
  $("#remoto-caja").classList.toggle("oculto", !esRxCon(e.modo));
  if (esRxCon(e.modo)) {
    const sim = e.modo === "rx_sim";
    $("#remoto-titulo").textContent = sim ? "TX remoto simulado (otra PC, opcional)" : "TX remoto (PC del compañero)";
    $("#remoto-ayuda").innerHTML = sim
      ? "En la otra PC: <code>python panel.py --red</code>, grupo <b>Transmisión simulada</b>. Escriba aquí su IP (vacío = TX virtual de esta PC):"
      : "En la PC del TX: <code>python panel.py --red</code>, grupo <b>Transmisión</b>. Escriba aquí su IP:";
    poner("#remoto-url", e.tx_remoto);
    const r = e.remoto, rm = r.estado?.modo;
    const cruce = r.ok && r.estado?.tx && (sim ? rm !== "tx_sim" : rm !== "tx")
      ? `<div class="nota aviso chico" style="margin-top:6px">⚠ Ese panel está en <b>${esc(e.modos[rm] || rm)}</b>: ${sim
          ? "es un TX real; esta Recepción simulada no verá su señal de radio (sólo su estado)."
          : "es un TX simulado; no emite radio, así que este USRP no recibirá nada."}</div>` : "";
    $("#remoto-estado").innerHTML = (!e.tx_remoto ? `<span class="suave">${sim ? "Usando el TX virtual de esta PC." : "Opcional: sin TX remoto, coordínense de palabra."}</span>`
      : r.ok && r.estado?.tx ? `<span style="color:var(--ok)">✓ Conectado</span> · ${r.estado.tx.activo ? "transmitiendo" : "apagado"} · ganancia ${f(r.estado.tx.ganancia_real_db, 1)} dB`
      : r.ok ? `<span style="color:var(--aviso)">Conectado, pero ese panel no está en Transmisión (${esc(e.modos[rm] || rm || "sin modo")})</span>`
      : r.t ? `<span style="color:var(--error)">✗ Sin respuesta: ${esc(r.error)}</span>` : "Conectando…") + cruce;
  }
  // simulación
  $("#tarjeta-sim").classList.toggle("oculto", e.modo !== "rx_sim");
  if (e.sim) {
    const cl = JSON.stringify(e.sim);
    if (cl !== S.claveSim) {
      S.claveSim = cl;
      $$("[data-sim]").forEach((i) => poner(i, e.sim[i.dataset.sim]));
      poner("#sim-obst", Object.entries(e.sim.obstaculos || {}).map(([k, v]) => `${k}=${v}`).join(" "));
      $("#sim-interf").checked = !!e.sim.interferencia;
    }
  }
}
$("#modos").addEventListener("click", (ev) => {
  const b = ev.target.closest("[data-modo]");
  if (b) elegirGrupo(b.dataset.modo);
});
$("#equipo-acciones").addEventListener("click", (ev) => {
  const b = ev.target.closest("[data-modo]");
  if (b) {
    S.tabPendiente = "inicio";
    toast("Conectando con el USRP… un X300/X310 tarda unos 15 s; la página queda en pausa mientras tanto.");
    accion("modo", { modo: b.dataset.modo });
  }
  if (ev.target.closest("[data-salir]") && confirm(`¿Salir de «${S.e.modos[S.e.modo]}»? El equipo se cierra; los datos no se pierden.`)) accion("salir_modo");
});
$("#dispositivos").addEventListener("click", (ev) => { if (ev.target.id === "buscar") accion("buscar"); });
$("#cfg-guardar").onclick = () => {
  const d = { frecuencia_hz: parseFloat($("#cfg-frec").value) * 1e6, "rx.direccion": $("#cfg-rx-dir").value, "rx.antena": $("#cfg-rx-ant").value,
              "rx.ganancia_db": $("#cfg-rx-g").value, "tx.direccion": $("#cfg-tx-dir").value, "tx.antena": $("#cfg-tx-ant").value,
              "tx.ganancia_db": $("#cfg-tx-g").value };
  accion("config", d, "config.yaml guardado");
};
$("#remoto-guardar").onclick = () => accion("remoto/url", { url: $("#remoto-url").value }, "TX remoto configurado");
$("#sim-guardar").onclick = () => {
  const d = {};
  $$("[data-sim]").forEach((i) => (d[i.dataset.sim] = i.value));
  d.obstaculos = {};
  $("#sim-obst").value.split(/[\s,;]+/).filter(Boolean).forEach((p) => { const [k, v] = p.split("="); if (k && v !== undefined && !isNaN(parseFloat(v))) d.obstaculos[k] = parseFloat(v); });
  d.interferencia = $("#sim-interf").checked;
  accion("sim", d, "Simulación actualizada");
};

// ------------------------------------------------------------------ CONTROL TX (local o remoto) dentro de Calibrar
function txInfo(e) {
  if (e.tx) return { modo: "local", t: e.tx };
  if (esRxCon(e.modo) && e.tx_remoto) return { modo: "remoto", t: e.remoto.ok ? e.remoto.estado?.tx : null };
  return { modo: "ninguno", t: null };
}
function pintarControlesRx(e) {
  // TX en calibrar
  const ti = txInfo(e), caja = $("#cal-tx");
  const clave = `${ti.modo}|${!!ti.t}`;
  if (caja.dataset.clave !== clave) {
    caja.dataset.clave = clave;
    caja.innerHTML = ti.modo === "ninguno"
      ? `<div class="nota chico">El TX está en la otra PC. Opcional: contrólelo desde aquí en <b>Configuración → TX remoto</b>.</div>`
      : !ti.t ? `<div class="nota aviso chico">TX remoto sin respuesta. Revise la IP en Configuración y que ese panel use <code>--red</code>.</div>`
      : `<div class="fila"><span class="etq" style="flex:1">Transmisor ${ti.modo === "remoto" ? (e.modo === "rx_sim" ? "(remoto, simulado)" : "(remoto)") : e.modo === "rx_sim" ? "(virtual, en esta PC)" : "(mismo USRP)"}</span>
           <button class="b chico" id="cal-tx-btn"></button></div>
         <div class="deslizador"><span class="etq">Ganancia TX</span><span class="valor" id="cal-tx-g-val"></span>
           <input type="range" min="0" max="31.5" step="0.5" id="cal-tx-g" style="grid-column:1/-1"></div>`;
    const b = $("#cal-tx-btn");
    if (b) b.onclick = () => {
      const on = !txInfo(S.e).t?.activo;
      if (ti.modo === "remoto") accion("remoto/accion", { accion: on ? "encender" : "apagar" });
      else accion(on ? "tx/encender" : "tx/apagar");
    };
    const g = $("#cal-tx-g");
    if (g) {
      g.oninput = () => ($("#cal-tx-g-val").textContent = `${f(g.value, 1)} dB`);
      g.onchange = () => ti.modo === "remoto" ? accion("remoto/accion", { accion: "ganancia", datos: { valor: g.value } }) : accion("ganancia", { lado: "tx", valor: g.value });
    }
  }
  if (ti.t) {
    const b = $("#cal-tx-btn");
    b.textContent = ti.t.activo ? "■ Apagar TX" : "▶ Encender TX";
    b.className = "b chico " + (ti.t.activo ? "" : "ok");
    const g = $("#cal-tx-g");
    if (!enFoco(g)) { g.value = ti.t.ganancia_real_db; $("#cal-tx-g-val").textContent = `${f(ti.t.ganancia_real_db, 1)} dB`; }
    g.disabled = !!e.bloqueo;
  }
  // RX
  const g = $("#rx-g");
  if (e.rx && !enFoco(g)) { g.value = e.rx.ganancia_real_db; $("#rx-g-val").textContent = `${f(e.rx.ganancia_real_db, 1)} dB`; }
  g.disabled = !!e.bloqueo;
  const mon = e.trabajo.activo && e.trabajo.tipo === "monitor";
  $("#monitor-btn").textContent = mon ? "■ Detener monitor" : "▶ Monitor en vivo";
  $("#monitor-btn").className = "b " + (mon ? "" : "prim");
  $("#cal-guardar").disabled = !!e.bloqueo;
  $("#cal-bloquear").textContent = e.bloqueo ? "🔓 Desbloquear" : "🔒 Bloquear";
  // espectro
  const esc_ = e.trabajo.activo && e.trabajo.tipo === "escaneo";
  $("#esp-btn").textContent = esc_ ? "■ Detener" : "Escanear";
  // medir
  $("#sa-auto").classList.toggle("oculto", e.modo !== "rx_sim");
  const ocupado = e.trabajo.activo && e.trabajo.tipo !== "monitor";
  $("#sa-medir").disabled = ocupado;
  $("#sa-auto").textContent = e.trabajo.activo && e.trabajo.tipo === "medir" ? "■ Detener" : "⏩ Medir todos";
  if (!$("#s-ncap").value) $("#s-ncap").placeholder = $("#s-exp").value === "pequena_escala" ? "1" : String(e.cfg.capturas_por_punto);
}
$("#rx-g").oninput = () => ($("#rx-g-val").textContent = `${f($("#rx-g").value, 1)} dB`);
$("#rx-g").onchange = () => accion("ganancia", { lado: "rx", valor: $("#rx-g").value });
$("#monitor-btn").onclick = () => {
  const mon = S.e.trabajo.activo && S.e.trabajo.tipo === "monitor";
  accion("monitor", { encender: !mon });
};
$("#cal-guardar").onclick = () => accion("config", { usar_ganancias_actuales: true }, "Ganancias guardadas en config.yaml");
$("#cal-bloquear").onclick = () => {
  if (S.e.bloqueo && !confirm("¿Desbloquear? Si cambia las ganancias en medio de una serie, las potencias dejan de ser comparables.")) return;
  accion("bloqueo", { bloquear: !S.e.bloqueo });
};

// ------------------------------------------------------------------ última captura
async function cargarUltima() {
  try {
    const r = await api("/api/ultima");
    S.ultima = r.captura;
    const c = r.captura;
    if (!c) { kpisCaptura("cal-kpis", null); kpisCaptura("med-kpis", null);
      ["cal-tiempo", "cal-tramas", "cal-canal", "cal-pdp"].forEach((i) => vacio(i, "Inicie el monitor o mida un punto"));
      ["med-canal", "med-pdp"].forEach((i) => vacio(i, "Sin capturas")); return; }
    const ctx = c.contexto.tipo === "monitor" ? `monitor #${c.contexto.n}` : `${c.contexto.punto} · captura ${c.contexto.captura}/${c.contexto.de}`;
    $("#cal-hora").textContent = `${c.hora} · ${ctx}`;
    $("#med-hora").textContent = `${c.hora} · ${ctx}`;
    kpisCaptura("cal-kpis", c.resumen); avisosLista("cal-avisos", c.avisos);
    kpisCaptura("med-kpis", c.resumen); avisosLista("med-avisos", c.avisos);
    graficasCaptura("cal", c);
    graficasCaptura("med", c, ["canal", "pdp"]);
    if (S.tab === "senal" && !S.senalFuente) pintarSenal();
  } catch (_) { /* reintenta en el siguiente ciclo */ }
}

// ------------------------------------------------------------------ MEDIR
const AYUDA = {
  prueba: "Un punto de referencia a ~1 m con línea de vista: verifica la detección de tramas, la potencia y el canal.",
  distancia: "Varias distancias sobre una misma línea (p. ej. un pasillo). Espaciadas en escala logarítmica mejoran el ajuste del modelo.",
  obstruccion: "Misma distancia. Primero LOS (sin obstáculo), luego cada obstáculo a mitad de camino entre TX y RX.",
  pequena_escala: "TX fijo; el RX avanza 1 cm por paso sobre 60 cm (~5 λ) con una regla pegada a la mesa. Use el celular para medir.",
  multitrayecto: "Un escenario LOS despejado y otro con mucha reflexión (armarios metálicos, esquina NLOS, pasillo).",
};
function actualizarFormSerie() {
  const x = $("#s-exp").value;
  $$("[data-para]").forEach((el) => el.classList.toggle("oculto", !el.dataset.para.split(" ").includes(x)));
  $("#s-ayuda").textContent = AYUDA[x];
  if (x === "pequena_escala" && $("#s-d1").value === "3") $("#s-d1").value = "2";
  if (x !== "pequena_escala" && x !== "prueba" && $("#s-d1").value === "2") $("#s-d1").value = "3";
  if (x === "prueba" && ["2", "3"].includes($("#s-d1").value)) $("#s-d1").value = "1";
  $("#s-ncap").value = "";
  if (S.e) $("#s-ncap").placeholder = x === "pequena_escala" ? "1" : String(S.e.cfg.capturas_por_punto);
}
$("#s-exp").onchange = actualizarFormSerie;
$("#s-crear").onclick = () => {
  const x = $("#s-exp").value;
  const d = { experimento: x, capturas: $("#s-ncap").value, nota: $("#s-nota").value,
              distancias: x === "distancia" ? $("#s-dist").value : $("#s-d1").value,
              escenarios: x === "obstruccion" ? $("#s-esc-obs").value : x === "multitrayecto" ? $("#s-esc-mul").value : "",
              inicio: $("#s-ini").value, paso: $("#s-paso").value, puntos: $("#s-pts").value, etiqueta: $("#s-etq").value };
  accion("serie/crear", d, "Serie creada");
};
$("#sa-nueva").onclick = () => {
  const s = S.serie;
  const pend = s ? s.puntos.filter((p) => p.estado === "pendiente").length : 0;
  if (pend && !confirm(`Quedan ${pend} puntos pendientes. ¿Cerrar esta serie? (las capturas ya guardadas se conservan)`)) return;
  accion("serie/borrar");
};
$("#sa-medir").onclick = () => accion("serie/medir", { id: "siguiente" });
$("#sa-saltar").onclick = () => { const p = siguientePunto(); if (p) accion("serie/saltar", { id: p.id }); };
$("#sa-auto").onclick = () => {
  if (S.e.trabajo.activo && S.e.trabajo.tipo === "medir") return accion("cancelar");
  accion("serie/medir", { id: "siguiente", todos: true });
};
$("#sa-tabla").addEventListener("click", (ev) => {
  const b = ev.target.closest("button[data-acc]");
  if (!b) return;
  const id = Number(b.dataset.id);
  if (b.dataset.acc === "medir") {
    const p = S.serie.puntos.find((q) => q.id === id);
    if (p.capturas.length && !confirm(`¿Repetir ${p.punto.etiqueta}? Las capturas anteriores de este punto van a la papelera.`)) return;
    accion("serie/medir", { id });
  } else accion("serie/saltar", { id });
});
document.addEventListener("keydown", (ev) => {
  if (S.tab !== "medir" || ev.code !== "Space" || /INPUT|TEXTAREA|SELECT|BUTTON/.test(document.activeElement?.tagName)) return;
  ev.preventDefault();
  if (siguientePunto() && !$("#sa-medir").disabled) $("#sa-medir").click();
});
function siguientePunto() { return S.serie?.puntos.find((p) => p.estado === "pendiente"); }
function mediaDb(v) { const a = v.filter((x) => x !== null && x !== undefined); return a.length ? 10 * Math.log10(a.reduce((s, x) => s + 10 ** (x / 10), 0) / a.length) : null; }
function instruccion(exp, p) {
  if (exp === "distancia") return `Coloque el RX a <b>${p.distancia_m} m</b> del TX (misma línea, antenas verticales a la misma altura).`;
  if (exp === "obstruccion") return /^los$/i.test(p.escenario) ? `Trayecto <b>despejado</b> (LOS)${p.distancia_m ? ` a ${p.distancia_m} m` : ""}.` : `Ponga <b>${esc(p.escenario)}</b> entre TX y RX, a mitad de camino.`;
  if (exp === "pequena_escala") return `Mueva la antena RX a <b>x = ${p.posicion_cm} cm</b> sobre la regla.`;
  if (exp === "multitrayecto") return /^los$/i.test(p.escenario) ? "Escenario con <b>línea de vista</b> y pocas reflexiones." : `Escenario <b>${esc(p.escenario)}</b>: cerca de superficies metálicas / NLOS.`;
  return `TX y RX con línea de vista${p.distancia_m ? ` a ${p.distancia_m} m` : ""}.`;
}
function descPunto(p) {
  const r = [];
  if (p.distancia_m !== undefined) r.push(`${p.distancia_m} m`);
  if (p.escenario) r.push(p.escenario);
  if (p.posicion_cm !== undefined) r.push(`${p.posicion_cm} cm`);
  return r.join(" · ");
}
async function cargarSerie() {
  try {
    const r = await api("/api/serie");
    S.serie = r.serie;
    pintarSerie();
  } catch (_) { /* reintenta */ }
}
function pintarSerie() {
  const s = S.serie;
  $("#serie-nueva").classList.toggle("oculto", !!s);
  $("#serie-actual").classList.toggle("oculto", !s);
  $("#serie-graf").classList.toggle("oculto", !s);
  if (!s) { actualizarFormSerie(); return; }
  const tot = s.puntos.length, med = s.puntos.filter((p) => p.estado === "medido").length, salt = s.puntos.filter((p) => p.estado === "saltado").length;
  $("#sa-titulo").textContent = EXP_NOMBRE[s.experimento];
  $("#sa-prog").style.width = `${(100 * (med + salt)) / tot}%`;
  $("#sa-resumen").textContent = `${med} de ${tot} puntos medidos${salt ? ` · ${salt} saltados` : ""} · ${s.capturas} captura(s) por punto${s.nota ? ` · ${s.nota}` : ""}`;
  const sig = siguientePunto();
  $("#sa-siguiente").classList.toggle("oculto", !sig);
  $("#sa-fin").classList.toggle("oculto", !!sig);
  if (sig) { $("#sa-sig-etq").textContent = `${sig.id + 1}/${tot} · ${sig.punto.etiqueta}`; $("#sa-sig-instr").innerHTML = instruccion(s.experimento, sig.punto); }
  else $("#sa-fin").innerHTML = `<b>Serie completa ✓</b> Revise la gráfica, repita los puntos dudosos y luego genere el reporte (pestaña <b>Reporte</b>) o cree otra serie.`;
  $("#sa-tabla").innerHTML = s.puntos.map((p) => {
    const P = mediaDb(p.capturas.filter((c) => c.validas).map((c) => c.p));
    const snr = p.capturas.filter((c) => c.validas).map((c) => c.snr);
    const avisos = [...new Set(p.capturas.flatMap((c) => c.avisos || []))];
    return `<tr class="${sig && sig.id === p.id ? "actual" : ""}" title="${esc(avisos.join(" | "))}">
      <td class="num suave">${p.id + 1}</td><td><b>${esc(p.punto.etiqueta)}</b> <span class="suave chico">${esc(descPunto(p.punto))}</span></td>
      <td><span class="estado ${p.estado}">${p.estado}${avisos.length ? " ⚠" : ""}</span></td>
      <td class="num">${f(P, 2)}</td><td class="num">${snr.length ? f(snr.reduce((a, b) => a + b, 0) / snr.length, 1) : "–"}</td>
      <td class="num">${p.capturas.length}</td>
      <td style="white-space:nowrap"><button class="b chico" data-acc="medir" data-id="${p.id}">${p.capturas.length ? "Repetir" : "Medir"}</button>
        ${p.estado === "pendiente" || p.estado === "saltado" ? `<button class="b chico" data-acc="saltar" data-id="${p.id}">${p.estado === "saltado" ? "Restaurar" : "Saltar"}</button>` : ""}</td></tr>`;
  }).join("");
  graficaSerie(s);
}
function graficaSerie(s) {
  const A = css("--acento"), O = css("--ok"), suave = css("--suave");
  const pts = s.puntos.filter((p) => p.capturas.some((c) => c.validas));
  const info = $("#sg-info");
  if (!pts.length) { vacio("sg-graf", "Las mediciones aparecerán aquí"); info.textContent = ""; return; }
  const Pm = pts.map((p) => mediaDb(p.capturas.filter((c) => c.validas).map((c) => c.p)));
  if (s.experimento === "distancia") {
    $("#sg-titulo").textContent = "Potencia vs distancia";
    const d0 = S.e.cfg.d0_m;
    const xs = [], ys = [];
    pts.forEach((p) => p.capturas.filter((c) => c.validas).forEach((c) => { xs.push(p.punto.distancia_m); ys.push(c.p); }));
    const tr = [{ x: xs, y: ys, mode: "markers", marker: { color: A, size: 5, opacity: 0.45 }, hovertemplate: "%{x} m<br>%{y:.2f} dBFS<extra>captura</extra>" },
                { x: pts.map((p) => p.punto.distancia_m), y: Pm, mode: "markers", marker: { color: A, size: 10, line: { color: css("--panel"), width: 1.5 } }, hovertemplate: "%{x} m<br>media %{y:.2f} dBFS<extra></extra>" }];
    const distintas = new Set(xs).size;
    if (distintas >= 2) {
      const X = xs.map((d) => 10 * Math.log10(d / d0)), n_ = X.length, mx = X.reduce((a, b) => a + b) / n_, my = ys.reduce((a, b) => a + b) / n_;
      const b = X.reduce((s_, x, i) => s_ + (x - mx) * (ys[i] - my), 0) / X.reduce((s_, x) => s_ + (x - mx) ** 2, 0), a = my - b * mx;
      const dmin = Math.min(...xs) * 0.85, dmax = Math.max(...xs) * 1.15, dg = Array.from({ length: 40 }, (_, i) => dmin * (dmax / dmin) ** (i / 39));
      tr.push({ x: dg, y: dg.map((d) => a + b * 10 * Math.log10(d / d0)), mode: "lines", line: { color: O, width: 2 }, hoverinfo: "skip" });
      tr.push({ x: dg, y: dg.map((d) => a - 20 * Math.log10(d / d0)), mode: "lines", line: { color: suave, width: 1, dash: "dot" }, hoverinfo: "skip" });
      const res = ys.map((y, i) => y - (a + b * X[i])), sig = Math.sqrt(res.reduce((s_, r) => s_ + r * r, 0) / Math.max(1, n_ - 2));
      info.innerHTML = `Ajuste preliminar: <b>n ≈ ${f(-b, 2)}</b> · P(d₀=${d0} m) ≈ ${f(a, 1)} dBFS · σ ≈ ${f(sig, 2)} dB
        <span class="suave">(línea punteada: espacio libre, n = 2). El reporte da el IC 95 %.</span>`;
    } else info.textContent = "Mida al menos 2 distancias para ver el ajuste.";
    plot("sg-graf", tr, { xaxis: { title: "distancia (m)", type: "log" }, yaxis: { title: "P recibida (dBFS)" } });
  } else if (s.experimento === "pequena_escala") {
    $("#sg-titulo").textContent = "Potencia vs posición";
    const lin = Pm.map((p) => 10 ** (p / 10)), media = lin.reduce((a, b) => a + b) / lin.length, pn = Pm.map((p) => p - 10 * Math.log10(media));
    const lam = S.e.cfg.lambda_cm;
    plot("sg-graf", [{ x: pts.map((p) => p.punto.posicion_cm), y: pn, mode: "lines+markers", line: { color: A, width: 1.5 }, marker: { size: 5 }, hovertemplate: "%{x} cm<br>%{y:.1f} dB<extra></extra>" }],
      { xaxis: { title: `posición (cm) · λ = ${f(lam, 1)} cm` }, yaxis: { title: "P / media (dB)" },
        shapes: [{ type: "line", xref: "paper", x0: 0, x1: 1, y0: 0, y1: 0, line: { color: suave, dash: "dot", width: 1 } }] });
    const span = Math.max(...pts.map((p) => p.punto.posicion_cm)) - Math.min(...pts.map((p) => p.punto.posicion_cm));
    const m = pn.reduce((a, b) => a + b) / pn.length, sd = Math.sqrt(pn.reduce((a, b) => a + (b - m) ** 2, 0) / pn.length);
    info.innerHTML = `Rango <b>${f(Math.max(...pn) - Math.min(...pn), 1)} dB</b> · σ ${f(sd, 1)} dB · recorrido ${f(span, 0)} cm = ${f(span / lam, 1)} λ.
      <span class="suave">Los desvanecimientos profundos se repiten cada ~λ/2 (${f(lam / 2, 1)} cm).</span>`;
  } else {
    $("#sg-titulo").textContent = s.experimento === "prueba" ? "Potencia por captura" : "Potencia por escenario";
    const ref = pts.find((p) => /^los$/i.test(p.punto.escenario || "")), Pref = ref ? Pm[pts.indexOf(ref)] : null;
    if (s.experimento === "prueba") {
      const cs = pts.flatMap((p) => p.capturas.filter((c) => c.validas));
      plot("sg-graf", [{ x: cs.map((_, i) => i + 1), y: cs.map((c) => c.p), mode: "lines+markers", line: { color: A } }], { xaxis: { title: "captura", dtick: 1 }, yaxis: { title: "P (dBFS)" } });
      info.textContent = `Variación entre capturas: ${f(Math.max(...cs.map((c) => c.p)) - Math.min(...cs.map((c) => c.p)), 2)} dB`;
    } else {
      const piso = Math.floor(Math.min(...Pm) / 5) * 5 - 5;       // las barras nacen abajo (dBFS es negativo)
      plot("sg-graf", [{ x: pts.map((p) => p.punto.etiqueta), y: Pm.map((p) => p - piso), base: piso, type: "bar", customdata: Pm,
        marker: { color: pts.map((p) => (p === ref ? O : A)) }, text: Pm.map((p) => (Pref !== null ? `${p - Pref >= 0 ? "+" : "−"}${f(Math.abs(p - Pref), 1)} dB` : "")),
        textposition: "outside", cliponaxis: false, hovertemplate: "%{x}<br>%{customdata:.2f} dBFS<extra></extra>" }],
      { xaxis: { title: "" }, yaxis: { title: "P media (dBFS)", range: [piso, Math.max(...Pm) + 4] } });
      info.innerHTML = Pref !== null ? "Etiquetas: cambio de potencia respecto a LOS (− = atenuación, + = la potencia subió)." : '<span class="suave">Mida "LOS" para ver la atenuación relativa.</span>';
    }
  }
}

// ------------------------------------------------------------------ ESPECTRO
$$("[data-rango]").forEach((b) => (b.onclick = () => {
  if (b.dataset.rango === "cfg") { const c = S.e.cfg.frecuencia_mhz; $("#esp-ini").value = (c - 20).toFixed(1); $("#esp-fin").value = (c + 20).toFixed(1); }
  else { const [a, z] = b.dataset.rango.split(" "); $("#esp-ini").value = a; $("#esp-fin").value = z; }
}));
$("#esp-btn").onclick = () => {
  if (S.e.trabajo.activo && S.e.trabajo.tipo === "escaneo") return accion("cancelar");
  const tx = txInfo(S.e).t;
  if (tx?.activo && !confirm("El TX está transmitiendo: verá su propia señal. ¿Escanear igual?")) return;
  accion("escaneo", { inicio: parseFloat($("#esp-ini").value), fin: parseFloat($("#esp-fin").value) });
};
async function cargarEscaneo() {
  try {
    const r = await api("/api/escaneo");
    S.escaneo = r.escaneo;
    pintarEscaneo();
  } catch (_) { /* reintenta */ }
}
function pintarEscaneo() {
  const s = S.escaneo;
  if (!s) { vacio("esp-graf", "Pulse «Escanear» para medir la banda (TX apagado)."); $("#esp-res").innerHTML = ""; return; }
  const y = s.p_db.map((p) => p - s.piso), A = css("--acento"), O = css("--ok");
  const shapes = [{ type: "rect", xref: "x", yref: "paper", x0: s.frecuencia_cfg_mhz - s.bw_mhz / 2, x1: s.frecuencia_cfg_mhz + s.bw_mhz / 2, y0: 0, y1: 1, fillcolor: A, opacity: 0.12, line: { width: 0 } }];
  const notas = [{ x: s.frecuencia_cfg_mhz, y: 0.99, yref: "paper", text: "config", showarrow: false, font: { color: A, size: 11 }, yanchor: "top" }];
  if (s.mejor_mhz) {
    shapes.push({ type: "rect", xref: "x", yref: "paper", x0: s.mejor_mhz - s.bw_mhz / 2, x1: s.mejor_mhz + s.bw_mhz / 2, y0: 0, y1: 1, fillcolor: O, opacity: 0.15, line: { color: O, width: 1, dash: "dot" } });
    notas.push({ x: s.mejor_mhz, y: 0.93, yref: "paper", text: "más limpia", showarrow: false, font: { color: O, size: 11 } });
  }
  [[1, 2412], [6, 2437], [11, 2462]].forEach(([c, fc]) => {
    if (s.f_mhz.length && fc > s.f_mhz[0] && fc < s.f_mhz[s.f_mhz.length - 1]) notas.push({ x: fc, y: 0.02, yref: "paper", text: `WiFi ${c}`, showarrow: false, font: { color: css("--suave"), size: 10 } });
  });
  plot("esp-graf", [{ x: s.f_mhz, y: y, mode: "lines", line: { color: A, width: 1 }, hovertemplate: "%{x:.2f} MHz<br>+%{y:.1f} dB<extra></extra>" }],
    { xaxis: { title: "frecuencia (MHz)" }, yaxis: { title: "dB sobre el piso" }, shapes, annotations: notas });
  if (s.final) {
    const enCfg = y.filter((_, i) => Math.abs(s.f_mhz[i] - s.frecuencia_cfg_mhz) < s.bw_mhz / 2).sort((a, b) => a - b);
    const p99 = enCfg.length ? enCfg[Math.floor(0.99 * (enCfg.length - 1))] : null;
    $("#esp-res").innerHTML = `<span>Ventana más limpia de ${f(s.bw_mhz, 0)} MHz: <b class="num">${f(s.mejor_mhz, 1)} MHz</b> (pico +${f(s.mejor_p99, 1)} dB) ·
      frecuencia actual ${f(s.frecuencia_cfg_mhz, 1)} MHz: pico +${f(p99, 1)} dB</span>
      <button class="b" id="esp-usar" ${S.e.bloqueo ? "disabled" : ""}>Usar ${f(s.mejor_mhz, 1)} MHz en config.yaml</button>`;
    $("#esp-usar").onclick = () => {
      if (!confirm(`¿Cambiar la frecuencia a ${f(s.mejor_mhz, 1)} MHz? Recuerde cambiarla también en la PC del TX.`)) return;
      accion("config", { frecuencia_hz: Math.round(s.mejor_mhz * 10) / 10 * 1e6 }, "Frecuencia actualizada");
    };
  } else $("#esp-res").innerHTML = '<span class="suave chico">Escaneando…</span>';
}

// ------------------------------------------------------------------ DATOS
async function cargarDatos() {
  if (!S.e?.modo || esTx(S.e.modo)) return;
  try {
    S.datos = await api("/api/datos");
    pintarDatos();
  } catch (err) { toast(err.message, true); }
}
function pintarDatos() {
  const d = S.datos;
  $("#d-carpeta").innerHTML = `Carpeta: <code>${esc(d.carpeta)}</code> · ${d.filas.length} capturas${d.papelera ? ` · ${d.papelera} en la papelera` : ""}`;
  $("#d-resumen").innerHTML = Object.keys(EXP_NOMBRE).map((k) => {
    const r = d.resumen[k];
    if (!r) return kpi(EXP_NOMBRE[k], "0", "capturas", "", "sin datos");
    const varias = r.ganancias.length > 1;
    return kpi(EXP_NOMBRE[k], r.capturas, "capturas", varias ? "aviso" : "ok", varias ? `⚠ ${r.ganancias.length} combinaciones de ganancia` : `${r.puntos} puntos · RX/TX ${r.ganancias[0].map((g) => f(g, 1)).join("/")} dB`);
  }).join("");
  const sel = $("#d-filtro"), act = sel.value;
  sel.innerHTML = `<option value="">Todos</option>` + Object.keys(d.resumen).map((k) => `<option value="${k}">${EXP_NOMBRE[k] || k}</option>`).join("");
  sel.value = act && d.resumen[act] ? act : "";
  pintarTablaDatos();
}
function pintarTablaDatos() {
  const d = S.datos, fil = $("#d-filtro").value;
  const filas = d.filas.filter((r) => !fil || r.experimento === fil);
  $("#d-tabla").innerHTML = filas.length ? filas.map((r) => `<tr><td><input type="checkbox" data-ruta="${esc(r.ruta)}"></td>
    <td>${esc(r.experimento)}</td><td><b>${esc(r.etiqueta)}</b></td><td class="num">${r.captura ?? ""}</td>
    <td class="num">${f(r.rx_g, 1)} / ${f(r.tx_g, 1)}</td><td class="chico suave">${esc((r.fecha || "").replace("T", " "))}</td>
    <td><button class="b chico" data-ver="${esc(r.ruta)}">Ver</button></td></tr>`).join("")
    : `<tr><td colspan="7" class="suave">No hay capturas.</td></tr>`;
  $("#d-todos").checked = false;
  $("#d-borrar").disabled = true;
}
$("#d-filtro").onchange = pintarTablaDatos;
$("#d-recargar").onclick = cargarDatos;
$("#d-todos").onchange = () => { $$("#d-tabla input[type=checkbox]").forEach((c) => (c.checked = $("#d-todos").checked)); $("#d-borrar").disabled = !$("#d-todos").checked; };
$("#d-tabla").addEventListener("change", () => ($("#d-borrar").disabled = !$$("#d-tabla input:checked").length));
$("#d-borrar").onclick = async () => {
  const rutas = $$("#d-tabla input:checked").map((c) => c.dataset.ruta);
  if (!confirm(`¿Mover ${rutas.length} captura(s) a la papelera? (no se borran: van a la carpeta *_papelera)`)) return;
  await accion("datos/borrar", { rutas }, `${rutas.length} captura(s) movidas a la papelera`);
  cargarDatos();
};
$("#d-tabla").addEventListener("click", async (ev) => {
  const b = ev.target.closest("[data-ver]");
  if (!b) return;
  $$("#d-tabla tr").forEach((t) => t.classList.remove("actual"));
  b.closest("tr").classList.add("actual");
  $("#dv-nombre").textContent = b.dataset.ver;
  $("#dv-meta").textContent = "Procesando…";
  try {
    const c = await api("/api/datos/ver?ruta=" + encodeURIComponent(b.dataset.ver));
    const m = c.meta;
    $("#dv-meta").innerHTML = `${esc(m.experimento)} · <b>${esc(m.etiqueta)}</b> · captura ${m.captura} · RX ${f(m.rx_ganancia_db, 1)} dB / TX ${f(m.tx_ganancia_db, 1)} dB
      · ${f(m.frecuencia_hz / 1e6, 1)} MHz${m.nota ? ` · ${esc(m.nota)}` : ""}${m.simulado ? ' · <span class="chip sim">simulado</span>' : ""}`;
    kpisCaptura("dv-kpis", c.resumen); avisosLista("dv-avisos", c.avisos);
    graficasCaptura("dv", c, ["tramas", "canal", "pdp"]);
    S.datoVisto = { c, nombre: b.dataset.ver };
    $("#dv-iq").disabled = !c.iq;
  } catch (err) { $("#dv-meta").textContent = err.message; }
});


// ------------------------------------------------------------------ SEÑAL I/Q (sólo gráficas de lo ya capturado)
function pintarSenal() {
  const fuente = S.senalFuente;                       // captura guardada abierta desde Datos (o la última)
  const c = fuente ? fuente.c : S.ultima;
  $("#sq-acciones").innerHTML = fuente ? '<button class="b chico" id="sq-volver">↩ Volver a la última captura</button>' : "";
  const v = c && c.iq;
  if (!v) {
    $("#sq-fuente").textContent = "";
    ["sq-tiempo", "sq-nube", "sq-sub"].forEach((i) => vacio(i, c ? "Sin tramas válidas en esta captura" : "Inicie el monitor o mida un punto"));
    return;
  }
  const t = v.trama;
  $("#sq-fuente").textContent = fuente ? `captura guardada · ${fuente.nombre}`
    : `${c.hora} · ${c.contexto.tipo === "monitor" ? `monitor #${c.contexto.n}` : `${c.contexto.punto} · captura ${c.contexto.captura}/${c.contexto.de}`}`;
  $("#sq-info").innerHTML = `Trama <b>${t.numero}</b> de ${t.de} válidas (la de mejor SNR: <b>${f(t.snr_db, 1)} dB</b>), a los ${f(t.t_ms, 2)} ms de la captura.`;
  $("#sq-nsub").textContent = v.sub.n;
  const A = css("--acento"), Q = css("--aviso"), suave = css("--suave"), O = css("--ok");
  // 1) I(t) y Q(t)
  const x = v.tiempo.i.map((_, k) => v.tiempo.t0_us + k * v.tiempo.dt_us);
  const fin = t.largo_us, lineas = [];
  for (let r = 1; r < t.rep; r++) lineas.push({ type: "line", x0: r * t.n_us, x1: r * t.n_us, yref: "paper", y0: 0, y1: 1, line: { color: suave, width: 1, dash: "dot" } });
  plot("sq-tiempo", [
    { x, y: v.tiempo.i, type: "scattergl", mode: "lines", name: "I (en fase)", line: { color: A, width: 1 } },
    { x, y: v.tiempo.q, type: "scattergl", mode: "lines", name: "Q (cuadratura)", line: { color: Q, width: 1 } }],
    { showlegend: true, legend: { orientation: "h", y: 1.12 }, xaxis: { title: "tiempo desde el inicio de la trama (µs)" }, yaxis: { title: "amplitud (escala del ADC)" },
      shapes: [{ type: "rect", x0: 0, x1: fin, yref: "paper", y0: 0, y1: 1, fillcolor: A, opacity: 0.07, line: { width: 0 } }, ...lineas] });
  // 2) nube I vs Q
  const m = Math.max(...v.nube.tr_i.map(Math.abs), ...v.nube.tr_q.map(Math.abs), 1e-6) * 1.15;
  plot("sq-nube", [
    { x: v.nube.si_i, y: v.nube.si_q, mode: "markers", name: "silencio (ruido)", marker: { color: suave, size: 3, opacity: 0.6 } },
    { x: v.nube.tr_i, y: v.nube.tr_q, mode: "markers", name: "trama", marker: { color: A, size: 3, opacity: 0.55 } }],
    { showlegend: true, legend: { orientation: "h", y: 1.1 }, xaxis: { title: "I", range: [-m, m], zeroline: true },
      yaxis: { title: "Q", range: [-m, m], scaleanchor: "x", zeroline: true } });
  // 3) por subportadora: anillo de Y(k) sobre la referencia X(k)
  plot("sq-sub", [
    { x: v.sub.x_re, y: v.sub.x_im, mode: "markers", name: "transmitido X(k)", marker: { color: suave, size: 8, symbol: "circle-open" } },
    { x: v.sub.y_re, y: v.sub.y_im, mode: "markers", name: "recibido Y(k)", marker: { color: O, size: 5 } }],
    { showlegend: true, legend: { orientation: "h", y: 1.1 }, xaxis: { title: "parte real", range: [-1.6, 1.6], zeroline: true },
      yaxis: { title: "parte imaginaria", range: [-1.6, 1.6], scaleanchor: "x", zeroline: true } });
}
$("#sq-acciones").addEventListener("click", (ev) => { if (ev.target.id === "sq-volver") { S.senalFuente = null; pintarSenal(); } });
$("#dv-iq").onclick = () => { if (S.datoVisto) { S.senalFuente = S.datoVisto; irA("senal"); } };

// ------------------------------------------------------------------ REPORTE
function pintarReporte(e) {
  const a = $("#r-abrir");
  a.style.pointerEvents = e.reporte_existe ? "" : "none";
  a.style.opacity = e.reporte_existe ? "" : ".45";
  const ocup = e.trabajo.activo && e.trabajo.tipo !== "monitor";
  $("#r-generar").disabled = ocup;
  $$("[data-exportar]").forEach((b) => (b.disabled = ocup));
  const r = e.reporte;
  $("#r-res").innerHTML = r ? `<div class="nota ${r.simulado ? "sim" : ""}"><b>Último reporte</b> (${esc(r.hora)}, ${r.n} capturas, ${f(r.segundos, 1)} s)
      <ul style="margin:4px 0 0;padding-left:18px" class="mono">${r.lineas.map((l) => `<li>${esc(l)}</li>`).join("") || "<li>Sin resultados todavía</li>"}</ul></div>` : "";
  const x = e.export;
  $("#x-res").innerHTML = x ? `<div class="fila"><a class="b prim" href="/descargas/${encodeURIComponent(x.nombre)}">⬇ Descargar ${esc(x.nombre)}</a>
      <span class="chico suave">${f(x.mb, 1)} MB · ${x.archivos} archivos</span></div>` : "";
}
$("#r-generar").onclick = () => accion("reporte", { latex: $("#r-latex").checked });
$$("[data-exportar]").forEach((b) => (b.onclick = () => {
  if (b.dataset.exportar === "todo" && !confirm("Incluye todas las capturas I/Q: puede pesar cientos de MB. ¿Continuar?")) return;
  accion("exportar", { tipo: b.dataset.exportar });
}));

// ------------------------------------------------------------------ TRANSMISOR
function pintarTx(e) {
  if (!e.tx) return;
  const t = e.tx, b = $("#tx-boton");
  b.textContent = t.activo ? "TRANSMITIENDO" : "APAGADO";
  b.classList.toggle("on", t.activo);
  const g = $("#tx-g");
  if (!enFoco(g)) { g.value = t.ganancia_real_db; $("#tx-g-val").textContent = `${f(t.ganancia_real_db, 1)} dB`; }
  g.disabled = !!e.bloqueo;
  const seg = Math.round(t.segundos || 0);
  $("#tx-kpis").innerHTML = [
    kpi("Frecuencia", f(t.frecuencia_real_hz / 1e6, 3), "MHz"),
    kpi("Antena", esc(t.antena)),
    kpi("Tiempo", t.activo ? `${Math.floor(seg / 60)}:${String(seg % 60).padStart(2, "0")}` : "–", ""),
    kpi("Tasa efectiva", t.activo ? f(t.tasa_efectiva / 1e6, 2) : "–", "MS/s", t.activo && t.tasa_efectiva && t.tasa_efectiva < 0.95 * t.tasa_real ? "aviso" : "", `nominal ${f(t.tasa_real / 1e6, 2)}`),
  ].join("");
  if (t.error && S.errorTx !== t.error) { S.errorTx = t.error; toast(t.error, true); }
  $("#tx-remoto-info").innerHTML = !esTx(e.modo) ? "" : e.red.activa
    ? `El panel RX puede controlar este TX. En la otra PC: <b>Recepción → Configuración → TX remoto</b> y escriba: ${e.red.ips.map((ip) => `<code>${esc(ip)}:${e.red.puerto}</code>`).join(" o ")}`
    : `Para que el panel RX controle este TX, reinicie con <code>python panel.py --red</code>.`;
}
$("#tx-boton").onclick = () => accion(S.e.tx.activo ? "tx/apagar" : "tx/encender");
$("#tx-g").oninput = () => ($("#tx-g-val").textContent = `${f($("#tx-g").value, 1)} dB`);
$("#tx-g").onchange = () => accion("ganancia", { lado: "tx", valor: $("#tx-g").value });

async function cargarSenal() {
  if (!S.senal) { try { S.senal = await api("/api/senal"); } catch (_) { return; } }
  const s = S.senal;
  const desc = `Trama = ${s.R} repeticiones de un símbolo Zadoff-Chu de ${s.N} muestras (${s.subportadoras} subportadoras, ${f(s.bw_mhz, 2)} MHz)
    → ${f(s.trama_us, 1)} µs, seguida de silencio hasta completar ${f(s.periodo_ms, 2)} ms. La repetición permite detectar la trama
    (Schmidl-Cox) y estimar el CFO; el espectro plano permite estimar H(f) = Y(f)/X(f); el silencio sirve para medir el ruido.`;
  $$(".js-senal-desc").forEach((el) => (el.innerHTML = desc));
  $("#senal-desc").innerHTML = desc;
  for (const [idT, idF] of [["senal-t", "senal-f"], ["g-senal-t", "g-senal-f"]]) {
    if (!document.getElementById(idT)) continue;
    plot(idT, [{ x: s.t_us, y: s.re, mode: "lines", line: { color: css("--acento"), width: 1 }, name: "I" },
               { x: s.t_us, y: s.im, mode: "lines", line: { color: css("--aviso"), width: 1 }, name: "Q" }],
      { xaxis: { title: "tiempo (µs)" }, yaxis: { title: "amplitud" }, showlegend: true, legend: { orientation: "h", y: 1.12 },
        shapes: Array.from({ length: s.R - 1 }, (_, i) => ({ type: "line", x0: ((i + 1) * s.trama_us) / s.R, x1: ((i + 1) * s.trama_us) / s.R, yref: "paper", y0: 0, y1: 1, line: { color: css("--suave"), dash: "dot", width: 1 } })) });
    plot(idF, [{ x: s.f_mhz, y: s.psd_db, mode: "lines", line: { color: css("--ok"), width: 1.5 } }],
      { xaxis: { title: "frecuencia (MHz, banda base)" }, yaxis: { title: "dB", range: [-50, 3] } });
  }
}

// ------------------------------------------------------------------ GUÍA
const GUIA = [
  { id: "antes", t: "Antes de empezar", pasos: [
      "Red: tarjeta Ethernet de cada PC en <code>192.168.10.1 / 255.255.255.0</code>; el USRP en <code>192.168.10.2</code>. En <b>Inicio</b> pulse «Buscar USRP».",
      "Antenas: en el TX, puerto <b>RF1 = TX/RX</b> (el único que transmite); en el RX, <b>RF2 = RX2</b>. Verticales, a la misma altura (~1 m).",
      "PC del compañero: este panel en <b>Transmisión</b> (<code>python panel.py --red</code>) o <code>python tx.py</code>.",
      "Con el TX apagado: pestaña <b>Espectro</b> → confirme que la frecuencia de <code>config.yaml</code> está libre.",
      "Pestaña <b>Calibrar</b>: ajuste las ganancias (pico ADC &lt; 0.5 de cerca, SNR &gt; 15 dB de lejos) → «Guardar ganancias» → «Bloquear».",
      "¿Sin el segundo USRP? En <b>Recepción</b> use «Probar con un solo USRP», o practique todo con <b>Transmisión simulada</b> + <b>Recepción simulada</b>." ] },
  { id: "prueba", t: "2.1 Señal de prueba", pide: ["Diseñar una señal conocida", "Transmitirla periódicamente con un SDR", "Capturar I/Q con otro SDR", "Detectar cada transmisión y estimar su potencia"],
    pasos: ["Diseño: <code>lab/senal.py</code> (Zadoff-Chu ×4 + silencio). Vea la forma de onda abajo.",
            "Transmisión periódica: <code>lab/usrp.py · transmitir_en_bucle</code> (grupo Transmisión).",
            "Captura y detección: <code>lab/procesamiento.py</code> — métrica de Schmidl-Cox, CFO, correlación fina y potencia = media(|r|²) − ruido.",
            "En <b>Medir</b>: serie «2.1», un punto a ~1 m. Las gráficas de <b>Calibrar</b> muestran las tramas detectadas."], senal: true },
  { id: "distancia", t: "2.2 Pérdida de propagación", pide: ["Medir a varias distancias", "Varias adquisiciones por distancia", "Graficar P vs d", "Estimar el modelo log-distancia", "Comparar modelo y mediciones"],
    pasos: ["Serie «2.2» con 0.5 0.75 1 1.5 2 3 4 5 6 m (escala logarítmica) sobre una misma línea.",
            "5 capturas por distancia (~100 tramas cada una). La gráfica en vivo muestra el ajuste preliminar de <i>n</i>.",
            "Modelo: P(d) = P(d₀) − 10·n·log₁₀(d/d₀) + X<sub>σ</sub>. El reporte da <i>n</i> con IC 95 %, σ y R²."] },
  { id: "obstruccion", t: "2.3 Efecto de las obstrucciones", pide: ["Medición con LOS", "Diferentes obstáculos", "Comparar potencias", "Analizar el efecto"],
    pasos: ["Serie «2.3» a distancia fija (p. ej. 3 m). <b>LOS primero</b>: es la referencia.",
            "Coloque cada obstáculo a mitad de camino; anote el material en la nota de la serie.",
            "La gráfica muestra la atenuación de cada obstáculo respecto a LOS."] },
  { id: "pequena_escala", t: "2.4 Desvanecimiento a pequeña escala", pide: ["TX fijo", "Mover el RX en pasos pequeños (varias λ)", "Capturar en cada posición", "Graficar P vs posición", "Diferenciar del path loss"],
    pasos: ["Serie «2.4»: 61 posiciones cada 1 cm (≈ 5 λ a 2.47 GHz), regla pegada a la mesa.",
            "Abra el panel en el celular (<code>--red</code>) y toque «Medir» después de mover la antena.",
            "Compare: aquí la potencia cambia ~10-20 dB en centímetros (interferencia entre trayectos); la pérdida por distancia cambia sólo fracciones de dB en 60 cm."] },
  { id: "multitrayecto", t: "2.5 Multitrayectoria y estimación del canal", pide: ["Estimar la respuesta del canal con la señal conocida", "Graficarla", "Al menos 2 escenarios: LOS y con multitrayectoria", "Identificar las componentes"],
    pasos: ["Estimación: H(f) = Y(f)/X(f) promediando repeticiones; h(τ) por IFFT con ventana de Hann (<code>respuesta_impulso</code>).",
            "Serie «2.5» con «LOS» y «multitrayecto» (armarios metálicos, esquina NLOS, pasillo).",
            "Resolución ≈ 1/B = 125 ns (37 m): en interiores varios ecos se funden. Compare τ<sub>rms</sub> y la selectividad de |H(f)|."] },
  { id: "analisis", t: "2.6 Análisis experimental", pide: ["Comparar distancia, obstrucciones, pequeña escala y multitrayecto", "¿Qué se compensa con potencia/ganancia y qué requiere procesamiento?"],
    pasos: ["Pestaña <b>Reporte</b> → «Generar reporte»: tabla comparativa y figuras para el informe.",
            "Gran escala (distancia, obstrucciones): cambian la potencia media → se compensan con margen de potencia/ganancia.",
            "Pequeña escala y multitrayecto: desvanecimientos selectivos y ISI → requieren diversidad, codificación/entrelazado, ecualización u OFDM con prefijo cíclico."] },
];
function pintarGuia() {
  $("#guia-contenido").innerHTML = GUIA.map((g, i) => `<div class="tarjeta c12">
    <h2><span class="paso-num">${i === 0 ? "0" : g.t.slice(2, 3)}</span>${g.t}<span class="der" id="gp-${g.id}"></span></h2>
    ${g.pide ? `<h3>Qué pide el enunciado</h3><ul>${g.pide.map((p) => `<li>${p}</li>`).join("")}</ul><h3>Cómo hacerlo aquí</h3>` : ""}
    <ol>${g.pasos.map((p) => `<li>${p}</li>`).join("")}</ol>
    ${g.senal ? `<details style="margin-top:10px"><summary>Ver la señal transmitida</summary><p class="chico js-senal-desc"></p>
        <div class="graf" id="g-senal-t"></div><div class="graf baja" id="g-senal-f"></div></details>` : ""}
    ${EXP_NOMBRE[g.id] ? `<div class="fila sep"><button class="b" data-ir="${g.id}">Ir a medir ${g.t.slice(0, 3)}</button></div>` : ""}
  </div>`).join("") + `
  <div class="tarjeta c6"><h2>Para la presentación</h2>
    <p class="chico">Se permite usar IA, pero evaluarán que entiendan el código. Qué hace cada archivo:</p>
    <div class="tabla-env"><table><tbody>
      <tr><td><code>lab/senal.py</code></td><td>diseño de la trama (2.1a)</td></tr>
      <tr><td><code>lab/procesamiento.py</code></td><td>detección, CFO, potencia, H(f), h(τ), τ<sub>rms</sub></td></tr>
      <tr><td><code>lab/analisis.py</code></td><td>modelo log-distancia, Rice/Rayleigh, comparación</td></tr>
      <tr><td><code>lab/usrp.py</code></td><td>control del USRP con la API de UHD (sin GNU Radio)</td></tr>
      <tr><td><code>lab/simulador.py</code></td><td>canal sintético con parámetros conocidos</td></tr>
      <tr><td><code>lab/panel/</code></td><td>este panel: servidor (<code>servidor.py</code>), lógica (<code>nucleo.py</code>), página (<code>web/</code>)</td></tr>
      <tr><td><code>rx.py</code>, <code>tx.py</code>, <code>reporte.py</code></td><td>lo mismo desde la terminal</td></tr>
    </tbody></table></div></div>
  <div class="tarjeta c6"><h2>Problemas frecuentes</h2>
    <details><summary>No se detectan tramas</summary><p class="chico">¿El TX transmite? ¿Misma frecuencia en ambos <code>config.yaml</code>? ¿Antena RX en RX2? Mire |r(t)| en Calibrar: deben verse ráfagas cada 0.5 ms.</p></details>
    <details><summary>Saturación (pico ADC &gt; 0.9)</summary><p class="chico">Baje la ganancia RX (o TX) y repita. Las capturas saturadas subestiman la potencia.</p></details>
    <details><summary>Overflows</summary><p class="chico">La PC no alcanzó a leer las muestras: cierre otros programas, use un cable directo y no mueva la ventana durante la captura.</p></details>
    <details><summary>El celular / la otra PC no abre el panel</summary><p class="chico">Inicie con <code>--red</code>, estén en la misma red y permita Python en el Firewall de Windows (red privada y pública).</p></details>
    <details><summary>Distintas ganancias en una serie</summary><p class="chico">La pestaña Datos lo advierte. Las potencias con ganancias distintas no son comparables: repita esos puntos con las ganancias bloqueadas.</p></details>
  </div>`;
}
$("#guia-contenido").addEventListener("click", (ev) => {
  const b = ev.target.closest("[data-ir]");
  if (!b) return;
  if (!S.e.modo || esTx(S.e.modo)) { toast("Elija primero Recepción o Recepción simulada en la barra izquierda.", true); return; }
  $("#s-exp").value = b.dataset.ir;
  actualizarFormSerie();
  irA("medir");
  if (S.serie) toast("Hay una serie abierta: ciérrela con «Nueva serie» para crear otra.");
});
$("#guia-contenido").addEventListener("toggle", (ev) => { if (ev.target.tagName === "DETAILS" && ev.target.open) cargarSenal().then(() => redimensionar(ev.target)); }, true);
function pintarGuiaProgreso(e) {
  GUIA.forEach((g) => {
    const el = document.getElementById("gp-" + g.id);
    if (!el) return;
    const n = e.progreso?.[g.id];
    el.innerHTML = n === undefined ? "" : n ? `<span class="chip ok">✓ ${n} capturas</span>` : `<span class="chip">pendiente</span>`;
  });
}

// ------------------------------------------------------------------ arranque
try { const t = localStorage.getItem("lab03-tab"); if (t) S.tab = t; } catch (_) { /* sin almacenamiento */ }
if (TABS[location.hash.slice(1)]) S.tab = location.hash.slice(1);
pintarGuia();
actualizarFormSerie();
pintarPestanas();
tick(true);
// Plotly no se entera cuando un contenedor oculto pasa a verse: se redimensiona al cambiar de tamaño
if (window.ResizeObserver) {
  const ro = new ResizeObserver((entradas) => entradas.forEach((en) => {
    if (window.Plotly && en.contentRect.width > 0 && en.target.classList.contains("js-plotly-plot")) Plotly.Plots.resize(en.target);
  }));
  document.querySelectorAll(".graf").forEach((g) => ro.observe(g));
} else window.addEventListener("resize", () => redimensionar(document.querySelector(".vista.activa")));
