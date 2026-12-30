"""python -m vigia.vivo [--demo | --foto CARPETA]"""
import argparse
import ctypes
import os
from pathlib import Path
from contextlib import ExitStack

from .. import ajustes, ojo
from .orbe import fotos


class Demo:
    velocidad = "normal"

    def pedir(self,texto,imagen,al_accion,parar):
        for a in [{"di":"Este es el título del proyecto."},
                  {"caja":[70,75,480,88]},
                  {"di":"Y aquí puedes guardar. Sin romper nada, por una vez."},
                  {"flecha":{"de":[705,384],"a":[892,507],"texto":"Guardar"},"color":"ambar"},
                  {"fin":True}]:
            if parar.wait(.12):
                return
            al_accion(a)

    def parar(self):
        pass

    def buscar(self,nombre):
        return None

    def editable(self):
        return True

    def ejecutar(self,*args):
        pass


def arrancar(args):
    from .captura import Captura, inventada, monitor
    from .ejecutor import Ejecutor
    from .lienzo import Lienzo
    from .mouse import Manos
    from .puente import Puente
    from .sesion import Sesion
    from .ventanas import Escritorio, evento, activar
    from .voz import Voz
    from ..entrada_pc import cursor

    with ExitStack() as pila, ojo.con_dpi():
        salto = evento(None,False,False,r"Local\VigiaVivo")
        if not salto:
            raise ctypes.WinError(ctypes.get_last_error())
        existe = ctypes.get_last_error()==183
        pila.callback(ojo.CloseHandle,salto)
        if existe:
            activar(salto)
            return
        pantalla = Escritorio(args.demo)
        lienzo = Lienzo()
        if args.demo:
            aj = {}
            demo = Demo()
            sesion = manos = demo
            foto = inventada(monitor(cursor()))
            captura = Captura(lambda:foto)
        else:
            aj = ajustes.cargar(args.config)
            base = args.config or os.getenv("VISTA_CONFIG")
            if base and aj.get("contexto"):
                aj["contexto"] = [Path(base).resolve().parent/p for p in aj["contexto"]]
            sesion = Sesion(aj)
            pila.callback(sesion.cerrar)
            manos = Manos()
            pila.callback(manos.uia.cerrar)
            pila.callback(manos.listador.cerrar)
            captura = Captura()
        pila.callback(captura.cerrar)
        voz = Voz(aj)
        pila.callback(voz.cerrar)
        motor = Ejecutor(sesion,captura,manos,voz,lienzo,pantalla.avisar)
        servidor = Puente(motor)
        pila.callback(servidor.cerrar)
        pila.callback(motor.parar)
        pantalla.ejecutar(motor,lienzo,salto)


def main():
    p = argparse.ArgumentParser(description="Vigía vivo")
    p.add_argument("--config")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--demo",action="store_true")
    g.add_argument("--foto",type=Path)
    args = p.parse_args()
    if args.foto:
        fotos(args.foto)
    else:
        arrancar(args)


if __name__=="__main__":
    main()
