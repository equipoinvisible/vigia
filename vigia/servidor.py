"""Servidor local del HUD. El servidor opcional de celular usa una dirección y un token independientes."""
from . import idioma
from .idioma import recurso, t as tr
import ctypes
import hmac
import http.server
import json
import os
import re
import secrets
import threading
from pathlib import Path

from . import acciones, cerebro, convoz, demo, manos_pc, mirada, ojo, ventana
from . import celular
from .ajustes import carpeta_datos, registro

HUD_DIR = Path(__file__).resolve().parent / "hud"
ARCHIVOS = {"/": ("index.html", "text/html; charset=utf-8"), "/hud.css": ("hud.css", "text/css; charset=utf-8"),
            "/hud.js": ("hud.js", "text/javascript; charset=utf-8")}
CSP = ("default-src 'none'; script-src 'self'; style-src 'self'; font-src 'self'; "
       "img-src 'self' blob: data:; connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")


class Ocupado(Exception):
    pass


class Vista:
    """Lo que ve el HUD y lo que hace cada botón."""

    def __init__(self, aj, es_demo=False):
        self.aj, self.es_demo = aj, es_demo
        if "idioma" in aj:
            idioma.configurar(aj["idioma"])
        self.cerrojo, self.pensando = threading.Lock(), threading.Lock()
        self.v = 1
        self.numero = 0
        self.cambio = threading.Lock()
        self.mirada, self.png, self.hud = None, None, None
        self.callado = threading.Event()
        self.celular = None
        self.inicio_pc = threading.Lock()
        self.ultimo_pc = None
        self.e = {"fase": "listo", "aviso": "", "ventana": None, "captura": 0, "pregunta": "", "modo": "", "respuesta": "",
                  "borrador": "", "comida": None, "tecla": aj["tecla"], "oido": False,
                  "notas": bool(aj.get("notas")), "opciones": acciones.opciones(aj), "demo": es_demo}
        if es_demo:
            self.png = demo.captura()
            self.e.update(demo.estado(), captura=1, opciones=demo.opciones())

    # ---------- Estado ----------
    def poner(self, **cambios):
        with self.cerrojo:
            self.e.update(cambios)
            self.v += 1

    def estado(self):
        pc = self.estado_pc() if not self.es_demo else None
        with self.cerrojo:
            if pc and pc != self.ultimo_pc:
                self.ultimo_pc = pc
                self.e.update(activo=pc["activo"], paso=pc["paso"], confirmar=pc["confirmar"],
                              estado=pc["estado"] if pc["activo"] else "")
                if pc["respuesta"]:
                    self.e.update(respuesta=pc["respuesta"], borrador="", comida=None)
                self.v += 1
            return {**self.e, "v": self.v}

    def aviso(self, texto, fase="listo"):
        self.poner(fase=fase, aviso=texto)

    # ---------- Mirar y preguntar ----------
    def mirar(self, pantalla=False, hwnd=None):
        with self.cambio:
            if self.pensando.locked():
                raise Ocupado(tr("Todavía estoy pensando la anterior."))
            return self._capturar(pantalla, hwnd)

    def _capturar(self, pantalla=False, hwnd=None):
        try:
            m = mirada.Mirada(hwnd or ojo.objetivo(), pantalla, self.aj)
        except Exception:
            self.mirada = self.png = None
            self.poner(ventana=None, captura=0, respuesta="", borrador="", comida=None, pregunta="")
            raise
        self.numero += 1
        self.mirada, self.png = m, m.png
        self.poner(ventana=m.publica(), captura=self.numero, aviso="", fase="listo", respuesta="", borrador="", comida=None, pregunta="")
        return m

    def preguntar(self, texto="", modo=None, voz=False):
        if not self.pensando.acquire(blocking=False):
            raise Ocupado(tr("Todavía estoy pensando la anterior."))
        try:
            texto = (texto or "").strip()[:2000]
            modo = modo if modo in cerebro.TAREAS else cerebro.modo_de(texto)
            with self.cambio:
                m = self._capturar() if voz or not self.mirada else self.mirada
            if voz and self.hud:
                try:
                    self.hud.mostrar(activar=False)
                except OSError:
                    pass
            self.poner(fase="pienso", aviso="", pregunta=texto if modo == "pregunta" else tr(cerebro.ETIQUETAS[modo]) + (f": {texto}" if texto else ""),
                       modo=modo, respuesta="", borrador="", comida=None)
            r = mirada.contestar(m, texto, modo, self.aj, voz)
            self.poner(fase="listo", respuesta=r["texto"], borrador=r["borrador"], comida=r["comida"])
            return r
        except (cerebro.ErrorCerebro, ojo.ErrorOjo) as e:
            self.aviso(str(e), "error")
            raise
        finally:
            self.pensando.release()

    def estado_pc(self):
        return manos_pc.canal().estado()

    def control_pc(self, ruta, d):
        if self.es_demo:
            return False
        if ruta == "/parar":
            manos_pc.detener()
            self.callado.set()
            return True
        if ruta == "/confirmar":
            if type(d.get("si")) is not bool:
                raise ValueError()
            return manos_pc.canal().responder(d["si"])
        texto = d.get("texto")
        if ruta != "/orden" or not isinstance(texto, str) or not 0 < len(texto.strip()) <= 2000:
            raise ValueError()
        texto.encode("utf-8")
        if re.fullmatch(r"(?:vig[ií]a[, ]+)?(?:para|stop)[.!]?", texto.strip(), re.I):
            return self.control_pc("/parar", {})
        respuesta = re.fullmatch(r"(?:vig[ií]a[, ]+)?(yes|sí|si|no)[.!]?", texto.strip(), re.I)
        if respuesta:
            pendiente = self.estado_pc().get("confirmar")
            return bool(pendiente and manos_pc.canal().responder(
                respuesta[1].lower() in ("yes", "sí", "si"), pendiente))
        with self.inicio_pc:
            if self.estado_pc()["activo"] or self.pensando.locked():
                return False
            inicio = threading.Event()
            aceptado = []

            def listo(ok):
                aceptado.append(ok)
                inicio.set()

            def hablar(t):
                acciones.hablar(t, self.aj, self.callado)

            def trabajar():
                try:
                    self.callado.clear()
                    r = manos_pc.ejecutar(texto, hablar, lambda t: manos_pc.confirmar(t, hablar),
                                          config=self.aj, al_iniciar=listo)
                    self.poner(fase="listo", aviso=r, respuesta=r)
                finally:
                    inicio.set()

            acciones.en_hilo(trabajar)
            inicio.wait()
            return bool(aceptado and aceptado[0])

    def _orden_escrita(self, texto):
        t = texto.strip().lower()
        if re.fullmatch(r"(?:vig[ií]a[, ]+)?(?:para|stop)[.!]?", t):
            return "/parar"
        if re.fullmatch(r"(?:vig[ií]a[, ]+)?(?:yes|sí|si|no)[.!]?", t):
            return "/orden"
        if re.match(r"^(?:vig[ií]a[, ]+)?(?:click (?:on )?|open |type .+ in |haz (?:doble )?click? |escribe .+ en |busca en .+ y |"
                    r"abre .+ y |llena |cierra |minimiza )", t):
            manos = convoz.manos(self.aj)
            if manos and hasattr(manos, "entender"):
                q = manos.entender(texto)
                if q and q[0] != "pc":
                    return None
            return "/orden"

    # ---------- Los botones ----------
    def hacer(self, ruta, d):
        """Atiende un POST del HUD. Devuelve un dict para contestar."""
        if ruta not in {"/api/mirar", "/api/preguntar", "/api/pegar", "/api/abrir", "/api/nota",
                        "/api/hablar", "/api/callar", "/api/olvidar", "/api/ocultar", "/api/voz",
                        "/api/orden", "/api/confirmar", "/api/parar"}:
            return None
        if not isinstance(d.get("texto", ""), str) or not isinstance(d.get("nombre", ""), str):
            raise ValueError(tr("Texto o nombre inválido."))
        modo = d.get("modo")
        if modo is not None and (not isinstance(modo, str) or modo not in cerebro.TAREAS):
            raise ValueError(tr("Modo no permitido."))
        if not isinstance(d.get("pantalla", False), bool):
            raise ValueError(tr("Opción de pantalla inválida."))
        if self.es_demo and ruta != "/api/ocultar":
            self.aviso(tr("Modo demostración: aquí no hago nada."))
            return {"ok": True}
        pc = ruta[4:] if ruta in ("/api/orden", "/api/confirmar", "/api/parar") else None
        if ruta == "/api/preguntar" and not modo:
            pc = self._orden_escrita(d.get("texto", ""))
        if pc:
            if not self.control_pc(pc, d):
                raise Ocupado(tr("Hay otro pedido o ya no queda una confirmación pendiente."))
            return {"ok": True}
        if ruta in ("/api/pegar", "/api/abrir") and self.estado_pc()["activo"]:
            raise Ocupado(tr("Hay una tarea en curso."))
        if ruta == "/api/mirar":
            self.mirar(pantalla=bool(d.get("pantalla")))
        elif ruta == "/api/preguntar":
            if self.pensando.locked():
                raise Ocupado(tr("Todavía estoy pensando la anterior."))
            acciones.en_hilo(self._preguntar_seguro, d.get("texto", ""), d.get("modo"))
        elif ruta == "/api/pegar":
            with self.cambio:
                if self.pensando.locked() or not self.e["borrador"] or d.get("captura") != self.e["captura"]:
                    raise Ocupado(tr("Vuelve a revisar el borrador antes de pegar."))
                self.aviso(acciones.pegar(d.get("texto", ""), self.mirada))
        elif ruta == "/api/abrir":
            if d.get("nombre") not in self.e["opciones"]:
                raise ValueError(tr("Destino fuera de la lista."))
            self.aviso(acciones.abrir(d["nombre"], self.aj))
        elif ruta == "/api/nota":
            e = self.estado()
            self.aviso(acciones.nota(self.aj, self.mirada, e["pregunta"], d.get("texto") or e["borrador"] or e["respuesta"]))
        elif ruta == "/api/hablar":
            acciones.en_hilo(self._hablar, d.get("texto") or self.estado()["respuesta"])
        elif ruta == "/api/callar":
            self.callado.set()
            acciones.callar(self.aj)
        elif ruta == "/api/olvidar":
            with self.cambio:
                if self.pensando.locked():
                    raise Ocupado(tr("Todavía estoy pensando la anterior."))
                self.mirada = self.png = None
                self.poner(ventana=None, captura=0, pregunta="", respuesta="", borrador="", comida=None, aviso=tr("Olvidé la captura."))
        elif ruta == "/api/ocultar":
            if self.hud:
                self.hud.ocultar()
        elif ruta == "/api/voz":
            return {"respuesta": self.por_voz(str(d.get("texto", "")))}
        else:
            return None
        return {"ok": True}

    def _preguntar_seguro(self, texto, modo):
        try:
            self.preguntar(texto, modo)
        except Ocupado as e:
            self.aviso(str(e))
        except (cerebro.ErrorCerebro, ojo.ErrorOjo):
            pass  # El aviso ya quedó en el HUD.
        except Exception as e:
            registro(f"preguntar: {type(e).__name__}")
            self.aviso(tr("Algo falló al preguntar. Prueba otra vez."), "error")

    def _hablar(self, texto):
        self.callado.clear()
        self.poner(fase="hablo")
        try:
            acciones.hablar(texto, self.aj, self.callado)
        except Exception as e:
            registro(f"hablar: {type(e).__name__}")
        self.poner(fase="listo")

    def por_voz(self, texto):
        """Vigía por voz («mira mi pantalla»): mira lo que tienes delante, lo muestra en el HUD y devuelve una respuesta corta."""
        r = self.preguntar(texto, None, voz=True)
        return r["borrador"] or r["texto"]

    # ---------- La tecla ----------
    def pulsada(self):
        try:
            h = self.hud and self.hud.buscar()
            if h and ojo.GetForegroundWindow() == h:
                self.hud.ocultar()
                return
            if not self.es_demo and not self.pensando.locked() and not self.estado_pc()["activo"]:
                self.mirar()
        except Exception as e:
            registro(f"tecla: {type(e).__name__}")
            self.aviso(tr("No pude mirar la ventana. Pulsa Mirar para reintentar."), "error")
        if self.hud:
            try:
                self.hud.mostrar()
            except OSError as e:
                registro("tecla: no se pudo abrir Edge")
                print(str(e), flush=True)


class Manejador(http.server.BaseHTTPRequestHandler):
    server_version, sys_version = "Vigia", ""

    def log_message(self, *_):
        pass

    def _mandar(self, codigo, cuerpo, tipo, extra=None):
        self.send_response(codigo)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(cuerpo)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(cuerpo)

    def _json(self, codigo, datos):
        self._mandar(codigo, json.dumps(datos, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def _permitido(self, token=None):
        s = self.server
        if len(self.headers.get_all("Host", [])) != 1 or self.headers.get("Host") not in s.hosts:
            self._json(403, {"error": tr("Host no permitido.")})
            return False
        origen = self.headers.get("Origin")
        if origen is not None and (len(self.headers.get_all("Origin")) > 1 or origen not in s.origenes):
            self._json(403, {"error": tr("Origen no permitido.")})
            return False
        if token is None:
            token = self.headers.get("X-Vista-Token", "")
        if not token.isascii() or not hmac.compare_digest(token, s.token):
            self._json(401, {"error": tr("Falta el token.")})
            return False
        return True

    def do_GET(self):
        ruta = self.path.partition("?")[0]
        partes = ruta.split("/", 2)
        if len(partes) == 3 and "/" + partes[2] in ARCHIVOS:
            if not self._permitido(partes[1]):
                return
            nombre, tipo = ARCHIVOS["/" + partes[2]]
            extra = {"Content-Security-Policy": CSP, "X-Frame-Options": "DENY"} if nombre.endswith(".html") else None
            contenido = (HUD_DIR / nombre).read_bytes()
            if nombre == "index.html" and self.server.vista.celular:
                boton = (b'<button popovertarget="vincular">QR</button><div popover id="vincular">'
                         b'<img src="qr.svg" width="270" height="270" alt="Vincular celular"></div>')
                contenido = contenido.replace(b"</header>", boton + b"</header>", 1)
            return self._mandar(200, recurso(nombre, contenido), tipo, extra)
        if len(partes) == 3 and partes[2] == "qr.svg":
            if not self._permitido(partes[1]):
                return
            ruta = "/api/qr.svg"
        elif not self._permitido():
            return
        vista = self.server.vista
        if ruta == "/api/qr.svg" and vista.celular:
            return self._mandar(200, celular.qr_svg(vista.celular), "image/svg+xml")
        if ruta == "/api/pc":
            return self._json(200, vista.estado_pc())
        if ruta == "/api/estado":
            return self._json(200, vista.estado())
        if ruta == "/api/captura":
            png = vista.png
            return self._mandar(200, png, "image/png") if png else self._json(404, {"error": tr("Sin captura.")})
        self._json(404, {"error": tr("No existe.")})

    def do_POST(self):
        try:
            largo = int(self.headers.get("Content-Length") or 0)
            if largo < 0:
                raise ValueError
        except ValueError:
            return self._json(400, {"error": tr("Longitud inválida.")})
        if largo > 65536:
            return self._json(413, {"error": tr("Demasiado grande.")})
        # Windows puede descartar el 401 si cerramos el socket con datos sin consumir.
        self.connection.settimeout(5)
        cuerpo = self.rfile.read(largo)
        if not self._permitido():
            return
        try:
            d = json.loads(cuerpo or b"{}")
            if not isinstance(d, dict):
                raise ValueError
        except (ValueError, RecursionError):
            return self._json(400, {"error": tr("JSON inválido.")})
        ruta = self.path.partition("?")[0]
        try:
            r = self.server.vista.hacer(ruta, d)
        except ValueError:
            return self._json(400, {"error": tr("Acción o parámetros no permitidos.")})
        except Ocupado as e:
            return self._json(409, {"error": str(e)})
        except (cerebro.ErrorCerebro, ojo.ErrorOjo, OSError) as e:
            self.server.vista.aviso(str(e)[:200], "error")
            return self._json(500, {"error": str(e)[:200]})
        except Exception as e:
            registro(f"post: {type(e).__name__}")
            return self._json(500, {"error": tr("Algo falló.")})
        return self._json(200, r) if r is not None else self._json(404, {"error": tr("No existe.")})


def crear_servidor(vista, puerto=0):
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", int(puerto)), Manejador)
    srv.daemon_threads = True
    srv.vista, srv.token = vista, secrets.token_urlsafe(24)
    p = srv.server_address[1]
    srv.hosts = {f"127.0.0.1:{p}", f"localhost:{p}"}
    srv.origenes = {f"http://127.0.0.1:{p}", f"http://localhost:{p}"}
    return srv


def servir(aj, puerto=0, sin_ventana=False, es_demo=False):
    """Inicia el servidor y, salvo en modo manual, la tecla global."""
    sesion = mutex = None
    vista = Vista(aj, es_demo)
    if not sin_ventana:
        ventana.leer_tecla(aj["tecla"])
        if not ventana.ruta_edge():
            raise OSError(tr("No encuentro Microsoft Edge para abrir el HUD."))
        crear = ojo._f(ojo.k32, "CreateMutexW", ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int, ctypes.c_wchar_p)
        mutex = crear(None, False, "VigiaHUD")
        if not mutex:
            raise ctypes.WinError(ctypes.get_last_error())
        if ctypes.get_last_error() == 183:
            ojo.CloseHandle(mutex)
            raise OSError(tr("Vigía ya está abierto."))
    try:
        with crear_servidor(vista, puerto) as srv:
            if aj.get("celular") is True and not es_demo:
                vista.celular = celular.Servidor(vista)
                acciones.en_hilo(vista.celular.serve_forever)
            p = srv.server_port
            url = f"http://127.0.0.1:{p}/{srv.token}/"
            if sin_ventana:
                print(tr("Dirección privada de Vigía: {url}").format(url=url), flush=True)
            else:
                vista.hud = ventana.HUD(url, aj)
                if not es_demo:
                    ojo.limpiar()
                    sesion = carpeta_datos() / "sesion.json"
                    sesion.write_text(json.dumps({"puerto": p, "token": srv.token, "pid": os.getpid()}), encoding="utf-8")

                def fallo(texto):
                    print(texto, flush=True)
                    vista.aviso(texto, "error")
                    vista.hud.mostrar()

                def cambio(tecla):
                    aviso = "" if tecla == aj["tecla"] else tr("{ocupada} ocupado. Usa {tecla} mientras se libera.").format(ocupada=aj['tecla'], tecla=tecla)
                    vista.poner(tecla=tecla, aviso=aviso)
                    print(aviso or tr("Vigía · {tecla} para abrir · Ctrl+C para salir").format(tecla=tecla), flush=True)
                    registro(f"tecla: {tecla}")

                acciones.en_hilo(ventana.escuchar_tecla, aj["tecla"], lambda: acciones.en_hilo(vista.pulsada), fallo, cambio, True)
            srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        if vista.celular:
            vista.celular.shutdown()
            vista.celular.server_close()
        if sesion:
            sesion.unlink(missing_ok=True)
        if vista.hud:
            vista.hud.cerrar()
        if mutex:
            ojo.CloseHandle(mutex)
