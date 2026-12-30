"""Entrada Win32. Coordenadas físicas en todo el escritorio virtual."""
from .idioma import t as tr
import ctypes as c
import json
import os
import re
import time
from ctypes import wintypes as w
from urllib.parse import urlsplit

from . import ojo

_u = ojo.u32
_en_punto = ojo._f(_u, "WindowFromPoint", w.HWND, w.POINT)
_raiz = ojo._f(_u, "GetAncestor", w.HWND, w.HWND, w.UINT)
_monitor = ojo._f(_u, "MonitorFromPoint", w.HMONITOR, w.POINT, w.DWORD)
_pulsada = ojo._f(_u, "GetAsyncKeyState", w.SHORT, c.c_int)


class Bloqueado(Exception):
    pass


class Prohibido(Bloqueado):
    """Decisión del usuario o límite de seguridad, nunca se reintenta."""


_adv = c.WinDLL("advapi32", use_last_error=True)
_token = ojo._f(_adv,"OpenProcessToken",w.BOOL,w.HANDLE,w.DWORD,c.POINTER(w.HANDLE))
_informacion = ojo._f(_adv,"GetTokenInformation",w.BOOL,w.HANDLE,w.DWORD,c.c_void_p,w.DWORD,c.POINTER(w.DWORD))


def elevado(pid):
    proceso = ojo.OpenProcess(0x1000,False,pid)
    if not proceso:
        return None
    token, valor, tam = w.HANDLE(), w.DWORD(), w.DWORD()
    try:
        if _token(proceso,8,c.byref(token)):  # TOKEN_QUERY
            if _informacion(token,20,c.byref(valor),c.sizeof(valor),c.byref(tam)):  # TokenElevation
                return bool(valor.value)
    finally:
        if token.value:
            ojo.CloseHandle(token)
        ojo.CloseHandle(proceso)


class HiloGUI(c.Structure):
    _fields_ = [("tam", w.DWORD), ("flags", w.DWORD), ("activa", w.HWND), ("foco", w.HWND),
                ("captura", w.HWND), ("menu", w.HWND), ("moviendo", w.HWND), ("caret", w.HWND),
                ("rect", w.RECT)]


def _foco(opcional=False):
    datos = HiloGUI(c.sizeof(HiloGUI))
    if not _u.GetGUIThreadInfo(0, c.byref(datos)) or not datos.foco:
        if opcional:
            return None
        raise Bloqueado(tr("No puedo verificar el foco de escritura."))
    if ojo.clase(datos.foco).lower().startswith(("edit", "richedit")) and ojo.GetWindowLongW(datos.foco, -16) & 0x20:
        raise Prohibido(tr("Campo de contraseña."))
    return datos.foco


class Mouse(c.Structure):
    _fields_ = [("x", w.LONG), ("y", w.LONG), ("dato", w.DWORD), ("flags", w.DWORD),
                ("tiempo", w.DWORD), ("extra", c.c_size_t)]


class Teclado(c.Structure):
    _fields_ = [("vk", w.WORD), ("scan", w.WORD), ("flags", w.DWORD),
                ("tiempo", w.DWORD), ("extra", c.c_size_t)]


class Datos(c.Union):
    _fields_ = [("mouse", Mouse), ("tecla", Teclado)]


class Entrada(c.Structure):
    _fields_ = [("tipo", w.DWORD), ("datos", Datos)]


_send = ojo._f(_u, "SendInput", w.UINT, w.UINT, c.POINTER(Entrada), c.c_int)


def _enviar(eventos):
    n = len(eventos)
    if _send(n, (Entrada * n)(*eventos), c.sizeof(Entrada)) != n:
        raise Bloqueado(tr("Windows rechazó la entrada."))


def _mouse(flags, dato=0, x=0, y=0):
    return Entrada(0, Datos(mouse=Mouse(x, y, dato, flags)))


def _tecla(vk, scan=0, flags=0):
    return Entrada(1, Datos(tecla=Teclado(vk, scan, flags)))


def cursor():
    p = w.POINT()
    if not _u.GetCursorPos(c.byref(p)):
        raise Bloqueado(tr("No puedo comprobar el puntero."))
    return p.x, p.y


def esquina(x, y, r):
    return (x <= r.left + 1 or x >= r.right - 2) and (y <= r.top + 1 or y >= r.bottom - 2)


def freno():
    if _pulsada(27) & 0x8000:
        return True
    x, y = cursor()
    m = ojo.MONITORINFO(c.sizeof(ojo.MONITORINFO))
    return not ojo.GetMonitorInfoW(_monitor(w.POINT(x, y), 0), c.byref(m)) or esquina(x, y, m.rcMonitor)


def ventana(punto=None):
    if punto is None:
        return ojo.GetForegroundWindow()
    h = _en_punto(w.POINT(*punto))
    return _raiz(h, 2) if h else None


def inspeccionar(punto):
    h = ventana(punto)
    if not h:
        raise Bloqueado(tr("No identifico la ventana."))
    foco = _foco() if punto is None else None
    titulo = ojo.titulo(h)
    proceso = ojo.proceso(ojo.pid(h))
    if not proceso:
        raise Bloqueado(tr("No identifico el programa."))
    args = ["-Punto", "-X", str(punto[0]), "-Y", str(punto[1])] if punto else []
    d = json.loads(ojo._uia("-Hwnd", str(h), "-Inspeccionar", *args, tiempo=5))
    return dict(d, hwnd=h, proceso=proceso, titulo=titulo, clase=ojo.clase(h), foco=foco)


def esperar_libre(comprobar):
    fin = time.monotonic()+.5
    while any(_pulsada(k) & 0x8000 for k in range(1,255)):
        comprobar()
        if time.monotonic() >= fin:
            raise Bloqueado(tr("Suelta las teclas y botones antes de continuar."))
        time.sleep(.01)


def verificar(d, punto, comprobar=lambda:None):
    esperar_libre(comprobar)
    if punto is None:
        foco = _foco(opcional=True)
        if d.get("foco") and foco != d["foco"]:
            raise Bloqueado(tr("Cambió el campo de escritura."))
    h = ventana(punto)
    if not h or h != d["hwnd"] or (ojo.pid(h) != d["pid"] if "pid" in d else ojo.proceso(ojo.pid(h)) != d["proceso"]):
        raise Bloqueado(tr("Cambió la ventana de destino."))
    if punto:
        actual = cursor()
        if any(abs(a-b)>3 for a,b in zip(actual,punto)) or ventana(actual)!=h:
            raise Bloqueado(tr("Cambió el puntero."))


def mover(punto, virtual):
    if ojo.escritorio_virtual() != virtual or not _monitor(w.POINT(*punto), 0):
        raise Bloqueado(tr("Cambió la pantalla o el punto queda fuera."))
    x, y, ancho, alto = virtual
    def absoluto(i, n):
        return ((2*i+1) * 65536) // (2*n)
    _enviar([_mouse(0xC001, x=absoluto(punto[0]-x, ancho), y=absoluto(punto[1]-y, alto))])


def pulsar(derecho, doble=False, medio=False):
    abajo, arriba = (32, 64) if medio else (8, 16) if derecho else (2, 4)
    _enviar([_mouse(abajo), _mouse(arriba)] * (2 if doble else 1))


def escribir(texto):
    # Una sola llamada para que no se intercalen otras entradas ni queden modificadores pulsados.
    datos = texto.encode("utf-16-le")
    _enviar([_tecla(0, unidad, flag) for unidad in memoryview(datos).cast("H") for flag in (4, 6)])


# Sin consola, Ejecutar, pegado, macros, claves imprimibles ni atajos arbitrarios.
TECLAS = {
    "enter": (13,), "tab": (9,), "shift+tab": (16, 9), "esc": (27,), "backspace": (8,),
    "left": (37,), "up": (38,), "right": (39,), "down": (40,), "home": (36,), "end": (35,),
    "ctrl+l": (17, 76), "ctrl+t": (17, 84), "ctrl+a": (17, 65), "ctrl+f": (17, 70),
    "ctrl+w": (17, 87), "alt+tab": (18, 9), "alt+f4": (18, 115), "win+down": (91, 40),
}


def tecla(combo):
    ks = TECLAS[combo]
    _enviar([_tecla(k, flags=int(35 <= k <= 40)) for k in ks] +
            [_tecla(k, flags=2 | int(35 <= k <= 40)) for k in reversed(ks)])


def scroll(dx, dy):
    _enviar([_mouse(f, n * 120) for f, n in ((0x1000, dx), (0x800, dy)) if n])


APPS = {"chrome": "chrome.exe", "google chrome": "chrome.exe", "edge": "msedge.exe",
        "microsoft edge": "msedge.exe", "firefox": "firefox.exe", "bloc de notas": "notepad.exe",
        "notepad": "notepad.exe", "calculadora": "calc.exe", "explorador": "explorer.exe",
        "calculator": "calc.exe", "file explorer": "explorer.exe"}


def abrir(destino):
    app = APPS.get(destino.lower().removesuffix(".exe"))
    if app:
        # App Paths de Windows, sin argumentos ni intérprete de comandos.
        import winreg
        from pathlib import Path
        for base in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
            try:
                ruta = winreg.QueryValue(base, "Software\\Microsoft\\Windows\\CurrentVersion\\App Paths\\" + app)
                p = Path(ruta.strip('"'))
                if p.is_absolute() and p.name.lower() == app and p.is_file():
                    return os.startfile(str(p))
            except OSError:
                continue
        for carpeta in ("System32", ""):
            p = Path(os.environ["SystemRoot"]) / carpeta / app
            if p.is_file():
                return os.startfile(str(p))
    url = urlsplit(destino)
    if (not re.match(r"^https?://", destino) or not url.hostname or url.username is not None
            or re.search(r'[\s\\"<>]', destino)):
        raise Bloqueado(tr("Solo abro programas conocidos y direcciones web."))
    os.startfile(destino)
