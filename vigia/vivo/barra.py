"""Barra de texto pegada al orbe y reglas puras de clics, arrastre y freno del mouse.

Todas las llamadas a tkinter viven exclusivamente en el hilo propio de Barra;
el resto del programa solo envía órdenes por una cola.
"""
from collections import deque
import ctypes as c
from ctypes import wintypes as w
import math
import queue
import threading
import time

from ..idioma import t as tr
from .. import entrada_pc as pc, ojo

FONDO = "#051629"
BORDE = "#00E5FF"
TEXTO = "#EFFFFF"
GUIA = "#759BB8"
SELECCION = "#0B4F71"
TRANSP = "#010203"
TEXTO_GUIA = "Escríbele a Vigía…"
MENSAJE_FRENO = 'Tomaste el mouse. Dime "continúa" para seguir'

ANCHO_BARRA = 360
ALTO_BARRA = 48
TAM_ORBE = 150
RADIO_ORBE = 48
MARGEN_ORBE = 8
RADIO_ESQUINA = 14
DURACION_ANIM = 0.14  # 140 ms (rango pedido: 120-160 ms)
POLL_COLA_MS = 25  # 40 veces por segundo: no se nota al escribir y pesa menos mientras juega
PASO_ANIM_MS = 16

u, k, f = ojo.u32, ojo.k32, ojo._f
P, I, U = c.c_void_p, c.c_int, c.c_uint

_afinidad = f(u, "SetWindowDisplayAffinity", I, P, U)
_posicionar = f(u, "SetWindowPos", I, P, P, I, I, I, I, U)
_set_foreground = f(u, "SetForegroundWindow", w.BOOL, w.HWND)
_bring_top = f(u, "BringWindowToTop", w.BOOL, w.HWND)
_attach_thread = f(u, "AttachThreadInput", w.BOOL, w.DWORD, w.DWORD, w.BOOL)
_hilo_actual = f(k, "GetCurrentThreadId", w.DWORD)

HWND_TOPMOST = P(-1)
SWP_SHOWWINDOW = 0x0040
SWP_NOACTIVATE = 0x0010


# ---------- Funciones y clases puras (sin ventanas ni reloj interno) ----------

def tiempo_doble_clic(ms_windows, tope_ms=350):
    """Convierte GetDoubleClickTime() (ms) a segundos, con tope de 350 ms."""
    if not ms_windows or ms_windows <= 0:
        return tope_ms / 1000.0
    return min(tope_ms, ms_windows) / 1000.0


def posicion_barra(ox, oy, area, ancho=ANCHO_BARRA, alto=ALTO_BARRA,
                   tam_orbe=TAM_ORBE, margen=MARGEN_ORBE):
    """Calcula (x, y, ancho, alto, lado) pegada al orbe y siempre dentro del monitor."""
    mx, my, mw, mh = area
    ancho_ef = min(ancho, max(80, mw))
    alto_ef = min(alto, max(32, mh))
    cx = ox + tam_orbe // 2
    cy = oy + tam_orbe // 2
    borde_der = cx + RADIO_ORBE + margen
    borde_izq = cx - RADIO_ORBE - margen
    x_der = borde_der
    x_izq = borde_izq - ancho_ef
    cabe_der = x_der >= mx and x_der + ancho_ef <= mx + mw
    cabe_izq = x_izq >= mx and x_izq + ancho_ef <= mx + mw
    espacio_der = (mx + mw) - borde_der
    espacio_izq = borde_izq - mx
    if cabe_der:
        lado, x = "derecha", x_der
    elif cabe_izq:
        lado, x = "izquierda", x_izq
    elif espacio_der >= espacio_izq:
        lado, x = "derecha", x_der
    else:
        lado, x = "izquierda", x_izq
    x = max(mx, min(mx + mw - ancho_ef, x))
    y = max(my, min(my + mh - alto_ef, cy - alto_ef // 2))
    return int(x), int(y), int(ancho_ef), int(alto_ef), lado


def rect_animacion(destino, progreso, minimo=28):
    """Interpola (x, y, ancho, alto) desde el borde pegado al orbe con suavizado ease-out."""
    x, y, ancho, alto, lado = destino
    p = max(0.0, min(1.0, float(progreso)))
    e = 1.0 - (1.0 - p) ** 3
    min_w = min(ancho, minimo)
    w_cur = round(min_w + (ancho - min_w) * e)
    x_cur = x + ancho - w_cur if lado == "izquierda" else x
    return int(x_cur), int(y), int(w_cur), int(alto)


def enviar_orden(motor, texto, espera_s=2.0, paso_s=0.01,
                 dormir=time.sleep, reloj=time.monotonic):
    """Envía una orden al motor. Si Vigía está activo, lo detiene antes y luego manda la nueva."""
    limpio = texto.strip()[:6000]
    if not limpio:
        return False
    permiso = getattr(motor, "permiso", None)
    if permiso and getattr(permiso, "texto", ""):
        if motor.orden(limpio):
            return True
    if motor.activo:
        motor.parar()
        limite = reloj() + espera_s
        while motor.activo and reloj() < limite:
            dormir(paso_s)
    return bool(motor.orden(limpio))


class EstadoBarra:
    """Reglas puras de apertura, cierre, foco y conservación del borrador de la barra."""

    def __init__(self):
        self.abierta = False
        self.texto = ""
        self.hwnd_previo = None
        self.destino = None

    def actualizar_texto(self, texto):
        self.texto = texto

    def abrir(self, ox, oy, area, hwnd_previo=None):
        if hwnd_previo:
            self.hwnd_previo = hwnd_previo
        self.destino = posicion_barra(ox, oy, area)
        self.abierta = True
        return ("abrir", self.destino, self.texto)

    def cerrar(self, restaurar_foco=True):
        if not self.abierta:
            return None
        self.abierta = False
        hwnd = self.hwnd_previo if restaurar_foco else None
        return ("cerrar", restaurar_foco, hwnd)

    def alternar(self, ox, oy, area, hwnd_previo=None):
        if self.abierta:
            return self.cerrar(restaurar_foco=True)
        return self.abrir(ox, oy, area, hwnd_previo)

    def al_arrastrar_orbe(self):
        return self.cerrar(restaurar_foco=True)

    def al_enter(self):
        if not self.abierta:
            return None
        orden = self.texto.strip()[:6000]
        self.abierta = False
        hwnd = self.hwnd_previo
        if orden:
            self.texto = ""
            return ("enviar", orden, hwnd)
        return ("cerrar", True, hwnd)

    def al_escape(self):
        return self.cerrar(restaurar_foco=True)

    def al_perder_foco(self):
        if not self.abierta:
            return None
        if self.texto.strip():
            return None
        return self.cerrar(restaurar_foco=False)

    def contiene(self, x, y):
        if not self.abierta or not self.destino:
            return False
        bx, by, bw, bh, _ = self.destino
        return bx <= x < bx + bw and by <= y < by + bh


class ControlOrbe:
    """Máquina de estados pura para clic, doble clic y arrastre del orbe."""

    def __init__(self, ventana_doble_clic=0.35, distancia_doble_clic=8.0, umbral_arrastre=4.0):
        self.ventana_doble_clic = float(ventana_doble_clic)
        self.distancia_doble_clic = float(distancia_doble_clic)
        self.umbral_arrastre = float(umbral_arrastre)
        self.presionado = None
        self.arrastrando = False
        self.pendiente = None
        self._es_doble = False

    def actualizar_ventana(self, segundos):
        self.ventana_doble_clic = float(segundos)

    def presionar(self, x, y, ox, oy, t):
        acciones = []
        self._es_doble = False
        if self.pendiente is not None:
            px, py, vence = self.pendiente
            self.pendiente = None
            if t > vence:
                acciones.append(("clic",))
            elif math.hypot(x - px, y - py) <= self.distancia_doble_clic:
                self._es_doble = True
        self.presionado = (x, y, ox, oy)
        self.arrastrando = False
        return acciones

    def mover(self, x, y, t):
        if self.presionado is None:
            return []
        x0, y0, ox0, oy0 = self.presionado
        acciones = []
        if not self.arrastrando:
            if math.hypot(x - x0, y - y0) <= self.umbral_arrastre:
                return []
            self.arrastrando = True
            self._es_doble = False
            self.pendiente = None
            acciones.append(("iniciar_arrastre",))
        acciones.append(("mover", ox0 + x - x0, oy0 + y - y0))
        return acciones

    def soltar(self, x, y, t, confirmando=False, confirmar_si=False):
        if self.presionado is None:
            return []
        self.presionado = None
        if self.arrastrando:
            self.arrastrando = False
            self._es_doble = False
            return [("fin_arrastre",)]
        if confirmando:
            self._es_doble = False
            self.pendiente = None
            return [("confirmar", bool(confirmar_si))]
        if self._es_doble:
            self._es_doble = False
            self.pendiente = None
            return [("doble_clic",)]
        self.pendiente = (x, y, t + self.ventana_doble_clic)
        return []

    def tick(self, t):
        if self.pendiente is None or self.presionado is not None:
            return []
        _, _, vence = self.pendiente
        if t >= vence:
            self.pendiente = None
            return [("clic",)]
        return []

    def clic_derecho(self):
        self.pendiente = None
        self._es_doble = False
        return [("menu",)]


class FrenoMouse:
    """Detiene la orden solo con movimiento real (>40 px netos en 250 ms) o clic físico."""

    def __init__(self, umbral_px=40.0, ventana_s=0.25):
        self.umbral_px = float(umbral_px)
        self.ventana_s = float(ventana_s)
        self._ultimo = None
        self._deltas = deque()
        self._sx = 0
        self._sy = 0

    def reiniciar(self):
        self._ultimo = None
        self._deltas.clear()
        self._sx = 0
        self._sy = 0

    def actualizar_reposo(self, x, y):
        self._deltas.clear()
        self._sx = 0
        self._sy = 0
        self._ultimo = (x, y)

    def _podar(self, t):
        limite = t - self.ventana_s
        while self._deltas and self._deltas[0][0] < limite:
            _, dx, dy = self._deltas.popleft()
            self._sx -= dx
            self._sy -= dy
        if not self._deltas:
            self._sx = 0
            self._sy = 0

    def evento(self, tipo, x, y, t, flags=0):
        """tipo es 'mover' o 'clic'. flags & 1 indica evento inyectado por Vigía."""
        if flags & 1:
            if tipo == "mover":
                self._ultimo = (x, y)
            return False
        if tipo == "clic":
            return True
        if tipo != "mover":
            return False
        self._podar(t)
        if self._ultimo is None:
            self._ultimo = (x, y)
            return False
        dx = x - self._ultimo[0]
        dy = y - self._ultimo[1]
        self._ultimo = (x, y)
        if dx == 0 and dy == 0:
            return False
        self._deltas.append((t, dx, dy))
        self._sx += dx
        self._sy += dy
        return math.hypot(self._sx, self._sy) > self.umbral_px


# ---------- Auxiliares Win32 y dibujo ----------

def _puntos_redondeado(x1, y1, x2, y2, r):
    r = min(r, max(0.0, (x2 - x1) / 2.0), max(0.0, (y2 - y1) / 2.0))
    return [
        x1 + r, y1, x1 + r, y1,
        x2 - r, y1, x2 - r, y1,
        x2, y1,
        x2, y1 + r, x2, y1 + r,
        x2, y2 - r, x2, y2 - r,
        x2, y2,
        x2 - r, y2, x2 - r, y2,
        x1 + r, y2, x1 + r, y2,
        x1, y2,
        x1, y2 - r, x1, y2 - r,
        x1, y1 + r, x1, y1 + r,
        x1, y1,
    ]


def _foco_ventana(hwnd):
    if not hwnd or not ojo.IsWindow(hwnd):
        return False
    if ojo.GetForegroundWindow() == hwnd:
        return True
    if _set_foreground(hwnd):
        return True
    actual = ojo.GetForegroundWindow()
    if not actual:
        return False
    t_actual = ojo.GetWindowThreadProcessId(actual, None)
    t_yo = _hilo_actual()
    if t_actual and t_actual != t_yo and _attach_thread(t_yo, t_actual, True):
        try:
            _bring_top(hwnd)
            return bool(_set_foreground(hwnd))
        finally:
            _attach_thread(t_yo, t_actual, False)
    return False


# ---------- Ventana tkinter persistente en hilo propio ----------

class Barra:
    """Barra de una línea en su propio hilo tkinter. Se crea una vez y se muestra/oculta por cola."""

    def __init__(self, al_enviar, permitir_grabacion=False, iniciar=True):
        self._al_enviar = al_enviar
        self._grabar = bool(permitir_grabacion)
        self._cola = queue.SimpleQueue()
        self._lock = threading.Lock()
        self._abierta = False
        self._rect = None
        self._hwnd = None
        self._listo = threading.Event()
        self._error = None
        self._hilo = None
        # Estado tocado únicamente dentro del hilo tkinter:
        self._estado = EstadoBarra()
        self._raiz = None
        self._canvas = None
        self._campo = None
        self._var = None
        self._id_fondo = None
        self._id_campo = None
        self._id_guia = None
        self._anim_id = None
        self._anim_inicio = 0.0
        self._foco_id = None
        self._gracia_foco = 0.0
        if iniciar:
            self.iniciar()

    # ---- Interfaz segura para otros hilos (NUNCA llama a tkinter) ----

    def iniciar(self, timeout=5.0):
        if self._hilo is not None:
            return
        self._hilo = threading.Thread(target=self._bucle_tk, name="VigiaBarraTk", daemon=True)
        self._hilo.start()
        self._listo.wait(timeout)
        if self._error is not None:
            raise self._error

    @property
    def abierta(self):
        with self._lock:
            return self._abierta

    @property
    def hwnd(self):
        with self._lock:
            return self._hwnd

    def contiene(self, x, y):
        with self._lock:
            if not self._abierta or not self._rect:
                return False
            bx, by, bw, bh = self._rect
            return bx <= x < bx + bw and by <= y < by + bh

    def abrir(self, ox, oy, area, hwnd_previo=None):
        self._cola.put(("abrir", ox, oy, area, hwnd_previo))

    def cerrar(self, restaurar_foco=True):
        self._cola.put(("cerrar", bool(restaurar_foco)))

    def alternar(self, ox, oy, area, hwnd_previo=None):
        self._cola.put(("alternar", ox, oy, area, hwnd_previo))

    def al_arrastrar_orbe(self):
        self._cola.put(("arrastre",))

    def permitir_grabacion(self, si):
        self._cola.put(("grabar", bool(si)))

    def detener(self):
        self._cola.put(("salir",))
        if self._hilo and self._hilo.is_alive() and threading.current_thread() is not self._hilo:
            self._hilo.join(timeout=1.5)

    # ---- Métodos exclusivos del hilo tkinter ----

    def _bucle_tk(self):
        import tkinter as tk
        try:
            with ojo.con_dpi():
                self._construir_ui(tk)
                self._listo.set()
                self._raiz.after(POLL_COLA_MS, self._procesar_cola)
                self._raiz.mainloop()
        except Exception as e:
            self._error = e
            self._listo.set()

    def _construir_ui(self, tk):
        raiz = tk.Tk()
        raiz.withdraw()
        raiz.overrideredirect(True)
        raiz.attributes("-topmost", True)
        raiz.configure(bg=TRANSP)
        try:
            raiz.wm_attributes("-transparentcolor", TRANSP)
        except tk.TclError:
            pass
        raiz.geometry(f"{ANCHO_BARRA}x{ALTO_BARRA}+0+0")

        canvas = tk.Canvas(raiz, width=ANCHO_BARRA, height=ALTO_BARRA,
                           bg=TRANSP, highlightthickness=0, bd=0)
        canvas.pack(fill="both", expand=True)

        var = tk.StringVar(master=raiz, value="")
        campo = tk.Entry(
            canvas, textvariable=var, font=("Segoe UI", 14),
            bg=FONDO, fg=TEXTO, insertbackground=BORDE,
            selectbackground=SELECCION, selectforeground=TEXTO,
            relief="flat", bd=0, highlightthickness=0,
        )
        guia = tk.Label(
            canvas, text=tr(TEXTO_GUIA), font=("Segoe UI", 14),
            bg=FONDO, fg=GUIA, bd=0, highlightthickness=0, anchor="w", cursor="xterm",
        )

        self._raiz = raiz
        self._canvas = canvas
        self._campo = campo
        self._var = var

        self._id_fondo = canvas.create_polygon(
            _puntos_redondeado(1, 1, ANCHO_BARRA - 2, ALTO_BARRA - 2, RADIO_ESQUINA),
            smooth=True, fill=FONDO, outline=BORDE, width=2,
        )
        self._id_campo = canvas.create_window(
            14, ALTO_BARRA // 2, anchor="w", window=campo,
            width=ANCHO_BARRA - 28, height=ALTO_BARRA - 14,
        )
        self._id_guia = canvas.create_window(
            17, ALTO_BARRA // 2, anchor="w", window=guia,
            width=ANCHO_BARRA - 32, height=ALTO_BARRA - 16,
        )

        var.trace_add("write", self._al_cambiar_texto)
        guia.bind("<Button-1>", lambda _e: self._campo.focus_force())
        canvas.bind("<Button-1>", lambda _e: self._campo.focus_force())
        campo.bind("<Return>", self._al_enter)
        campo.bind("<Escape>", self._al_escape)
        raiz.bind("<Escape>", self._al_escape)
        raiz.bind("<FocusOut>", self._al_foco_fuera)

        raiz.update_idletasks()
        hwnd = pc._raiz(campo.winfo_id(), 2)
        with self._lock:
            self._hwnd = hwnd
        self._aplicar_afinidad(self._grabar)

    def _aplicar_afinidad(self, permitir):
        self._grabar = bool(permitir)
        if self._hwnd:
            _afinidad(self._hwnd, 0 if self._grabar else 17)

    def _dibujar_tamano(self, ancho, alto):
        self._canvas.configure(width=ancho, height=alto)
        self._canvas.coords(
            self._id_fondo,
            *_puntos_redondeado(1, 1, ancho - 2, alto - 2, RADIO_ESQUINA),
        )
        pad = 14
        ancho_campo = max(1, ancho - 2 * pad)
        self._canvas.coords(self._id_campo, pad, alto // 2)
        self._canvas.itemconfigure(self._id_campo, width=ancho_campo, height=max(1, alto - 14))
        self._canvas.coords(self._id_guia, pad + 3, alto // 2)
        self._canvas.itemconfigure(self._id_guia, width=max(1, ancho_campo - 4), height=max(1, alto - 16))
        self._actualizar_guia(ancho)

    def _actualizar_guia(self, ancho_actual=None):
        texto = self._var.get()
        mostrar = (texto == "") and (ancho_actual is None or ancho_actual >= 90)
        self._canvas.itemconfigure(self._id_guia, state="normal" if mostrar else "hidden")

    def _al_cambiar_texto(self, *_):
        self._estado.actualizar_texto(self._var.get())
        self._actualizar_guia()

    def _cancelar_anim(self):
        if self._anim_id is not None:
            try:
                self._raiz.after_cancel(self._anim_id)
            except Exception:
                pass
            self._anim_id = None

    def _cancelar_foco_check(self):
        if self._foco_id is not None:
            try:
                self._raiz.after_cancel(self._foco_id)
            except Exception:
                pass
            self._foco_id = None

    def _mostrar_tk(self, destino):
        self._cancelar_anim()
        self._cancelar_foco_check()
        self._aplicar_afinidad(self._grabar)
        self._anim_inicio = time.monotonic()
        self._gracia_foco = self._anim_inicio + DURACION_ANIM + 0.06
        x0, y0, w0, h0 = rect_animacion(destino, 0.0)
        self._dibujar_tamano(w0, h0)
        self._raiz.update_idletasks()
        if self._hwnd:
            _posicionar(self._hwnd, HWND_TOPMOST, x0, y0, w0, h0, SWP_NOACTIVATE)
        self._raiz.deiconify()
        if self._hwnd:
            _posicionar(self._hwnd, HWND_TOPMOST, x0, y0, w0, h0, SWP_SHOWWINDOW)
            _foco_ventana(self._hwnd)
        self._raiz.lift()
        self._campo.focus_force()
        self._campo.icursor("end")
        with self._lock:
            self._abierta = True
            self._rect = destino[:4]
        self._anim_id = self._raiz.after(PASO_ANIM_MS, self._animar_paso)

    def _animar_paso(self):
        self._anim_id = None
        if not self._estado.abierta or not self._estado.destino:
            return
        progreso = (time.monotonic() - self._anim_inicio) / DURACION_ANIM
        x, y, ancho, alto = rect_animacion(self._estado.destino, progreso)
        self._dibujar_tamano(ancho, alto)
        if self._hwnd:
            _posicionar(self._hwnd, HWND_TOPMOST, x, y, ancho, alto, SWP_NOACTIVATE)
        if progreso < 1.0:
            self._anim_id = self._raiz.after(PASO_ANIM_MS, self._animar_paso)
        else:
            self._actualizar_guia(ancho)

    def _ocultar_tk(self, restaurar_foco, hwnd_previo):
        self._cancelar_anim()
        self._cancelar_foco_check()
        tenia_foco = bool(self._hwnd and ojo.GetForegroundWindow() == self._hwnd)
        self._raiz.withdraw()
        with self._lock:
            self._abierta = False
            self._rect = None
        if restaurar_foco and tenia_foco and hwnd_previo and hwnd_previo != self._hwnd:
            _foco_ventana(hwnd_previo)

    def _al_enter(self, _ev=None):
        self._estado.actualizar_texto(self._var.get())
        accion = self._estado.al_enter()
        if not accion:
            return "break"
        if accion[0] == "enviar":
            _, orden, hwnd_previo = accion
            self._var.set("")
            self._ocultar_tk(True, hwnd_previo)
            self._al_enviar(orden)
        else:
            _, restaurar, hwnd_previo = accion
            self._ocultar_tk(restaurar, hwnd_previo)
        return "break"

    def _al_escape(self, _ev=None):
        self._estado.actualizar_texto(self._var.get())
        accion = self._estado.al_escape()
        if accion:
            _, restaurar, hwnd_previo = accion
            self._ocultar_tk(restaurar, hwnd_previo)
        return "break"

    def _al_foco_fuera(self, _ev=None):
        if not self._estado.abierta or time.monotonic() < self._gracia_foco:
            return
        self._cancelar_foco_check()
        self._foco_id = self._raiz.after(30, self._verificar_foco_fuera)

    def _verificar_foco_fuera(self):
        self._foco_id = None
        if not self._estado.abierta or time.monotonic() < self._gracia_foco:
            return
        if self._hwnd and ojo.GetForegroundWindow() == self._hwnd:
            return
        if self._raiz.focus_get() is not None:
            return
        self._estado.actualizar_texto(self._var.get())
        accion = self._estado.al_perder_foco()
        if accion:
            _, restaurar, hwnd_previo = accion
            self._ocultar_tk(restaurar, hwnd_previo)

    def _procesar_cola(self):
        salir = False
        while True:
            try:
                cmd = self._cola.get_nowait()
            except queue.Empty:
                break
            op = cmd[0]
            if op == "salir":
                salir = True
                break
            elif op == "grabar":
                self._aplicar_afinidad(cmd[1])
            elif op == "abrir":
                _, ox, oy, area, hwnd_previo = cmd
                previo = hwnd_previo if hwnd_previo != self._hwnd else None
                accion = self._estado.abrir(ox, oy, area, previo)
                self._mostrar_tk(accion[1])
            elif op == "alternar":
                _, ox, oy, area, hwnd_previo = cmd
                previo = hwnd_previo if hwnd_previo != self._hwnd else None
                accion = self._estado.alternar(ox, oy, area, previo)
                if accion and accion[0] == "abrir":
                    self._mostrar_tk(accion[1])
                elif accion and accion[0] == "cerrar":
                    self._ocultar_tk(accion[1], accion[2])
            elif op == "cerrar":
                accion = self._estado.cerrar(restaurar_foco=cmd[1])
                if accion:
                    self._ocultar_tk(accion[1], accion[2])
            elif op == "arrastre":
                accion = self._estado.al_arrastrar_orbe()
                if accion:
                    self._ocultar_tk(accion[1], accion[2])
        if salir:
            self._cancelar_anim()
            self._cancelar_foco_check()
            with self._lock:
                self._abierta = False
                self._rect = None
            self._raiz.destroy()
            return
        self._raiz.after(POLL_COLA_MS, self._procesar_cola)
