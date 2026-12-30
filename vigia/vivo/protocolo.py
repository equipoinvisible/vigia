"""Un objeto por línea. Ningún argumento extra puede saltarse la política local."""
import json

import re
from urllib.parse import urlsplit

COLORES = dict(cian=0x00E5FF, ambar=0xFFB32B, verde=0x37FFA2, rojo=0xFF405C)
DIBUJOS = {"flecha", "circulo", "caja", "subraya", "texto", "trazo", "numero", "borra"}
CLICS = {"clic", "doble", "derecho", "medio"}
MODIFICADORES = {"ctrl":17, "alt":18, "shift":16, "win":91}
TECLAS = {
    "enter":13, "tab":9, "esc":27, "backspace":8, "delete":46, "supr":46,
    "insert":45, "space":32, "espacio":32, "home":36, "inicio":36, "end":35, "fin":35,
    "repág":33, "repag":33, "pageup":33, "avpág":34, "avpag":34, "pagedown":34,
    "left":37, "izquierda":37, "up":38, "arriba":38, "right":39, "derecha":39,
    "down":40, "abajo":40, "+":107, "-":109, "plus":107, "minus":109,
    ",":188, "coma":188, ".":190, "punto":190, "comma":188, "period":190,
    "mute":173, "volume_mute":173, "volume_down":174, "volume_up":175,
    "media_next_track":176, "media_prev_track":177, "media_next":176, "media_prev":177, "media_previous":177, "media_stop":178,
    "play":179, "play_pause":179, "media_play_pause":179,
    **{f"f{i}":111+i for i in range(1,25)},
}


def teclas(v, sostenida=False):
    if not isinstance(v, str) or not 0 < len(v) <= 48:
        return ()
    v = v.lower()
    if sostenida and v in MODIFICADORES:
        return (MODIFICADORES[v],)
    if v == "+" or v.endswith("++"):
        v = v[:-1] + "plus"
    *mods, base = v.split("+")
    if len(set(mods)) != len(mods) or not set(mods) <= MODIFICADORES.keys():
        return ()
    vk = ord(base.upper()) if re.fullmatch("[a-z0-9]", base) else TECLAS.get(base)
    if not vk or (vk == 76 and "win" in mods) or (vk == 46 and {"ctrl","alt"} <= set(mods)):
        return ()
    return tuple(MODIFICADORES[m] for m in mods) + (vk,)


def texto(t, n=300, varias=False):
    return (isinstance(t, str) and 0 < len(t) <= n and bool(t.strip())
            and not re.search(r"[\0-\x09\x0b-\x1f\x7f\ud800-\udfff\u202a-\u202e\u2066-\u2069]", t)
            and (varias or "\n" not in t))


def destino(v):
    if not texto(v, 2048):
        return False
    if re.fullmatch(r"[\w .()+&-]{1,100}", v):
        return True
    try:
        u = urlsplit(v)
        return bool(re.match("^https?://", v) and u.hostname and u.username is None
                    and u.port != 0 and not re.search(r'[\s\\"<>]', v))
    except ValueError:
        return False


def vector(v, n=2, minimo=0, maximo=8192):
    return isinstance(v, list) and len(v) == n and all(type(i) is int and minimo <= i <= maximo for i in v)


def tipo(a):
    return next(k for k in a if k not in ("color","etiqueta"))


def valida(a):
    if not isinstance(a, dict) or len(a.keys() - {"color","etiqueta"}) != 1:
        return False
    k = tipo(a)
    v = a[k]
    if "etiqueta" in a and (k not in CLICS|{"pulsa","tecla","mantiene","escribe","arrastra"}
                            or not texto(a["etiqueta"],120)):
        return False
    if "color" in a and (k not in DIBUJOS or a["color"] not in tuple(COLORES)):
        return False
    if k == "pulsa":
        return (type(v) is int and 1 <= v <= 80) or (texto(v,60) and bool(v.replace("…","").replace("...","").strip()))
    if k == "zoom":
        return vector(v,4) and min(v[2:]) >= 40
    if k in CLICS or k == "mueve":
        return vector(v)
    if k in {"fin", "borra", "mira"}:
        return v is True
    if k in {"di", "pregunta"}:
        return texto(v) and len(v.split()) <= 18
    if k == "escribe":
        return texto(v, 6000, True)
    if k == "abre":
        return destino(v)
    if k == "tecla":
        return bool(teclas(v))
    if k == "mantiene":
        return (isinstance(v,list) and len(v)==2 and bool(teclas(v[0],True))
                and type(v[1]) in (int,float) and 0 < v[1] <= 5)
    if k == "espera":
        return type(v) in (int, float) and 0 <= v <= 5
    if k == "rueda":
        return vector(v, 2, -30, 30) and any(v)
    if k in {"arrastra", "subraya", "caja"}:
        return vector(v, 4) and (k != "caja" or min(v[2:]) > 0)
    if k == "circulo":
        return vector(v, 3) and v[2] > 0
    if k == "trazo":
        return isinstance(v, list) and 2 <= len(v) <= 512 and all(map(vector, v))
    if not isinstance(v, dict):
        return False
    if k == "flecha":
        return (v.keys() <= {"de", "a", "texto"} and vector(v.get("a"))
                and vector(v.get("de", [0, 0])) and texto(v.get("texto", "x"), 90))
    if k == "texto":
        return (v.keys() <= {"en", "t", "tam"} and vector(v.get("en")) and texto(v.get("t"), 160)
                and type(v.get("tam", 22)) is int and 10 <= v.get("tam", 22) <= 96)
    return (k == "numero" and v.keys() == {"en", "n"} and vector(v["en"])
            and type(v["n"]) is int and 0 < v["n"] <= 999)


def unico(pares):
    if len(dict(pares)) != len(pares):
        raise ValueError()
    return dict(pares)


def partir(t, tope=18):
    """Corta una frase larga donde respira. Antes se descartaba entera y Vigía se quedaba mudo."""
    trozos, palabras = [], t.split()
    while len(palabras) > tope:
        corte = next((i for signos in (".!?…", ";:", ",") for i in range(tope, 3, -1)
                      if palabras[i-1].rstrip("»\"”)")[-1:] in tuple(signos)), tope)
        trozos.append(" ".join(palabras[:corte]))
        palabras = palabras[corte:]
    return trozos + [" ".join(palabras)]


def abreviar(a):
    """Una frase hablada larga sale como varias cortas; todo lo demás, igual."""
    if isinstance(a, dict) and len(a) == 1:
        (k, v), = a.items()
        if k in ("di", "pregunta") and texto(v, 2000, True) and len(v.split()) > 18:
            *antes, ultima = partir(v)
            return [{"di":x} for x in antes] + [{k:ultima}]
    return [a]


class Lineas:
    def __init__(self, emitir):
        self.emitir = emitir
        self.resto = ""
        self.descartar = False

    def delta(self, texto):
        partes = (self.resto + texto).split("\n")
        self.resto = partes.pop()
        for linea in partes:
            omitir, self.descartar = self.descartar, False
            if omitir or len(linea) > 40000:
                continue
            try:
                a = json.loads(linea.strip().removeprefix("```json").strip().strip(chr(96)), object_pairs_hook=unico)
                listas = [x for x in abreviar(a) if valida(x)]
            except (ValueError, RecursionError, TypeError):
                continue
            for x in listas:
                self.emitir(x)
        if len(self.resto) > 40000:
            self.resto, self.descartar = "", True

    def fin(self):
        self.delta("\n")
