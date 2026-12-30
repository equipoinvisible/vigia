"""HTTP por loopback. Las direcciones de la LAN y la entrada de Windows son ficticias."""
from vigia import idioma as _idioma
_idioma.IDIOMA_POR_DEFECTO = "es"
_idioma.configurar("es")
import http.client
import json
import secrets
import threading
import time
from unittest.mock import Mock, patch

from vigia import celular, manos_pc, servidor, turnos
from tests.test_vista import AJ, Aislada


class LANLocal(celular.Servidor):
    def get_request(self):
        sock, (_, puerto) = super().get_request()
        return sock, ("192.168.1.14", puerto)


class Celular(Aislada):
    def setUp(self):
        super().setUp()
        self.c = turnos.Canal("Prueba" + secrets.token_hex(12))
        self.enterContext(patch.object(turnos, "_canal", self.c))
        self.vista = servidor.Vista(AJ)
        with patch.object(celular, "direccion", return_value=("127.0.0.1", 0)):
            self.srv = self.enterContext(LANLocal(self.vista))
        self.srv.host = "192.168.1.2:5500"
        self.vista.celular = self.srv
        self.iniciar(self.srv)

    def iniciar(self, srv):
        h = threading.Thread(target=srv.serve_forever, args=(.01,), daemon=True)
        h.start()
        self.addCleanup(h.join, 1)
        self.addCleanup(srv.shutdown)

    def pedir(self, ruta, datos=None, token=True, **headers):
        headers.setdefault("Host", self.srv.host)
        if token:
            headers.setdefault("X-Vista-Token", self.srv.token)
        con = http.client.HTTPConnection(*self.srv.server_address, timeout=2)
        try:
            con.request("GET" if datos is None else "POST", ruta, None if datos is None else json.dumps(datos), headers)
            r = con.getresponse()
            return r.status, r.read()
        finally:
            con.close()

    def test_ip_privada_estricta(self):
        for ip in ("8.8.8.8", "127.0.0.1", "0.0.0.0", "172.15.1.1", "172.32.0.1", "169.254.1.2", "::1"):
            self.assertFalse(self.srv.verify_request(None, (ip, 123)))
            with self.assertRaises(ValueError):
                celular.direccion({"ip_celular": ip})
        for ip in ("10.1.2.3", "192.168.1.1", "172.16.0.1", "172.31.255.1"):
            self.assertTrue(self.srv.verify_request(None, (ip, 123)))

    def test_token_host_origin(self):
        for ruta, d in [("/orden", {"texto": "simulado"}), ("/estado", None), ("/confirmar", {"si": True}), ("/parar", {})]:
            self.assertEqual(self.pedir(ruta, d, token=False)[0], 401)
            self.assertEqual(self.pedir(ruta, d, **{"X-Vista-Token": "otro"})[0], 401)
            self.assertEqual(self.pedir(ruta, d, Host="localhost")[0], 403)
            self.assertEqual(self.pedir(ruta, d, Origin="https://example.invalid")[0], 403)
            self.assertEqual(self.pedir(ruta, d, Origin="null")[0], 403)
        self.assertEqual(self.pedir("/estado", Origin="http://" + self.srv.host)[0], 200)

    def test_recursos_y_qr_solo_local(self):
        self.assertGreaterEqual(len(self.srv.token), 40)
        for ruta in ("/", "/movil.css", "/movil.js"):
            codigo, body = self.pedir(ruta, token=False)
            self.assertEqual(codigo, 200)
            self.assertNotIn(self.srv.token.encode(), body)
        for ruta in ("/../PASE.md", "/api/qr.svg", "/api/captura", "/%2e%2e/archivo.js"):
            self.assertEqual(self.pedir(ruta)[0], 404)
        local = self.enterContext(servidor.crear_servidor(self.vista))
        self.iniciar(local)
        self.assertNotEqual(local.token, self.srv.token)
        con = http.client.HTTPConnection(*local.server_address, timeout=2)
        self.addCleanup(con.close)
        con.request("GET", "/api/qr.svg")
        self.assertEqual(con.getresponse().status, 401)
        con.request("GET", "/" + local.token + "/qr.svg")
        self.assertIn(b"<svg", con.getresponse().read())

    def test_limites_y_validacion(self):
        self.assertEqual(self.pedir("/confirmar", {"si": "sí"})[0], 400)
        self.assertEqual(self.pedir("/confirmar", {"si": True})[0], 409)
        self.assertEqual(self.pedir("/orden", {"texto": " "})[0], 400)
        with patch.object(self.vista, "control_pc", return_value=True):
            for _ in range(9):
                self.assertEqual(self.pedir("/orden", {"texto": "prueba"})[0], 200)
            self.assertEqual(self.pedir("/orden", {"texto": "prueba"})[0], 429)
            self.assertEqual(self.pedir("/parar", {})[0], 200)

    def test_orden_confirmar_estado_parar(self):
        pedido = threading.Event()
        def bucle(texto, pedir, hud, aj, max_pasos, comprobar):
            self.c.poner(paso="Paso 1 de 15")
            if pedir("Enviar"):
                pedido.set()
            while True:
                comprobar()
                time.sleep(.01)

        with patch.object(manos_pc, "_bucle", side_effect=bucle), patch.object(manos_pc, "pc") as pc, \
                patch.object(manos_pc, "puntero", return_value=Mock()), patch.object(servidor.acciones, "hablar") as hablar:
            pc.freno.return_value = False
            self.assertEqual(self.pedir("/orden", {"texto": "prueba"})[0], 200)
            for _ in range(50):
                e = json.loads(self.pedir("/estado")[1])
                if e["confirmar"]:
                    break
                time.sleep(.01)
            self.assertEqual(e["confirmar"], "Enviar")
            self.assertEqual(e["paso"], "Paso 1 de 15")
            hud = self.vista.estado()
            self.assertEqual(hud["confirmar"], "Enviar")
            self.assertTrue(hud["activo"])
            self.assertEqual(self.pedir("/confirmar", {"si": True})[0], 200)
            self.assertTrue(pedido.wait(1))
            self.assertGreater(self.vista.estado()["v"], hud["v"])
            self.assertEqual(self.pedir("/confirmar", {"si": True})[0], 409)
            self.assertEqual(self.pedir("/parar", {})[0], 200)
            for _ in range(100):
                if not self.c.estado()["activo"]:
                    break
                time.sleep(.01)
            self.assertIn("detenida", self.c.estado()["respuesta"])
            self.assertEqual(hablar.call_count, 2)
