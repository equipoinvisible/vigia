"""Superficies premultiplicadas BGRA para Windows y codificación GDI+ en memoria."""
from ..idioma import t as tr
import ctypes as c
import uuid
from ctypes import wintypes as w

from .. import ojo

P, F, I, U, ref = c.c_void_p, c.c_float, c.c_int, c.c_uint, c.byref
gd = c.WinDLL("gdiplus")
ole = c.OleDLL("ole32")


class Inicio(c.Structure):
    _fields_ = [("version", U), ("callback", P), ("hilo", I), ("codecs", I)]


class Calidad(c.Structure):
    _fields_ = [("n", U), ("guid", c.c_byte * 16), ("cuantos", U), ("tipo", U), ("valor", P)]


def guid(s):
    return (c.c_byte * 16).from_buffer_copy(uuid.UUID(s).bytes_le)


def comprobar(estado):
    if estado:
        raise OSError(tr("GDI+ devolvió {estado}").format(estado=estado))


token = P()
comprobar(gd.GdiplusStartup(ref(token), ref(Inicio(1)), None))
lock = ojo._f(ojo.k32, "GlobalLock", P, P)
unlock = ojo._f(ojo.k32, "GlobalUnlock", I, P)
dib = ojo._f(ojo.g32, "CreateDIBSection", P, P, P, U, c.POINTER(P), P, U)


def codificar(bitmap, jpeg=False):
    flujo, handle = P(), P()
    ole.CreateStreamOnHGlobal(None, True, ref(flujo))
    tabla = c.cast(flujo, c.POINTER(c.POINTER(P))).contents
    try:
        calidad = U(80)
        opciones = Calidad(1, guid("1d5be4b5-fa4a-452d-9cdd-5db35105e7eb"), 1, 4,
                           c.cast(ref(calidad), P))
        codec = guid(("557cf401" if jpeg else "557cf406") + "-1a04-11d3-9a73-0000f81ef32e")
        comprobar(gd.GdipSaveImageToStream(bitmap, flujo, ref(codec), ref(opciones) if jpeg else None))
        ole.GetHGlobalFromStream(flujo, ref(handle))
        largo = c.c_ulonglong()
        seek = c.WINFUNCTYPE(I, P, c.c_longlong, U, P)(tabla[5])
        comprobar(seek(flujo, 0, 2, ref(largo)))
        datos = lock(handle)
        if not datos:
            raise OSError(tr("No pude leer la imagen."))
        try:
            return c.string_at(datos, largo.value)
        finally:
            unlock(handle)
    finally:
        c.WINFUNCTYPE(U, P)(tabla[2])(flujo)


def jpeg(ancho, alto, datos):
    b = P()
    comprobar(gd.GdipCreateBitmapFromScan0(ancho, alto, ancho*4, 0x22009, datos, ref(b)))
    try:
        return codificar(b, True)
    finally:
        gd.GdipDisposeImage(b)


def tinta(rgb, a=255):
    return U((max(0, min(255, int(a))) << 24) | rgb)


class Superficie:
    def __init__(self, ancho, alto, escala=1):
        self.w, self.h = ancho*escala, alto*escala
        self.dc = ojo.CreateCompatibleDC(None)
        self.bits, self.im, self.g, self.fuente = P(), P(), P(), P()
        bi = ojo.BITMAPINFOHEADER(40, self.w, -self.h, 1, 32)
        self.bm = dib(self.dc, ref(bi), 0, ref(self.bits), None, 0)
        if not self.bm:
            raise OSError(tr("Sin superficie de dibujo."))
        self.viejo = ojo.SelectObject(self.dc, self.bm)
        comprobar(gd.GdipCreateBitmapFromScan0(self.w, self.h, self.w*4, 0xE200B, self.bits, ref(self.im)))
        comprobar(gd.GdipGetImageGraphicsContext(self.im, ref(self.g)))
        gd.GdipSetSmoothingMode(self.g, 4)
        gd.GdipScaleWorldTransform(self.g, F(escala), F(escala), 0)
        comprobar(gd.GdipCreateFontFamilyFromName("Segoe UI", None, ref(self.fuente)))
        self.pluma, self.pincel = P(), P()
        gd.GdipCreatePen1(0, F(1), 0, ref(self.pluma))
        gd.GdipSetPenLineJoin(self.pluma, 2)
        gd.GdipSetPenLineCap197819(self.pluma, 2, 2, 0)
        gd.GdipCreateSolidFill(0, ref(self.pincel))

    def __enter__(self):
        return self

    def __exit__(self, *_):
        gd.GdipDeleteBrush(self.pincel)
        gd.GdipDeletePen(self.pluma)
        gd.GdipDeleteFontFamily(self.fuente)
        gd.GdipDeleteGraphics(self.g)
        gd.GdipDisposeImage(self.im)
        ojo.SelectObject(self.dc, self.viejo)
        ojo.DeleteObject(self.bm)
        ojo.DeleteDC(self.dc)

    def limpiar(self, color=0, alfa=0):
        gd.GdipGraphicsClear(self.g, tinta(color, alfa))

    def png(self):
        gd.GdipFlush(self.g, 1)
        return codificar(self.im)

    def pen(self, color, ancho, alfa):
        gd.GdipSetPenColor(self.pluma, tinta(color, alfa))
        gd.GdipSetPenWidth(self.pluma, F(ancho))
        return self.pluma

    def brush(self, color, alfa):
        gd.GdipSetSolidFillColor(self.pincel, tinta(color, alfa))
        return self.pincel

    def disco(self, x, y, r, color, alfa=255):
        gd.GdipFillEllipse(self.g, self.brush(color, alfa), F(x-r), F(y-r), F(2*r), F(2*r))

    def luz(self, x, y, r, color, alfa):
        ruta, b = P(), P()
        gd.GdipCreatePath(0, ref(ruta))
        gd.GdipAddPathEllipse(ruta, F(x-r), F(y-r), F(2*r), F(2*r))
        gd.GdipCreatePathGradientFromPath(ruta, ref(b))
        gd.GdipSetPathGradientCenterColor(b, tinta(color, alfa))
        gd.GdipSetPathGradientSurroundColorsWithCount(b, ref(tinta(color, 0)), ref(I(1)))
        gd.GdipFillPath(self.g, b, ruta)
        gd.GdipDeleteBrush(b)
        gd.GdipDeletePath(ruta)

    def arco(self, x, y, r, inicio, grados, color, ancho=1, alfa=255):
        gd.GdipDrawArc(self.g, self.pen(color, ancho, alfa), F(x-r), F(y-r), F(2*r), F(2*r),
                       F(inicio), F(grados))

    def linea(self, puntos, color, ancho=1, alfa=255):
        datos = (F * (len(puntos)*2))(*(v for p in puntos for v in p))
        gd.GdipDrawLines(self.g, self.pen(color, ancho, alfa), datos, len(puntos))

    def texto(self, x, y, s, tam=20, color=0xF2FCFF, borde=4, limite=4000):
        ruta = P()
        gd.GdipCreatePath(0, ref(ruta))
        rect = (F*4)(x, y, limite, 4096)
        gd.GdipAddPathString(ruta, s, -1, self.fuente, 1, F(tam), rect, None)
        if borde:
            gd.GdipDrawPath(self.g, self.pen(0x020C1C, borde, 245), ruta)
        gd.GdipFillPath(self.g, self.brush(color, 255), ruta)
        gd.GdipDeletePath(ruta)
