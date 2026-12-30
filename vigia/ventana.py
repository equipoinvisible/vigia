"""La ventana del HUD: Microsoft Edge en modo app (sin pestañas ni barra), siempre encima, y la tecla global.

Edge corre con su propio perfil en %LOCALAPPDATA%\\Vigia\\edge: no toca tu navegador ni tu historial.
La tecla usa RegisterHotKey, como la F9 de Vigía: Windows avisa solo cuando se aprieta, sin espiar el teclado.
"""
from .idioma import t as tr
import ctypes
import os
import subprocess
import time
from urllib.parse import urlsplit
from ctypes import wintypes as w
from pathlib import Path

from . import ojo
from .ajustes import carpeta_datos

u32, _f = ojo.u32, ojo._f
SetWindowPos = _f(u32, "SetWindowPos", w.BOOL, w.HWND, w.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, w.UINT)
ShowWindow = _f(u32, "ShowWindow", w.BOOL, w.HWND, ctypes.c_int)
SetForegroundWindow = _f(u32, "SetForegroundWindow", w.BOOL, w.HWND)
PostMessageW = _f(u32, "PostMessageW", w.BOOL, w.HWND, w.UINT, w.WPARAM, w.LPARAM)
GetDpiForWindow = _f(u32, "GetDpiForWindow", w.UINT, w.HWND)
RegisterHotKey = _f(u32, "RegisterHotKey", w.BOOL, w.HWND, ctypes.c_int, w.UINT, w.UINT)
UnregisterHotKey = _f(u32, "UnregisterHotKey", w.BOOL, w.HWND, ctypes.c_int)
SetTimer = _f(u32, "SetTimer", ctypes.c_size_t, w.HWND, ctypes.c_size_t, w.UINT, ctypes.c_void_p)
KillTimer = _f(u32, "KillTimer", w.BOOL, w.HWND, ctypes.c_size_t)
SetWindowLongW = _f(u32, "SetWindowLongW", w.LONG, w.HWND, ctypes.c_int, w.LONG)
SetLayeredWindowAttributes = _f(u32, "SetLayeredWindowAttributes", w.BOOL, w.HWND, w.DWORD, w.BYTE, w.DWORD)
GetMessageW = _f(u32, "GetMessageW", w.BOOL, ctypes.POINTER(w.MSG), w.HWND, w.UINT, w.UINT)
HWND_TOPMOST = w.HWND(-1)


def ruta_edge():
    for v in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA"):
        p = Path(os.environ.get(v, "")) / "Microsoft" / "Edge" / "Application" / "msedge.exe"
        if p.exists():
            return p
    return None


class HUD:
    def __init__(self, url, aj):
        self.url, self.aj = url, aj
        self.titulo = f"{ojo.TITULO_HUD} · {urlsplit(url).port}"
        self.perfil = carpeta_datos() / "edge"

    def buscar(self):
        hallada = []

        def una(h, _):
            if ojo.clase(h) == "Chrome_WidgetWin_1" and self.titulo in ojo.titulo(h) and ojo.proceso(ojo.pid(h)).lower() == "msedge.exe":
                hallada.append(h)
                return False
            return True

        ojo.EnumWindows(ojo.WNDENUMPROC(una), 0)
        return hallada[0] if hallada else None

    def lanzar(self):
        edge = ruta_edge()
        if not edge:
            raise OSError(tr("No encuentro Microsoft Edge para abrir el HUD."))
        subprocess.Popen([str(edge), f"--app={self.url}", f"--user-data-dir={self.perfil}", "--no-first-run", "--no-default-browser-check",
                          "--inprivate", "--disable-sync", "--disable-extensions", f"--window-size={self.aj['ancho']},{self.aj['alto']}"],
                         creationflags=ojo.OCULTO)
        for _ in range(80):
            time.sleep(.1)
            h = self.buscar()
            if h:
                self.acomodar(h)
                return h
        raise OSError(tr("Edge no abrió el HUD a tiempo."))

    def acomodar(self, h):
        """La primera vez: a la derecha de la pantalla de trabajo, del tamaño de la configuración."""
        with ojo.con_dpi():
            m = ojo.MONITORINFO()
            m.cbSize = ctypes.sizeof(m)
            ojo.GetMonitorInfoW(ojo.MonitorFromWindow(ojo.GetForegroundWindow(), 2), ctypes.byref(m))
            escala = (GetDpiForWindow(h) or 96) / 96
            ancho, alto = int(self.aj["ancho"] * escala), int(self.aj["alto"] * escala)
            r = m.rcWork
            alto = min(alto, r.bottom - r.top - int(24 * escala))
            estilo = ojo.GetWindowLongW(h, -20)
            SetWindowLongW(h, -20, estilo | 0x80000)  # WS_EX_LAYERED
            if not SetLayeredWindowAttributes(h, 0, 246, 2):  # LWA_ALPHA
                SetWindowLongW(h, -20, estilo)
            SetWindowPos(h, HWND_TOPMOST, r.right - ancho - int(16 * escala), r.top + int(12 * escala), ancho, alto, 0x0040)

    def mostrar(self, activar=True):
        h = self.buscar()
        if not h:
            return self.lanzar()
        if ojo.IsIconic(h):
            ShowWindow(h, 9 if activar else 4)  # SW_RESTORE / SW_SHOWNOACTIVATE
        SetWindowPos(h, HWND_TOPMOST, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0040 | (0 if activar else 0x0010))  # NOSIZE|NOMOVE|SHOWWINDOW
        if activar:
            SetForegroundWindow(h)
        return h

    def ocultar(self):
        h = self.buscar()
        if h:
            ShowWindow(h, 6)  # SW_MINIMIZE: queda en la barra de tareas
        return h

    def cerrar(self):
        h = self.buscar()
        if h:
            PostMessageW(h, 0x0010, 0, 0)  # WM_CLOSE


def leer_tecla(texto):
    """"Ctrl+Alt+J" -> (modificadores, código). Vale Ctrl, Alt, Shift, Win, letras, números, Espacio y F1 a F24."""
    mods, codigo = 0, None
    for p in [x.strip().lower() for x in texto.split("+")]:
        if p in ("ctrl", "control"):
            mods |= 0x2
        elif p == "alt":
            mods |= 0x1
        elif p in ("shift", "mayus"):
            mods |= 0x4
        elif p in ("win", "windows"):
            mods |= 0x8
        elif p in ("espacio", "space"):
            codigo = 0x20
        elif len(p) == 1 and p.isalnum():
            codigo = ord(p.upper())
        elif p[:1] == "f" and p[1:].isdigit() and 1 <= int(p[1:]) <= 24:
            codigo = 0x6F + int(p[1:])
    if codigo is None or not mods:
        raise ValueError(tr("No entiendo la tecla «{texto}». Usa algo como Ctrl+Alt+J.").format(texto=texto))
    return mods, codigo


def escuchar_tecla(texto, al_pulsar, al_fallar, al_cambiar=None, mantener_shift=False):
    """Usa el atajo preferido en cuanto Windows lo libere. No intercepta teclas de otros programas."""
    mods, codigo = leer_tecla(texto)
    identificador, reloj = 7, 0
    if not RegisterHotKey(None, identificador, mods | 0x4000, codigo):
        error = ctypes.get_last_error()
        if error != 1409 or (mods, codigo) != (3, ord("J")) or not RegisterHotKey(None, 8, 0x4007, codigo):
            al_fallar(tr("No pude registrar {texto} (Windows {error}). Cambia la tecla en la configuración.").format(texto=texto, error=error))
            return
        identificador = 8
        reloj = SetTimer(None, 0, 5000, None)
    extra = mantener_shift and (mods, codigo) == (3, ord("J")) and (
        identificador == 8 or RegisterHotKey(None, 8, 0x4007, codigo))
    try:
        if al_cambiar:
            al_cambiar(texto if identificador == 7 else "Ctrl+Alt+Shift+J")
        m = w.MSG()
        while GetMessageW(ctypes.byref(m), None, 0, 0) > 0:
            if m.message == 0x0312 and (m.wParam == identificador or extra and m.wParam == 8):  # WM_HOTKEY
                al_pulsar()
            elif reloj and m.message == 0x0113 and m.wParam == reloj:  # WM_TIMER
                if RegisterHotKey(None, 7, mods | 0x4000, codigo):
                    if not extra:
                        UnregisterHotKey(None, 8)
                    identificador = 7
                    KillTimer(None, reloj)
                    reloj = 0
                    if al_cambiar:
                        al_cambiar(texto)
    finally:
        if reloj:
            KillTimer(None, reloj)
        UnregisterHotKey(None, identificador)
        if extra and identificador != 8:
            UnregisterHotKey(None, 8)
