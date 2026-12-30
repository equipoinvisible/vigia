"""Idioma de la interfaz, compartido por los hilos del proceso."""
import ctypes
import re
import json
from html import escape

if __package__:
    from .ingles import INGLES, WEB
else:  # puntero.py también admite ejecución directa.
    from ingles import INGLES, WEB

IDIOMA_POR_DEFECTO = "auto"
OPCIONES = ("es", "en", "auto")


def windows():
    try:
        # Los diez bits bajos son el idioma primario, sin la región.
        codigo = ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3ff
        return "es" if codigo == 10 else "en"  # 10 es español; el resto del mundo, inglés.
    except (AttributeError, OSError):
        return "es"


def resolver(valor):
    if valor == "auto":
        return windows()
    return "en" if valor == "en" else "es"


_actual = resolver(IDIOMA_POR_DEFECTO)


def configurar(valor):
    global _actual
    _actual = resolver(valor)


def ingles(aj=None):
    if aj and "idioma" in aj:
        return resolver(aj["idioma"]) == "en"
    return _actual == "en"


def t(texto):
    return INGLES.get(texto, texto) if ingles() else texto


def sapi(voz):
    """Solo se inyecta en los dos guiones fijos de Windows."""
    return (f"$en = {voz}.GetInstalledVoices() | Where-Object {{ $_.Enabled -and "
            "$_.VoiceInfo.Culture.TwoLetterISOLanguageName -eq 'en' } | "
            "Select-Object -First 1; "
            f"if ($en) {{ {voz}.SelectVoice($en.VoiceInfo.Name) }}; ")


# Solo recursos estáticos propios. Nunca se traduce el contenido del usuario.
_HTML = re.compile(r'(?<=>)([^<>]+)(?=<)|((?:alt|title|placeholder|aria-label)=")([^"]*)"')
_LITERAL = re.compile(r'"((?:[^"\\\n]|\\.)*)"')


def recurso(nombre, datos):
    if not ingles() or not nombre.endswith((".html", ".js", ".css")):
        return datos
    s = datos.decode("utf-8")
    if nombre.endswith(".html"):
        def traducir(m):
            if m[2]:
                return m[2] + escape(t(m[3]), quote=True) + '"'
            clave = m[1].strip()
            return m[1].replace(clave, escape(t(clave), quote=False)) if clave else m[1]
        s = _HTML.sub(traducir, s.replace('<html lang="es">', '<html lang="en">'))
    else:
        s = _LITERAL.sub(lambda m: json.dumps(t(m[1]), ensure_ascii=False)
                         if m[1] in WEB else m[0], s)
    return s.encode("utf-8")
