"""HTTP solo en loopback, sin CORS ni registro de rutas, cuerpos o cabeceras."""
import hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import secrets

from .cliente import ruta
from .ejecutor import ESTADOS
from .protocolo import texto
from .sesion import hilo


class Peticion(BaseHTTPRequestHandler):
    def setup(self):
        self.request.settimeout(.8)
        super().setup()

    def log_message(self,*_):
        pass

    def responder(self,codigo=200,d=None):
        b = json.dumps(d if d is not None else {"ok":codigo==200}).encode()
        self.send_response(codigo)
        self.send_header("Content-Type","application/json")
        self.send_header("Cache-Control","no-store")
        self.send_header("Content-Length",str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def atender(self):
        if (self.headers.get("Origin") or
            not hmac.compare_digest(self.headers.get("X-Vista-Token","").encode(),self.server.token)):
            return self.responder(403)
        e = self.server.ejecutor
        if self.command=="GET":
            if self.path=="/estado":
                return self.responder(200,e.datos())
            return self.responder(404)
        try:
            n = int(self.headers.get("Content-Length",0))
            if not 0<=n<=32768:
                return self.responder(413)
            datos = json.loads(self.rfile.read(n)) if n else {}
            if not isinstance(datos,dict):
                raise ValueError()
            t = datos.get("texto","")
            if self.path=="/orden" and texto(t,6000,True):
                ok = e.orden(t)
            elif self.path=="/parar":
                e.parar()
                ok = True
            elif self.path=="/confirmar" and type(datos.get("si")) is bool:
                ok = e.confirmar(datos["si"])
            elif self.path=="/fase":
                estado,nivel = datos["estado"],datos.get("nivel",0)
                if (estado not in ESTADOS-{"confirmar"} or type(nivel) not in (float,int)
                    or not 0<=nivel<=1 or not (t=="" or texto(t,500,True))):
                    raise ValueError()
                if not e.activo:
                    e.fase(estado,t,nivel)
                ok = True
            else:
                return self.responder(400)
            self.responder(200 if ok else 409)
        except (ValueError,KeyError,TypeError,RecursionError):
            self.responder(400)

    do_GET = do_POST = atender


class Puente(ThreadingHTTPServer):
    def __init__(self,ejecutor,archivo=None):
        self.ejecutor = ejecutor
        self.archivo = archivo or ruta()
        self.token = secrets.token_hex(32).encode()
        super().__init__(("127.0.0.1",0),Peticion)
        self.archivo.parent.mkdir(parents=True,exist_ok=True)
        tmp = self.archivo.with_suffix(".tmp")
        tmp.write_text(json.dumps(dict(puerto=self.server_port,token=self.token.decode())),encoding="utf-8")
        os.replace(tmp,self.archivo)
        hilo(self.serve_forever,.05)

    def handle_error(self,*_):
        pass

    def cerrar(self):
        self.shutdown()
        self.server_close()
        self.archivo.unlink(missing_ok=True)
