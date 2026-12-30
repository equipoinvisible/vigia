"""La configuración. Nada personal vive en esta carpeta: el archivo se lee de afuera.

Orden: --config RUTA, después la variable VISTA_CONFIG y, si no hay ninguna, los valores de abajo.
Las rutas del archivo pueden ir relativas a la carpeta donde está el archivo.
"""
import datetime as dt
import json
import os
import shutil
from pathlib import Path

DEFECTO = {
    "tecla": "Ctrl+Alt+J",   # Muestra u oculta el HUD y mira la ventana que tienes delante.
    "claude": "",            # Ruta a claude.exe. Vacío: la busca en el PATH y en ~/.local/bin.
    "modelo": "sonnet",
    "cerebro_manos": "claude",
    "celular": False,
    "ip_celular": "",
    "puerto_celular": 0,
    "asistente": "",            # Carpeta de un asistente de voz con comun.py (voz) y manos.py (lista de qué abrir). Opcional.
    "notas": "",             # Archivo .md donde van las notas del botón Guardar nota.
    "oido": [],              # Orden que graba una frase y escribe el texto. "asistente" usa la escucha del asistente de voz.
    "abrir": [],             # Sin asistente de voz: [{"nombre": "YouTube", "url": "https://www.youtube.com/"}]
    "meta_proteina": 0,      # Gramos al día. Con 0, la ficha de comida no dibuja el aro.
    "nombre": "",            # Cómo te llamas, para el modelo. Opcional.
    "ancho": 440,
    "alto": 860,
    "captura_max": 1600,     # Lado mayor de la captura, en píxeles.
    "texto_max": 6000,       # Letras del texto de la ventana que se le pasan al modelo.
}


def carpeta_datos():
    """Donde Vista guarda su sesión, su registro y el perfil de Edge del HUD. Fuera de la carpeta del código."""
    c = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "Vigia"
    c.mkdir(parents=True, exist_ok=True)
    return c


def cargar(ruta=None):
    ruta = ruta or os.environ.get("VISTA_CONFIG")
    datos, base = {}, Path.cwd()
    if ruta:
        p = Path(ruta).expanduser().resolve()
        datos, base = json.loads(p.read_text(encoding="utf-8")), p.parent
    aj = {**DEFECTO, **{k: v for k, v in datos.items() if not k.startswith("_")}}
    for k in ("asistente", "notas", "claude"):
        if aj[k] and not Path(aj[k]).is_absolute():
            aj[k] = str((base / aj[k]).resolve())
    if isinstance(aj["oido"], list):
        aj["oido"] = [str((base / x).resolve()) if not Path(x).is_absolute() and (base / x).exists() else str(x) for x in aj["oido"]]
    if not aj["claude"]:
        aj["claude"] = shutil.which("claude") or str(Path.home() / ".local" / "bin" / "claude.exe")
    return aj


def registro(que):
    """Una línea de vida por evento. Nunca guarda lo que se ve ni lo que se pregunta."""
    try:
        r = carpeta_datos() / "registro.txt"
        viejas = r.read_text(encoding="utf-8").splitlines()[-80:] if r.exists() else []
        r.write_text("\n".join([*viejas, f"{dt.datetime.now():%Y-%m-%d %H:%M:%S}  {que}"]) + "\n", encoding="utf-8")
    except OSError:
        pass
