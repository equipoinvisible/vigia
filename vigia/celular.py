"""Servidor opcional para una LAN de confianza. La URL de vinculación solo aparece en Vista."""
from .idioma import recurso, t as tr
import hmac
import http.server
import ipaddress
import json
import re
import secrets
import socket
import threading
import time
from collections import deque
from pathlib import Path

MOVIL = Path(__file__).resolve().parents[1] / "movil"
REDES = tuple(map(ipaddress.ip_network, ("192.168.0.0/16", "10.0.0.0/8", "172.16.0.0/12")))
TIPOS = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
         ".css": "text/css; charset=utf-8", ".svg": "image/svg+xml", ".png": "image/png",
         ".woff2": "font/woff2", ".webmanifest": "application/manifest+json", ".ico": "image/x-icon"}


def privada(ip):
    try:
        return any(ipaddress.IPv4Address(ip) in red for red in REDES)
    except ValueError:
        return False


def direccion(aj):
    ip = aj.get("ip_celular")
    if not ip:
        candidatas = {item[4][0] for item in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)
                      if privada(item[4][0])}
        if len(candidatas) != 1:
            raise ValueError(tr("Indica la IPv4 de casa en ip_celular."))
        ip = candidatas.pop()
    if not privada(ip):
        raise ValueError(tr("Se necesita una IP privada de casa."))
    return ip, int(aj.get("puerto_celular", 0))


def qr_svg(srv):
    from .puntero import generar_qr
    m = generar_qr(f"http://{srv.host}/#token={srv.token}")
    n = len(m) + 8
    celdas = "".join(f"M{x+4} {y+4}h1v1h-1z" for y, fila in enumerate(m)
                     for x, oscuro in enumerate(fila) if oscuro)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {n} {n}" shape-rendering="crispEdges">'
            f'<rect width="100%" height="100%" fill="white"/><path d="{celdas}"/></svg>').encode()


class Servidor(http.server.ThreadingHTTPServer):
    def __init__(self, vista):
        self.vista = vista
        self.token = secrets.token_urlsafe(32)
        self.lock = threading.Lock()
        self.pedidos = deque()
        self.conexiones = threading.BoundedSemaphore(16)
        super().__init__(direccion(vista.aj), Manejador)
        self.host = f"{self.server_address[0]}:{self.server_port}"

    def verify_request(self, request, addr):
        return privada(addr[0])

    def process_request(self, request, addr):
        if not self.conexiones.acquire(False):
            self.shutdown_request(request)
            return
        request.settimeout(4)
        super().process_request(request, addr)

    def process_request_thread(self, request, addr):
        try:
            super().process_request_thread(request, addr)
        finally:
            self.conexiones.release()

    def admitir(self, ip, orden):
        ahora = time.monotonic()
        with self.lock:
            while self.pedidos and self.pedidos[0][0] <= ahora - 60:
                self.pedidos.popleft()
            if len(self.pedidos) >= 600 or sum(i == ip for _, i, _ in self.pedidos) >= 180:
                return False
            if orden and sum(o for _, _, o in self.pedidos) >= 10:
                return False
            self.pedidos.append((ahora, ip, orden))
            return True


class Manejador(http.server.BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def _enviar(self, codigo, datos, tipo="application/json"):
        cuerpo = datos if isinstance(datos, bytes) else json.dumps(datos).encode()
        self.send_response(codigo)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(cuerpo)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; "
                         "form-action 'none'; object-src 'none'; img-src 'self' data:")
        self.end_headers()
        self.wfile.write(cuerpo)

    def _autorizar(self, api):
        s, h = self.server, self.headers
        ip = self.client_address[0]
        tokens = h.get_all("X-Vista-Token", [])
        valido = len(tokens) == 1 and tokens[0].isascii() and hmac.compare_digest(tokens[0], s.token)
        if (not privada(ip) or h.get_all("Host") != [s.host]
                or h.get_all("Origin") not in (None, ["http://" + s.host])):
            return 403
        if not (valido and self.path == "/parar") and not s.admitir(ip, valido and self.path == "/orden"):
            return 429
        if api and not valido:
            return 401

    def do_GET(self):
        ruta = self.path.partition("?")[0]
        if codigo := self._autorizar(ruta == "/estado"):
            return self._enviar(codigo, {"error": tr("Acceso rechazado.")})
        if ruta == "/estado":
            return self._enviar(200, self.server.vista.estado_pc())
        # La página es pública dentro de la LAN. El fragmento del QR no viaja en la petición.
        nombre = "index.html" if ruta == "/" else ruta[1:]
        if re.fullmatch(r"(?:[\w-]+/)*[\w.-]+", nombre):
            p = (MOVIL / nombre).resolve()
            if p.is_relative_to(MOVIL) and p.suffix in TIPOS and p.is_file():
                return self._enviar(200, recurso(p.name, p.read_bytes()), TIPOS[p.suffix])
        self._enviar(404, {"error": tr("Recurso no disponible.")})

    def do_POST(self):
        try:
            longitudes = self.headers.get_all("Content-Length", [])
            if len(longitudes) > 1 or "Transfer-Encoding" in self.headers:
                raise ValueError
            n = int(longitudes[0]) if longitudes else 0
            if not 0 <= n <= 8192:
                return self._enviar(413, {})
            bruto = self.rfile.read(n)
            if codigo := self._autorizar(True):
                return self._enviar(codigo, {"error": tr("Acceso rechazado.")})
            d = json.loads(bruto or b"{}")
            if not isinstance(d, dict) or len(bruto) != n:
                raise ValueError
            if self.path not in ("/orden", "/confirmar", "/parar"):
                return self._enviar(404, {})
            ok = self.server.vista.control_pc(self.path, d)
            self._enviar(200 if ok else 409, {"ok": ok})
        except (ValueError, RecursionError):
            self._enviar(400, {"error": tr("Pedido inválido.")})
