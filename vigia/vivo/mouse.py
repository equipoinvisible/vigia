"""Entrada física, verificación independiente del modelo y auxiliares UIA separados."""
from ..idioma import t as tr
import json
import math
import os
import queue
import re
import subprocess
import threading
import time
import unicodedata

from .. import entrada_pc as pc, ojo
from ..entrada_pc import Bloqueado, Prohibido
from .protocolo import CLICS, teclas
from .atajos import normal
from .sesion import hilo

# Tope, no espera fija: Chrome suele contestar entre 40 y 120 ms, y sin respuesta no se sabe si el botón dice «Enviar».
PRESUPUESTO_UIA = .15
JUEGO = re.compile(r"r5apex|easy[ _-]?anti[ _-]?cheat|battleye|vanguard|vgc\.exe")
PROTEGIDO = re.compile(
    r"\b(?:uac|loginui|lockapp|consent\.exe|logonui|credentialui\w*|windows ?hello|"
    r"control de cuentas de usuario|user account control|pantalla de bloqueo|lock screen|"
    r"1password|bitwarden|keepass\w*|lastpass|dashlane|nordpass|password manager|"
    r"securityhealth\w*|sechealthui\w*|windows security|seguridad de windows|"
    r"credenciales|credentials|credentialmanager|credwiz|credprovhost|"
    r"proton[ -]?pass|roboform|(?:administrador|gestor) de contrasenas)\b")
SECRETO = re.compile(
    r"\b(?:password|contrasena|passcode|pin|otp|2fa|cvv|cvc|iban|one.time (?:password|code)|"
    r"verification code|codigo (?:de (?:un solo uso|un uso|verificacion|seguridad|acceso)|sms)|"
    r"(?:credit |debit )?card number|account number|tarjeta de (?:credito|debito)|cuenta bancaria|n(?:umero|ro)\.? ?(?:de )?(?:la |mi )?tarjeta|"
    r"numero de cuenta)\b")
AGENTE = re.compile(r"claude|codex|antigravity")
NAVEGADORES = {"chrome.exe","msedge.exe","firefox.exe","brave.exe","opera.exe","vivaldi.exe"}
ACEPTA = re.compile(r"\b(?:permitir|aprobar|allow|approve|conceder|autorizar|authorize|authorise|grant|dar permiso)\b")
AFIRMA = re.compile(r"^(?:ok|aceptar|accept|si|yes|confirmar|confirm|continuar|continue|de acuerdo|agree|i agree|okay|proceed)$")
RIESGO = re.compile(
    r"\b(?:enviar|envia|mandar|manda|publicar|publica|comentar|send|publish|post|submit comment|"
    r"comprar|compra|pagar|pago|transferir|transferencia|suscrib\w*|suscripcion|finalizar pedido|"
    r"delete|remove|format|reset|order|check[ -]?out|unsubscribe|sign[ -]?out|log[ -]?out|"
    r"comment|submit|payment|wire|empty bin|empty the (?:recycle bin|trash)|"
    r"accept permissions?|authorize|authorise|"
    r"formatear|restablecer|cancelar suscripcion|cerrar sesion|"
    r"buy|pay|purchase|place order|transfer|subscribe|subscription|"
    r"(?:borrar|eliminar|suprimir) (?:para siempre|definitivamente|permanentemente|de forma permanente)|"
    r"vaciar (?:la )?papelera|empty (?:recycle bin|trash)|(?:permanently delete|delete permanently|delete forever)|"
    r"(?:des)?instala(?:r|cion)?|(?:un)?install(?:ation)?|aceptar permisos|grant permissions?)\b|➤")
TERMINAL = re.compile(r"\b(?:cmd|pwsh|powershell|conhost|windowsterminal|terminal|iterm|bash|wsl|mintty|"
                      r"consolewindowclass|termcontrol|cascadia\w*|xterm)\b")
MENSAJE = re.compile(r"whatsapp|telegram|messenger|discord|slack|gmail|outlook|correo|e-?mail|"
                      r"mensaje|message|comentario|comment|chat\b|teams\b|redactar|compose|reply|inbox|direct message|text message|sms|responder|bandeja de entrada")
BUSCAR = re.compile(r"busca\w*|search|omnibox|address bar|barra de direcciones|urlbar")
DEFENSA = re.compile(r"defender|firewall|antivirus|proteccion en tiempo real|real.time protection|"
                      r"proteccion contra virus|virus . threat protection|cortafuegos|virus and threat protection|virus protection|windows security|anti-virus|tamper protection|seguridad de windows")
APAGAR = re.compile(r"desacti\w*|apag\w*|disable\w*|turn off|turn .* off|switch off|switch .* off|power off|deactivat\w*|shut ?down|\boff\b|\bstop\b|set-mppreference|netsh.*\boff\b|"
                     r"stop-service|remove-mppreference|set-netfirewallprofile|sc stop")


def datos(d,*campos):
    return normal(" ".join(str(d.get(c) or "") for c in campos))


def entorno(d):
    ventana = datos(d,"proceso","titulo","clase")
    if JUEGO.search(datos(d,"proceso")):  # Por programa: una página que hable de «Vanguard» no es un juego.
        raise Prohibido(tr("Este juego usa antitrampas. Podrían cerrarte la cuenta si envío entradas."))
    if PROTEGIDO.search(ventana):
        raise Prohibido(tr("Esta ventana está protegida."))
    if d.get("elevado"):
        raise Prohibido(tr("La ventana se abrió como administrador. Windows no acepta mis entradas."))


def consola(d):
    return (normal(d.get("titulo","")) in ("ejecutar","run") or
            TERMINAL.search(datos(d,"proceso","clase","clases","campo")))


def permiso(orden,k,v,d,local=False):
    entorno(d)
    if d.get("protegido") or d.get("bloqueado"):
        raise Prohibido(tr("Campo de contraseña."))
    if d.get("invisible"):
        raise Bloqueado(tr("El control no está visible."))
    etiqueta = (d.get("accion") or d.get("nombre") or "").strip()
    boton = normal(etiqueta.replace("&",""))
    campo = datos(d,"campo","nombre","clases")
    contexto = datos(d,"proceso","titulo","clase","dialogo","nombres","clases","campo","nombre","accion")
    dialogo = datos(d,"dialogo","nombres","titulo")
    if PROTEGIDO.search(datos(d,"dialogo","clases")):
        raise Prohibido(tr("Esta ventana está protegida."))
    keys = teclas(v) if k=="tecla" else teclas(v[0],True) if k=="mantiene" else ()
    enter = bool(keys and keys[-1]==13)
    activa = k in CLICS or k=="arrastra" or enter or bool(keys and keys[-1]==32)
    escribe = k=="escribe" or bool(keys)
    texto = normal(d.get("borrador","")+v) if k=="escribe" else ""
    if k=="escribe" and re.search(r"[\u200b-\u200f\u2028-\u202e\u2060-\u206f\ufeff]",v) and consola(d):
        raise Prohibido(tr("No puedo comprobar los caracteres del comando."))
    if escribe and (SECRETO.search(campo) or SECRETO.search(normal(orden)) or
                    SECRETO.search(texto) or re.search(r"(?<!\d)(?:\d[ -]?){13,19}(?!\d)",texto)):
        raise Prohibido(tr("No puedo introducir datos de acceso ni bancarios."))
    if escribe and re.search(r"set-mppreference\s+-disable|set-netfirewallprofile.*-enabled\s+false",texto):
        raise Prohibido(tr("No puedo desactivar las protecciones del equipo."))
    if (activa or escribe) and ((DEFENSA.search(contexto) and
            (APAGAR.search(boton+" "+normal(orden)+" "+dialogo) or
             re.search("toggle|switch|checkbox|interruptor",campo))) or
            (DEFENSA.search(texto+" "+normal(orden)) and APAGAR.search(texto+" "+normal(orden)))):
        raise Prohibido(tr("No puedo desactivar las protecciones del equipo."))
    if not activa and k!="escribe" and not keys:
        return ""
    acepta = ACEPTA.search(boton) and not re.search(r"\b(no permitir|denegar|don.t allow|disallow)\b",boton)
    generico = AFIRMA.fullmatch(boton)
    if AGENTE.search(contexto) and (acepta and activa or
            (ACEPTA.search(dialogo) or re.search(r"permisos?|permissions?",dialogo)) and
            (enter or generico and activa or keys and keys[-1] in (49,65,83,89,32))):
        raise Prohibido(tr("Solo tú puedes aprobar permisos de un agente."))
    terminal = consola(d)
    envio = enter or (k=="escribe" and "\n" in v)
    if terminal:
        if ((keys and ((17 in keys and keys[-1]==86) or (16 in keys and keys[-1]==45)))
                or (k in ("derecho","medio") and normal(d.get("titulo","")) not in ("ejecutar","run"))):
            raise Prohibido(tr("No puedo comprobar el comando pegado. Escríbelo completo."))
        if (envio or (activa and (generico or boton in ("ejecutar","run"))) or
                keys in ((17,77),(17,74))):
            comando = d.get("comando","") + (v if k=="escribe" else "")
            if not comando.strip() or re.search(r"[\u200b-\u200f\u2028-\u202e\u2060-\u206f\ufeff]",comando):
                raise Prohibido(tr("No puedo mostrar el comando completo. Ejecútalo tú."))
            if (SECRETO.search(normal(comando)) or
                    (DEFENSA.search(normal(comando)) and APAGAR.search(normal(comando)))):
                raise Prohibido(tr("No puedo ejecutar ese comando protegido."))
            return tr("Ejecutar en ")+d["proceso"]+"\n"+comando
    if not terminal and envio:
        documento = (d["proceso"].lower() in ("notepad.exe","wordpad.exe","winword.exe")
                     and not MENSAJE.search(datos(d,"campo","titulo")))
        if (BUSCAR.search(campo) or documento) and not (acepta or generico or RIESGO.search(boton)):
            return ""
        if MENSAJE.search(contexto):
            mensaje = d.get("borrador","") + (v if k=="escribe" else "")
            return tr("Enviar en ")+d["proceso"]+"\n"+(mensaje or etiqueta or tr("El mensaje actual"))
    if keys and 16 in keys and keys[-1]==46:
        return tr("Eliminar definitivamente la selección")
    # La fila de una lista («Factura: pago pendiente…») trae mucho texto; un botón, pocas palabras.
    if activa and (acepta or len(boton)<=60 and RIESGO.search(boton) or
                   (generico or enter and not boton) and
                   (RIESGO.search(dialogo) or ACEPTA.search(dialogo) or re.search(r"\b(permisos?|permissions?)\b",dialogo))):
        detalle = d.get("dialogo") or d.get("proceso","")
        return (etiqueta or tr("Confirmar"))+" · "+detalle+"\n"+d.get("borrador","")
    return ""


class UIA:
    def __init__(self):
        self.lock = threading.Lock()
        self.p = None
        self.cerrado = False
        hilo(self.calentar)

    def calentar(self):
        with self.lock:
            if self.cerrado or (self.p and self.p.poll() is None):
                return
            self.listo = threading.Event()
            self.salida = queue.Queue()
            self.pendiente = 0
            self.p = subprocess.Popen(["powershell.exe","-NoLogo","-NoProfile","-NonInteractive",
                "-ExecutionPolicy","Bypass","-File",str(ojo.AQUI/"uia.ps1"),"-Vivo"],
                stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
                text=True,encoding="utf-8",creationflags=ojo.OCULTO)
            hilo(self.leer,self.p,self.salida,self.listo)
            # Inicializar el deserializador y UIA antes de la primera consulta.
            self.p.stdin.write('{"calentar":true}\n')
            self.p.stdin.flush()

    @staticmethod
    def leer(p,q,listo):
        try:
            for linea in p.stdout:
                if linea.strip()=="caliente":
                    listo.set()
                else:
                    q.put(linea)
        finally:
            q.put("{}")
            p.stdout.close()
            p.stdin.close()

    def cerrar(self):
        self.cerrado = True
        if self.p:
            self.p.kill()

    def pedir(self, limite=None, **datos):
        fin = limite or time.monotonic()+.25
        with self.lock:
            try:
                if not self.p or self.p.poll() is not None:
                    raise OSError()
                if not self.listo.wait(max(0,fin-time.monotonic())):
                    raise Bloqueado(tr("Windows aún está preparando los controles."))
                if self.pendiente:
                    # Una respuesta tardía nunca pertenece al clic siguiente.
                    if self.salida.empty() and time.monotonic()-self.pendiente>2:
                        raise OSError()
                    self.salida.get(timeout=max(0,fin-time.monotonic()))
                    self.pendiente = 0
                if time.monotonic()>=fin:
                    raise Bloqueado(tr("Windows no respondió a tiempo."))
                self.pendiente = time.monotonic()
                self.p.stdin.write(json.dumps(datos)+"\n")
                self.p.stdin.flush()
                r = json.loads(self.salida.get(timeout=max(0,fin-time.monotonic())))
                self.pendiente = 0
            except queue.Empty:
                raise Bloqueado(tr("Windows no respondió a tiempo."))
            except (OSError,ValueError):
                if self.p:
                    self.p.kill()
                self.p = None
                hilo(self.calentar)
                raise Bloqueado(tr("Windows no respondió a tiempo."))
            if r.get("bloqueado"):
                raise Prohibido(tr("Windows no pudo verificar un destino seguro."))
            return r

    def inspeccionar(self,p=None,ajustar=False,limite=None):
        d = identificar(p)
        if p is None:
            d["foco"] = pc._foco(opcional=True)
        x,y = p or (0,0)
        try:
            meta = self.pedir(limite,h=d["hwnd"],p=p is not None,x=x,y=y,ajustar=ajustar)
        except Prohibido:
            raise
        except (Bloqueado,TimeoutError,OSError):
            meta = {}
        return {**meta,**d}


def identificar(p=None):
    h = pc.ventana(p)
    pid = ojo.pid(h) if h else 0
    if not pid:
        raise Bloqueado(tr("No identifico la ventana."))
    if pid==os.getpid():
        raise Bloqueado(tr("No puedo accionar mi propia interfaz."))
    d = dict(hwnd=h,pid=pid,proceso=ojo.proceso(pid),titulo=ojo.titulo(h),
             clase=ojo.clase(h),elevado=pc.elevado(pid))
    entorno(d)
    if not d["proceso"]:
        raise Bloqueado(tr("No identifico el programa."))
    return d


def vigilar_frente():
    h = pc.ventana()
    if h:
        entorno(dict(proceso=ojo.proceso(ojo.pid(h)),titulo=ojo.titulo(h)))


def mover(punto,velocidad,comprobar):
    origen = pc.cursor()
    virtual = ojo.escritorio_virtual()
    dur = min(.22,.09+math.dist(origen,punto)/12000)*{"normal":1,"rapida":.5,"instantanea":0}[velocidad]
    inicio = time.monotonic()
    while True:
        comprobar()
        t = min(1,(time.monotonic()-inicio)/dur) if dur else 1
        f = t*t*(3-2*t)
        pc.mover(tuple(round(x+(y-x)*f) for x,y in zip(origen,punto)),virtual)
        if t>=1:
            return
        time.sleep(.006)


def combo(ks,comprobar,duracion=0):
    if not ks:
        raise Prohibido(tr("Combinación de teclas no permitida."))
    def evento(vk,flags):
        extendida = 33<=vk<=40 or vk in (45,46,91) or 173<=vk<=179
        return pc._tecla(vk,flags=flags|int(extendida))
    bajar = [evento(k,0) for k in ks]
    soltar = [evento(k,2) for k in reversed(ks)]
    if not duracion:
        return pc._enviar(bajar+soltar)
    try:
        pc._enviar(bajar)
        fin = time.monotonic()+min(duracion,5)
        while time.monotonic()<fin:
            comprobar()
            time.sleep(.006)
    finally:
        pc._enviar(soltar)


class Manos:
    velocidad = "normal"

    def __init__(self):
        self.uia = UIA()
        self.listador = UIA()
        self.limpiar()

    def limpiar(self):
        self.borrador = ""
        self.destino = None
        self.movimiento = 0
        self.instante_entrada = None

    def programa(self):
        return identificar()["proceso"]

    def listar(self,limite):
        d = identificar()
        respuesta = self.listador.pedir(limite=limite,h=d["hwnd"],lista=True)
        if pc.ventana()!=d["hwnd"]:
            return []
        controles = []
        for c in respuesta.get("controles",[])[:80]:
            if (c.get("uid") and not c.get("protegido") and
                    not SECRETO.search(normal(c["nombre"])) and
                    not PROTEGIDO.search(normal(c["nombre"]))):
                controles.append(dict(c,hwnd=d["hwnd"],pid=d["pid"]))
        return controles

    def resolver(self,v,foto,comprobar):
        if type(v) is int:
            if not 1<=v<=len(foto.controles):
                raise Bloqueado(tr("Ese número no está en la foto."))
            return foto.controles[v-1]
        def clave(s):
            s = s.replace("…","").replace("...","").strip().casefold()
            return "".join(c for c in unicodedata.normalize("NFD",s) if not unicodedata.combining(c))
        fin = time.monotonic()+3
        while time.monotonic()<fin:
            comprobar()
            try:
                # Con .35 s un programa lento contestaba siempre tarde y nunca se encontraba el botón.
                lista = self.listar(min(fin,time.monotonic()+1.2))
            except Prohibido:
                raise
            except Bloqueado:
                lista = []
            if time.monotonic()>=fin:
                break
            candidatos = [d for d in lista if clave(d["nombre"])==clave(v)]
            if len(candidatos)>1:
                raise Bloqueado(tr("Hay varios controles con ese nombre. Usa el número."))
            if candidatos:
                return candidatos[0]
            time.sleep(min(.06,max(0,fin-time.monotonic())))
        raise Bloqueado(tr("No apareció un control con ese nombre en 3 s."))

    def buscar(self,nombre):
        try:
            d = self.uia.pedir(h=pc.ventana(),nombre=nombre,limite=time.monotonic()+PRESUPUESTO_UIA)
        except Bloqueado:
            return None
        return d if d.get("centro") else None

    def editable(self):
        return bool(pc.ventana())

    def abrir(self,v,orden,confirmar,comprobar):
        nombre = normal(v)
        if PROTEGIDO.search(nombre):
            raise Prohibido(tr("Destino protegido."))
        app = None
        if not v.startswith(("http://","https://")) and nombre.removesuffix(".exe") not in pc.APPS:
            app = self.uia.pedir(inicio=v,limite=time.monotonic()+2).get("app","")
            if not app or re.search(r'["/\\\x00-\x1f]',app) or PROTEGIDO.search(normal(app)):
                raise Bloqueado(tr("No encuentro esa aplicación en Inicio."))
        comprobar()
        antes = pc.ventana()
        self.instante_entrada = time.monotonic()
        if app:
            os.startfile("shell:AppsFolder\\"+app)
        else:
            pc.abrir(v)
        inicio = time.monotonic()
        esperado = pc.APPS.get(nombre.removesuffix(".exe"))
        while time.monotonic()<inicio+5:
            comprobar()
            h = pc.ventana()
            # Si ya estaba al frente (una pestaña nueva en el mismo Chrome), la ventana no cambia.
            misma = h==antes
            if h and ojo.pid(h)!=os.getpid() and (not misma or time.monotonic()-inicio>.6):
                nuevo = identificar()
                proceso = nuevo["proceso"].lower()
                if misma:
                    if (proceso==esperado or nombre in normal(nuevo["titulo"]) or
                            v.startswith(("http://","https://")) and proceso in NAVEGADORES):
                        return
                elif not esperado or esperado=="calc.exe" or proceso==esperado:
                    return
            time.sleep(.02)
        raise Bloqueado(tr("La aplicación no tomó el foco."))

    def ejecutar(self,k,v,foto,orden,confirmar,comprobar,local=False,etiqueta=""):
        self.movimiento = 0
        self.instante_entrada = None
        def seguro():
            comprobar()
            vigilar_frente()

        seguro()
        if k == "abre":
            self.limpiar()
            return self.abrir(v,orden,confirmar,seguro)
        p = fin = None
        control = None
        if k == "pulsa":
            control = self.resolver(v,foto,comprobar)
            x,y,a,b = control["rect"]
            p,k = (x+a//2,y+b//2),"clic"
            seguro()
        elif k == "control" and local:
            p,k = tuple(v["centro"]),"clic"
            etiqueta = v.get("accion","")
        elif k in CLICS or k in ("arrastra","mueve"):
            p = foto.punto(v[:2])
            if k=="arrastra":
                fin = foto.punto(v[2:])
        elif k=="rueda":
            p = pc.cursor()
        limite = time.monotonic()+PRESUPUESTO_UIA
        def verificar_uid(dato,confirmado=False):
            if control and (not control.get("uid") or control["uid"] not in (dato.get("ancestros") or [dato.get("id")])
                            or any(control[c]!=dato.get(c) for c in ("hwnd","pid"))):
                if confirmado:
                    raise Prohibido(tr("Cambió el destino de la confirmación."))
                raise Bloqueado(tr("El control desapareció o cambió."))

        d = self.uia.inspeccionar(p,k in CLICS and not local and control is None,limite)
        verificar_uid(d)
        if (local and isinstance(v,dict) and d.get("id") and
                v.get("uid") not in d.get("ancestros",[d["id"]])):
            raise Bloqueado(tr("El control no está visible."))
        if control is None and "centro" in d and k in CLICS:
            centro = tuple(d["centro"])
            if pc.ventana(centro)==pc.ventana(p):
                p = centro
        destinos = [(d,p)]
        if fin:
            destinos.append((self.uia.inspeccionar(fin,limite=limite),fin))
        destino = (d.get("hwnd"),d.get("pid"))
        if getattr(self,"destino",None)!=destino:
            self.borrador = ""
        def evaluar(dato):
            if self.borrador:
                dato = dict(dato,borrador=self.borrador,comando=self.borrador)
            aviso = permiso(orden,k,v,dato,local)
            for rotulo in (etiqueta,control["nombre"] if control else ""):
                if not rotulo:
                    continue
                # Una etiqueta propuesta solo puede añadir una restricción. Nunca
                # sustituye la validación de Windows ni es prueba de consentimiento.
                extra = dict(dato,accion=rotulo,nombre=rotulo,campo=rotulo,
                             dialogo=datos(dato,"dialogo")+" "+rotulo)
                advertencia = permiso(orden,k,v,extra,local)
                aviso = aviso or advertencia
            return aviso
        avisos = [evaluar(dato) for dato,_ in destinos]
        if any(avisos):
            if k=="doble" or k=="mantiene":
                raise Prohibido(tr("Para esta acción usa una sola pulsación."))
            confirmar(" → ".join(dict.fromkeys(x for x in avisos if x)))
        seguro()

        def desplazar(pos):
            inicio = time.monotonic()
            try:
                mover(pos,"instantanea" if local else self.velocidad,seguro)
            finally:
                self.movimiento += time.monotonic()-inicio

        if p and k!="rueda":
            pc.esperar_libre(seguro)
            desplazar(p)
        if any(avisos):
            for (dato,pos),aviso in zip(destinos,avisos):
                nuevo = self.uia.inspeccionar(pos,limite=time.monotonic()+.12)
                verificar_uid(nuevo,confirmado=True)
                uid = dato.get("uid") or dato.get("id")
                if (any(nuevo.get(c)!=dato.get(c) for c in ("hwnd","pid","foco")) or
                        uid and uid not in nuevo.get("ancestros",[nuevo.get("id")]) or evaluar(nuevo)!=aviso):
                    raise Prohibido(tr("Cambió el destino de la confirmación."))
        elif control:
            actual = self.uia.inspeccionar(p,limite=time.monotonic()+PRESUPUESTO_UIA)
            verificar_uid(actual)
            if evaluar(actual):
                raise Bloqueado(tr("Cambió la acción del control."))
        elif k in CLICS and d.get("id") and time.monotonic()<limite+self.movimiento:
            # Un hover puede cambiar la etiqueta. Solo frenar si aparece un riesgo nuevo.
            actual = self.uia.inspeccionar(p,limite=limite+self.movimiento)
            if evaluar(actual):
                raise Bloqueado(tr("Cambió la acción del control."))
        if fin and pc.ventana(fin)!=destinos[1][0]["hwnd"]:
            raise Bloqueado(tr("Cambió el final del arrastre."))
        pc.verificar(d,p,seguro)
        seguro()
        self.instante_entrada = time.monotonic()-self.movimiento
        if k in CLICS:
            if k=="medio":
                pc.pulsar(False,medio=True)
            else:
                pc.pulsar(k=="derecho",k=="doble")
        elif fin:
            try:
                pc._enviar([pc._mouse(2)])
                desplazar(fin)
            finally:
                pc._enviar([pc._mouse(4)])
        elif k=="escribe":
            for i in range(0,len(v),256):
                if i:
                    nuevo = self.uia.inspeccionar(limite=time.monotonic()+PRESUPUESTO_UIA)
                    if nuevo.get("id") and d.get("id") and nuevo["id"]!=d["id"]:
                        raise Bloqueado(tr("Cambió el campo de escritura."))
                    evaluar(nuevo)
                    pc.verificar(d,None,seguro)
                    seguro()
                pc.escribir(v[i:i+256])
        elif k=="volumen" and local:
            combo((v,),seguro)
        elif k=="tecla":
            ks = teclas(v)
            combo(ks,seguro)
            if ks==(91,82):
                # Evitar que el comando llegue al programa anterior a Win+R.
                limite = time.monotonic()+2
                while time.monotonic()<limite:
                    seguro()
                    h = pc.ventana()
                    if h and normal(ojo.titulo(h)) in ("ejecutar","run"):
                        break
                    time.sleep(.015)
                else:
                    raise Bloqueado(tr("La aplicación no tomó el foco."))
        elif k=="mantiene":
            combo(teclas(v[0],True),seguro,v[1])
        elif k=="rueda":
            pc.scroll(*v)
        elif k!="mueve":
            raise Bloqueado(tr("Paso desconocido."))
        self.destino = destino
        if k=="escribe" and not any(avisos):
            self.borrador += v
        elif k not in ("mueve","rueda"):
            self.borrador = ""
