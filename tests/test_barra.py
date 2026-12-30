"""Pruebas sin ventanas, foco ni movimiento del mouse para la barra, gestos del orbe y freno."""
from vigia import idioma as _idioma
_idioma.IDIOMA_POR_DEFECTO = "es"
_idioma.configurar("es")
import ctypes as c
import math
import threading
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from vigia.vivo.barra import (
    Barra,
    ControlOrbe,
    EstadoBarra,
    FrenoMouse,
    MENSAJE_FRENO,
    enviar_orden,
    posicion_barra,
    rect_animacion,
    tiempo_doble_clic,
)
from vigia.vivo import ventanas


class TiempoYGestoOrbe(unittest.TestCase):
    def test_tiempo_doble_clic_tope_350ms(self):
        self.assertAlmostEqual(tiempo_doble_clic(500), 0.35)
        self.assertAlmostEqual(tiempo_doble_clic(350), 0.35)
        self.assertAlmostEqual(tiempo_doble_clic(220), 0.22)
        self.assertAlmostEqual(tiempo_doble_clic(0), 0.35)

    def test_un_clic_espera_ventana_y_luego_escucha(self):
        ctrl = ControlOrbe(ventana_doble_clic=0.35)
        self.assertEqual(ctrl.presionar(100, 100, 50, 50, 1.00), [])
        self.assertEqual(ctrl.soltar(100, 100, 1.05), [])
        self.assertEqual(ctrl.tick(1.20), [])
        self.assertEqual(ctrl.tick(1.39), [])
        self.assertEqual(ctrl.tick(1.40), [("clic",)])
        self.assertEqual(ctrl.tick(2.00), [])

    def test_doble_clic_no_dispara_clic_simple(self):
        ctrl = ControlOrbe(ventana_doble_clic=0.35, distancia_doble_clic=8.0)
        self.assertEqual(ctrl.presionar(100, 100, 50, 50, 1.00), [])
        self.assertEqual(ctrl.soltar(100, 100, 1.04), [])
        self.assertEqual(ctrl.tick(1.18), [])
        # Segundo clic dentro de 350 ms y a 3 px de distancia
        self.assertEqual(ctrl.presionar(103, 100, 50, 50, 1.22), [])
        # Incluso si se mantiene pulsado más allá de 1.04+0.35, no debe disparar clic simple
        self.assertEqual(ctrl.tick(1.45), [])
        self.assertEqual(ctrl.soltar(103, 100, 1.46), [("doble_clic",)])
        self.assertEqual(ctrl.tick(2.00), [])

    def test_dos_clics_lentos_son_dos_clics_simples(self):
        ctrl = ControlOrbe(ventana_doble_clic=0.35)
        eventos = []
        eventos += ctrl.presionar(100, 100, 50, 50, 1.00)
        eventos += ctrl.soltar(100, 100, 1.04)
        eventos += ctrl.tick(1.45)  # pasa el límite de 350 ms
        eventos += ctrl.presionar(100, 100, 50, 50, 1.50)
        eventos += ctrl.soltar(100, 100, 1.54)
        eventos += ctrl.tick(1.95)
        self.assertEqual(eventos, [("clic",), ("clic",)])

    def test_dos_clics_separados_no_son_doble_clic(self):
        ctrl = ControlOrbe(ventana_doble_clic=0.35, distancia_doble_clic=8.0)
        eventos = []
        eventos += ctrl.presionar(100, 100, 50, 50, 1.00)
        eventos += ctrl.soltar(100, 100, 1.03)
        # Rápido (120 ms después), pero separado 35 px
        eventos += ctrl.presionar(135, 100, 50, 50, 1.15)
        eventos += ctrl.soltar(135, 100, 1.18)
        eventos += ctrl.tick(1.60)
        self.assertNotIn(("doble_clic",), eventos)
        self.assertEqual(eventos, [("clic",)])

    def test_arrastre_supera_4px_inicia_al_instante_y_no_clica(self):
        ctrl = ControlOrbe()
        self.assertEqual(ctrl.presionar(100, 100, 200, 300, 1.00), [])
        # <= 4 px no inicia arrastre
        self.assertEqual(ctrl.mover(103, 102, 1.01), [])
        self.assertFalse(ctrl.arrastrando)
        # > 4 px inicia al instante, sin soltar
        acc = ctrl.mover(105, 100, 1.02)
        self.assertEqual(acc, [("iniciar_arrastre",), ("mover", 205, 300)])
        self.assertTrue(ctrl.arrastrando)
        # Movimientos posteriores solo mueven
        self.assertEqual(ctrl.mover(120, 110, 1.03), [("mover", 220, 310)])
        self.assertEqual(ctrl.soltar(120, 110, 1.05), [("fin_arrastre",)])
        self.assertEqual(ctrl.tick(2.00), [])


class EstadoYPosicionBarra(unittest.TestCase):
    def test_abrir_y_cerrar_con_doble_clic(self):
        est = EstadoBarra()
        area = (0, 0, 1920, 1040)
        acc1 = est.alternar(1770, 400, area, hwnd_previo=1234)
        self.assertEqual(acc1[0], "abrir")
        self.assertTrue(est.abierta)
        self.assertEqual(est.hwnd_previo, 1234)
        acc2 = est.alternar(1770, 400, area, hwnd_previo=1234)
        self.assertEqual(acc2, ("cerrar", True, 1234))
        self.assertFalse(est.abierta)

    def test_arrastre_cierra_y_conserva_texto(self):
        est = EstadoBarra()
        area = (0, 0, 1920, 1040)
        est.abrir(0, 400, area, hwnd_previo=55)
        est.actualizar_texto("abre el navegador y busca")
        acc = est.al_arrastrar_orbe()
        self.assertEqual(acc, ("cerrar", True, 55))
        self.assertFalse(est.abierta)
        self.assertEqual(est.texto, "abre el navegador y busca")
        # Al volver a abrir, el borrador sigue ahí
        acc2 = est.abrir(1770, 400, area, hwnd_previo=55)
        self.assertEqual(acc2[0], "abrir")
        self.assertEqual(acc2[2], "abre el navegador y busca")

    def test_foco_fuera_vacia_cierra_con_texto_queda(self):
        est = EstadoBarra()
        area = (0, 0, 1920, 1040)
        est.abrir(0, 400, area, hwnd_previo=77)
        self.assertEqual(est.al_perder_foco(), ("cerrar", False, None))
        self.assertFalse(est.abierta)

        est.abrir(0, 400, area, hwnd_previo=77)
        est.actualizar_texto("borrador pendiente")
        self.assertIsNone(est.al_perder_foco())
        self.assertTrue(est.abierta)
        self.assertEqual(est.texto, "borrador pendiente")

    def test_enter_y_escape(self):
        est = EstadoBarra()
        area = (0, 0, 1920, 1040)
        est.abrir(0, 400, area, hwnd_previo=99)
        est.actualizar_texto("hola vigia")
        self.assertEqual(est.al_escape(), ("cerrar", True, 99))
        self.assertFalse(est.abierta)
        self.assertEqual(est.texto, "hola vigia")

        est.abrir(0, 400, area, hwnd_previo=99)
        self.assertEqual(est.al_enter(), ("enviar", "hola vigia", 99))
        self.assertFalse(est.abierta)
        self.assertEqual(est.texto, "")

    def test_orbe_en_las_4_esquinas_y_monitor_izquierdo_negativo(self):
        monitores = [
            ("principal", (0, 0, 1920, 1040)),
            ("izquierda_negativo", (-1920, 0, 1920, 1040)),
            ("izquierda_arriba_negativo", (-2560, -1440, 2560, 1400)),
        ]
        for nombre, area in monitores:
            mx, my, mw, mh = area
            esquinas = [
                ("sup_izq", mx, my, "derecha"),
                ("sup_der", mx + mw - 150, my, "izquierda"),
                ("inf_izq", mx, my + mh - 150, "derecha"),
                ("inf_der", mx + mw - 150, my + mh - 150, "izquierda"),
            ]
            for pos, ox, oy, lado_esperado in esquinas:
                with self.subTest(monitor=nombre, esquina=pos):
                    dest = posicion_barra(ox, oy, area)
                    bx, by, bw, bh, lado = dest
                    self.assertEqual(lado, lado_esperado)
                    self.assertGreaterEqual(bx, mx)
                    self.assertLessEqual(bx + bw, mx + mw)
                    self.assertGreaterEqual(by, my)
                    self.assertLessEqual(by + bh, my + mh)
                    # Cada fotograma de la animación queda dentro del monitor y crece desde el orbe
                    prev_w = 0
                    for p in (0.0, 0.25, 0.5, 0.75, 1.0):
                        ax, ay, aw, ah = rect_animacion(dest, p)
                        self.assertGreaterEqual(aw, prev_w)
                        prev_w = aw
                        self.assertGreaterEqual(ax, mx)
                        self.assertLessEqual(ax + aw, mx + mw)
                        self.assertEqual((ay, ah), (by, bh))
                        if lado == "izquierda":
                            self.assertEqual(ax + aw, bx + bw)
                        else:
                            self.assertEqual(ax, bx)


class EnterConVigiaActivo(unittest.TestCase):
    def test_enter_detiene_vigia_activo_y_manda_nueva_orden(self):
        llamadas = []

        class MotorFalso:
            def __init__(self):
                self.activo = True
                self.permiso = SimpleNamespace(texto="")
                self._pasos_parar = 2

            def parar(self):
                llamadas.append("parar")

            def orden(self, texto):
                if self.activo:
                    return False
                llamadas.append(("orden", texto))
                return True

        motor = MotorFalso()
        ahora = [0.0]

        def dormir_falso(dt):
            ahora[0] += dt
            motor._pasos_parar -= 1
            if motor._pasos_parar <= 0:
                motor.activo = False

        ok = enviar_orden(motor, "  abre el bloc de notas  ",
                          dormir=dormir_falso, reloj=lambda: ahora[0])
        self.assertTrue(ok)
        self.assertEqual(llamadas, ["parar", ("orden", "abre el bloc de notas")])

    def test_enter_con_vigia_dormido_no_llama_parar(self):
        motor = Mock(activo=False, permiso=SimpleNamespace(texto=""))
        motor.orden.return_value = True
        self.assertTrue(enviar_orden(motor, "dime la hora"))
        motor.parar.assert_not_called()
        motor.orden.assert_called_once_with("dime la hora")


class PruebasFrenoMouse(unittest.TestCase):
    def test_vibrado_optico_1_a_3px_durante_5s_no_para(self):
        freno = FrenoMouse(umbral_px=40.0, ventana_s=0.25)
        freno.actualizar_reposo(500, 500)
        # 500 muestras cada 10 ms = 5.0 segundos, oscilando 1..3 px alrededor de (500, 500)
        patron = [(2, 1), (-1, 2), (3, -2), (-2, -1), (1, 3), (-3, 0), (0, -2), (2, -3)]
        for i in range(500):
            dx, dy = patron[i % len(patron)]
            t = i * 0.01
            self.assertFalse(freno.evento("mover", 500 + dx, 500 + dy, t, flags=0),
                             f"Falso freno en paso {i}, t={t:.2f}s")

    def test_movimiento_60px_para(self):
        freno = FrenoMouse(umbral_px=40.0, ventana_s=0.25)
        freno.actualizar_reposo(400, 400)
        # En 10 pasos de 6 px durante 100 ms -> supera 40 px y frena
        freno_activado = False
        for i in range(1, 11):
            if freno.evento("mover", 400 + i * 6, 400, i * 0.01, flags=0):
                freno_activado = True
                break
        self.assertTrue(freno_activado)

    def test_movimiento_60px_en_un_salto_y_coordenadas_negativas_para(self):
        freno = FrenoMouse(umbral_px=40.0, ventana_s=0.25)
        freno.actualizar_reposo(-1500, 300)
        self.assertTrue(freno.evento("mover", -1440, 300, 0.05, flags=0))

    def test_movimientos_pequenos_espaciados_mas_de_250ms_no_paran(self):
        freno = FrenoMouse(umbral_px=40.0, ventana_s=0.25)
        freno.actualizar_reposo(100, 100)
        self.assertFalse(freno.evento("mover", 130, 100, 0.10, flags=0))
        self.assertFalse(freno.evento("mover", 160, 100, 0.50, flags=0))

    def test_movimiento_inyectado_y_clic_inyectado_no_paran(self):
        freno = FrenoMouse(umbral_px=40.0, ventana_s=0.25)
        freno.actualizar_reposo(100, 100)
        # Vigía mueve 800 px y hace clic con flags & 1
        self.assertFalse(freno.evento("mover", 900, 500, 0.05, flags=1))
        self.assertFalse(freno.evento("clic", 900, 500, 0.06, flags=1))
        # Vibrado físico posterior de 2 px desde la nueva posición tampoco para
        self.assertFalse(freno.evento("mover", 902, 500, 0.08, flags=0))

    def test_clic_fisico_para(self):
        freno = FrenoMouse(umbral_px=40.0, ventana_s=0.25)
        self.assertTrue(freno.evento("clic", 300, 300, 0.10, flags=0))


class IntegracionEscritorioSinVentanas(unittest.TestCase):
    def _crear_escritorio(self):
        with patch.object(ventanas, "monitor", return_value=(0, 0, 1920, 1040)), \
             patch.object(ventanas.pc, "cursor", return_value=(500, 500)), \
             patch.object(ventanas.ajustes, "carpeta_datos") as carpeta:
            carpeta.return_value = Mock(__truediv__=Mock(return_value=Mock(
                read_text=Mock(side_effect=OSError),
                write_text=Mock(),
            )))
            esc = ventanas.Escritorio(demo=True)
        esc.x, esc.y = 1770, 400
        esc.orbe = Mock(h=101)
        esc.burbuja = Mock(h=102)
        esc.capa = Mock(h=103)
        esc.motor = Mock(
            activo=False,
            stop=threading.Event(),
            permiso=SimpleNamespace(texto=""),
            manos=SimpleNamespace(velocidad="normal"),
        )
        esc.barra = BarraFalsa()
        return esc

    def test_doble_clic_abre_y_cierra_barra_incluso_con_vigia_activo(self):
        esc = self._crear_escritorio()
        esc.motor.activo = True
        esc.microfono = Mock()
        reloj = [10.0]
        pos = [(1800, 450)]
        with patch.object(ventanas, "monitor", return_value=(0, 0, 1920, 1040)), \
             patch.object(ventanas.pc, "cursor", side_effect=lambda: pos[0]), \
             patch.object(ventanas, "capturar"), \
             patch.object(ventanas, "defecto", return_value=0), \
             patch.object(ventanas.u, "ReleaseCapture"), \
             patch.object(ventanas.u, "GetDoubleClickTime", return_value=500), \
             patch.object(ventanas.ojo, "GetForegroundWindow", return_value=999), \
             patch.object(ventanas.time, "monotonic", side_effect=lambda: reloj[0]):
            # Primer doble clic -> abre barra, no llama microfono
            esc.mensajes(101, 0x201, 0, 0)
            reloj[0] += 0.03
            esc.mensajes(101, 0x202, 0, 0)
            reloj[0] += 0.12
            esc.mensajes(101, 0x201, 0, 0)
            reloj[0] += 0.03
            esc.mensajes(101, 0x202, 0, 0)
            self.assertTrue(esc.barra.abierta)
            esc.microfono.assert_not_called()

            # Segundo doble clic -> cierra barra
            reloj[0] += 0.50
            esc.mensajes(101, 0x201, 0, 0)
            reloj[0] += 0.03
            esc.mensajes(101, 0x202, 0, 0)
            reloj[0] += 0.12
            esc.mensajes(101, 0x201, 0, 0)
            reloj[0] += 0.03
            esc.mensajes(101, 0x202, 0, 0)
            self.assertFalse(esc.barra.abierta)
            esc.microfono.assert_not_called()

    def test_arrastre_cierra_barra_al_pasar_4px_y_conserva_texto(self):
        esc = self._crear_escritorio()
        esc.barra.abrir(esc.x, esc.y, (0, 0, 1920, 1040), hwnd_previo=999)
        esc.barra.estado.actualizar_texto("texto a medio escribir")
        pos = [(1800, 450)]
        reloj = [1.0]
        with patch.object(ventanas, "monitor", return_value=(0, 0, 1920, 1040)), \
             patch.object(ventanas.pc, "cursor", side_effect=lambda: pos[0]), \
             patch.object(ventanas, "capturar"), \
             patch.object(ventanas, "defecto", return_value=0), \
             patch.object(ventanas.u, "ReleaseCapture"), \
             patch.object(ventanas.u, "GetDoubleClickTime", return_value=500), \
             patch.object(ventanas.time, "monotonic", side_effect=lambda: reloj[0]):
            esc.mensajes(101, 0x201, 0, 0)
            # 3 px -> todavía abierta
            pos[0] = (1803, 450)
            esc.mensajes(101, 0x200, 0, 0)
            self.assertTrue(esc.barra.abierta)
            # 5 px -> se cierra al instante, sin haber soltado (0x202)
            pos[0] = (1805, 450)
            esc.mensajes(101, 0x200, 0, 0)
            self.assertFalse(esc.barra.abierta)
            self.assertEqual(esc.barra.estado.texto, "texto a medio escribir")
            esc.mensajes(101, 0x202, 0, 0)

    def test_raton_frena_con_60px_y_muestra_mensaje_globo(self):
        esc = self._crear_escritorio()
        esc.motor.activo = True
        esc.freno.actualizar_reposo(200, 200)
        ev_vib = ventanas.EventoMouse(pt=ventanas.w.POINT(202, 201), flags=0)
        ev_iny = ventanas.EventoMouse(pt=ventanas.w.POINT(900, 200), flags=1)
        ev_real = ventanas.EventoMouse(pt=ventanas.w.POINT(960, 200), flags=0)
        with patch.object(ventanas, "siguiente", return_value=0), \
             patch.object(ventanas, "hilo", side_effect=lambda fn, *a: fn(*a)), \
             patch.object(ventanas.time, "monotonic", side_effect=[1.0, 1.02, 1.05]):
            esc.raton(0, 0x200, c.addressof(ev_vib))
            self.assertFalse(esc.motor.stop.is_set())
            esc.raton(0, 0x200, c.addressof(ev_iny))
            self.assertFalse(esc.motor.stop.is_set())
            esc.raton(0, 0x200, c.addressof(ev_real))
        self.assertTrue(esc.motor.stop.is_set())
        esc.motor.parar.assert_called_once_with(True)
        self.assertEqual(esc.cola.get(), ("dormido", MENSAJE_FRENO, 0))

    def test_clic_en_orbe_no_dispara_freno_mouse(self):
        esc = self._crear_escritorio()
        esc.motor.activo = True
        ev_orbe = ventanas.EventoMouse(pt=ventanas.w.POINT(esc.x + 50, esc.y + 50), flags=0)
        ev_fuera = ventanas.EventoMouse(pt=ventanas.w.POINT(100, 100), flags=0)
        with patch.object(ventanas, "siguiente", return_value=0), \
             patch.object(ventanas, "hilo", side_effect=lambda fn, *a: fn(*a)):
            esc.raton(0, 0x201, c.addressof(ev_orbe))
            self.assertFalse(esc.motor.stop.is_set())
            esc.raton(0, 0x201, c.addressof(ev_fuera))
        self.assertTrue(esc.motor.stop.is_set())
        self.assertEqual(esc.cola.get(), ("dormido", MENSAJE_FRENO, 0))

    def test_barra_solo_encola_sin_tocar_tkinter(self):
        barra = Barra(al_enviar=Mock(), iniciar=False)
        barra.abrir(10, 20, (0, 0, 1920, 1040), hwnd_previo=123)
        barra.alternar(10, 20, (0, 0, 1920, 1040), hwnd_previo=123)
        barra.al_arrastrar_orbe()
        barra.permitir_grabacion(True)
        barra.cerrar(False)
        ops = []
        while not barra._cola.empty():
            ops.append(barra._cola.get_nowait()[0])
        self.assertEqual(ops, ["abrir", "alternar", "arrastre", "grabar", "cerrar"])
        self.assertIsNone(barra._raiz)


class BarraFalsa:
    """Doble de prueba en memoria que delega en EstadoBarra sin crear ventanas."""

    def __init__(self):
        self.estado = EstadoBarra()
        self.hwnd = 555
        self.grabar = False

    @property
    def abierta(self):
        return self.estado.abierta

    def contiene(self, x, y):
        return self.estado.contiene(x, y)

    def abrir(self, ox, oy, area, hwnd_previo=None):
        self.estado.abrir(ox, oy, area, hwnd_previo)

    def cerrar(self, restaurar_foco=True):
        self.estado.cerrar(restaurar_foco)

    def alternar(self, ox, oy, area, hwnd_previo=None):
        self.estado.alternar(ox, oy, area, hwnd_previo)

    def al_arrastrar_orbe(self):
        self.estado.al_arrastrar_orbe()

    def permitir_grabacion(self, si):
        self.grabar = bool(si)


if __name__ == "__main__":
    unittest.main()
