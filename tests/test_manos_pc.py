"""Sin dispositivos, red externa, credenciales, escritorio ni modelos reales."""
from vigia import idioma as _idioma
_idioma.IDIOMA_POR_DEFECTO = "es"
_idioma.configurar("es")
import ctypes
import json
import secrets
import subprocess
import sys
import threading
import time
import unittest
from unittest.mock import Mock, patch

from vigia import cerebro, entrada_pc, manos_pc as pc, ojo, servidor, turnos
from tests.test_vista import Aislada, AJ

FOTO = dict(png=b"ficticia", virtual=(-1920, -240, 4480, 1680), ancho=1600, alto=600)
CAMPO = dict(proceso="app.exe", titulo="Notas", nombre="Tema", nombres="", clase="App", clases="Edit",
             protegido=False, editable=True, id="1", hwnd=42)
CLICK = dict(accion="click", x=100, y=200)
ESCRIBIR = dict(accion="escribir", texto="texto ficticio")
FIN = dict(accion="listo", resumen="Hecho")


class Manos(Aislada):
    def setUp(self):
        super().setUp()
        self.c = turnos.Canal("Prueba" + secrets.token_hex(12))
        self.enterContext(patch.object(turnos, "_canal", self.c))
        self.win = self.enterContext(patch.object(pc, "pc"))
        self.win.freno.return_value = False
        self.win.inspeccionar.return_value = CAMPO
        self.win.TECLAS = entrada_pc.TECLAS
        self.capturar = self.enterContext(patch.object(ojo, "capturar", return_value=FOTO))
        self.pensar = self.enterContext(patch.object(cerebro, "preguntar"))
        self.voz, self.pedir, self.hud = Mock(), Mock(return_value=True), Mock()
        self.enterContext(patch.object(pc, "puntero", return_value=self.hud))
        self.enterContext(patch.object(entrada_pc, "_send", side_effect=AssertionError("Entrada real prohibida")))

    def hacer(self, *acciones, orden="prueba", **limites):
        self.pensar.side_effect = [json.dumps(a) for a in acciones]
        r = pc.ejecutar(orden, self.voz, self.pedir, self.hud, config=AJ, **limites)
        self.assertFalse(list(ojo.OJO.glob("*.png")))
        self.assertFalse(self.c.estado()["activo"])
        return r

    def test_abrir_antes_del_primer_clic(self):
        with patch.object(ojo, "pid"), patch.object(ojo, "proceso", return_value="chrome.exe"):
            self.assertEqual(self.hacer(CLICK, FIN, orden="Abre el Bloc de notas y escribe: Hola"), "Hecho")
            self.win.abrir.assert_called_once_with("bloc de notas")
            self.hacer(CLICK, FIN, orden="Visita ejemplo.com")
            self.win.abrir.assert_called_with("https://ejemplo.com")
        self.win.mover.assert_not_called()
        self.win.pulsar.assert_not_called()

    def test_clic_en_ventana_correcta_registra_uia_antes(self):
        vistos = []
        registro = self.tmp / "Vigia" / "acciones.log"
        self.win.pulsar.side_effect = lambda *args: vistos.append(registro.read_text(encoding="utf-8"))
        with patch.object(ojo, "pid"), patch.object(ojo, "proceso", return_value="Notepad.exe"):
            self.hacer(dict(CLICK, texto="inventado"), FIN, orden="En Bloc de notas cambia el tema")
        self.win.abrir.assert_not_called()
        self.assertIn('destino UIA "Tema"', vistos[0])
        self.assertNotIn("inventado", vistos[0])

    def test_escala_dpi_y_hud(self):
        self.assertEqual(self.hacer(CLICK, FIN), "Hecho")
        self.hud.puntero.assert_called_once_with(-1640, 320)
        self.hud.pulso.assert_called_once()
        self.win.mover.assert_called_once_with((-1640, 320), FOTO["virtual"])
        self.win.pulsar.assert_called_once_with(False, False)
        self.assertEqual(self.capturar.call_count, 2)
        self.pedir.assert_not_called()
        self.voz.assert_called_once_with("Hecho")
        for x in (-1, 1600, True, 3.14):
            with self.assertRaises(pc.Bloqueado):
                pc.coordenadas(FOTO, x, 0)

    def test_sendinput_sintetico(self):
        with patch.object(entrada_pc, "_send", side_effect=lambda n, *_: n) as send, \
             patch.object(entrada_pc, "_monitor", return_value=1), \
             patch.object(ojo, "escritorio_virtual", return_value=FOTO["virtual"]):
            entrada_pc.mover((320, 600), FOTO["virtual"])
            m = send.call_args.args[1][0].datos.mouse
            self.assertEqual((m.flags, m.x, m.y), (0xC001, 32775, 32787))
            entrada_pc.escribir("á😀")
            self.assertEqual(send.call_args.args[0], 6)
            entrada_pc.pulsar(False, True)
            self.assertEqual(send.call_args.args[0], 4)
            self.assertEqual(ctypes.sizeof(entrada_pc.Entrada), 40 if ctypes.sizeof(ctypes.c_void_p) == 8 else 28)

    def test_esc(self):
        with patch.object(entrada_pc, "_pulsada", return_value=0x8000):
            self.win.freno.side_effect = entrada_pc.freno
            self.assertIn("detenida", self.hacer(CLICK))
        self.capturar.assert_not_called()

    def test_esquinas_monitor_negativo(self):
        rect = ojo.w.RECT(-1920, -240, 0, 840)
        for p in [(-1920, -240), (-1, 839), (-1920, 839), (-1, -240)]:
            self.win.freno.return_value = entrada_pc.esquina(*p, rect)
            self.assertIn("detenida", self.hacer(CLICK))
        self.win.mover.assert_not_called()


    def test_maximos(self):
        self.assertIn("máximo", self.hacer(CLICK, CLICK, max_pasos=2))
        self.assertEqual(self.win.pulsar.call_count, 2)
        self.assertIn("tiempo", self.hacer(dict(accion="esperar", seg=5), max_seg=.1))

    def test_contrasena_terminal_y_proteccion_incierta(self):
        for d in [dict(protegido=True), dict(protegido=None), dict(editable=False), dict(clases="xterm")] + [
                dict(proceso=p) for p in ("WindowsTerminal.exe", "cmd.exe", "powershell.exe", "pwsh.exe", "Code.exe")]:
            self.win.inspeccionar.return_value = dict(CAMPO, **d)
            self.hacer(ESCRIBIR, FIN)
        self.win.escribir.assert_not_called()

    def test_permisos_y_seguridad(self):
        for t in ("Claude Permission", "Control de cuentas de usuario", "Seguridad de Windows", "Windows Security"):
            self.win.inspeccionar.return_value = dict(CAMPO, titulo=t)
            self.hacer(CLICK, FIN)
        self.win.pulsar.assert_not_called()
        self.pedir.assert_not_called()

    def test_botones_peligrosos(self):
        self.pedir.return_value = 1  # No es True.
        for nombre in "Enviar publicar comprar pagar borrar eliminar aceptar permitir allow send post buy delete confirm".split():
            self.win.inspeccionar.return_value = dict(CAMPO, nombre=nombre)
            self.assertIn("Cancelado", self.hacer(CLICK))
            self.assertIn(nombre, self.pedir.call_args.args[0])
        self.win.pulsar.assert_not_called()
        self.pedir.return_value = True
        self.assertEqual(self.hacer(CLICK, FIN), "Hecho")
        self.win.pulsar.assert_called_once()

    def test_cambio_despues_de_confirmar(self):
        self.win.inspeccionar.side_effect = [dict(CAMPO, nombres="Enviar"), CAMPO]
        self.assertIn("cambió", self.hacer(CLICK))
        self.win.pulsar.assert_not_called()

    def test_foco_nativo_cambia_en_la_misma_ventana(self):
        with patch.object(entrada_pc, "_foco", return_value=23):
            with self.assertRaisesRegex(pc.Bloqueado, "campo"):
                entrada_pc.verificar(dict(CAMPO, foco=22), None)

    def test_cierre_inesperado_no_deja_confirmacion(self):
        self.c.poner(activo=True, confirmar="Enviar")
        self.assertFalse(self.c.estado()["activo"])
        self.assertFalse(self.c.responder(True))
        self.assertEqual(self.hacer(FIN), "Hecho")

    def test_registro_sin_texto_y_atajos(self):
        self.assertEqual(self.hacer(ESCRIBIR, FIN), "Hecho")
        registro = (self.tmp / "Vigia" / "acciones.log").read_text()
        self.assertIn("escribir", registro)
        self.assertNotIn(ESCRIBIR["texto"], registro)
        for combo in ("ctrl+v", "win+r", "a"):
            self.hacer(dict(accion="tecla", combo=combo))
        self.win.tecla.assert_not_called()

    def test_fallo_cerebro_y_borrado(self):
        self.assertIn("cerebro", self.hacer({"accion": "ejecutar_shell"}))
        self.voz.assert_called_once()
        self.win.pulsar.assert_not_called()

    def test_codex_con_adjunto(self):
        with patch.object(pc.shutil, "which", return_value="codex"), \
             patch.object(cerebro, "correr_cancelable", return_value=Mock(returncode=0, stdout=json.dumps(FIN))) as correr:
            self.assertEqual(pc.ejecutar("prueba", self.voz, self.pedir, self.hud,
                                         config=dict(AJ, cerebro_manos="codex")), "Hecho")
            orden = correr.call_args.args[0]
            self.assertEqual(orden[:2], ["codex", "exec"])
            self.assertIn("--image", orden)
            self.assertFalse(list(ojo.OJO.glob("*.png")))

    def test_candado_entre_procesos(self):
        script = ("from vigia.turnos import Canal\n"
                  f"c=Canal('{self.c.nombre}')\n"
                  "with c.turno() as libre:\n assert not libre\n c.detener()")
        with self.c.turno() as libre:
            self.assertTrue(libre)
            subprocess.run([sys.executable, "-B", "-c", script], check=True, timeout=8, creationflags=ojo.OCULTO)
            self.assertTrue(self.c.detenido())


    def test_hud_orden_y_parada(self):
        vista = servidor.Vista(AJ)
        self.pensar.return_value = json.dumps(dict(accion="esperar", seg=5))
        with patch.object(servidor.acciones, "hablar"):
            self.assertTrue(vista.hacer("/api/preguntar", {"texto": "haz clic en Inicio"})["ok"])
            self.assertFalse(vista.control_pc("/orden", {"texto": "otro"}))
            self.assertTrue(vista.control_pc("/parar", {}))
            for _ in range(100):
                if not self.c.estado()["activo"]:
                    break
                time.sleep(.01)
            self.assertFalse(self.c.estado()["activo"])
            self.assertIsNone(vista.hacer("/api/oir", {}))


