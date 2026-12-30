"""Última imagen del monitor bajo el puntero, en píxeles físicos y solo en RAM."""
from ..idioma import t as tr
import ctypes as c
from ctypes import wintypes as w
from dataclasses import dataclass, replace
import unicodedata
import threading
import time

from .. import ajustes, entrada_pc as pc, ojo
from .graficos import jpeg, Superficie, dib, P
from .sesion import hilo
from .mouse import PROTEGIDO

try:
    import numpy as np
except ImportError:
    np = None


@dataclass(frozen=True)
class Foto:
    datos: bytes
    rect: tuple
    ancho: int
    alto: int
    muestra: bytes = b""
    controles: tuple = ()
    fina: bytes = b""

    def zona(self,v):
        x,y,a,b = v
        if x+a>self.ancho or y+b>self.alto:
            raise pc.Bloqueado(tr("Punto fuera de la captura."))
        i,j = self.punto((x,y))
        d,f = self.punto((x+a,y+b),False)
        return i,j,d-i,f-j

    def con_controles(self,lista):
        i,j,w,h = self.rect
        visibles = []
        for d in lista[:80]:
            x,y,a,b = d["rect"]
            px,py = x+a//2,y+b//2
            if a>0 and b>0 and i<=px<i+w and j<=py<j+h and d.get("uid"):
                visibles.append(dict(d,centro=(px,py),imagen=((px-i)*self.ancho//w,(py-j)*self.alto//h),
                                     nombre=limpio(d["nombre"])[:60]))
        return replace(self,controles=tuple(visibles))

    def listado(self):
        return "\n".join(f"#{n} {d['tipo']} «{d['nombre']}» {d['imagen'][0]},{d['imagen'][1]}"
                         for n,d in enumerate(self.controles,1))

    def punto(self, par, estricto=True):
        x,y = par
        if estricto and not (0 <= x < self.ancho and 0 <= y < self.alto):
            raise pc.Bloqueado(tr("Punto fuera de la captura."))
        izq,arriba,w,h = self.rect
        return izq+x*w//self.ancho, arriba+y*h//self.alto


def monitor(punto, trabajo=False):
    m = ojo.MONITORINFO(c.sizeof(ojo.MONITORINFO))
    if not ojo.GetMonitorInfoW(pc._monitor(w.POINT(*punto), 2), c.byref(m)):
        raise pc.Bloqueado(tr("No encuentro el monitor."))
    r = m.rcWork if trabajo else m.rcMonitor
    return r.left, r.top, r.right-r.left, r.bottom-r.top


def limpio(s):
    return " ".join("".join(" " if unicodedata.category(ch).startswith("C") else ch
                            for ch in s).split())


_usuario = c.WinDLL("user32",use_last_error=True)
_gdi = c.WinDLL("gdi32")
_enum = c.WINFUNCTYPE(w.BOOL,w.HWND,w.LPARAM)
_usuario.EnumWindows.argtypes = [_enum,w.LPARAM]
_usuario.IsWindowVisible.argtypes = _usuario.IsIconic.argtypes = [w.HWND]
_usuario.GetWindowRect.argtypes = [w.HWND,c.POINTER(w.RECT)]
_gdi.PatBlt.argtypes = [w.HDC,c.c_int,c.c_int,c.c_int,c.c_int,w.DWORD]
_gdi.SaveDC.argtypes = [w.HDC]
_gdi.RestoreDC.argtypes = [w.HDC,c.c_int]
_gdi.ExcludeClipRect.argtypes = [w.HDC,c.c_int,c.c_int,c.c_int,c.c_int]
# Una ventana por capas, transparente o sin superficie propia puede dejar ver lo de atrás.
_TRASLUCIDA = 0x80000|0x20|0x200000
_procesos = {}


def ventanas_visibles():
    ventanas = []
    @_enum
    def agregar(h,_):
        r = w.RECT()
        if (_usuario.IsWindowVisible(h) and not _usuario.IsIconic(h)
                and _usuario.GetWindowRect(h,c.byref(r))):
            ventanas.append((h,r.left,r.top,r.right,r.bottom))
        return True
    if not _usuario.EnumWindows(agregar,0):
        raise pc.Bloqueado(tr("No identifico la ventana."))
    return ventanas


def cubre(h):
    """Lo que esta ventana tapa seguro, sin su sombra. Si puede dejar ver lo de atrás, nada."""
    if ojo.GetWindowLongW(h,-20) & _TRASLUCIDA:
        return None
    r = ojo.marco(h)
    return r.left,r.top,r.right,r.bottom


def tapar(dc,rect,ancho,alto):
    """Pinta de negro solo lo que se ve de una ventana protegida. Windows las lista de adelante hacia atrás."""
    x,y,w0,h0 = rect
    encima = []
    ahora = time.monotonic()
    if len(_procesos)>512:
        _procesos.clear()
    for h,i,j,d,f in ventanas_visibles():
        if i>=x+w0 or d<=x or j>=y+h0 or f<=y or ojo.oculta(h):
            continue
        pid = ojo.pid(h)
        vence,nombre = _procesos.get(pid,(0,""))
        if vence<=ahora:
            nombre = ojo.proceso(pid) if pid else ""
            _procesos[pid] = ahora+2,nombre
        if nombre and not PROTEGIDO.search((nombre+" "+ojo.clase(h)).lower()):
            delante = cubre(h)
            if delante:
                encima.append(delante)
            continue
        izq,arr = (i-x)*ancho//w0,(j-y)*alto//h0
        der,ab = -((x-d)*ancho//w0),-((y-f)*alto//h0)
        guardado = _gdi.SaveDC(dc)
        try:
            for a,b,e,g in encima:  # Redondeo hacia adentro: ante la duda, se tapa de más.
                _gdi.ExcludeClipRect(dc,-((x-a)*ancho//w0),-((y-b)*alto//h0),(e-x)*ancho//w0,(g-y)*alto//h0)
            if not guardado or not _gdi.PatBlt(dc,izq,arr,der-izq,ab-arr,0x00000042):  # BLACKNESS
                raise pc.Bloqueado(tr("No se pudo proteger la captura."))
        finally:
            _gdi.RestoreDC(dc,-1)


def tomar(rect=None):
    rect = rect or monitor(pc.cursor())
    x,y,w0,h0 = rect
    factor = min(1,1366/max(w0,h0))
    ancho,alto = max(1,round(w0*factor)),max(1,round(h0*factor))
    # Copia directa a un DIB del tamaño de envío. Evita leer una segunda superficie 4K.
    pantalla = ojo.GetDC(None)
    if not pantalla:
        raise pc.Bloqueado(tr("No se pudo leer el monitor."))
    dc = ojo.CreateCompatibleDC(pantalla)
    bi = ojo.BITMAPINFOHEADER(40,ancho,-alto,1,32)
    bits = P()
    bm = dib(dc,c.byref(bi),0,c.byref(bits),None,0)
    viejo = ojo.SelectObject(dc,bm)
    try:
        ojo.SetStretchBltMode(dc,3)  # COLORONCOLOR
        if not bm or not viejo or not ojo.StretchBlt(dc,0,0,ancho,alto,pantalla,x,y,w0,h0,0x00CC0020):
            raise pc.Bloqueado(tr("No se pudo capturar el monitor."))
        tapar(dc,rect,ancho,alto)
        ojo.g32.GdiFlush()
        paso = max(1,ancho//80)*4
        muestra = b"".join(c.string_at(bits.value+4*ancho*i,ancho*4)[1::paso]
                           for i in range(0,alto,max(1,alto//45)))
        fina = b"".join(c.string_at(bits.value+4*ancho*i,ancho*4)[1::16] for i in range(0,alto,4))
        return Foto(jpeg(ancho,alto,bits),rect,ancho,alto,muestra,fina=fina)
    finally:
        ojo.SelectObject(dc,viejo)
        ojo.DeleteObject(bm)
        ojo.DeleteDC(dc)
        ojo.ReleaseDC(None,pantalla)


def inventada(rect=(0,0,1280,720)):
    with Superficie(1280,720) as s:
        s.limpiar(0x081A32,255)
        s.texto(80,85,tr("Proyecto Aurora"),52)
        s.texto(80,190,tr("Revisar el boceto y elegir un color"),28)
        s.texto(880,505,tr("Guardar"),30)
        return Foto(jpeg(1280,720,s.bits),rect,1280,720,b"demo")


def quieta(a,b):
    if a.rect != b.rect or len(a.muestra) != len(b.muestra):
        return False
    if np is not None:
        dif = np.frombuffer(a.muestra,"u1").astype("i2") - np.frombuffer(b.muestra,"u1")
        return np.count_nonzero(abs(dif)>12) <= len(dif)*.005
    return sum(abs(i-j)>12 for i,j in zip(a.muestra,b.muestra)) <= len(b.muestra)*.005


def sin_cambio(a,b):
    """Más fina que quieta: una palabra corta o una casilla sí cuentan; el cursor que parpadea, no."""
    if a.rect != b.rect or not a.fina or len(a.fina) != len(b.fina):
        return quieta(a,b)
    if np is not None:
        dif = np.frombuffer(a.fina,"u1").astype("i2") - np.frombuffer(b.fina,"u1")
        return np.count_nonzero(abs(dif)>24) < 10
    return sum(abs(i-j)>24 for i,j in zip(a.fina,b.fina)) < 10


class Captura:
    def __init__(self, fuente=tomar):
        self.fuente = fuente
        self.cv = threading.Condition()
        self.motivos = set()
        self.ultima = None
        self.instante = 0
        self.fallo = ""
        self.cerrada = False
        self.recorte = None
        self.generacion = 0
        hilo(self.bucle)

    def zona(self,rect):
        with self.cv:
            if rect != self.recorte:
                self.recorte = rect
                self.generacion += 1
                self.ultima,self.instante = None,0
                self.cv.notify_all()

    def activar(self, motivo, si):
        with self.cv:
            if si:
                self.motivos.add(motivo)
            else:
                self.motivos.discard(motivo)
            if not self.motivos:
                # Sin foto guardada tampoco hay instante: la próxima orden espera una nueva.
                self.ultima,self.instante,self.fallo = None,0,""
                self.generacion += 1
            self.cv.notify_all()

    def cerrar(self):
        with self.cv:
            self.cerrada = True
            self.cv.notify_all()

    def bucle(self):
        with ojo.con_dpi():
            while True:
                with self.cv:
                    self.cv.wait_for(lambda:self.motivos or self.cerrada)
                    if self.cerrada:
                        return
                    gen,rect = self.generacion,self.recorte
                inicio = time.monotonic()
                fallo = ""
                try:
                    foto = self.fuente(rect) if rect else self.fuente()
                except Exception as e:
                    foto,fallo = None,f"{type(e).__name__}: {e}"
                with self.cv:
                    if gen == self.generacion:
                        self.ultima,self.instante,self.fallo = foto,inicio,fallo
                        self.cv.notify_all()
                    self.cv.wait_for(lambda:self.cerrada or gen != self.generacion,
                                     max(0,.25-time.monotonic()+inicio))

    def obtener(self, parar, estable=False):
        fin = time.monotonic()+1.2
        desde = time.monotonic() if estable else 0
        anterior = None
        with self.cv:
            while not parar.is_set() and time.monotonic()<fin:
                if self.instante>desde:
                    desde = self.instante
                    # Un fallo suelto (cambio de resolución, aviso de Windows) se reintenta hasta el límite.
                    if self.ultima:
                        if not estable or (anterior and quieta(anterior,self.ultima)):
                            return self.ultima
                        anterior = self.ultima
                self.cv.wait(.025)
            fallo = self.fallo
        if parar.is_set():
            raise pc.Bloqueado(tr("Captura interrumpida."))
        if anterior:
            return anterior
        ajustes.registro(f"captura sin foto: {fallo or 'no llegó a tiempo'}")
        raise pc.Bloqueado(tr("Windows no me dejó leer la pantalla. Dímelo otra vez."))
