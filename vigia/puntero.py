"""Cursor HUD de Vigía: anillo cian sobre todos los monitores, sin bloquear clics ni aparecer en la barra de tareas.

Solo usa la biblioteca estándar de Python, tkinter y ctypes (Win32).
API segura desde cualquier hilo:
    p = Puntero()
    p.puntero(x, y)       # píxeles reales de pantalla (con DPI)
    p.pulso()             # onda al hacer clic
    p.estado("Paso 1…")   # banda inferior con "Esc para parar"
    p.mostrar_qr(url)     # muestra QR del celular (vacío para ocultar)
    p.cerrar()
"""
from __future__ import annotations

if __package__:
    from .idioma import t as tr
else:
    from idioma import t as tr
import argparse
import ctypes
import gc
import math
import queue
import sys
import threading
import time
import tkinter as tk
from ctypes import wintypes as w

# Colores del HUD (clave de transparencia poco común para evitar halos)
TRANSPARENTE = "#010203"
COLORREF_TRANSPARENTE = 0x00030201  # BGR de #010203
CIAN = "#00E5FF"
CIAN_MEDIO = "#009DB8"
CIAN_OSCURO = "#00566B"
CIAN_CLARO = "#D8FAFF"
AMBAR = "#FFB547"
FONDO_HUD = "#060F1C"
FONDO_CHIP = "#0B1B2E"
TEXTO = "#E6F4FA"
TENUE = "#89A6BC"

# Constantes Win32
GWL_EXSTYLE = -20
WS_EX_TOPMOST = 0x00000008
WS_EX_TRANSPARENT = 0x00000020
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_APPWINDOW = 0x00040000
WS_EX_LAYERED = 0x00080000
WS_EX_NOACTIVATE = 0x08000000
LWA_COLORKEY = 0x00000001
HWND_TOPMOST = w.HWND(-1)
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOACTIVATE = 0x0010
SWP_FRAMECHANGED = 0x0020
SWP_SHOWWINDOW = 0x0040
GA_ROOT = 2
SM_XVIRTUALSCREEN = 76
SM_YVIRTUALSCREEN = 77
SM_CXVIRTUALSCREEN = 78
SM_CYVIRTUALSCREEN = 79
SPI_GETWORKAREA = 0x0030
DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 = ctypes.c_void_p(-4)


def _win32():
    """Devuelve firmas Win32 aisladas en su propia instancia de user32."""
    u32 = ctypes.WinDLL("user32", use_last_error=True)

    def _f(nombre, res, *args):
        fn = getattr(u32, nombre)
        fn.restype = res
        fn.argtypes = args
        return fn

    return {
        "GetSystemMetrics": _f("GetSystemMetrics", ctypes.c_int, ctypes.c_int),
        "SystemParametersInfoW": _f("SystemParametersInfoW", w.BOOL, w.UINT, w.UINT, ctypes.c_void_p, w.UINT),
        "GetAncestor": _f("GetAncestor", w.HWND, w.HWND, w.UINT),
        "GetWindowLongW": _f("GetWindowLongW", w.LONG, w.HWND, ctypes.c_int),
        "SetWindowLongW": _f("SetWindowLongW", w.LONG, w.HWND, ctypes.c_int, w.LONG),
        "SetLayeredWindowAttributes": _f("SetLayeredWindowAttributes", w.BOOL, w.HWND, w.DWORD, w.BYTE, w.DWORD),
        "SetWindowPos": _f("SetWindowPos", w.BOOL, w.HWND, w.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, w.UINT),
        "SetThreadDpiAwarenessContext": _f("SetThreadDpiAwarenessContext", ctypes.c_void_p, ctypes.c_void_p),
    }


def _activar_dpi_hilo(api):
    try:
        api["SetThreadDpiAwarenessContext"](DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2)
    except Exception:
        pass


def _geometria_pantalla(api):
    """Devuelve (vx, vy, vw, vh) de todos los monitores y (wx, wy, ww, wh) del área de trabajo principal."""
    vx = api["GetSystemMetrics"](SM_XVIRTUALSCREEN)
    vy = api["GetSystemMetrics"](SM_YVIRTUALSCREEN)
    vw = api["GetSystemMetrics"](SM_CXVIRTUALSCREEN) or 1920
    vh = api["GetSystemMetrics"](SM_CYVIRTUALSCREEN) or 1080
    rect = w.RECT()
    if api["SystemParametersInfoW"](SPI_GETWORKAREA, 0, ctypes.byref(rect), 0):
        wx, wy = rect.left, rect.top
        ww, wh = max(320, rect.right - rect.left), max(240, rect.bottom - rect.top)
    else:
        wx, wy, ww, wh = vx, vy, vw, vh
    return (vx, vy, vw, vh), (wx, wy, ww, wh)


# -------------------- Generador QR puro en Python (ISO/IEC 18004, ECC-L, V1..V10) --------------------
# (version, bloques_g1, datos_g1, bloques_g2, datos_g2, ec_por_bloque, alineacion)
_QR_SPECS = [
    (1, 1, 19, 0, 0, 7, ()),
    (2, 1, 34, 0, 0, 10, (6, 18)),
    (3, 1, 55, 0, 0, 15, (6, 22)),
    (4, 1, 80, 0, 0, 20, (6, 26)),
    (5, 1, 108, 0, 0, 26, (6, 30)),
    (6, 2, 68, 0, 0, 18, (6, 34)),
    (7, 2, 78, 0, 0, 20, (6, 22, 38)),
    (8, 2, 97, 0, 0, 24, (6, 24, 42)),
    (9, 2, 116, 0, 0, 30, (6, 26, 46)),
    (10, 2, 68, 2, 69, 18, (6, 28, 50)),
]

_GF_EXP = [0] * 512
_GF_LOG = [0] * 256
_v = 1
for _i in range(255):
    _GF_EXP[_i] = _v
    _GF_LOG[_v] = _i
    _v <<= 1
    if _v & 0x100:
        _v ^= 0x11D
for _i in range(255, 512):
    _GF_EXP[_i] = _GF_EXP[_i - 255]


def _gf_mul(a: int, b: int) -> int:
    if a == 0 or b == 0:
        return 0
    return _GF_EXP[_GF_LOG[a] + _GF_LOG[b]]


def _rs_gen(grado: int) -> list[int]:
    poly = [1]
    for i in range(grado):
        factor = [1, _GF_EXP[i]]
        res = [0] * (len(poly) + 1)
        for j, a in enumerate(poly):
            res[j] ^= a
            res[j + 1] ^= _gf_mul(a, factor[1])
        poly = res
    return poly


def _rs_ec(datos: list[int], ec_len: int) -> list[int]:
    gen = _rs_gen(ec_len)
    reg = [0] * ec_len
    for b in datos:
        factor = b ^ reg[0]
        reg = reg[1:] + [0]
        if factor:
            for i in range(ec_len):
                reg[i] ^= _gf_mul(gen[i + 1], factor)
    return reg


def _bch_formato(mascara: int) -> int:
    # ECC-L = 01
    datos = (0b01 << 3) | mascara
    rem = datos << 10
    for i in range(4, -1, -1):
        if rem & (1 << (i + 10)):
            rem ^= 0x537 << i
    return ((datos << 10) | rem) ^ 0x5412


def _bch_version(ver: int) -> int:
    rem = ver << 12
    for i in range(5, -1, -1):
        if rem & (1 << (i + 12)):
            rem ^= 0x1F25 << i
    return (ver << 12) | rem


def _penalizacion(m: list[list[int]]) -> int:
    n = len(m)
    pen = 0
    for r in range(n):
        run_c = run_r = 1
        for c in range(1, n):
            if m[r][c] == m[r][c - 1]:
                run_r += 1
            else:
                if run_r >= 5:
                    pen += 3 + (run_r - 5)
                run_r = 1
            if m[c][r] == m[c - 1][r]:
                run_c += 1
            else:
                if run_c >= 5:
                    pen += 3 + (run_c - 5)
                run_c = 1
        if run_r >= 5:
            pen += 3 + (run_r - 5)
        if run_c >= 5:
            pen += 3 + (run_c - 5)
    for r in range(n - 1):
        for c in range(n - 1):
            v = m[r][c]
            if v == m[r][c + 1] == m[r + 1][c] == m[r + 1][c + 1]:
                pen += 3
    patron1 = [1, 0, 1, 1, 1, 0, 1, 0, 0, 0, 0]
    patron2 = [0, 0, 0, 0, 1, 0, 1, 1, 1, 0, 1]
    for r in range(n):
        fila = m[r]
        col = [m[k][r] for k in range(n)]
        for i in range(n - 10):
            if fila[i:i + 11] == patron1 or fila[i:i + 11] == patron2:
                pen += 40
            if col[i:i + 11] == patron1 or col[i:i + 11] == patron2:
                pen += 40
    oscuros = sum(sum(fila) for fila in m)
    pct = (oscuros * 100) / (n * n)
    pen += int(abs(pct - 50) // 5) * 10
    return pen


def generar_qr(texto: str) -> list[list[int]] | None:
    """Genera una matriz QR (0/1) estándar en modo byte ECC-L (versiones 1..10). Devuelve None si no cabe."""
    crudo = texto.encode("utf-8")
    spec = None
    for s in _QR_SPECS:
        ver, bg1, dg1, bg2, dg2, _ec, _al = s
        total_datos = bg1 * dg1 + bg2 * dg2
        bits_largo = 8 if ver <= 9 else 16
        capacidad_bytes = (total_datos * 8 - 4 - bits_largo) // 8
        if len(crudo) <= capacidad_bytes:
            spec = s
            break
    if spec is None:
        return None

    ver, bg1, dg1, bg2, dg2, ec_len, alineacion = spec
    total_datos = bg1 * dg1 + bg2 * dg2
    bits_largo = 8 if ver <= 9 else 16

    bits: list[int] = []

    def meter(val: int, nbits: int):
        for sh in range(nbits - 1, -1, -1):
            bits.append((val >> sh) & 1)

    meter(0b0100, 4)  # Modo byte
    meter(len(crudo), bits_largo)
    for b in crudo:
        meter(b, 8)
    cap_bits = total_datos * 8
    meter(0, min(4, cap_bits - len(bits)))
    if len(bits) % 8:
        meter(0, 8 - (len(bits) % 8))
    palabras = [
        int("".join(str(x) for x in bits[i:i + 8]), 2)
        for i in range(0, len(bits), 8)
    ]
    relleno = (0xEC, 0x11)
    idx_r = 0
    while len(palabras) < total_datos:
        palabras.append(relleno[idx_r])
        idx_r ^= 1

    bloques_datos: list[list[int]] = []
    bloques_ec: list[list[int]] = []
    pos = 0
    for _ in range(bg1):
        b = palabras[pos:pos + dg1]
        pos += dg1
        bloques_datos.append(b)
        bloques_ec.append(_rs_ec(b, ec_len))
    for _ in range(bg2):
        b = palabras[pos:pos + dg2]
        pos += dg2
        bloques_datos.append(b)
        bloques_ec.append(_rs_ec(b, ec_len))

    flujo: list[int] = []
    max_d = max(len(b) for b in bloques_datos)
    for i in range(max_d):
        for b in bloques_datos:
            if i < len(b):
                flujo.append(b[i])
    for i in range(ec_len):
        for ec in bloques_ec:
            flujo.append(ec[i])

    bitstream: list[int] = []
    for byte in flujo:
        for sh in range(7, -1, -1):
            bitstream.append((byte >> sh) & 1)

    n = 17 + 4 * ver
    base = [[0] * n for _ in range(n)]
    funcion = [[False] * n for _ in range(n)]

    def fijar(r: int, c: int, val: int):
        if 0 <= r < n and 0 <= c < n:
            base[r][c] = val
            funcion[r][c] = True

    def poner_finder(r0: int, c0: int):
        for dr in range(-1, 8):
            for dc in range(-1, 8):
                r, c = r0 + dr, c0 + dc
                if 0 <= r < n and 0 <= c < n:
                    if 0 <= dr <= 6 and 0 <= dc <= 6:
                        osc = dr in (0, 6) or dc in (0, 6) or (2 <= dr <= 4 and 2 <= dc <= 4)
                    else:
                        osc = False
                    fijar(r, c, 1 if osc else 0)

    poner_finder(0, 0)
    poner_finder(0, n - 7)
    poner_finder(n - 7, 0)

    for i in range(8, n - 8):
        fijar(6, i, 1 if i % 2 == 0 else 0)
        fijar(i, 6, 1 if i % 2 == 0 else 0)

    for r in alineacion:
        for c in alineacion:
            if funcion[r][c]:
                continue
            for dr in range(-2, 3):
                for dc in range(-2, 3):
                    osc = max(abs(dr), abs(dc)) != 1
                    fijar(r + dr, c + dc, 1 if osc else 0)

    # Reservar zonas de formato
    for i in range(9):
        if i != 6:
            fijar(8, i, 0)
            fijar(i, 8, 0)
    for i in range(8):
        fijar(8, n - 1 - i, 0)
        fijar(n - 1 - i, 8, 0)
    fijar(4 * ver + 9, 8, 1)  # Módulo oscuro fijo

    # Información de versión (V7..V10)
    if ver >= 7:
        vbits = _bch_version(ver)
        for i in range(18):
            bit = (vbits >> i) & 1
            r = i // 3
            c = n - 11 + (i % 3)
            fijar(r, c, bit)
            fijar(c, r, bit)

    # Colocar datos en zigzag
    bit_i = 0
    col = n - 1
    subiendo = True
    while col > 0:
        if col == 6:
            col -= 1
        filas = range(n - 1, -1, -1) if subiendo else range(n)
        for r in filas:
            for dc in (0, -1):
                c = col + dc
                if not funcion[r][c]:
                    base[r][c] = bitstream[bit_i] if bit_i < len(bitstream) else 0
                    bit_i += 1
        col -= 2
        subiendo = not subiendo

    mascaras = (
        lambda r, c: (r + c) % 2 == 0,
        lambda r, c: r % 2 == 0,
        lambda r, c: c % 3 == 0,
        lambda r, c: (r + c) % 3 == 0,
        lambda r, c: ((r // 2) + (c // 3)) % 2 == 0,
        lambda r, c: ((r * c) % 2) + ((r * c) % 3) == 0,
        lambda r, c: (((r * c) % 2) + ((r * c) % 3)) % 2 == 0,
        lambda r, c: (((r + c) % 2) + ((r * c) % 3)) % 2 == 0,
    )

    mejor_m = None
    mejor_pen = 10**9
    for idx, fn in enumerate(mascaras):
        cand = [fila[:] for fila in base]
        for r in range(n):
            for c in range(n):
                if not funcion[r][c] and fn(r, c):
                    cand[r][c] ^= 1
        fbits = _bch_formato(idx)
        for i in range(15):
            bit = (fbits >> i) & 1
            # Tira superior-izquierda
            if i < 6:
                cand[i][8] = bit
            elif i < 8:
                cand[i + 1][8] = bit
            else:
                cand[n - 15 + i][8] = bit
            # Tira horizontal
            if i < 8:
                cand[8][n - 1 - i] = bit
            elif i < 9:
                cand[8][15 - i] = bit
            else:
                cand[8][14 - i] = bit
        pen = _penalizacion(cand)
        if pen < mejor_pen:
            mejor_pen = pen
            mejor_m = cand

    return mejor_m


# -------------------- Ventana HUD transparente y segura entre hilos --------------------
class Puntero:
    """Superposición transparente sobre todos los monitores con anillo cian, pulsos, estado y QR."""

    def __init__(self):
        self._cola: queue.SimpleQueue = queue.SimpleQueue()
        self._cerrado = threading.Event()
        self._listo = threading.Event()
        self._error: Exception | None = None
        self._hilo = threading.Thread(target=self._correr_tk, name="VigiaPunteroHUD", daemon=True)
        self._hilo.start()
        self._listo.wait(timeout=3.0)

    def __enter__(self) -> "Puntero":
        return self

    def __exit__(self, *_):
        self.cerrar()

    def _enviar(self, cmd: str, *args) -> None:
        if not self._cerrado.is_set():
            self._cola.put((cmd, args))

    def puntero(self, x: int, y: int) -> None:
        """Mueve el anillo cian suavemente hasta (x, y) en píxeles reales de pantalla (con DPI)."""
        self._enviar("puntero", int(round(x)), int(round(y)))

    def pulso(self) -> None:
        """Dispara una onda expansiva cian en la posición actual del puntero."""
        self._enviar("pulso")

    def estado(self, texto: str) -> None:
        """Actualiza la banda inferior central de estado (incluye 'Esc para parar')."""
        self._enviar("estado", "" if texto is None else str(texto))

    def mostrar_qr(self, texto: str) -> None:
        """Muestra el QR del celular para escanear. Pasa cadena vacía para ocultarlo."""
        self._enviar("qr", "" if texto is None else str(texto))

    def cerrar(self) -> None:
        """Cierra la ventana superpuesta y detiene el hilo de Tk."""
        if not self._cerrado.is_set():
            self._cola.put(("cerrar", ()))
            self._cerrado.set()
        if self._hilo.is_alive() and threading.current_thread() is not self._hilo:
            self._hilo.join(timeout=2.5)

    # ---------- Hilo dedicado de Tk ----------
    def _correr_tk(self) -> None:
        try:
            api = _win32()
            _activar_dpi_hilo(api)
            (vx, vy, vw, vh), (wx, wy, ww, wh) = _geometria_pantalla(api)

            root = tk.Tk()
            root.title(tr("Vigía Puntero"))
            root.overrideredirect(True)
            root.configure(bg=TRANSPARENTE)
            root.attributes("-topmost", True)
            root.attributes("-transparentcolor", TRANSPARENTE)
            root.geometry(f"{vw}x{vh}{vx:+d}{vy:+d}")

            canvas = tk.Canvas(root, width=vw, height=vh, bg=TRANSPARENTE, highlightthickness=0, bd=0)
            canvas.pack(fill="both", expand=True)
            root.update_idletasks()

            hwnd = api["GetAncestor"](root.winfo_id(), GA_ROOT) or root.winfo_id()
            ex = api["GetWindowLongW"](hwnd, GWL_EXSTYLE)
            nuevo = (
                (ex & ~WS_EX_APPWINDOW)
                | WS_EX_LAYERED
                | WS_EX_TRANSPARENT
                | WS_EX_TOOLWINDOW
                | WS_EX_TOPMOST
                | WS_EX_NOACTIVATE
            )
            api["SetWindowLongW"](hwnd, GWL_EXSTYLE, nuevo)
            api["SetLayeredWindowAttributes"](hwnd, COLORREF_TRANSPARENTE, 0, LWA_COLORKEY)
            api["SetWindowPos"](
                hwnd,
                HWND_TOPMOST,
                vx,
                vy,
                vw,
                vh,
                SWP_NOACTIVATE | SWP_SHOWWINDOW | SWP_FRAMECHANGED,
            )
        except Exception as exc:
            self._error = exc
            self._cerrado.set()
            self._listo.set()
            return

        estado_ui = {
            "vx": vx,
            "vy": vy,
            "wx": wx - vx,
            "wy": wy - vy,
            "ww": ww,
            "wh": wh,
            "visible": False,
            "x": float((wx - vx) + ww // 2),
            "y": float((wy - vy) + wh // 2),
            "tx": float((wx - vx) + ww // 2),
            "ty": float((wy - vy) + wh // 2),
            "cola_x": float((wx - vx) + ww // 2),
            "cola_y": float((wy - vy) + wh // 2),
            "ang": 0.0,
            "pulsos": [],  # lista de tiempos de inicio
            "estado_txt": "",
            "estado_cambio": True,
            "qr_txt": "",
            "qr_cambio": False,
            "qr_matriz": None,
            "ultimo_top": time.monotonic(),
            "vivo": True,
        }

        def dibujar_estado():
            canvas.delete("barra")
            txt = estado_ui["estado_txt"].strip()
            if not txt:
                return
            cx = estado_ui["wx"] + estado_ui["ww"] // 2
            by = estado_ui["wy"] + estado_ui["wh"] - 44
            alerta = any(k in txt.lower() for k in ("sí", "si?", "confirm", "esperando", "aviso", "error", "approval", "waiting", "notice"))
            acento = AMBAR if alerta else CIAN

            etiqueta = txt if len(txt) <= 56 else txt[:55] + "…"
            ancho_txt = max(180, len(etiqueta) * 8 + 44)
            ancho_esc = 128
            total_w = min(estado_ui["ww"] - 40, ancho_txt + ancho_esc + 38)
            h = 44
            x0, y0 = cx - total_w // 2, by - h // 2
            x1, y1 = x0 + total_w, y0 + h

            # Marco principal del HUD inferior
            canvas.create_rectangle(x0, y0, x1, y1, fill=FONDO_HUD, outline=CIAN_OSCURO, width=1, tags="barra")
            canvas.create_rectangle(x0 + 1, y0 + 1, x1 - 1, y1 - 1, outline=acento, width=1, tags="barra")
            # Esquinas estilo HUD
            lon = 12
            for sx, sy, dx, dy in (
                (x0, y0, lon, lon),
                (x1, y0, -lon, lon),
                (x0, y1, lon, -lon),
                (x1, y1, -lon, -lon),
            ):
                canvas.create_line(sx, sy, sx + dx, sy, fill=acento, width=2, tags="barra")
                canvas.create_line(sx, sy, sx, sy + dy, fill=acento, width=2, tags="barra")

            # Punto indicador vivo
            canvas.create_oval(x0 + 14, by - 5, x0 + 24, by + 5, fill=acento, outline=CIAN_CLARO, width=1, tags="barra")
            canvas.create_text(
                x0 + 34,
                by,
                text=etiqueta,
                fill=TEXTO,
                anchor="w",
                font=("Bahnschrift SemiBold", 11),
                tags="barra",
            )
            # Separador + chip "Esc para parar"
            sep_x = x1 - ancho_esc - 16
            canvas.create_line(sep_x, y0 + 9, sep_x, y1 - 9, fill=CIAN_OSCURO, width=1, tags="barra")
            canvas.create_rectangle(
                sep_x + 10,
                y0 + 8,
                x1 - 10,
                y1 - 8,
                fill=FONDO_CHIP,
                outline=AMBAR,
                width=1,
                tags="barra",
            )
            canvas.create_text(
                (sep_x + 10 + x1 - 10) // 2,
                by,
                text=tr("Esc para parar"),
                fill=AMBAR,
                anchor="center",
                font=("Bahnschrift", 10, "bold"),
                tags="barra",
            )

        def dibujar_qr():
            canvas.delete("qr")
            txt = estado_ui["qr_txt"].strip()
            if not txt:
                return
            matriz = estado_ui["qr_matriz"]
            margen = 28
            card_w = 276
            if matriz:
                n = len(matriz)
                quiet = 3
                tam_total = n + 2 * quiet
                esc = max(3, min(7, 212 // tam_total))
                lado = tam_total * esc
                card_h = lado + 96
            else:
                lado = esc = quiet = 0
                card_h = 166
            x1 = estado_ui["wx"] + estado_ui["ww"] - margen
            y1 = estado_ui["wy"] + estado_ui["wh"] - 86
            x0 = x1 - card_w
            y0 = y1 - card_h

            canvas.create_rectangle(x0, y0, x1, y1, fill=FONDO_HUD, outline=CIAN, width=2, tags="qr")
            lon = 16
            for sx, sy, dx, dy in (
                (x0, y0, lon, lon),
                (x1, y0, -lon, lon),
                (x0, y1, lon, -lon),
                (x1, y1, -lon, -lon),
            ):
                canvas.create_line(sx, sy, sx + dx, sy, fill=CIAN_CLARO, width=2, tags="qr")
                canvas.create_line(sx, sy, sx, sy + dy, fill=CIAN_CLARO, width=2, tags="qr")

            canvas.create_text(
                (x0 + x1) // 2,
                y0 + 18,
                text=tr("J.A.R.V.I.S · CONTROL MÓVIL"),
                fill=CIAN,
                font=("Bahnschrift", 10, "bold"),
                tags="qr",
            )
            canvas.create_text(
                (x0 + x1) // 2,
                y0 + 36,
                text=tr("Escanea con la cámara del iPhone"),
                fill=TENUE,
                font=("Segoe UI", 9),
                tags="qr",
            )

            if matriz:
                qx0 = (x0 + x1 - lado) // 2
                qy0 = y0 + 52
                canvas.create_rectangle(qx0, qy0, qx0 + lado, qy0 + lado, fill="#FFFFFF", outline=CIAN_MEDIO, width=1, tags="qr")
                for r, fila in enumerate(matriz):
                    ry0 = qy0 + (r + quiet) * esc
                    for c, bit in enumerate(fila):
                        if bit:
                            cx0 = qx0 + (c + quiet) * esc
                            canvas.create_rectangle(cx0, ry0, cx0 + esc, ry0 + esc, fill="#05080F", outline="", tags="qr")
                url_y = qy0 + lado + 22
                url_mostrar = txt if len(txt) <= 36 else txt[:33] + "…"
                canvas.create_text(
                    (x0 + x1) // 2,
                    url_y,
                    text=url_mostrar,
                    fill=TEXTO,
                    font=("Consolas", 8),
                    tags="qr",
                )
            else:
                canvas.create_rectangle(x0 + 16, y0 + 56, x1 - 16, y1 - 24, fill=FONDO_CHIP, outline=AMBAR, width=1, tags="qr")
                canvas.create_text(
                    (x0 + x1) // 2,
                    (y0 + 56 + y1 - 24) // 2,
                    text=txt,
                    fill=TEXTO,
                    width=card_w - 44,
                    font=("Consolas", 11, "bold"),
                    tags="qr",
                )

        def dibujar_puntero(ahora: float):
            canvas.delete("cursor")
            if not estado_ui["visible"]:
                return
            x, y = estado_ui["x"], estado_ui["y"]
            cx, cy = estado_ui["cola_x"], estado_ui["cola_y"]
            ang = estado_ui["ang"]

            # Estela sutil al desplazarse
            dist = math.hypot(x - cx, y - cy)
            if dist > 2.5:
                canvas.create_oval(cx - 14, cy - 14, cx + 14, cy + 14, outline=CIAN_OSCURO, width=1, tags="cursor")

            # Ondas expansivas de clic
            activos = []
            pulsando = False
            for t0 in estado_ui["pulsos"]:
                dt = ahora - t0
                if dt < 0.52:
                    activos.append(t0)
                    pulsando = True
                    p = dt / 0.52
                    ease = 1.0 - (1.0 - p) ** 2
                    r1 = 14 + 50 * ease
                    col = CIAN_CLARO if p < 0.2 else (CIAN if p < 0.55 else (CIAN_MEDIO if p < 0.8 else CIAN_OSCURO))
                    w_o = 3 if p < 0.35 else (2 if p < 0.7 else 1)
                    canvas.create_oval(x - r1, y - r1, x + r1, y + r1, outline=col, width=w_o, tags="cursor")
                    if dt > 0.08:
                        p2 = min(1.0, (dt - 0.08) / 0.44)
                        r2 = 10 + 36 * (1.0 - (1.0 - p2) ** 2)
                        col2 = CIAN if p2 < 0.5 else CIAN_OSCURO
                        canvas.create_oval(x - r2, y - r2, x + r2, y + r2, outline=col2, width=1, tags="cursor")
            estado_ui["pulsos"] = activos

            # Halo técnico exterior (anillo segmentado rotatorio)
            r_ext = 28
            for k in range(4):
                inicio = (ang + k * 90) % 360
                canvas.create_arc(
                    x - r_ext,
                    y - r_ext,
                    x + r_ext,
                    y + r_ext,
                    start=inicio,
                    extent=56,
                    style="arc",
                    outline=CIAN,
                    width=2,
                    tags="cursor",
                )

            # Anillo intermedio contrarrotatorio
            r_mid = 20
            for k in range(3):
                inicio = (-ang * 1.6 + k * 120) % 360
                canvas.create_arc(
                    x - r_mid,
                    y - r_mid,
                    x + r_mid,
                    y + r_mid,
                    start=inicio,
                    extent=76,
                    style="arc",
                    outline=AMBAR if (pulsando and k == 0) else CIAN_MEDIO,
                    width=2,
                    tags="cursor",
                )

            # Marcas de retícula (4 ejes)
            tick_col = AMBAR if pulsando else CIAN_CLARO
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                canvas.create_line(
                    x + dx * 12,
                    y + dy * 12,
                    x + dx * 18,
                    y + dy * 18,
                    fill=tick_col,
                    width=2,
                    tags="cursor",
                )

            # Núcleo luminoso central
            canvas.create_oval(x - 9, y - 9, x + 9, y + 9, outline=CIAN, width=2, tags="cursor")
            canvas.create_oval(x - 3, y - 3, x + 3, y + 3, fill=CIAN_CLARO, outline=CIAN, width=1, tags="cursor")

        def tick():
            while True:
                try:
                    cmd, args = self._cola.get_nowait()
                except queue.Empty:
                    break
                if cmd == "puntero":
                    nx = float(args[0] - estado_ui["vx"])
                    ny = float(args[1] - estado_ui["vy"])
                    if not estado_ui["visible"]:
                        estado_ui["visible"] = True
                        estado_ui["x"] = estado_ui["cola_x"] = nx
                        estado_ui["y"] = estado_ui["cola_y"] = ny
                    estado_ui["tx"], estado_ui["ty"] = nx, ny
                elif cmd == "pulso":
                    estado_ui["visible"] = True
                    estado_ui["pulsos"].append(time.monotonic())
                elif cmd == "estado":
                    if args[0] != estado_ui["estado_txt"]:
                        estado_ui["estado_txt"] = args[0]
                        estado_ui["estado_cambio"] = True
                elif cmd == "qr":
                    nuevo_qr = args[0]
                    if nuevo_qr != estado_ui["qr_txt"]:
                        estado_ui["qr_txt"] = nuevo_qr
                        estado_ui["qr_matriz"] = generar_qr(nuevo_qr) if nuevo_qr.strip() else None
                        estado_ui["qr_cambio"] = True
                elif cmd == "cerrar":
                    estado_ui["vivo"] = False
                    try:
                        root.quit()
                    except tk.TclError:
                        pass
                    return

            ahora = time.monotonic()
            # Deslizamiento suave exponencial (~60 fps)
            estado_ui["x"] += (estado_ui["tx"] - estado_ui["x"]) * 0.24
            estado_ui["y"] += (estado_ui["ty"] - estado_ui["y"]) * 0.24
            estado_ui["cola_x"] += (estado_ui["x"] - estado_ui["cola_x"]) * 0.14
            estado_ui["cola_y"] += (estado_ui["y"] - estado_ui["cola_y"]) * 0.14
            estado_ui["ang"] = (estado_ui["ang"] + 2.4) % 360.0

            dibujar_puntero(ahora)
            if estado_ui["estado_cambio"]:
                estado_ui["estado_cambio"] = False
                dibujar_estado()
            if estado_ui["qr_cambio"]:
                estado_ui["qr_cambio"] = False
                dibujar_qr()

            if ahora - estado_ui["ultimo_top"] > 2.0:
                estado_ui["ultimo_top"] = ahora
                api["SetWindowPos"](
                    hwnd,
                    HWND_TOPMOST,
                    0,
                    0,
                    0,
                    0,
                    SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE,
                )

            if estado_ui["vivo"]:
                root.after(16, tick)

        self._listo.set()
        root.after(16, tick)
        try:
            root.mainloop()
        except tk.TclError:
            pass
        finally:
            try:
                root.destroy()
            except tk.TclError:
                pass
            dibujar_estado = dibujar_qr = dibujar_puntero = tick = None
            canvas = root = None
            gc.collect()
            self._cerrado.set()


def _demo() -> int:
    """Recorre 4 puntos con el anillo cian sin hacer clics reales y se cierra sola."""
    api = _win32()
    _activar_dpi_hilo(api)
    _, (wx, wy, ww, wh) = _geometria_pantalla(api)

    puntos = [
        (wx + int(ww * 0.24), wy + int(wh * 0.28), tr("Paso 1 de 4 · Ubicando ventana activa…")),
        (wx + int(ww * 0.72), wy + int(wh * 0.26), tr("Paso 2 de 4 · Revisando menú superior…")),
        (wx + int(ww * 0.64), wy + int(wh * 0.64), tr("Paso 3 de 4 · Simulando foco en botón…")),
        (wx + int(ww * 0.34), wy + int(wh * 0.56), tr("Paso 4 de 4 · Esperando tu sí")),
    ]

    with Puntero() as p:
        if p._error:
            print(tr("No se pudo abrir la superposición: {error}").format(error=p._error), file=sys.stderr)
            return 1
        p.mostrar_qr("http://192.168.1.42:8765/#token=demo-ficticio-vigia")
        for px, py, txt in puntos:
            p.estado(txt)
            p.puntero(px, py)
            time.sleep(0.55)
            p.pulso()
            time.sleep(0.45)
        p.mostrar_qr("")
        time.sleep(0.25)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=tr("Cursor HUD transparente de Vigía."))
    parser.add_argument("--demo", action="store_true", help=tr("Mueve el anillo por 4 puntos sin hacer clics y se cierra solo."))
    args = parser.parse_args(argv)
    if args.demo:
        return _demo()
    parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
