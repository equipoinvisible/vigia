"""Cliente importable por el dueño del micrófono. Sin dependencias de la interfaz."""
import http.client
import json
import os
from pathlib import Path
import threading
import time


def ruta():
    return Path(os.environ["LOCALAPPDATA"])/"Vigia"/"vivo.json"


def _llamar(destino, datos=None):
    fin = time.monotonic()+.295
    hecho = threading.Event()
    salida = []

    def trabajo():
        try:
            info = json.loads(ruta().read_text(encoding="utf-8"))
            conexion = http.client.HTTPConnection("127.0.0.1",info["puerto"],timeout=.26)
            try:
                cuerpo = None if datos is None else json.dumps(datos).encode()
                if time.monotonic()>=fin:
                    return
                conexion.request("GET" if datos is None else "POST",destino,cuerpo,
                                 {"X-Vista-Token":info["token"],"Content-Type":"application/json"})
                r = conexion.getresponse()
                if r.status==200:
                    salida.append(json.loads(r.read()))
            finally:
                conexion.close()
        except Exception:
            pass
        finally:
            hecho.set()

    try:
        threading.Thread(target=trabajo,daemon=True).start()
        return salida[0] if hecho.wait(max(0,fin-time.monotonic())) and salida else None
    except Exception:
        return None


def estado():
    """Lo que hace el orbe ahora mismo (activo, estado, confirmar, pausa, diciendo), o None si no contesta."""
    return _llamar("/estado")


def vivo_abierto():
    return estado() is not None


def mandar_orden(t):
    return _llamar("/orden",dict(texto=t)) is not None


def mandar_fase(estado,texto="",nivel=0):
    return _llamar("/fase",dict(estado=estado,texto=texto,nivel=nivel)) is not None


def parar():
    return _llamar("/parar",{}) is not None


def confirmar(si):
    return _llamar("/confirmar",dict(si=si)) is not None
