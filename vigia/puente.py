"""Para que otro programa use los ojos de Vista, por ejemplo un asistente de voz («Vigía, mira mi pantalla»).

Si el HUD está abierto, le pasa el pedido: se ve la captura y la respuesta, con sus botones. Si no, lo hace aquí mismo.
Siempre devuelve una respuesta corta, para decirla en voz alta.
"""
from . import idioma
from .idioma import t as tr
import json
import urllib.error
import urllib.request

from . import ajustes, cerebro, mirada, ojo
from .ajustes import carpeta_datos, registro


def sesion():
    try:
        return json.loads((carpeta_datos() / "sesion.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


class _SinRedireccion(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def _al_hud(s, texto, tiempo):
    pedido = urllib.request.Request(f"http://127.0.0.1:{int(s['puerto'])}/api/voz", data=json.dumps({"texto": texto}).encode("utf-8"),
                                    headers={"Content-Type": "application/json", "X-Vista-Token": s["token"]}, method="POST")
    with urllib.request.build_opener(urllib.request.ProxyHandler({}), _SinRedireccion()).open(pedido, timeout=tiempo) as r:  # Sin proxy: es la misma PC.
        return json.loads(r.read().decode("utf-8"))["respuesta"]


def preguntar(texto, config=None, tiempo=170):
    """Mira la ventana que tienes delante y contesta `texto`, corto. Lanza un error con un mensaje en el idioma configurado si no puede."""
    aj = ajustes.cargar(config)
    idioma.configurar(aj["idioma"])
    s = sesion()
    if s:
        try:
            return _al_hud(s, texto, tiempo)
        except urllib.error.HTTPError as e:
            try:
                motivo = json.loads(e.read().decode("utf-8")).get("error")
            except ValueError:
                motivo = None
            if e.code == 409:
                return motivo or tr("Todavía estoy pensando lo anterior.")
            if e.code == 500 and motivo:
                return motivo
            registro(f"puente: el HUD contestó {e.code}")
            return tr("El HUD rechazó el pedido. Vuelve a abrir Vista.")
        except (OSError, ValueError, KeyError):
            registro("puente: el HUD no contestó; miro desde aquí")
    try:
        _, r = mirada.una_vez(texto, aj, voz=True)
    except (cerebro.ErrorCerebro, ojo.ErrorOjo) as e:
        return str(e)
    return r["borrador"] or r["texto"]


def foto_de_pantalla():
    """Guarda en %TEMP%\\vigia-ojo una captura de la ventana que tienes delante y devuelve su ruta. Quien la usa la borra."""
    m = mirada.Mirada(con_texto=False)
    return ojo.guardar(m.png)
