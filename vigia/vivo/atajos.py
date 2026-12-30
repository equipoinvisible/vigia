"""Solo frases completas del usuario, nunca texto extraído de una imagen."""
import re
import unicodedata

from .protocolo import valida

COMBOS = {
    "play":"media_play_pause", "pause":"media_play_pause", "play pause":"media_play_pause",
    "back":"alt+left", "forward":"alt+right", "close tab":"ctrl+w", "close the tab":"ctrl+w",
    "new tab":"ctrl+t", "next":"ctrl+tab", "next tab":"ctrl+tab", "copy":"ctrl+c",
    "paste":"ctrl+v", "undo":"ctrl+z", "save":"ctrl+s", "minimize":"win+down",
    "maximize":"win+up", "previous tab":"ctrl+shift+tab", "reload":"f5", "refresh":"f5",
    "find on the page":"ctrl+f", "find on page":"ctrl+f", "find in page":"ctrl+f", "zoom in":"ctrl+plus",
    "zoom out":"ctrl+minus", "page down":"pagedown", "page up":"pageup",
    "scroll down one page":"pagedown", "scroll up one page":"pageup",
    "scroll down a page":"pagedown", "scroll up a page":"pageup",
    "go to end":"ctrl+end", "go to start":"ctrl+home", "to the end":"ctrl+end", "to the top":"ctrl+home", "to the beginning":"ctrl+home",
    "redo":"ctrl+y", "cut":"ctrl+x", "select all":"ctrl+a", "desktop":"win+d",
    "show desktop":"win+d", "full screen":"f11", "fullscreen":"f11",
    "dale play":"media_play_pause","reproduce":"media_play_pause",
    "atras":"alt+left","adelante":"alt+right","cierra la pestana":"ctrl+w",
    "nueva pestana":"ctrl+t","siguiente":"ctrl+tab","copia":"ctrl+c","pega":"ctrl+v",
    "deshaz":"ctrl+z","guarda":"ctrl+s","minimiza":"win+down","maximiza":"win+up",
    "pestana anterior":"ctrl+shift+tab","recarga":"f5","busca en la pagina":"ctrl+f",
    "acerca":"ctrl+plus","aleja":"ctrl+minus","baja una pagina":"pagedown",
    "sube una pagina":"pageup","al final":"ctrl+end","al inicio":"ctrl+home",
    "rehaz":"ctrl+y","corta":"ctrl+x","selecciona todo":"ctrl+a",
    "escritorio":"win+d","pantalla completa":"f11",
}
VOLUMEN = {"volume up":175,"volume down":174,"mute":173,"mute volume":173,
           "turn up the volume":175,"turn down the volume":174,
           "raise the volume":175,"lower the volume":174,
           "sube el volumen":175,"baja el volumen":174,"silencio":173,"silencia":173,
           "volumen arriba":175,"volumen abajo":174,"sube volumen":175,"baja volumen":174}


def normal(t):
    return "".join(c for c in unicodedata.normalize("NFD",t.lower().strip().strip(".!¿?¡"))
                   if not unicodedata.combining(c))


def local(t, manos, reciente=None):
    k = normal(t)
    if k in ("otra vez","un poco mas","again","a little more","a bit more") and reciente:
        if "volumen" in reciente:
            return {"volumen":reciente["volumen"]}
        if "rueda" in reciente:
            giro = reciente["rueda"]
            if k in ("un poco mas","a little more","a bit more"):
                giro = [(1 if n>0 else -1)*max(1,round(abs(n)/2)) if n else 0 for n in giro]
            return {"rueda":giro}
    if k in COMBOS:
        return {"tecla":COMBOS[k]}
    if k in VOLUMEN:
        return {"volumen":VOLUMEN[k]}
    if k in ("baja","sube","scroll up","scroll down"):
        return {"rueda":[0,3 if k in ("sube","scroll up") else -3]}
    if k in ("borra los dibujos","clear drawings","clear the drawings","erase the drawings"):
        return {"borra":True}
    t = t.strip().rstrip(".!")  # Whisper cierra casi todo con un punto.
    m = re.fullmatch(r"(?:dale |haz |hazle |da )?clic (?:en|a|sobre) (?:el |la )?(?:bot[oó]n (?:de )?)?(.{1,120})",t,re.I)
    if not m:
        m = re.fullmatch(r"click (?:on )?(?:the )?(?:button )?(.{1,120})",t,re.I)
    if m:
        d = manos.buscar(m[1])
        if d:
            return {"control":d}
    m = re.fullmatch(r"(open|abre) (.+)", t, re.I)
    if m and valida({"abre":m[2]}) and not re.search(r"\b(?:and|then|y|luego)\b",m[2],re.I):
        from ..entrada_pc import APPS
        if m[1].lower()=="open" or normal(m[2]) in APPS or m[2].startswith(("https://","http://")):
            return {"abre":m[2]}
    # Solo lo que pides letra por letra. «Escribe un correo para Ana» o «escribe hola y guarda» los entiende Claude.
    m = (re.fullmatch(r"escribe(?: textual(?:mente)?| literal(?:mente)?|:) ?:? ?(.+)",t,re.I|re.S)
         or re.fullmatch(r"(?:type|write)(?: (?:literally|exactly|verbatim)\b:?|:) ?(.+)",t,re.I|re.S)
         or re.fullmatch(r"(?:escribe|type|write) [\"«“](.+)[\"»”]",t,re.I|re.S))
    if m and valida({"escribe":m[1]}) and manos.editable():
        return {"escribe":m[1]}
