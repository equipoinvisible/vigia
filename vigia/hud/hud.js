// Vigía: HUD táctico. Consulta /api/estado y envía cada acción con X-Vista-Token.
"use strict";

const ingles = document.documentElement.lang === "en";
const modos = { explicar: "Explicar", resumir: "Resumir", traducir: "Traducir", redactar: "Redactar", calorias: "Calorías", pregunta: "Pregunta" };
const nombreModo = (modo) => ingles && Object.hasOwn(modos, modo) ? modos[modo] : modo;

function formato(plantilla, campos) {
  return plantilla.replace(/\{(\w+)\}/g, (_, campo) => campos[campo]);
}

const $ = (s) => document.querySelector(s);

// La ruta privada autentica el HTML y sus recursos. La API solo acepta la cabecera.
document.title = `Vigía · ${location.port}`;
const TOKEN = location.pathname.split("/")[1] || "";
const FASE_DEMO = new URLSearchParams(location.search).get("fase");
const HIST_CLAVE = `vigia_hist_${location.port || "local"}`;
const MAX_HISTORIAL = 6;

const FASES = {
  listo: ["EN LÍNEA", "Te veo. Pregúntame lo que tienes delante."],
  escucho: ["TE ESCUCHO", "Habla. Cuando te calles, pienso."],
  pienso: ["ANALIZANDO", "Mirando la captura y el texto de la ventana…"],
  actuando: ["ACTUANDO", "Ejecutando pasos en la pantalla…"],
  confirmar: ["ESPERANDO TU SÍ", "Confirma antes de continuar."],
  hablo: ["HABLANDO", "Te lo leo en voz alta."],
  error: ["AVISO", "Algo no salió."],
  apagado: ["SIN CONEXIÓN", "El servidor de Vista no contesta. Ábrelo con la tecla."],
};

const antes = { v: -1, captura: -1, respuesta: null, borrador: null, opciones: "", aviso: "", comida: "", pregunta: "", historialSrv: "" };
let estado = null;
let urlCaptura = null;
let historialLocal = cargarHistorial();

function cargarHistorial() {
  try {
    const raw = sessionStorage.getItem(HIST_CLAVE);
    const arr = raw ? JSON.parse(raw) : [];
    return Array.isArray(arr) ? arr.slice(0, MAX_HISTORIAL) : [];
  } catch {
    return [];
  }
}

function guardarHistorial() {
  try {
    sessionStorage.setItem(HIST_CLAVE, JSON.stringify(historialLocal.slice(0, MAX_HISTORIAL)));
  } catch {
    // sessionStorage puede no estar disponible en modo restringido
  }
}

function horaCorta() {
  return new Date().toLocaleTimeString(document.documentElement.lang, { hour: "2-digit", minute: "2-digit" });
}

function registrarOrden(texto, etiqueta = "ORDEN") {
  const limpio = (texto || "").trim();
  if (!limpio) return;
  if (historialLocal[0] && historialLocal[0].texto === limpio) return;
  historialLocal.unshift({ texto: limpio, etiqueta: String(nombreModo(etiqueta) || "ORDEN").toUpperCase(), hora: horaCorta() });
  historialLocal = historialLocal.slice(0, MAX_HISTORIAL);
  guardarHistorial();
  dibujarHistorial(historialLocal);
}

function dibujarHistorial(lista) {
  const ul = $("#historial");
  const num = $("#historial-num");
  const items = Array.isArray(lista) ? lista.slice(0, MAX_HISTORIAL) : [];
  num.textContent = String(items.length);
  ul.replaceChildren();
  if (!items.length) {
    const li = document.createElement("li");
    li.className = "historial-vacio";
    li.textContent = "Sin órdenes recientes todavía.";
    ul.appendChild(li);
    return;
  }
  items.forEach((it) => {
    const texto = typeof it === "string" ? it : (it.texto || it.orden || "");
    if (!texto) return;
    const hora = typeof it === "object" && it.hora ? it.hora : "--:--";
    const tag = typeof it === "object" && (it.etiqueta || it.modo) ? String(nombreModo(it.etiqueta || it.modo)) : "ORDEN";
    const li = document.createElement("li");
    li.className = "historial-item";
    li.title = "Toca para cargar esta orden";

    const sHora = document.createElement("span");
    sHora.className = "hist-hora";
    sHora.textContent = hora;

    const sTxt = document.createElement("span");
    sTxt.className = "hist-texto";
    sTxt.textContent = texto;

    const sTag = document.createElement("span");
    sTag.className = "hist-tag";
    sTag.textContent = tag.slice(0, 10);

    li.append(sHora, sTxt, sTag);
    li.onclick = () => {
      $("#texto").value = texto;
      $("#texto").focus();
    };
    ul.appendChild(li);
  });
}

async function api(ruta, datos) {
  const r = await fetch(ruta, {
    method: datos ? "POST" : "GET",
    headers: { "X-Vista-Token": TOKEN, ...(datos ? { "Content-Type": "application/json" } : {}) },
    body: datos ? JSON.stringify(datos) : undefined,
    cache: "no-store",
  });
  const json = (r.headers.get("Content-Type") || "").includes("json") ? await r.json() : null;
  if (!r.ok) throw new Error((json && json.error) || `Error ${r.status}`);
  return json;
}

async function accion(ruta, datos = {}) {
  try {
    await api(ruta, datos);
  } catch (e) {
    avisar(e.message);
  }
  pedir();
}

// ---------- Dibujar ----------
let tAviso = 0;
function avisar(texto) {
  const el = $("#aviso");
  el.textContent = texto;
  el.classList.add("ver");
  clearTimeout(tAviso);
  tAviso = setTimeout(() => el.classList.remove("ver"), Math.min(9000, 2500 + texto.length * 45));
}

let rafTeclear = 0;
function teclear(el, texto) {
  cancelAnimationFrame(rafTeclear);
  if (!texto) { el.textContent = ""; return; }
  const t0 = performance.now(), dura = Math.min(1100, 8 * texto.length);
  const paso = (t) => {
    const n = Math.ceil(texto.length * Math.min(1, (t - t0) / dura));
    el.textContent = texto.slice(0, n);
    if (n < texto.length) rafTeclear = requestAnimationFrame(paso);
  };
  rafTeclear = requestAnimationFrame(paso);
}

async function traerCaptura(id) {
  try {
    const r = await fetch("/api/captura", { headers: { "X-Vista-Token": TOKEN }, cache: "no-store" });
    if (!r.ok) throw new Error();
    const blob = await r.blob();
    if (antes.captura !== id) return;
    if (urlCaptura) URL.revokeObjectURL(urlCaptura);
    urlCaptura = URL.createObjectURL(blob);
    $("#captura").src = urlCaptura;
    $("#captura").hidden = false;
    $("#vacio").hidden = true;
  } catch {
    if (antes.captura !== id) return;
    $("#captura").hidden = true;
    $("#vacio").hidden = false;
  }
}

function fase(f, linea) {
  document.body.dataset.fase = f;
  const [nombre, porDefecto] = FASES[f] || FASES.listo;
  $("#fase").textContent = nombre;
  $("#linea").textContent = linea || porDefecto;
  $("#chip-conexion").textContent = f === "apagado" ? "OFFLINE" : (f === "actuando" ? "EN ACCIÓN" : "LOCAL");
}

function render(e) {
  estado = e;
  let f = e.demo && FASE_DEMO && FASES[FASE_DEMO] ? FASE_DEMO : (e.fase || "listo");
  if (e.confirmar) f = "confirmar";
  else if (e.activo && f === "listo") f = "actuando";

  const lineaEstado = e.estado || (f === "error" || f === "escucho" ? e.aviso : "");
  fase(f, lineaEstado);

  const pasoEl = $("#paso-vivo");
  const textoPaso = e.paso ? String(e.paso) : "";
  pasoEl.hidden = !textoPaso;
  pasoEl.textContent = textoPaso;

  const confCaja = $("#confirmacion");
  confCaja.hidden = !e.confirmar;
  if (e.confirmar) $("#confirmacion-texto").textContent = String(e.confirmar);

  const tecla = e.tecla || "Ctrl+Alt+Shift+J";
  $("#atajo").textContent = formato("{tecla} muestra u oculta · Esc oculta o para", { tecla });
  $("#tecla-vacio").textContent = tecla;

  if (e.aviso && e.aviso !== antes.aviso && f !== "error" && f !== "escucho") avisar(e.aviso);
  antes.aviso = e.aviso;

  if (Array.isArray(e.historial)) {
    const firma = JSON.stringify(e.historial);
    if (firma !== antes.historialSrv) {
      antes.historialSrv = firma;
      dibujarHistorial(e.historial);
    }
  } else if (e.pregunta && e.pregunta !== antes.pregunta) {
    antes.pregunta = e.pregunta;
    registrarOrden(e.pregunta, e.modo || "ORDEN");
  }

  if (e.captura !== antes.captura) {
    antes.captura = e.captura;
    if (urlCaptura) URL.revokeObjectURL(urlCaptura);
    urlCaptura = null;
    $("#captura").removeAttribute("src");
    $("#captura").hidden = true;
    $("#vacio").hidden = false;
    if (e.captura) traerCaptura(e.captura);
  }
  const v = e.ventana;
  $("#ventana-titulo").textContent = v ? v.titulo || "Ventana sin título" : "Sin captura";
  $("#ventana-titulo").title = v ? v.titulo : "";
  $("#ventana-proceso").hidden = !v;
  if (v) $("#ventana-proceso").textContent = (v.fuente === "pantalla" ? "pantalla · " : "") + (v.proceso || "?").replace(/\.exe$/i, "");

  $("#pregunta").textContent = e.pregunta || "Respuesta";
  $("#modelo").textContent = f === "pienso" ? "ANALIZANDO" : (f === "actuando" ? "ACTUANDO" : "");
  if (e.respuesta !== antes.respuesta) {
    antes.respuesta = e.respuesta;
    teclear($("#respuesta"), e.respuesta);
  }

  const comida = JSON.stringify(e.comida || null);
  if (comida !== antes.comida) {
    antes.comida = comida;
    $("#comida").hidden = !e.comida;
    if (e.comida) {
      const c = e.comida;
      $("#comida-que").textContent = c.que;
      $("#kcal").textContent = c.kcal;
      $("#comida-prot").textContent = formato("{proteina_g} g de proteína", c)
        + (c.meta_proteina ? formato(" de {meta_proteina} g al día", c) : "")
        + (c.gramos ? formato(" · unos {gramos} g", c) : "");
      const parte = c.meta_proteina ? c.parte_meta : 0;
      $("#aro-num").textContent = c.meta_proteina ? `${Math.round(parte * 100)}%` : "–";
      $("#aro").style.strokeDashoffset = "314.16";
      requestAnimationFrame(() => requestAnimationFrame(() => { $("#aro").style.strokeDashoffset = String(314.16 * (1 - parte)); }));
    }
  }

  if (e.borrador !== antes.borrador) {
    antes.borrador = e.borrador;
    $("#borrador-caja").hidden = !e.borrador;
    $("#borrador").value = e.borrador || "";
    if (e.borrador) $("#borrador").focus();
  }
  if (v) $("#pegar-txt").textContent = formato("Pegar en «{titulo}»", {
    titulo: v.titulo.slice(0, 34) + (v.titulo.length > 34 ? "…" : ""),
  });

  const opciones = JSON.stringify(e.opciones || []);
  if (opciones !== antes.opciones) {
    antes.opciones = opciones;
    const sel = $("#abrir-lista");
    sel.replaceChildren(...(e.opciones || []).map((n) => new Option(n.charAt(0).toUpperCase() + n.slice(1), n)));
    sel.disabled = $("#abrir").disabled = !(e.opciones || []).length;
  }

  const ocupado = f === "pienso" || f === "escucho";
  document.querySelectorAll(".modo, #enviar, #mirar, #mirar-pantalla, #olvidar, #pegar").forEach((b) => { b.disabled = ocupado; });
  $("#mic").disabled = ocupado || !e.oido;
  $("#mic").title = e.oido ? "Hablar" : "El micrófono no está configurado";
  $("#nota").disabled = !e.notas || !(e.respuesta || e.borrador);
  $("#leer").disabled = !(e.respuesta || e.borrador) && f !== "hablo";
  $("#leer-txt").textContent = f === "hablo" ? "Callar" : "Leer en voz alta";
}

// ---------- Preguntar el estado ----------
let tPedir = 0;
async function pedir() {
  clearTimeout(tPedir);
  try {
    const e = await api("/api/estado");
    if (e.v === undefined || e.v > antes.v) {
      antes.v = e.v === undefined ? antes.v + 1 : e.v;
      render(e);
    }
  } catch {
    antes.v = -1;
    fase("apagado", TOKEN ? "" : "Abre el HUD con la tecla para conectarte.");
  }
  tPedir = setTimeout(pedir, document.hidden ? 2000 : 450);
}

// ---------- Botones ----------
function preguntar(modo = null) {
  const caja = $("#texto");
  const texto = caja.value.trim();
  if (!texto && !modo) { caja.focus(); return; }
  registrarOrden(texto || nombreModo(modo), modo || "ORDEN");
  caja.value = "";
  accion("/api/preguntar", { texto, modo });
}

async function pararTodo() {
  cancelAnimationFrame(rafTeclear);
  const soportaParar = Boolean(estado && ("activo" in estado || "paso" in estado || "confirmar" in estado));
  if (soportaParar) {
    await accion("/api/parar", {});
  } else {
    await accion("/api/callar", {});
  }
  avisar("Parada solicitada.");
}

$("#enviar").onclick = () => preguntar();
$("#texto").addEventListener("keydown", (ev) => {
  if (ev.key === "Enter" && !ev.shiftKey) { ev.preventDefault(); if (!$("#enviar").disabled) preguntar(); }
});
document.querySelectorAll(".modo").forEach((b) => { b.onclick = () => preguntar(b.dataset.modo); });
$("#parar").onclick = pararTodo;
$("#conf-si").onclick = () => accion("/api/confirmar", { si: true });
$("#conf-no").onclick = () => accion("/api/confirmar", { si: false });
$("#mic").onclick = () => accion("/api/oir");
$("#mirar").onclick = () => accion("/api/mirar", { pantalla: false });
$("#mirar-pantalla").onclick = () => accion("/api/mirar", { pantalla: true });
$("#olvidar").onclick = () => accion("/api/olvidar");
$("#leer").onclick = () => {
  if (estado && estado.fase === "hablo") return accion("/api/callar");
  accion("/api/hablar", { texto: estado && estado.borrador ? $("#borrador").value : "" });
};
$("#nota").onclick = () => accion("/api/nota", { texto: estado && estado.borrador ? $("#borrador").value : "" });
const pegar = () => accion("/api/pegar", { texto: $("#borrador").value, captura: estado.captura });
$("#pegar").onclick = pegar;
$("#borrador").addEventListener("keydown", (ev) => {
  if (ev.key === "Enter" && ev.ctrlKey) { ev.preventDefault(); if (!$("#pegar").disabled) pegar(); }
});
$("#abrir").onclick = () => accion("/api/abrir", { nombre: $("#abrir-lista").value });
$("#ocultar").onclick = () => accion("/api/ocultar");
document.addEventListener("keydown", (ev) => {
  if (ev.key !== "Escape") return;
  if (estado && (estado.activo || estado.confirmar || estado.fase === "hablo")) {
    pararTodo();
  } else {
    accion("/api/ocultar");
  }
});
document.addEventListener("visibilitychange", () => { if (!document.hidden) { pedir(); $("#texto").focus(); } });

// ---------- El reactor, el reloj y el historial ----------
(() => {
  const g = $("#bobinas");
  for (let i = 0; i < 10; i++) {
    const r = document.createElementNS("http://www.w3.org/2000/svg", "rect");
    Object.entries({ x: 96, y: 47, width: 8, height: 12, rx: 1.5, transform: `rotate(${i * 36} 100 100)` }).forEach(([k, v]) => r.setAttribute(k, v));
    g.appendChild(r);
  }
  const reloj = () => { $("#reloj").textContent = horaCorta(); };
  reloj();
  setInterval(reloj, 10000);
  dibujarHistorial(historialLocal);
})();

pedir();
$("#texto").focus();
