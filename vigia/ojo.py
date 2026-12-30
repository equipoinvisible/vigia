"""Los ojos: qué ventana tienes delante, una captura en PNG y el texto que Windows sabe leer de ella.

Solo usa lo que traen Windows y Python: ctypes para la captura y UI Automation (uia.ps1) para el texto.
Las capturas se escriben en %TEMP%\\vigia-ojo solo mientras el modelo las mira, y se borran al contestar.
Usa sus propias copias de user32 y gdi32: así no cambia nada en el programa que lo importe (por ejemplo, Vigía).
"""
from .idioma import t as tr
import ctypes
import os
import secrets
import struct
import subprocess
import tempfile
import time
import zlib
from ctypes import wintypes as w
from pathlib import Path

OJO = Path(tempfile.gettempdir()) / "vigia-ojo"
AQUI = Path(__file__).resolve().parent
OCULTO = getattr(subprocess, "CREATE_NO_WINDOW", 0)
TITULO_HUD = "Vigía"
IGNORAR = {"Shell_TrayWnd", "Shell_SecondaryTrayWnd", "Progman", "WorkerW", "TaskListThumbnailWnd", "ForegroundStaging",
           "MultitaskingViewFrame", "XamlExplorerHostIslandWindow", "Windows.UI.Core.CoreWindow", "NotifyIconOverflowWindow",
           "TopLevelWindowForOverflowXamlIsland"}

u32 = ctypes.WinDLL("user32", use_last_error=True)
g32 = ctypes.WinDLL("gdi32")
k32 = ctypes.WinDLL("kernel32", use_last_error=True)
dwm = ctypes.WinDLL("dwmapi")
c_int, c_void_p = ctypes.c_int, ctypes.c_void_p


class MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", w.DWORD), ("rcMonitor", w.RECT), ("rcWork", w.RECT), ("dwFlags", w.DWORD)]


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [("biSize", w.DWORD), ("biWidth", w.LONG), ("biHeight", w.LONG), ("biPlanes", w.WORD), ("biBitCount", w.WORD),
                ("biCompression", w.DWORD), ("biSizeImage", w.DWORD), ("biXPelsPerMeter", w.LONG), ("biYPelsPerMeter", w.LONG),
                ("biClrUsed", w.DWORD), ("biClrImportant", w.DWORD)]


WNDENUMPROC = ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)


def _f(dll, nombre, res, *args):
    f = getattr(dll, nombre)
    f.restype, f.argtypes = res, args
    return f


GetForegroundWindow = _f(u32, "GetForegroundWindow", w.HWND)
GetWindowTextW = _f(u32, "GetWindowTextW", c_int, w.HWND, w.LPWSTR, c_int)
GetClassNameW = _f(u32, "GetClassNameW", c_int, w.HWND, w.LPWSTR, c_int)
GetWindowThreadProcessId = _f(u32, "GetWindowThreadProcessId", w.DWORD, w.HWND, ctypes.POINTER(w.DWORD))
IsWindow = _f(u32, "IsWindow", w.BOOL, w.HWND)
IsWindowVisible = _f(u32, "IsWindowVisible", w.BOOL, w.HWND)
IsIconic = _f(u32, "IsIconic", w.BOOL, w.HWND)
GetWindowRect = _f(u32, "GetWindowRect", w.BOOL, w.HWND, ctypes.POINTER(w.RECT))
GetWindowLongW = _f(u32, "GetWindowLongW", w.LONG, w.HWND, c_int)
EnumWindows = _f(u32, "EnumWindows", w.BOOL, WNDENUMPROC, w.LPARAM)
GetDC = _f(u32, "GetDC", w.HDC, w.HWND)
ReleaseDC = _f(u32, "ReleaseDC", c_int, w.HWND, w.HDC)
PrintWindow = _f(u32, "PrintWindow", w.BOOL, w.HWND, w.HDC, w.UINT)
MonitorFromWindow = _f(u32, "MonitorFromWindow", w.HMONITOR, w.HWND, w.DWORD)
GetMonitorInfoW = _f(u32, "GetMonitorInfoW", w.BOOL, w.HMONITOR, ctypes.POINTER(MONITORINFO))
SetThreadDpiAwarenessContext = _f(u32, "SetThreadDpiAwarenessContext", c_void_p, c_void_p)
CreateCompatibleDC = _f(g32, "CreateCompatibleDC", w.HDC, w.HDC)
CreateCompatibleBitmap = _f(g32, "CreateCompatibleBitmap", w.HBITMAP, w.HDC, c_int, c_int)
SelectObject = _f(g32, "SelectObject", w.HGDIOBJ, w.HDC, w.HGDIOBJ)
DeleteObject = _f(g32, "DeleteObject", w.BOOL, w.HGDIOBJ)
DeleteDC = _f(g32, "DeleteDC", w.BOOL, w.HDC)
BitBlt = _f(g32, "BitBlt", w.BOOL, w.HDC, c_int, c_int, c_int, c_int, w.HDC, c_int, c_int, w.DWORD)
StretchBlt = _f(g32, "StretchBlt", w.BOOL, w.HDC, c_int, c_int, c_int, c_int, w.HDC, c_int, c_int, c_int, c_int, w.DWORD)
SetStretchBltMode = _f(g32, "SetStretchBltMode", c_int, w.HDC, c_int)
SetBrushOrgEx = _f(g32, "SetBrushOrgEx", w.BOOL, w.HDC, c_int, c_int, c_void_p)
GetDIBits = _f(g32, "GetDIBits", c_int, w.HDC, w.HBITMAP, w.UINT, w.UINT, c_void_p, ctypes.POINTER(BITMAPINFOHEADER), w.UINT)
DwmGetWindowAttribute = _f(dwm, "DwmGetWindowAttribute", ctypes.c_long, w.HWND, w.DWORD, c_void_p, w.DWORD)
OpenProcess = _f(k32, "OpenProcess", w.HANDLE, w.DWORD, w.BOOL, w.DWORD)
QueryFullProcessImageNameW = _f(k32, "QueryFullProcessImageNameW", w.BOOL, w.HANDLE, w.DWORD, w.LPWSTR, ctypes.POINTER(w.DWORD))
CloseHandle = _f(k32, "CloseHandle", w.BOOL, w.HANDLE)


class ErrorOjo(Exception):
    pass


class con_dpi:
    """Mientras dura, este hilo ve los píxeles reales (sin la escala de Windows). No toca al resto del programa."""

    def __enter__(self):
        self.antes = SetThreadDpiAwarenessContext(c_void_p(-4))  # PER_MONITOR_AWARE_V2
        return self

    def __exit__(self, *_):
        if self.antes:
            SetThreadDpiAwarenessContext(c_void_p(self.antes))


# ---------- Qué ventana es ----------
def titulo(h):
    b = ctypes.create_unicode_buffer(512)
    GetWindowTextW(h, b, 512)
    return b.value


def clase(h):
    b = ctypes.create_unicode_buffer(256)
    GetClassNameW(h, b, 256)
    return b.value


def pid(h):
    p = w.DWORD()
    GetWindowThreadProcessId(h, ctypes.byref(p))
    return p.value


def proceso(numero):
    h = OpenProcess(0x1000, False, numero)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return ""
    try:
        b, n = ctypes.create_unicode_buffer(1024), w.DWORD(1024)
        return Path(b.value).name if QueryFullProcessImageNameW(h, 0, b, ctypes.byref(n)) else ""
    finally:
        CloseHandle(h)


def marco(h):
    """El rectángulo visible de la ventana, sin la sombra invisible de Windows 10 y 11."""
    r = w.RECT()
    if DwmGetWindowAttribute(h, 9, ctypes.byref(r), ctypes.sizeof(r)) != 0:  # DWMWA_EXTENDED_FRAME_BOUNDS
        GetWindowRect(h, ctypes.byref(r))
    return r


def oculta(h):
    v = w.DWORD()
    return DwmGetWindowAttribute(h, 14, ctypes.byref(v), ctypes.sizeof(v)) == 0 and v.value != 0  # DWMWA_CLOAKED


def es_hud(h):
    return bool(h) and titulo(h).startswith(TITULO_HUD)


def sirve(h):
    """¿Es una ventana de verdad para mirar? No el HUD, ni la barra de tareas, ni avisos chicos, ni este mismo programa."""
    if not h or not IsWindow(h) or not IsWindowVisible(h) or oculta(h):
        return False
    if clase(h) in IGNORAR or GetWindowLongW(h, -20) & 0x80:  # GWL_EXSTYLE, WS_EX_TOOLWINDOW
        return False
    t = titulo(h)
    if not t or t.startswith(TITULO_HUD) or pid(h) == os.getpid():
        return False
    with con_dpi():
        r = marco(h)
    return r.right - r.left >= 160 and r.bottom - r.top >= 100


def objetivo():
    """La ventana que tienes delante. Si la de adelante no sirve (el HUD, un aviso), la primera que sí, de arriba hacia abajo."""
    h = GetForegroundWindow()
    if sirve(h):
        return h
    hallada = []

    def una(x, _):
        if not IsIconic(x) and sirve(x):
            hallada.append(x)
            return False
        return True

    EnumWindows(WNDENUMPROC(una), 0)
    return hallada[0] if hallada else None


def info(h):
    return {"pid": pid(h) if h else 0, "hwnd": int(h or 0), "titulo": titulo(h)[:200] if h else "", "proceso": proceso(pid(h)) if h else ""}


# ---------- La captura ----------
def _rect_monitor(h):
    m = MONITORINFO()
    m.cbSize = ctypes.sizeof(m)
    GetMonitorInfoW(MonitorFromWindow(h or GetForegroundWindow(), 2), ctypes.byref(m))  # MONITOR_DEFAULTTONEAREST
    return m.rcMonitor


def _bits(dc, bm, ancho, alto):
    bi = BITMAPINFOHEADER(ctypes.sizeof(BITMAPINFOHEADER), ancho, -alto, 1, 32, 0, 0, 0, 0, 0, 0)
    buf = ctypes.create_string_buffer(ancho * alto * 4)
    if GetDIBits(dc, bm, 0, alto, buf, ctypes.byref(bi), 0) != alto:
        raise ErrorOjo(tr("Windows no me dejó leer la captura."))
    return buf.raw


def _negra(bgra):
    muestra = bgra[0::4 * 61] + bgra[1::4 * 61] + bgra[2::4 * 61]
    return max(muestra, default=0) < 10


def _copiar(h, r, por_ventana, ancho_final, alto_final):
    """Copia el rectángulo r (de la pantalla, o de la ventana h con PrintWindow) y lo achica. Devuelve BGRA de arriba hacia abajo."""
    ancho, alto = r.right - r.left, r.bottom - r.top
    pantalla = GetDC(None)
    dc1, dc2 = CreateCompatibleDC(pantalla), CreateCompatibleDC(pantalla)
    bm1 = bm2 = None
    try:
        if por_ventana:
            wr = w.RECT()
            GetWindowRect(h, ctypes.byref(wr))
            bm1 = CreateCompatibleBitmap(pantalla, wr.right - wr.left, wr.bottom - wr.top)
            viejo1 = SelectObject(dc1, bm1)
            if not PrintWindow(h, dc1, 2):  # PW_RENDERFULLCONTENT: también navegadores y apps con aceleración
                SelectObject(dc1, viejo1)
                return None
            ox, oy = r.left - wr.left, r.top - wr.top
        else:
            bm1 = CreateCompatibleBitmap(pantalla, ancho, alto)
            viejo1 = SelectObject(dc1, bm1)
            BitBlt(dc1, 0, 0, ancho, alto, pantalla, r.left, r.top, 0x00CC0020 | 0x40000000)  # SRCCOPY | CAPTUREBLT
            ox = oy = 0
        bm2 = CreateCompatibleBitmap(pantalla, ancho_final, alto_final)
        viejo2 = SelectObject(dc2, bm2)
        SetStretchBltMode(dc2, 4)  # HALFTONE: achica sin dejar el texto ilegible
        SetBrushOrgEx(dc2, 0, 0, None)
        StretchBlt(dc2, 0, 0, ancho_final, alto_final, dc1, ox, oy, ancho, alto, 0x00CC0020)
        SelectObject(dc2, viejo2)
        SelectObject(dc1, viejo1)
        return _bits(dc2, bm2, ancho_final, alto_final)
    finally:
        for b in (bm1, bm2):
            if b:
                DeleteObject(b)
        DeleteDC(dc1), DeleteDC(dc2)
        ReleaseDC(None, pantalla)


def png(ancho, alto, bgra):
    """PNG sin dependencias: pasa BGRA a RGB y lo comprime con zlib."""
    rgb = bytearray(ancho * alto * 3)
    rgb[0::3], rgb[1::3], rgb[2::3] = bgra[2::4], bgra[1::4], bgra[0::4]
    fila = ancho * 3
    crudo = b"".join(b"\x00" + rgb[i:i + fila] for i in range(0, len(rgb), fila))

    def trozo(tipo, datos):
        return struct.pack(">I", len(datos)) + tipo + datos + struct.pack(">I", zlib.crc32(tipo + datos) & 0xFFFFFFFF)

    return (b"\x89PNG\r\n\x1a\n" + trozo(b"IHDR", struct.pack(">IIBBBBB", ancho, alto, 8, 2, 0, 0, 0)) +
            trozo(b"IDAT", zlib.compress(bytes(crudo), 6)) + trozo(b"IEND", b""))


def escritorio_virtual():
    """Origen (puede ser negativo) y tamaño en píxeles físicos."""
    with con_dpi():
        return tuple(u32.GetSystemMetrics(i) for i in (76, 77, 78, 79))


def _ocultar_hud():
    """El HUD puede mostrar el QR privado. No incluirlo en capturas de pantalla."""
    ventanas = []

    def una(h, _):
        if (IsWindowVisible(h) and not IsIconic(h) and clase(h) == "Chrome_WidgetWin_1"
                and titulo(h).startswith(TITULO_HUD + " · ") and proceso(pid(h)).lower() == "msedge.exe"):
            ventanas.append(h)
        return True

    if not EnumWindows(WNDENUMPROC(una), 0):
        raise ErrorOjo(tr("No pude comprobar el HUD."))
    if ventanas:
        mostrar = _f(u32, "ShowWindow", w.BOOL, w.HWND, c_int)
        for h in ventanas:
            mostrar(h, 6)
        time.sleep(.25)
        if any(IsWindowVisible(h) and not IsIconic(h) for h in ventanas):
            raise ErrorOjo(tr("Cierra el HUD antes de continuar."))


def capturar(h=None, pantalla=False, maximo=1600, *, virtual=False):
    """{"png", "ancho", "alto", "fuente"}. fuente es "ventana" o "pantalla" (el monitor de esa ventana)."""
    with con_dpi():
        if virtual or pantalla:
            _ocultar_hud()
        ventana = bool(h) and not (pantalla or virtual) and IsWindow(h) and not IsIconic(h)
        if not ventana and not (pantalla or virtual):
            raise ErrorOjo(tr("Activa una ventana o pide Pantalla explícitamente."))
        if virtual:
            x, y, ancho, alto = escritorio_virtual()
            r = w.RECT(x, y, x + ancho, y + alto)
        else:
            r = marco(h) if ventana else _rect_monitor(h)
        ancho, alto = r.right - r.left, r.bottom - r.top
        if ancho < 8 or alto < 8:
            raise ErrorOjo(tr("Esa ventana es demasiado chica para mirarla."))
        escala = min(1.0, maximo / ancho, maximo / alto)
        fa, fh = max(1, round(ancho * escala)), max(1, round(alto * escala))
        bgra = _copiar(h, r, ventana, fa, fh)
        fuente = "ventana" if ventana else "pantalla"
        if bgra is None or _negra(bgra):
            raise ErrorOjo(tr("No pude capturar esa vista. Revisa lo visible antes de pedir Pantalla."))
    datos = {"png": png(fa, fh, bgra), "ancho": fa, "alto": fh, "fuente": fuente}
    if virtual:
        datos["virtual"] = (x, y, ancho, alto)
    return datos


def guardar(datos_png):
    """Escribe la captura en %TEMP%\\vigia-ojo para que el modelo la lea. Quien la pide la borra al terminar."""
    OJO.mkdir(exist_ok=True)
    ruta = OJO / f"vista-{secrets.token_hex(16)}.png"
    with ruta.open("xb") as archivo:
        try:
            archivo.write(datos_png)
            archivo.flush()
        except OSError:
            archivo.close()
            ruta.unlink(missing_ok=True)
            raise
    return ruta


def limpiar():
    """Recupera restos de cierres abruptos sin tocar consultas simultáneas."""
    for f in OJO.glob("vista-*.png"):
        try:
            if time.time() - f.stat().st_mtime < 600:
                continue
            f.unlink()
        except OSError:
            pass


# ---------- El texto, con UI Automation ----------
def _uia(*args, tiempo=15, entrada=None):
    r = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(AQUI / "uia.ps1"), *args],
                       input=entrada, capture_output=True, timeout=tiempo, creationflags=OCULTO)
    if r.returncode:
        raise ErrorOjo(r.stderr.decode("utf-8", "replace").strip()[:200] or tr("UI Automation falló."))
    return r.stdout.decode("utf-8", "replace").strip()


def texto(h, maximo=6000):
    """Lo que Windows sabe leer de la ventana (botones, títulos, la página entera en un navegador). Nunca los campos de contraseña."""
    if not h:
        return ""
    try:
        return _uia("-Hwnd", str(int(h)), "-Max", str(int(maximo)))[:maximo]
    except (OSError, subprocess.TimeoutExpired, ErrorOjo):
        return ""


def escribir(h, proceso_id, texto):
    """El mismo proceso de UIA valida el destino y escribe, sin teclas ni portapapeles."""
    try:
        return _uia("-Hwnd", str(int(h)), "-Proceso", str(int(proceso_id)), "-Pegar",
                    entrada=texto.encode("utf-8"), tiempo=10) == "OK"
    except (OSError, subprocess.TimeoutExpired, ErrorOjo, ValueError):
        return False
