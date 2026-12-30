// Vigía · Control remoto móvil (iPhone / navegador en red local).
// Token tomado de ?t=... o #token=..., guardado en sessionStorage y enviado en X-Vista-Token.
"use strict";
const $ = (s) => document.querySelector(s);

const TOKEN_CLAVE = "vigia_token";
const VOZ_CLAVE = "vigia_voz";

function obtenerToken() {
  let token = "";
  try {
    const query = new URLSearchParams(location.search);
    const hashRaw = location.hash ? location.hash.slice(1) : "";
    const hash = new URLSearchParams(hashRaw);
    const desdeUrl = query.get("t") || query.get("token") || hash.get("token") || hash.get("t") || "";
    if (desdeUrl) {
      token = desdeUrl.trim();
      sessionStorage.setItem(TOKEN_CLAVE, token);
      history.replaceState(null, "", location.pathname);
    } else {
      token = (sessionStorage.getItem(TOKEN_CLAVE) || "").trim();
    }
  } catch {
    const query = new URLSearchParams(location.search);
    const hash = new URLSearchParams(location.hash ? location.hash.slice(1) : "");
    token = (query.get("t") || query.get("token") || hash.get("token") || hash.get("t") || "").trim();
  }
  return token;
}

const TOKEN = obtenerToken();
let vozActiva = true;
try {
  vozActiva = sessionStorage.getItem(VOZ_CLAVE) !== "0";
} catch {
  vozActiva = true;
}

let ultimaRespuesta = "";
let primeraCarga = true;
let tEstado = 0;
let tAviso = 0;
let reconocimiento = null;

function avisar(texto) {
  const el = $("#aviso");
  el.textContent = texto;
  el.classList.add("ver");
  clearTimeout(tAviso);
  tAviso = setTimeout(() => el.classList.remove("ver"), Math.min(7000, 2200 + texto.length * 40));
}

const ingles = document.documentElement.lang === "en";
const idiomaVoz = ingles ? "en-US" : "es-ES";

function elegirVoz() {
  if (!("speechSynthesis" in window)) return null;
  const voces = window.speechSynthesis.getVoices() || [];
  if (ingles) return voces.find((v) => /^en[-_]US/i.test(v.lang)) || voces.find((v) => /^en/i.test(v.lang)) || null;
  return (
    voces.find((v) => /^es[-_](ES|MX|419|US)/i.test(v.lang)) ||
    voces.find((v) => /^es/i.test(v.lang)) ||
    null
  );
}

function hablar(texto, forzar = false) {
  const limpio = (texto || "").trim();
  if (!limpio || (!vozActiva && !forzar)) return;
  if (!("speechSynthesis" in window) || typeof SpeechSynthesisUtterance === "undefined") return;
  try {
    window.speechSynthesis.cancel();
    const u = new SpeechSynthesisUtterance(limpio);
    u.lang = idiomaVoz;
    const voz = elegirVoz();
    if (voz) u.voice = voz;
    u.rate = 1.02;
    window.speechSynthesis.speak(u);
  } catch {
    // Algunos navegadores bloquean síntesis antes de una interacción del usuario
  }
}

function callarVoz() {
  if (!("speechSynthesis" in window)) return;
  try {
    window.speechSynthesis.cancel();
  } catch {
    // noop
  }
}

function actualizarBotonVoz() {
  const b = $("#voz-toggle");
  b.classList.toggle("activo", vozActiva);
  b.setAttribute("aria-pressed", vozActiva ? "true" : "false");
  b.title = vozActiva ? "Lectura en voz alta activada" : "Lectura en voz alta silenciada";
}

async function api(ruta, datos) {
  const headers = { "X-Vista-Token": TOKEN };
  if (datos !== undefined) headers["Content-Type"] = "application/json";
  const r = await fetch(ruta, {
    method: datos !== undefined ? "POST" : "GET",
    headers,
    body: datos !== undefined ? JSON.stringify(datos) : undefined,
    cache: "no-store",
  });
  const json = (r.headers.get("Content-Type") || "").includes("json") ? await r.json() : null;
  if (!r.ok) throw new Error((json && json.error) || `Error ${r.status}`);
  return json;
}

function pintarEstado(e) {
  const confirmar = (e.confirmar || "").trim();
  const activo = Boolean(e.activo);
  const paso = (e.paso || "").trim();
  const textoEstado = (e.estado || "").trim();
  const respuesta = (e.respuesta ?? e.ultima_respuesta ?? "").trim();

  let fase = "listo";
  let tituloFase = "EN LÍNEA";
  let chip = "CONECTADO";

  if (confirmar) {
    fase = "confirmar";
    tituloFase = "ESPERANDO TU SÍ";
    chip = "¿LO HAGO?";
  } else if (activo) {
    fase = "actuando";
    tituloFase = "ACTUANDO";
    chip = "EN ACCIÓN";
  }

  document.body.dataset.fase = fase;
  $("#fase").textContent = textoEstado || tituloFase;
  $("#paso").textContent = paso || (activo ? "Trabajando en la PC…" : "Listo para tu siguiente orden.");
  $("#chip-estado").textContent = chip;

  const panelConf = $("#confirmar-panel");
  panelConf.hidden = !confirmar;
  if (confirmar) $("#confirmar-texto").textContent = confirmar;

  if (respuesta !== ultimaRespuesta) {
    const cambioReal = !primeraCarga && Boolean(respuesta);
    ultimaRespuesta = respuesta;
    $("#respuesta").textContent = respuesta;
    $("#btn-repetir").disabled = !respuesta;
    if (cambioReal) hablar(respuesta);
  }
  primeraCarga = false;
}

async function consultarEstado() {
  clearTimeout(tEstado);
  if (!TOKEN) {
    document.body.dataset.fase = "apagado";
    $("#fase").textContent = "SIN CÓDIGO";
    $("#paso").textContent = "Escanea el QR desde la PC para conectar.";
    $("#chip-estado").textContent = "SIN TOKEN";
    $("#sin-token").hidden = false;
    return;
  }
  try {
    const e = await api("/estado");
    $("#sin-token").hidden = true;
    pintarEstado(e || {});
  } catch {
    document.body.dataset.fase = "apagado";
    $("#fase").textContent = "SIN CONEXIÓN";
    $("#paso").textContent = "No puedo hablar con la PC. Revisa que sigas en la misma red Wi-Fi.";
    $("#chip-estado").textContent = "OFFLINE";
  }
  tEstado = setTimeout(consultarEstado, 1000);
}

// ---------- Micrófono (web si hay HTTPS; en Safari HTTP enfoca texto para dictado de iOS) ----------
function soportaMicrofonoWeb() {
  return Boolean(window.isSecureContext && (window.SpeechRecognition || window.webkitSpeechRecognition));
}

function enfocarDictadoTeclado() {
  const campo = $("#orden");
  $("#mic-ayuda").textContent = "Usa el micrófono del teclado de iOS para dictar.";
  campo.focus();
  campo.classList.add("resaltado");
  setTimeout(() => campo.classList.remove("resaltado"), 900);
}

function tocarMicrofono() {
  if (!soportaMicrofonoWeb()) {
    enfocarDictadoTeclado();
    return;
  }
  const btn = $("#btn-mic");
  if (reconocimiento) {
    try { reconocimiento.stop(); } catch { /* noop */ }
    reconocimiento = null;
    btn.classList.remove("escuchando");
    return;
  }
  const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
  const r = new SR();
  r.lang = idiomaVoz;
  r.interimResults = true;
  r.continuous = false;
  reconocimiento = r;
  btn.classList.add("escuchando");
  $("#mic-ayuda").textContent = "Escuchando… habla ahora.";

  r.onresult = (ev) => {
    let texto = "";
    for (let i = 0; i < ev.results.length; i++) texto += ev.results[i][0].transcript;
    $("#orden").value = texto.trim();
  };
  r.onerror = () => {
    btn.classList.remove("escuchando");
    reconocimiento = null;
    enfocarDictadoTeclado();
  };
  r.onend = () => {
    btn.classList.remove("escuchando");
    reconocimiento = null;
    $("#mic-ayuda").textContent = "Toca el micrófono para dictar o escribe abajo.";
  };
  try {
    r.start();
  } catch {
    btn.classList.remove("escuchando");
    reconocimiento = null;
    enfocarDictadoTeclado();
  }
}

// ---------- Acciones ----------
async function mandarOrden() {
  if (!TOKEN) {
    avisar("Escanea el QR de la PC primero.");
    return;
  }
  const campo = $("#orden");
  const texto = campo.value.trim();
  if (!texto) {
    campo.focus();
    avisar("Escribe o dicta una orden primero.");
    return;
  }
  const btn = $("#btn-mandar");
  btn.disabled = true;
  try {
    await api("/orden", { texto });
    campo.value = "";
    avisar("Orden enviada a la PC.");
    consultarEstado();
  } catch (err) {
    avisar(err.message || "No se pudo enviar la orden.");
  } finally {
    btn.disabled = false;
  }
}

async function responderConfirmacion(si) {
  if (!TOKEN) return;
  $("#btn-si").disabled = true;
  $("#btn-no").disabled = true;
  try {
    await api("/confirmar", { si: Boolean(si) });
    avisar(si ? "Confirmado: adelante." : "Cancelado.");
    consultarEstado();
  } catch (err) {
    avisar(err.message || "No se pudo enviar tu respuesta.");
  } finally {
    $("#btn-si").disabled = false;
    $("#btn-no").disabled = false;
  }
}

async function pararPC() {
  callarVoz();
  if (!TOKEN) return;
  try {
    await api("/parar", {});
    avisar("Parada enviada a la PC.");
    consultarEstado();
  } catch (err) {
    avisar(err.message || "No se pudo detener la PC.");
  }
}

// ---------- Eventos ----------
$("#btn-mic").onclick = tocarMicrofono;
$("#btn-mandar").onclick = mandarOrden;
$("#btn-parar").onclick = pararPC;
$("#btn-si").onclick = () => responderConfirmacion(true);
$("#btn-no").onclick = () => responderConfirmacion(false);
$("#btn-repetir").onclick = () => hablar(ultimaRespuesta, true);

$("#voz-toggle").onclick = () => {
  vozActiva = !vozActiva;
  try { sessionStorage.setItem(VOZ_CLAVE, vozActiva ? "1" : "0"); } catch { /* noop */ }
  if (!vozActiva) callarVoz();
  actualizarBotonVoz();
};

$("#orden").addEventListener("keydown", (ev) => {
  if (ev.key === "Enter" && (ev.ctrlKey || ev.metaKey)) {
    ev.preventDefault();
    mandarOrden();
  }
});

if ("speechSynthesis" in window) {
  window.speechSynthesis.onvoiceschanged = () => { elegirVoz(); };
}

$("#mic-ayuda").textContent = soportaMicrofonoWeb()
  ? "Toca el micrófono para dictar tu orden."
  : "Sin micro web en HTTP: toca aquí y usa el dictado del teclado iOS.";

actualizarBotonVoz();
consultarEstado();
