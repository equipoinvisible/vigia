"""Cola de trazos sin esperas. El reloj de la interfaz hace avanzar cada recorrido."""
from ..idioma import t as tr
import math
import queue
import time

from .graficos import Superficie
from .protocolo import COLORES, tipo


def parcial(puntos, f):
    largos = [math.dist(a,b) for a,b in zip(puntos,puntos[1:])]
    resto = sum(largos)*f
    salida = [puntos[0]]
    for a,b,l in zip(puntos,puntos[1:],largos):
        if resto < l:
            salida.append(tuple(x+(y-x)*resto/l for x,y in zip(a,b)))
            break
        salida.append(b)
        resto -= l
    return salida


def pintar(s, a, f, punto=lambda p:p, escala=1):
    k = tipo(a)
    v = a[k]
    color = COLORES[a.get("color","cian")]

    def linea(ps):
        for w, alpha in ((12,32),(7,65),(3,255)):
            s.linea(ps,color,w*escala,alpha)

    if k == "circulo":
        for w, alpha in ((12,32),(7,65),(3,255)):
            s.arco(*punto(v[:2]),v[2]*escala,-90,360*f,color,w*escala,alpha)
    elif k == "numero":
        x,y = punto(v["en"])
        n = str(v["n"])
        s.disco(x,y,19*escala*f,0x031222)
        s.arco(x,y,18*escala,-90,360*f,color,3*escala)
        if f > .45:
            s.texto(x-(6*len(n)+2)*escala,y-14*escala,n,19*escala)
    elif k == "texto":
        tam = v.get("tam",22)*escala
        s.texto(*punto(v["en"]),v["t"][:math.ceil(len(v["t"])*f)],tam,0xF4FCFF,tam*.19)
    elif k == "flecha":
        x,y = punto(v["a"])
        inicio = punto(v["de"]) if "de" in v else (x+(-105 if x>130 else 105)*escala,y-60*escala)
        ps = parcial([inicio,(x,y)],f)
        linea(ps)
        ang = math.atan2(y-inicio[1], x-inicio[0])
        x,y = ps[-1]
        for d in (-.5,.5):
            linea([(x,y),(x-17*escala*math.cos(ang+d),y-17*escala*math.sin(ang+d))])
        if "texto" in v:
            s.texto(inicio[0],inicio[1]-32*escala,v["texto"],20*escala)
    else:
        if k == "caja":
            x,y,w,h = v
            ps = [(x,y),(x+w,y),(x+w,y+h),(x,y+h),(x,y)]
        else:
            ps = v if k == "trazo" else [v[:2],v[2:]]
        linea(parcial(list(map(punto,ps)),f))


class Lienzo:
    def __init__(self):
        self.cola = queue.SimpleQueue()
        self.trazos = []
        self.animando = False

    def poner(self, a, foto):
        self.cola.put((a,foto))

    def cuadro(self, s, origen):
        if self.cola.empty() and not self.animando:
            return False
        t = time.monotonic()
        while not self.cola.empty():
            a,foto = self.cola.get()
            if "borra" in a:
                self.trazos.clear()
            else:
                self.trazos.append((a,foto,t))
        self.trazos = self.trazos[-80:]
        self.animando = False
        s.limpiar()
        for a,foto,inicio in self.trazos:
            def local(p):
                x,y = foto.punto(p, estricto=False)
                return x-origen[0],y-origen[1]
            duracion = {"numero":.18,"texto":.21,"trazo":.35}.get(tipo(a),.28)
            f = min(1,(t-inicio)/duracion)
            self.animando |= f < 1
            pintar(s,a,1-(1-f)**3,local,foto.rect[2]/foto.ancho)
        return True


def lamina(ruta):
    with Superficie(1000,540,2) as s:
        s.limpiar(0x061120,255)
        s.luz(210,175,470,0x07406B,138)
        for i in range(0,1000,32):
            s.linea([(i,0),(i,540)],0x548AB2,.55,52)
        for i in range(0,540,32):
            s.linea([(0,i),(1000,i)],0x548AB2,.55,52)
        s.texto(60,43,tr("VIGÍA    /    LIENZO"),16,0x56EFFF,0)
        s.texto(56,79,tr("Anotaciones en pantalla"),38)
        for a in [
            {"numero":{"en":[83,213],"n":1}},
            {"texto":{"en":[120,193],"t":tr("Elige el archivo"),"tam":26}},
            {"subraya":[121,237,305,237],"color":"ambar"},
            {"caja":[61,290,370,159],"color":"verde"},
            {"texto":{"en":[92,308],"t":tr("Actividad"),"tam":22}},
            {"trazo":[[93,416],[136,390],[172,405],[227,366],[266,383],[313,357],[350,369],[392,332]]},
            {"flecha":{"de":[566,245],"a":[746,334],"texto":tr("Pulsa aquí para guardar")},"color":"ambar"},
            {"circulo":[805,375,68],"color":"rojo"},
            {"texto":{"en":[758,357],"t":tr("Guardar"),"tam":23}},
            {"numero":{"en":[525,228],"n":2},"color":"ambar"}]:
            pintar(s,a,1)
        ruta.write_bytes(s.png())
