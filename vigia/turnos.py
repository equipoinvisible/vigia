"""Coordinación de Vista y voz, aun cuando viven en procesos distintos de Windows."""
from .idioma import t as tr
import ctypes
import json
import mmap
import threading
import time
from contextlib import contextmanager
from ctypes import wintypes as w

from . import ojo

_crear = ojo._f(ojo.k32, "CreateMutexW", w.HANDLE, w.LPVOID, w.BOOL, w.LPCWSTR)
_abrir = ojo._f(ojo.k32, "OpenMutexW", w.HANDLE, w.DWORD, w.BOOL, w.LPCWSTR)
_esperar = ojo._f(ojo.k32, "WaitForSingleObject", w.DWORD, w.HANDLE, w.DWORD)
_soltar = ojo._f(ojo.k32, "ReleaseMutex", w.BOOL, w.HANDLE)
_libre = dict(activo=False, paso="", estado="", respuesta="", confirmar="")


class Canal:
    def __init__(self, nombre=r"Local\VigiaPC1"):
        self.nombre = nombre
        self.memoria = mmap.mmap(-1, 32768, tagname=nombre + "Datos")

    @contextmanager
    def _mutex(self, sufijo):
        h = _crear(None, False, self.nombre + sufijo)
        if not h:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            yield h, ctypes.get_last_error() == 183
        finally:
            ojo.CloseHandle(h)

    @contextmanager
    def _datos(self):
        with self._mutex("Estado") as (h, _):
            if _esperar(h, 1000) not in (0, 128):
                raise OSError(tr("No se pudo coordinar el turno."))
            try:
                bruto = self.memoria[:].partition(b"\0")[0]
                d = json.loads(bruto) if bruto else dict(_libre)
                yield d
                nuevo = json.dumps(d, ensure_ascii=False).encode() + b"\0"
                if nuevo != bruto + b"\0":
                    self.memoria[:] = nuevo.ljust(len(self.memoria), b"\0")
            finally:
                _soltar(h)

    @contextmanager
    def turno(self):
        # La existencia del objeto (sin adquirirlo) también excluye reentradas.
        # Al morir el proceso Windows cierra el último handle.
        with self._mutex("Manos") as (_, ocupado):
            if ocupado:
                yield False
                return
            with self._datos() as d:
                d.update(_libre, activo=True, parar=False, decision=None)
            try:
                yield True
            finally:
                with self._datos() as d:
                    d.update(activo=False, confirmar="", decision=None)

    def estado(self):
        with self._datos() as d:
            # La voz puede conservar el mapa después de un cierre abrupto del HUD, o viceversa.
            if d["activo"]:
                h = _abrir(0x100000, False, self.nombre + "Manos")
                if h:
                    ojo.CloseHandle(h)
                elif ctypes.get_last_error() == 2:
                    d.update(_libre, parar=True, decision=False)
            return {k: d[k] for k in _libre}

    def poner(self, **datos):
        with self._datos() as d:
            d.update(datos)

    def detener(self):
        self.poner(parar=True, confirmar="", decision=False)

    def detenido(self):
        with self._datos() as d:
            return d.get("parar", False)

    def responder(self, si, pregunta=None):
        with self._datos() as d:
            if (type(si) is not bool or not d["confirmar"] or d["vence"] <= time.monotonic()
                    or (pregunta is not None and pregunta != d["confirmar"])):
                return False
            d.update(decision=si, confirmar="")
            return True

    def confirmar(self, texto, hablar):
        hablar(texto + tr(". ¿Lo hago?"))
        fin = time.monotonic() + 8
        with self._datos() as d:
            if d.get("parar") or not d["activo"]:
                return False
            d.update(confirmar=texto, decision=None, vence=fin)
        try:
            while time.monotonic() < fin:
                with self._datos() as d:
                    if d["decision"] is not None:
                        return d["decision"]
                time.sleep(.04)
            return False
        finally:
            self.poner(confirmar="", decision=None)


# Inicialización perezosa para que importar el puente no cree recursos de sesión.
_inicio = threading.Lock()
_canal = None


def canal():
    global _canal
    with _inicio:
        if _canal is None:
            _canal = Canal()
        return _canal
