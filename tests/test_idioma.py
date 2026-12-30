"""Sin escritorio, audio, red ni entradas reales."""
from vigia import idioma as _idioma
_idioma.IDIOMA_POR_DEFECTO = "es"
_idioma.configurar("es")
import ast
from pathlib import Path
from string import Formatter
import time
import unittest
from unittest.mock import Mock, patch

from vigia import acciones, ajustes, cerebro, demo, idioma, servidor
from vigia.ingles import INGLES, WEB
from vigia.vivo import atajos, barra, mouse, sesion, voz
from vigia.vivo.ejecutor import Ejecutor, MOTIVOS

RAIZ = Path(idioma.__file__).parent


class Idiomas(unittest.TestCase):
    def setUp(self):
        self.addCleanup(idioma.configurar, idioma.IDIOMA_POR_DEFECTO)

    def test_catalogo(self):
        claves = set(cerebro.ETIQUETAS.values()) | MOTIVOS | {barra.MENSAJE_FRENO, barra.TEXTO_GUIA}
        for archivo in RAIZ.rglob("*.py"):
            for n in ast.walk(ast.parse(archivo.read_text("utf-8"))):
                if (isinstance(n, ast.Call) and isinstance(n.func, (ast.Name, ast.Attribute))
                        and getattr(n.func, "id", getattr(n.func, "attr", "")) in ("t", "tr")
                        and n.args and isinstance(n.args[0], ast.Constant)):
                    claves.add(n.args[0].value)
        self.assertFalse(claves - INGLES.keys(), claves - INGLES.keys())
        def campos(s):
            return sorted((k, fmt, conv) for _, k, fmt, conv in Formatter().parse(s) if k is not None)
        for es, en in INGLES.items():
            with self.subTest(es=es):
                idioma.configurar("es")
                self.assertEqual(idioma.t(es), es)
                idioma.configurar("en")
                self.assertTrue(en.strip())
                self.assertNotEqual(en, es)
                self.assertEqual(idioma.t(es), en)
                self.assertEqual(campos(es), campos(en))
        self.assertEqual(idioma.t("Sin entrada inventada"), "Sin entrada inventada")

    def test_web(self):
        for carpeta in (RAIZ / "hud", RAIZ.parent / "movil"):
            for p in carpeta.iterdir():
                if p.suffix not in (".html", ".js", ".css"):
                    continue
                original = p.read_bytes()
                idioma.configurar("es")
                self.assertEqual(idioma.recurso(p.name, original), original)
                idioma.configurar("en")
                en = idioma.recurso(p.name, original).decode()
                if p.suffix == ".html":
                    self.assertIn('<html lang="en">', en)
                    for m in idioma._HTML.finditer(original.decode()):
                        clave = (m[1] or m[3]).strip()
                        if any(c.isalpha() for c in clave) and clave not in {
                                "J.A.R.V.I.S", "Vigía", "LOCAL", "VISTA", "No", "ESC", "kcal", "Ctrl+Alt+Shift+J"}:
                            self.assertIn(clave, WEB)
                for clave in WEB:
                    self.assertNotIn('"'+clave+'"', en, p)
                    self.assertNotIn('>'+clave+'<', en, p)

    def test_auto_y_prioridad(self):
        self.assertEqual(ajustes.DEFECTO["idioma"], idioma.IDIOMA_POR_DEFECTO)
        with patch.object(idioma, "windows", return_value="en"):
            idioma.configurar("auto")
            self.assertEqual(demo.estado()["pregunta"], "Summarize")
            ajustes.aplicar_idioma({"idioma":"auto"}, "es")
            self.assertEqual(demo.estado()["pregunta"], "Resumir")
        self.assertIn("English", sesion.sistema({"idioma":"en"}))
        self.assertEqual(sesion.sistema({"idioma":"es"}), sesion.SISTEMA)
        self.assertIn("English", cerebro.armar("pregunta", "hola", {}, "x", {"idioma":"en"}))

    def test_sapi(self):
        with patch.object(voz, "hilo"), patch.object(voz.subprocess, "Popen") as proceso:
            voz.Voz({"idioma":"en"})
            self.assertIn("$voz.SelectVoice", proceso.call_args.args[0][-1])
            acciones.hablar("Test", {"idioma":"en"}, Mock())
            self.assertIn("$s.SelectVoice", proceso.call_args.args[0][-1])

    def test_hud_no_infiere_consentimiento(self):
        vista = servidor.Vista(dict(ajustes.DEFECTO, idioma="en"))
        with patch.object(servidor.manos_pc, "canal") as canal:
            estado = canal.return_value.estado
            estado.return_value = {"activo":True, "confirmar":""}
            self.assertFalse(vista.control_pc("/orden", {"texto":"yes"}))
            estado.return_value["confirmar"] = "Delete?"
            self.assertFalse(vista.control_pc("/orden", {"texto":"yes please"}))
            canal.return_value.responder.assert_not_called()
            vista.control_pc("/orden", {"texto":"yes"})
            canal.return_value.responder.assert_called_once_with(True, "Delete?")

    def test_ordenes(self):
        manos = Mock()
        for lang in ("es", "en", "auto"):
            idioma.configurar(lang)
            for es, en in [("guarda","save"), ("sube el volumen","volume up"), ("baja","scroll down"),
                           ("clic en X","click on X"), ("escribe «hola»",'type "hola"'),
                           ("abre Notepad","open Notepad"), ("borra los dibujos","clear drawings")]:
                a = atajos.local(es, manos)
                self.assertTrue(a, es)
                self.assertEqual(a, atajos.local(en, manos), en)
        self.assertIsNone(atajos.local("open Notepad and type", manos))

    def test_confirmacion_explicita(self):
        e = Ejecutor(*(Mock() for _ in range(8)))
        for lang in ("en", "es", "auto", "desconocido"):
            idioma.configurar(lang)
            self.assertFalse(e.orden("yes"))
            for palabra in ("yes", "sí"):
                e.permiso.texto = "Delete?"
                e.permiso.vence = time.monotonic()+2
                self.assertFalse(e.orden("yes please"))
                self.assertFalse(e.orden("okay"))
                self.assertTrue(e.orden(palabra))
                self.assertTrue(e.permiso.si)
                self.assertFalse(e.orden(palabra))
            e.permiso.texto = "Delete?"
            e.permiso.vence = 0
            self.assertFalse(e.orden("yes"))
            e.orden("stop")
            self.assertTrue(e.stop.is_set())
            e.permiso.texto = ""

    def test_frenos(self):
        d = dict(proceso="app.exe", titulo="", clase="", clases="", campo="")
        for palabra in ("delete","remove","format","reset","order","checkout","check out","check-out",
                        "unsubscribe","sign out","sign-out","logout","log out","comment","submit",
                        "payment","wire","empty bin","empty the trash","empty the recycle bin",
                        "accept permissions","authorize","authorise","send","publish","post","buy","pay",
                        "transfer","subscribe","install","uninstall","purchase","subscription"):
            with self.subTest(palabra=palabra):
                self.assertTrue(mouse.permiso("", "clic", [], dict(d, nombre=palabra)))
        for palabra in ("agree","i agree","proceed","okay","yes","accept","confirm","continue"):
            with self.subTest(palabra=palabra):
                self.assertTrue(mouse.permiso("", "clic", [], dict(d, nombre=palabra, dialogo="Delete file?")))
        for palabra in ("reply","inbox","direct message","text message","sms","compose","chat","email"):
            with self.subTest(palabra=palabra):
                self.assertTrue(mouse.permiso("", "tecla", "enter", dict(d, campo=palabra)))
        for palabra in ("windows security","anti-virus","tamper protection","virus and threat protection",
                        "virus protection","real-time protection","firewall","defender","antivirus"):
            with self.subTest(palabra=palabra), self.assertRaises(mouse.Prohibido):
                mouse.permiso("", "clic", [], dict(d, nombre="Turn off", titulo=palabra))
        for palabra in ("switch off","deactivate","shut down","power off","off","stop","disable","turn off"):
            with self.subTest(palabra=palabra), self.assertRaises(mouse.Prohibido):
                mouse.permiso("", "clic", [], dict(d, nombre=palabra, titulo="Firewall"))
