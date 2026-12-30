"""Vigía: mira la ventana que tienes delante y te ayuda con ella. Ctrl+Alt+J muestra u oculta el HUD.

  python -m vigia --config RUTA                       prende el HUD y la tecla (para dejarlo corriendo, con pythonw)
  python -m vigia --probar-captura [--pantalla]       mira la ventana de adelante y dice qué vio, sin preguntarle a nadie
  python -m vigia --probar "¿qué es esto?" [--modo resumir] [--voz] [--pantalla]
                                                      mira, le pregunta a Claude y escribe la respuesta
  python -m vigia --sin-ventana --puerto 5181         solo el servidor, para ver el HUD en un navegador
  python -m vigia --sin-ventana --demo --puerto 5182  el HUD con datos inventados, sin mirar ni preguntar nada
"""
import argparse
import sys
import time

from . import ajustes, cerebro, mirada, ojo, servidor


def main():
    a = argparse.ArgumentParser(prog="python -m vigia", description="Vigía: un asistente que mira tu pantalla.")
    a.add_argument("--config", help="Archivo de configuración (si no, la variable VISTA_CONFIG).")
    a.add_argument("--puerto", type=int, default=0, help="Puerto local. 0 = uno libre al azar.")
    a.add_argument("--sin-ventana", action="store_true", help="No abre el HUD ni la tecla: solo el servidor.")
    a.add_argument("--demo", action="store_true", help="HUD con datos inventados.")
    a.add_argument("--servir", action="store_true", help="Prende el servidor (es lo que hace sin otras opciones).")
    modo = a.add_mutually_exclusive_group()
    modo.add_argument("--probar-captura", action="store_true", help="Mira y dice qué vio. No pregunta nada.")
    modo.add_argument("--probar", metavar="PREGUNTA", help="Mira, pregunta a Claude y escribe la respuesta.")
    a.add_argument("--modo", choices=sorted(cerebro.TAREAS), help="explicar, resumir, traducir, redactar, calorias o pregunta.")
    a.add_argument("--pantalla", action="store_true", help="La pantalla entera en vez de la ventana.")
    a.add_argument("--voz", action="store_true", help="Respuesta corta, para leerla en voz alta.")
    x = a.parse_args()
    if x.demo and (x.probar is not None or x.probar_captura):
        a.error("--demo solo sirve para el HUD con datos inventados.")
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    try:
        ejecutar(x)
    except (cerebro.ErrorCerebro, ojo.ErrorOjo, OSError, ValueError) as exc:
        a.exit(1, f"No pude iniciar o completar la operación: {exc}\n")


def ejecutar(x):
    aj = ajustes.cargar(x.config) if not x.demo else dict(ajustes.DEFECTO)
    if x.probar_captura:
        t = time.time()
        m = mirada.Mirada(pantalla=x.pantalla, aj=aj)
        t_cap = time.time() - t
        m.esperar_texto(15)
        print(f"Ventana: «{m['titulo']}» ({m['proceso'] or 'programa desconocido'})")
        print(f"Captura de la {m['fuente']}: {m['ancho']}x{m['alto']}, {len(m.png) // 1024} KB, en {t_cap:.2f} s")
        print(f"Texto leído con UI Automation: {len(m['texto'])} letras, en {time.time() - t:.2f} s en total")
        return
    if x.probar is not None:
        t = time.time()
        m, r = mirada.una_vez(x.probar, aj, modo=x.modo, voz=x.voz, pantalla=x.pantalla)
        print(f"Miré «{m['titulo']}» ({m['proceso']}), modo {r['modo']}, {time.time() - t:.1f} s:\n")
        print(r["borrador"] or r["texto"])
        if r["comida"]:
            print("\nFicha:", r["comida"])
        return
    servidor.servir(aj, x.puerto, x.sin_ventana, x.demo)


if __name__ == "__main__":
    main()
