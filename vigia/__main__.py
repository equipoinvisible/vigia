"""Vigía: mira la ventana que tienes delante y te ayuda con ella. Ctrl+Alt+J muestra u oculta el HUD.

  python -m vigia --config RUTA                       prende el HUD y la tecla (para dejarlo corriendo, con pythonw)
  python -m vigia --probar-captura [--pantalla]       mira la ventana de adelante y dice qué vio, sin preguntarle a nadie
  python -m vigia --probar "¿qué es esto?" [--modo resumir] [--voz] [--pantalla]
                                                      mira, le pregunta a Claude y escribe la respuesta
  python -m vigia --sin-ventana --puerto 5181         solo el servidor, para ver el HUD en un navegador
  python -m vigia --sin-ventana --demo --puerto 5182  el HUD con datos inventados, sin mirar ni preguntar nada
"""
from .idioma import t as tr
import argparse
import sys
import time

from . import ajustes, cerebro, mirada, ojo, servidor


def main():
    valor = ajustes.idioma_cli()
    a = argparse.ArgumentParser(prog="python -m vigia", description=tr("Vigía: un asistente que mira tu pantalla."))
    ajustes.opcion_idioma(a, valor)
    a.add_argument("--config", help=tr("Archivo de configuración (si no, la variable VISTA_CONFIG)."))
    a.add_argument("--puerto", type=int, default=0, help=tr("Puerto local. 0 = uno libre al azar."))
    a.add_argument("--sin-ventana", action="store_true", help=tr("No abre el HUD ni la tecla: solo el servidor."))
    a.add_argument("--demo", action="store_true", help=tr("HUD con datos inventados."))
    a.add_argument("--servir", action="store_true", help=tr("Prende el servidor (es lo que hace sin otras opciones)."))
    modo = a.add_mutually_exclusive_group()
    modo.add_argument("--probar-captura", action="store_true", help=tr("Mira y dice qué vio. No pregunta nada."))
    modo.add_argument("--probar", metavar=tr("PREGUNTA"), help=tr("Mira, pregunta a Claude y escribe la respuesta."))
    a.add_argument("--modo", choices=sorted(cerebro.TAREAS), help=tr("explicar, resumir, traducir, redactar, calorias o pregunta."))
    a.add_argument("--pantalla", action="store_true", help=tr("La pantalla entera en vez de la ventana."))
    a.add_argument("--voz", action="store_true", help=tr("Respuesta corta, para leerla en voz alta."))
    x = a.parse_args()
    if x.demo and (x.probar is not None or x.probar_captura):
        a.error(tr("--demo solo sirve para el HUD con datos inventados."))
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    try:
        ejecutar(x)
    except (cerebro.ErrorCerebro, ojo.ErrorOjo, OSError, ValueError) as exc:
        a.exit(1, tr("No pude iniciar o completar la operación: {exc}\n").format(exc=exc))


def ejecutar(x):
    aj = ajustes.cargar(x.config) if not x.demo else dict(ajustes.DEFECTO)
    ajustes.aplicar_idioma(aj, x.lang)
    if x.probar_captura:
        t = time.time()
        m = mirada.Mirada(pantalla=x.pantalla, aj=aj)
        t_cap = time.time() - t
        m.esperar_texto(15)
        print(tr("Ventana: «{titulo}» ({proceso})").format(titulo=m['titulo'], proceso=m['proceso'] or tr('programa desconocido')))
        print(tr("Captura de la {fuente}: {ancho}x{alto}, {kb} KB, en {tiempo:.2f} s").format(fuente=tr(m['fuente']), ancho=m['ancho'], alto=m['alto'], kb=len(m.png) // 1024, tiempo=t_cap))
        print(tr("Texto leído con UI Automation: {letras} letras, en {tiempo:.2f} s en total").format(letras=len(m['texto']), tiempo=time.time() - t))
        return
    if x.probar is not None:
        t = time.time()
        m, r = mirada.una_vez(x.probar, aj, modo=x.modo, voz=x.voz, pantalla=x.pantalla)
        print(tr("Miré «{titulo}» ({proceso}), modo {modo}, {tiempo:.1f} s:\n").format(titulo=m['titulo'], proceso=m['proceso'], modo=tr(r['modo']), tiempo=time.time() - t))
        print(r["borrador"] or r["texto"])
        if r["comida"]:
            print(tr("\nFicha:"), r["comida"])
        return
    servidor.servir(aj, x.puerto, x.sin_ventana, x.demo)


if __name__ == "__main__":
    main()
