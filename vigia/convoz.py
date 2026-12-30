"""Integración opcional con un asistente de voz local: una carpeta con comun.py (voz) y manos.py (lista cerrada de qué abrir).

Sin "asistente" en la configuración, Vista funciona igual con lo básico de Windows. Solo usa estas funciones del asistente de voz:
comun.hablar(texto, parar), comun.entorno_de_voz(), manos.lista() y manos.abrir_fila(fila). Nunca lee sus datos.
"""
import importlib
import sys
from pathlib import Path

from .ajustes import registro


def _modulo(aj, nombre):
    carpeta = aj.get("asistente")
    if not carpeta or not (Path(carpeta) / f"{nombre}.py").exists():
        return None
    if carpeta not in sys.path:
        sys.path.append(carpeta)  # Al final: nunca tapa un módulo de Python.
    try:
        return importlib.import_module(nombre)
    except Exception as e:
        registro(f"vigia: no pude cargar {nombre}: {type(e).__name__}")
        return None


def comun(aj):
    return _modulo(aj, "comun")


def manos(aj):
    return _modulo(aj, "manos")


def orden_oido(aj):
    """La escucha del asistente de voz: su Python de voz con voz.py --escuchar. None si no está."""
    c = comun(aj)
    casa = c and getattr(c, "entorno_de_voz", lambda: None)()
    if not casa:
        return None
    python = Path(casa) / "venv-reels" / "Scripts" / "python.exe"
    voz = Path(aj["asistente"]) / "voz.py"
    return [str(python), str(voz), "--escuchar"] if python.exists() and voz.exists() else None
