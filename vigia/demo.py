"""Modo demostración: el HUD lleno con datos inventados, sin mirar tu pantalla ni llamar a Claude. Sirve para capturas y para diseñar."""
from .idioma import t as tr
from . import ojo

def opciones():
    return ["YouTube", tr("Correo"), tr("Calendario"), tr("Notas")]


def estado():
    return {
        "ventana": {"titulo": tr("Cómo dormir mejor para recuperar músculo · Navegador"), "proceso": "msedge.exe", "fuente": "ventana", "ancho": 960, "alto": 600},
        "pregunta": tr("Resumir"),
        "modo": "resumir",
        "respuesta": (tr("Es una guía sobre sueño y recuperación muscular. Lo central: dormir de 7 a 9 horas mejora la reparación del músculo "
                      "y el rendimiento del día siguiente; con menos de 6 horas rindes peor y te cuesta más recuperarte.\n"
                      "Lo práctico: misma hora para acostarte, cuarto oscuro y fresco, y nada de pantallas en la última hora.")),
    }


def captura(ancho=960, alto=600):
    """Una página falsa, dibujada a mano: barra, título, párrafos y una foto."""
    px = bytearray(ancho * alto * 4)

    def rect(x, y, w, h, bgr):
        for fila in range(max(0, y), min(alto, y + h)):
            i = (fila * ancho + max(0, x)) * 4
            px[i:i + max(0, min(w, ancho - x)) * 4] = bytes((*bgr, 255)) * max(0, min(w, ancho - x))

    rect(0, 0, ancho, alto, (24, 18, 14))
    rect(0, 0, ancho, 44, (40, 32, 26))
    for i, c in enumerate(((95, 95, 255), (71, 181, 255), (120, 220, 120))):
        rect(16 + i * 20, 16, 12, 12, c)
    rect(90, 12, 520, 20, (60, 50, 42))
    rect(60, 80, 520, 30, (235, 235, 240))
    rect(60, 122, 380, 16, (150, 140, 130))
    for n in range(9):
        rect(60, 170 + n * 30, 520 - (n % 3) * 70, 12, (120, 112, 104))
    rect(620, 80, 280, 200, (110, 80, 40))
    rect(650, 200, 220, 60, (70, 181, 255))
    rect(700, 120, 120, 70, (255, 230, 62))
    rect(620, 300, 280, 14, (120, 112, 104))
    rect(620, 326, 220, 14, (120, 112, 104))
    rect(60, 470, 160, 38, (255, 230, 62))
    return ojo.png(ancho, alto, bytes(px))
