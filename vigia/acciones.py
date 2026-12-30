"""Las manos de Vista, con lista cerrada. Cada una la confirma la persona con un clic o Enter en el HUD:
pegar un borrador en el campo activo, abrir algo de la lista, guardar una nota, leer en voz alta y escuchar una pregunta.

No hay ninguna acción que mande, publique, compre o borre. Pegar nunca escribe en un campo de contraseña
y no aprieta Enter: enviar siempre es de la persona.
"""
from .idioma import ingles, sapi, t as tr
import ctypes
import datetime as dt
import os
import re
import subprocess
import threading
import time
from ctypes import wintypes as w
from pathlib import Path

from . import convoz, ojo
from .ajustes import registro

u32 = ojo.u32
k32 = ojo.k32
_f = ojo._f
SetForegroundWindow = _f(u32, "SetForegroundWindow", w.BOOL, w.HWND)
BringWindowToTop = _f(u32, "BringWindowToTop", w.BOOL, w.HWND)
ShowWindow = _f(u32, "ShowWindow", w.BOOL, w.HWND, ctypes.c_int)
AttachThreadInput = _f(u32, "AttachThreadInput", w.BOOL, w.DWORD, w.DWORD, w.BOOL)
GetCurrentThreadId = _f(k32, "GetCurrentThreadId", w.DWORD)


def traer(h):
    """Pone la ventana h adelante. True solo si de verdad quedó adelante."""
    if ojo.IsIconic(h):
        ShowWindow(h, 9)  # SW_RESTORE
    adelante = ojo.GetForegroundWindow()
    yo, suyo = GetCurrentThreadId(), ojo.GetWindowThreadProcessId(adelante, None) if adelante else 0
    unido = bool(suyo) and suyo != yo and AttachThreadInput(yo, suyo, True)
    try:
        BringWindowToTop(h)
        SetForegroundWindow(h)
    finally:
        if unido:
            AttachThreadInput(yo, suyo, False)
    for _ in range(30):
        if ojo.GetForegroundWindow() == h:
            return True
        time.sleep(.05)
    return False


def pegar(texto, mirada):
    """Pega el borrador en el campo activo de la ventana que se miró. No aprieta Enter."""
    texto = (texto or "").strip()
    if not texto:
        return tr("No hay nada que pegar.")
    if len(texto) > 5000:
        return tr("Es demasiado largo para pegarlo de una vez.")
    h = mirada and mirada.get("hwnd")
    if not h or not ojo.IsWindow(h):
        return tr("Esa ventana ya no está abierta.")
    if ojo.titulo(h)[:200] != mirada.get("titulo"):
        return tr("La ventana cambió desde que la miré. Toca Mirar y vuelve a pedir el borrador.")
    if ojo.pid(h) != mirada.get("pid") or not traer(h) or ojo.GetForegroundWindow() != h:
        return tr("No pude comprobar la ventana de destino. No pegué nada.")
    if not ojo.escribir(h, mirada["pid"], texto):
        return tr("No pegué nada. Elige un campo vacío y editable que Windows pueda verificar. Se excluyen las contraseñas.")
    registro("pegar: hecho")
    return tr("Pegado. Revisa el borrador antes de enviarlo.")


# ---------- Abrir ----------
def opciones(aj):
    m = convoz.manos(aj)
    if m:
        d = m.lista()
        return [f["nombre"] for f in d.get("paginas", []) + d.get("programas", [])]
    return [x["nombre"] for x in aj.get("abrir") or [] if str(x.get("url", "")).startswith("https://")]


def abrir(nombre, aj):
    m = convoz.manos(aj)
    if m:
        d = m.lista()
        fila = next((f for f in d.get("paginas", []) + d.get("programas", []) if f["nombre"] == nombre), None)
        if not fila:
            return tr("«{nombre}» no está en tu lista.").format(nombre=nombre)
        m.abrir_fila(fila)
        return tr("Abierto: {nombre}.").format(nombre=nombre)
    fila = next((x for x in aj.get("abrir") or [] if x.get("nombre") == nombre), None)
    if not fila or not str(fila.get("url", "")).startswith("https://"):
        return tr("«{nombre}» no está en tu lista.").format(nombre=nombre)
    os.startfile(fila["url"])
    return tr("Abierto: {nombre}.").format(nombre=nombre)


# ---------- Nota ----------
def nota(aj, mirada, pregunta, texto):
    ruta = aj.get("notas")
    if not ruta:
        return tr("Falta elegir dónde guardar las notas: pon \"notas\" en la configuración.")
    texto = (texto or "").strip()
    if not texto:
        return tr("No hay nada que guardar todavía.")
    ruta = Path(ruta)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    nuevo = not ruta.exists()
    ventana = (mirada or {}).get("titulo") or tr("sin ventana")
    with ruta.open("a", encoding="utf-8") as f:
        if nuevo:
            f.write(tr("# Notas de Vigía\n\nLo que guardaste con el botón Guardar nota del HUD.\n"))
        f.write(f"\n## {dt.datetime.now():%d/%m/%Y %H:%M} · {ventana[:90]}\n\n**{pregunta or tr('Nota')}**\n\n{texto}\n")
    return tr("Guardado en {archivo}.").format(archivo=ruta.name)


# ---------- Voz ----------
def hablar(texto, aj, parar):
    """Lee el texto en voz alta. Con asistente de voz, con su voz; sin asistente de voz, con la voz de Windows. Se calla si se prende `parar`."""
    texto = re.sub(r"\s+", " ", texto or "").strip()[:1500]
    if not texto:
        return
    c = None if ingles(aj) else convoz.comun(aj)
    if c and hasattr(c, "hablar"):
        c.hablar(texto, parar)
        return
    guion = ("[Console]::InputEncoding = [Text.Encoding]::UTF8; Add-Type -AssemblyName System.Speech; $s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
             + (sapi("$s") if ingles(aj) else "") + "$s.Speak([Console]::In.ReadToEnd())")
    p = subprocess.Popen(["powershell.exe", "-NoProfile", "-Command", guion], stdin=subprocess.PIPE, creationflags=ojo.OCULTO)
    p.stdin.write(texto.encode("utf-8"))
    p.stdin.close()
    while p.poll() is None:
        if parar.is_set():
            p.kill()
            break
        time.sleep(.1)


def callar(aj):
    c = convoz.comun(aj)
    if c and hasattr(c, "callar"):
        c.callar()


# ---------- Oído ----------
def orden_oido(aj):
    o = aj.get("oido")
    if o == "asistente":
        return convoz.orden_oido(aj)
    return o if isinstance(o, list) and o else None


def oir(aj):
    """Graba una frase con la escucha configurada y devuelve el texto. El audio no se guarda."""
    orden = orden_oido(aj)
    if not orden:
        raise OSError(tr("El micrófono todavía no está configurado."))
    r = subprocess.run(orden, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=90, creationflags=ojo.OCULTO)
    lineas = [x.strip() for x in (r.stdout or "").splitlines() if x.strip()]
    ultima = lineas[-1] if lineas else ""
    if ultima.startswith("!"):
        raise OSError(ultima[1:].strip())
    if r.returncode:
        raise OSError(tr("La escucha falló."))
    return ultima


def en_hilo(f, *args):
    threading.Thread(target=f, args=args, daemon=True).start()
