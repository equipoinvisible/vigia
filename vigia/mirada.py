"""Una mirada: la captura de una ventana, su título, su programa y su texto, y la respuesta del modelo sobre ella.

La usan el HUD, las pruebas por línea de comandos y el puente con el asistente de voz.
"""
from .idioma import t as tr
import threading
import time

from . import cerebro, ojo


class Mirada(dict):
    """hwnd, titulo, proceso, fuente, ancho, alto, cuando y texto. El PNG queda en memoria (para la miniatura), nunca en disco."""

    def __init__(self, hwnd=None, pantalla=False, aj=None, con_texto=True):
        aj = aj or {}
        hwnd = hwnd or ojo.objetivo()
        cap = ojo.capturar(hwnd, pantalla, int(aj.get("captura_max") or 1600))
        super().__init__(**ojo.info(hwnd), fuente=cap["fuente"], ancho=cap["ancho"], alto=cap["alto"], cuando=time.time(), texto="")
        self.png = cap["png"]
        self._hilo = None
        if con_texto and hwnd:  # El texto tarda un segundo: se lee en paralelo, mientras escribes la pregunta.
            self._hilo = threading.Thread(target=lambda: self.__setitem__("texto", ojo.texto(hwnd, int(aj.get("texto_max") or 6000))), daemon=True)
            self._hilo.start()

    def esperar_texto(self, segundos=8):
        if self._hilo:
            self._hilo.join(segundos)

    def publica(self):
        """Lo que puede ver el HUD: sin el texto leído ni la imagen."""
        return {k: self[k] for k in ("titulo", "proceso", "fuente", "ancho", "alto")}


def contestar(m, texto, modo, aj, voz=False):
    """{"modo", "texto", "comida", "borrador"}. La captura se escribe en %TEMP%\\vigia-ojo solo mientras el modelo la mira."""
    m.esperar_texto()
    ruta = ojo.guardar(m.png)
    try:
        salida = cerebro.preguntar(cerebro.armar(modo, texto, m, ruta, aj, voz), ruta, aj)
    finally:
        ruta.unlink(missing_ok=True)
    if modo == "calorias":
        x = cerebro.comida(salida, aj)
        if not x:
            return {"modo": modo, "texto": tr("No veo ninguna comida en lo que tienes en pantalla."), "comida": None, "borrador": ""}
        frase = tr("{que}: unas {kcal} calorías y {proteina} gramos de proteína, a ojo.").format(que=x['que'], kcal=x['kcal'], proteina=x['proteina_g'])
        if x["meta_proteina"]:
            frase += tr(" Es el {porcentaje} % de tu meta de proteína del día.").format(porcentaje=round(x['parte_meta'] * 100))
        return {"modo": modo, "texto": frase, "comida": x, "borrador": ""}
    salida = cerebro.limpiar(salida)
    if modo == "redactar":
        if "NADA QUE RESPONDER" in salida.upper():
            return {"modo": modo, "texto": tr("No veo nada a qué responder en esta ventana."), "comida": None, "borrador": ""}
        return {"modo": modo, "texto": tr("Este es el borrador. Revísalo y, si te gusta, pégalo en la ventana."), "comida": None, "borrador": salida}
    return {"modo": modo, "texto": salida, "comida": None, "borrador": ""}


def una_vez(texto, aj, modo=None, voz=False, pantalla=False, hwnd=None):
    """Mira la ventana que tienes delante y contesta. Para las pruebas y para Vigía por voz cuando el HUD está cerrado."""
    modo = modo or cerebro.modo_de(texto)
    m = Mirada(hwnd, pantalla, aj)
    return m, contestar(m, texto, modo, aj, voz)
