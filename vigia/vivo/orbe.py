"""Reactor de 96 px, rasterizado igual para el escritorio, las láminas y el icono."""
import math
from pathlib import Path
import struct

from .graficos import Superficie
from .protocolo import COLORES

ESTADOS = ("dormido", "escuchando", "pensando", "actuando", "hablando", "confirmar")
HIELO = 0xE3FFFF
AZUL = 0x038AFF


def polar(r, a):
    a = math.radians(a)
    return 75 + r*math.cos(a), 75 + r*math.sin(a)


def pintar(s, estado, t, nivel=.6, micro=False):
    s.limpiar()
    cian, ambar, verde, rojo = COLORES.values()
    si = estado == "confirmar"
    dormido = estado == "dormido"
    manos = estado == "actuando"
    oye = estado == "escuchando"
    voz = estado == "hablando"
    luz = ambar if manos else verde if si else cian
    base = 0xFF570B if manos else 0x00B777 if si else AZUL
    pulso = (1 + math.sin(t*(12 if voz else 2.4))) / 2
    fuerza = .42+.18*pulso if dormido else 1
    rapidez = (7, 38, 226, 100, 60, 20)[ESTADOS.index(estado)]
    arco = lambda r, a, d, color, w, f=255: s.arco(75, 75, r, a, d, color, w, f*fuerza)
    s.luz(75, 75, 75, base, 210*fuerza)
    s.luz(75, 75, 64, luz, 180*fuerza)
    s.disco(75, 75, 48, 0x020A17, 247)
    s.luz(75, 70, 46, base, 132*fuerza)
    arco(47.6, 0, 360, luz, .65, 170)
    arco(46, 0, 360, base, 2, 75)
    for i in range(96):
        a = i*3.75 + t*rapidez*.22
        largo = 3.5 if i % 8 == 0 else 1.4
        s.linea([polar(42.8, a), polar(42.8+largo, a)], luz, .8, fuerza*(215 if i % 4 == 0 else 85))
    for j, (r, n, w, velocidad) in enumerate(((39.5, 3, 2.3, 1), (33, 6, 3.6, -.73), (25, 12, 2, 1.47))):
        inicio = t*rapidez*velocidad + j*33
        arco(r, 0, 360, base, w+3, 50)
        for i in range(n):
            a, d = inicio+i*360/n, 360/n
            color = (verde if (a+d/2) % 360 < 180 else rojo) if si else luz
            arco(r, a, d*.63, color, w+3, 52)
            arco(r, a, d*.63, color, w, 235 if (i+j)%3 else 130)
            arco(r, a, d*.32, HIELO, .72, 230)
            arco(r, a+d*.74, d*.09, color, w, 170)
            if j < 2:
                arco(r-2.8, a+4, d*.43, color, .7, 170)
    for i in range(22):
        a = i*137.51 + t*(8+i%6)*(-1 if i%2 else 1)
        xy = polar(50+(i*7)%16+2*math.sin(i+t*2), a)
        s.disco(*xy, .45+(i%3)*.26, luz, fuerza*(135+105*math.sin(t*3+i)))
    if oye:
        for i in range(3):
            r = 49+(t*17+6*i)%18
            for a in (-32, 148):
                arco(r, a, 64, luz, 1.5, (68-r)*13)
        for i in range(36):
            a = i*10
            h = 2+13*nivel*abs(math.sin(i*11+9*t))
            s.linea([polar(49, a), polar(49+h, a)], luz, 1.5, 220)
    if manos or estado == "pensando":
        for j in range(1 if manos else 3):
            a = t*rapidez*2+j*120
            for i in range(15):
                arco(48, a-i*4, 4, luz, 2.4, 240-15*i)
            xy = polar(48, a)
            s.luz(*xy, 13, luz, 240)
            s.disco(*xy, 3 if manos else 2, HIELO)
    radio = (10+8*nivel+3*pulso if voz else 6+pulso if dormido else 10+2*pulso)
    s.disco(75, 75, 22, 0x011324)
    arco(21.5, 0, 360, luz, .8, 200)
    arco(18.7, 0, 360, base, .7)
    s.luz(75, 75, radio*2.55, base, 235*fuerza)
    s.luz(75, 75, radio*1.76, luz, 255*fuerza)
    s.disco(75, 75, radio, luz, 230*fuerza)
    s.disco(75, 75, radio*.73, HIELO, 255*fuerza)
    s.luz(75, 75, radio, 0xFFFFFF, 255)
    if voz or oye:
        for i in range(-6, 7):
            h = 1+(.4+.6*abs(math.cos(i*1.9+t*9)))*(13-abs(i)*1.7)*nivel
            x = 75+i*2.7
            s.linea([(x,75-h), (x,75+h)], 0x00162B if voz else HIELO, 1.5)
    if si:
        for x, col in [(53, rojo), (97, verde)]:
            s.disco(x, 75, 13, 0x020C1B)
            s.arco(x, 75, 11, 0, 360, col, 1.8)
        for d in (-1,1):
            s.linea([(49,75-4*d),(57,75+4*d)], rojo, 2)
        s.linea([(92,75),(96,79),(102,71)], verde, 2)
    if not micro and not si:
        s.disco(108, 109, 10, 0x041322)
        s.arco(108,109,9.5,0,360,luz,.8,180)
        s.arco(108,108,3,180,180,HIELO,1.35)
        s.linea([(104,111),(112,111)],HIELO,5)
        s.disco(108,111,1.1,0x001522)


def fotos(carpeta):
    from .lienzo import lamina
    carpeta = Path(carpeta)
    carpeta.mkdir(parents=True, exist_ok=True)
    with Superficie(150, 150, 4) as s:
        for estado in ESTADOS:
            pintar(s, estado, 1.84, .94, estado in ("escuchando","hablando"))
            (carpeta / (estado+".png")).write_bytes(s.png())
    lamina(carpeta / "lienzo.png")


def icono(ruta):
    with Superficie(150,150) as s:
        pintar(s, "pensando", 1.84, micro=True)
        png = s.png()
        Path(ruta).write_bytes(struct.pack("<HHHBBBBHHII", 0,1,1,150,150,0,0,1,32,len(png),22) + png)
