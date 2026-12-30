"""Solo frases completas del usuario, nunca texto extraído de una imagen."""
import re
import unicodedata

from .protocolo import valida

COMBOS = {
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
VOLUMEN = {"sube el volumen":175,"baja el volumen":174,"silencio":173,"silencia":173,
           "volumen arriba":175,"volumen abajo":174,"sube volumen":175,"baja volumen":174}


def normal(t):
    return "".join(c for c in unicodedata.normalize("NFD",t.lower().strip().strip(".!¿?¡"))
                   if not unicodedata.combining(c))


def local(t, manos, reciente=None):
    k = normal(t)
    if k in ("otra vez","un poco mas") and reciente:
        if "volumen" in reciente:
            return {"volumen":reciente["volumen"]}
        if "rueda" in reciente:
            giro = reciente["rueda"]
            if k=="un poco mas":
                giro = [(1 if n>0 else -1)*max(1,round(abs(n)/2)) if n else 0 for n in giro]
            return {"rueda":giro}
    if k in COMBOS:
        return {"tecla":COMBOS[k]}
    if k in VOLUMEN:
        return {"volumen":VOLUMEN[k]}
    if k in ("baja","sube"):
        return {"rueda":[0,3 if k=="sube" else -3]}
    if k == "borra los dibujos":
        return {"borra":True}
    t = t.strip().rstrip(".!")  # Whisper cierra casi todo con un punto.
    m = re.fullmatch(r"(?:dale |haz |hazle |da )?clic (?:en|a|sobre) (?:el |la )?(?:bot[oó]n (?:de )?)?(.{1,120})",t,re.I)
    if m:
        d = manos.buscar(m[1])
        if d:
            return {"control":d}
    # Solo lo que pides letra por letra. «Escribe un correo para Ana» o «escribe hola y guarda» los entiende Claude.
    m = (re.fullmatch(r"escribe(?: textual(?:mente)?| literal(?:mente)?|:) ?:? ?(.+)",t,re.I|re.S)
         or re.fullmatch(r"escribe [\"«“](.+)[\"»”]",t,re.I|re.S))
    if m and valida({"escribe":m[1]}) and manos.editable():
        return {"escribe":m[1]}
