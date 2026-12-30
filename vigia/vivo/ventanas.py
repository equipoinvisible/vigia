"""Ventanas Win32 sin activación y eventos físicos. Todos los HWND viven en el hilo de la interfaz."""
from ..idioma import t as tr
import ctypes as c
from ctypes import wintypes as w
import json
import math
import queue
import textwrap
import time
from contextlib import ExitStack

from .. import ajustes, entrada_pc as pc, ojo
from .barra import Barra, ControlOrbe, FrenoMouse, MENSAJE_FRENO, enviar_orden, tiempo_doble_clic
from .captura import monitor
from .graficos import Superficie, gd, P, I, U, ref
from .orbe import pintar
from .sesion import hilo

u,k,f = ojo.u32,ojo.k32,ojo._f
L,S = c.c_ssize_t,c.c_size_t
PROC = c.WINFUNCTYPE(L,P,U,S,L)
HOOK = c.WINFUNCTYPE(L,I,S,L)
CLICS_MOUSE = (0x201,0x204,0x207,0x20B)


class EventoMouse(c.Structure):
    _fields_ = [("pt",w.POINT),("dato",w.DWORD),("flags",w.DWORD),("tiempo",w.DWORD),("extra",S)]


class Clase(c.Structure):
    _fields_ = [("estilo",U),("proc",PROC),("extra",I),("bytes",I),
                ("mod",P),("icono",P),("cursor",P),("fondo",P),
                ("menu",w.LPCWSTR),("nombre",w.LPCWSTR)]


mod = f(k,"GetModuleHandleW",P,w.LPCWSTR)(None)
crear = f(u,"CreateWindowExW",P,U,w.LPCWSTR,w.LPCWSTR,U,I,I,I,I,P,P,P,P)
defecto = f(u,"DefWindowProcW",L,P,U,S,L)
mostrar = f(u,"ShowWindow",I,P,I)
afinidad = f(u,"SetWindowDisplayAffinity",I,P,U)
actualizar = f(u,"UpdateLayeredWindow",I,P,P,P,P,P,P,U,P,U)
capturar = f(u,"SetCapture",P,P)
destruir = f(u,"DestroyWindow",I,P)
temporizar = f(u,"SetTimer",S,P,S,U,P)
poner_hook = f(u,"SetWindowsHookExW",P,I,HOOK,P,U)
siguiente = f(u,"CallNextHookEx",L,P,I,S,L)
quitar = f(u,"UnhookWindowsHookEx",I,P)
menu_nuevo = f(u,"CreatePopupMenu",P)
agregar = f(u,"AppendMenuW",I,P,U,S,w.LPCWSTR)
menu_ver = f(u,"TrackPopupMenu",I,P,U,I,I,I,P,P)
menu_fin = f(u,"DestroyMenu",I,P)
evento = f(k,"CreateEventW",P,P,I,I,w.LPCWSTR)
activar = f(k,"SetEvent",I,P)
esperar = f(k,"WaitForSingleObject",U,P,U)
abrir_evento = f(k,"OpenEventW",P,U,I,w.LPCWSTR)


def senal(nombre):
    h = evento(None,False,False,"Local\\Vigia"+nombre)
    if h:
        activar(h)
        ojo.CloseHandle(h)


def oyendo():
    """True o False según el micrófono de la voz de Vigía. None si esa voz no está abierta."""
    h = abrir_evento(0x100000,False,"Local\\VigiaOyendo")
    if not h:
        return None
    try:
        return esperar(h,0)==0
    finally:
        ojo.CloseHandle(h)


class Capa:
    def __init__(self,pila,ancho,alto,interactivo=False):
        self.s = pila.enter_context(Superficie(ancho,alto))
        estilo = 0x08080088 | (0 if interactivo else 0x20)
        self.h = crear(estilo,"VistaVivo",tr("Vigía Vivo"),0x80000000,0,0,ancho,alto,None,None,mod,None)
        if not self.h:
            raise c.WinError(c.get_last_error())
        pila.callback(destruir,self.h)
        self.excluir(True)
        self.visible = False

    def excluir(self,si):
        if not afinidad(self.h,17 if si else 0):
            raise OSError(tr("No pude proteger la capa de las capturas."))

    def ver(self,si):
        if si!=self.visible:
            mostrar(self.h,8 if si else 0)
            self.visible = si

    def enviar(self,x,y):
        s = self.s
        gd.GdipFlush(s.g,1)
        if not actualizar(self.h,None,ref(w.POINT(x,y)),ref(w.SIZE(s.w,s.h)),s.dc,
                          ref(w.POINT(0,0)),0,ref(U(0x01FF0000)),2):
            raise c.WinError(c.get_last_error())
        self.ver(True)


def pantalla_completa():
    h = ojo.GetForegroundWindow()
    if not h or ojo.clase(h) in ("Progman","WorkerW","Shell_TrayWnd"):
        return False
    r = w.RECT()
    if not f(u,"GetClientRect",I,P,P)(h,ref(r)):
        return False
    p = w.POINT()
    f(u,"ClientToScreen",I,P,P)(h,ref(p))
    x,y,an,al = monitor((p.x+r.right//2,p.y+r.bottom//2))
    return p.x<=x and p.y<=y and p.x+r.right>=x+an and p.y+r.bottom>=y+al


class Escritorio:
    def __init__(self,demo=False):
        self.demo = demo
        self.cola = queue.SimpleQueue()
        self.micro = self.grabar = self.oculto = False
        self.juego = True
        self.nivel = self.hasta = self.salto = self.revision = self.proximo = 0
        self.estado,self.texto = "dormido",""
        self.frase = ""
        self.permanente = False
        self.cache = {}
        self.ultimo_esc = 0
        self.esc_abajo = False
        self.barra = None
        self._ventana_previa = None
        self.control = ControlOrbe(tiempo_doble_clic(u.GetDoubleClickTime()))
        self.freno = FrenoMouse()
        self.ruta = ajustes.carpeta_datos()/"orbe.json"
        x,y,an,al = monitor(pc.cursor(),True)
        self.x,self.y = x+an-150,y+(al-150)//2
        self.velocidad = "normal"
        try:
            d = json.loads(self.ruta.read_text(encoding="utf-8"))
            self.x,self.y = int(d["x"]),int(d["y"])
            self.juego,self.grabar = bool(d["juego"]),bool(d["grabar"])
            if d["velocidad"] in ("normal","rapida","instantanea"):
                self.velocidad = d["velocidad"]
        except (OSError,ValueError,KeyError,TypeError):
            pass
        self.pegar()

    def pegar(self):
        x,y,w0,h0 = monitor((self.x+75,self.y+75),True)
        der,abajo = x+w0-150,y+h0-150
        self.x,self.y = min(der,max(x,self.x)),min(abajo,max(y,self.y))
        _,self.x,self.y = min((abs(a-self.x)+abs(b-self.y),a,b) for a,b in
                               [(x,self.y),(der,self.y),(self.x,y),(self.x,abajo)])

    def guardar(self):
        self.ruta.write_text(json.dumps(dict(x=self.x,y=self.y,juego=self.juego,grabar=self.grabar,
                                             velocidad=self.motor.manos.velocidad)),encoding="utf-8")

    def avisar(self,estado,texto,nivel):
        self.cola.put((estado,texto,nivel))

    def microfono(self,permanente=False):
        """Un clic escucha una vez. El menú prende o apaga la escucha permanente. El micrófono es de la voz de Vigía."""
        if self.demo:
            self.micro = not self.micro
            self.motor.fase("escuchando" if self.micro else "dormido")
        elif oyendo() is None:
            if self.motor.activo:
                self.motor.parar()
            else:
                self.motor.fase("dormido",tr("La voz de Vigía está apagada. Haz doble clic y escríbeme."))
        else:
            senal("Micro" if permanente else "Escucha")

    def _ventana_externa(self):
        h = ojo.GetForegroundWindow()
        propias = {getattr(getattr(self,n,None),"h",None) for n in ("orbe","burbuja","capa")}
        if self.barra:
            propias.add(self.barra.hwnd)
        return h if h and h not in propias else None

    def _en_mi_ui(self,x,y):
        if self.x<=x<self.x+150 and self.y<=y<self.y+150:
            return True
        return bool(self.barra and self.barra.contiene(x,y))

    def _enviar_desde_barra(self,texto):
        hilo(enviar_orden,self.motor,texto)

    def _frenar_mouse(self):
        self.motor.parar(True)
        self.avisar("dormido",tr(MENSAJE_FRENO),0)

    def escribir(self,alternar=False):
        if not self.barra:
            return
        area = monitor((self.x+75,self.y+75),True)
        previo = self._ventana_externa() or self._ventana_previa
        if alternar:
            self.barra.alternar(self.x,self.y,area,previo)
        else:
            self.barra.abrir(self.x,self.y,area,previo)

    def _ejecutar_acciones(self,acciones):
        for accion in acciones:
            op = accion[0]
            if op=="iniciar_arrastre":
                if self.barra:
                    self.barra.al_arrastrar_orbe()
            elif op=="mover":
                self.x,self.y = accion[1],accion[2]
                self.orbe.enviar(self.x,self.y)
            elif op=="fin_arrastre":
                self.pegar()
                self.guardar()
            elif op=="confirmar":
                self.motor.confirmar(accion[1])
            elif op=="doble_clic":
                self.escribir(alternar=True)
            elif op=="clic":
                self.microfono()
            elif op=="menu":
                self.menu()

    def menu(self):
        previo = self._ventana_externa()
        if previo:
            self._ventana_previa = previo
        m,vel = menu_nuevo(),menu_nuevo()
        velocidades = ("normal","rapida","instantanea")
        for i,t in enumerate(("Normal",tr("Rápida"),tr("Instantánea"))):
            agregar(vel,8 if self.motor.manos.velocidad==velocidades[i] else 0,10+i,t)
        voz = self.demo or oyendo() is not None
        agregar(m,(8 if self.permanente else 0) if voz else 1,1,tr("Escuchar siempre") if voz else tr("Micrófono (la voz está apagada)"))
        agregar(m,0,2,tr("Escribir"))
        agregar(m,0,3,tr("Parar"))
        agregar(m,16,vel,tr("Velocidad"))
        agregar(m,8 if self.grabar else 0,4,tr("Salir en mis grabaciones"))
        agregar(m,8 if self.juego else 0,5,tr("Ocultar mientras juego"))
        agregar(m,0,6,tr("Cerrar"))
        i = menu_ver(m,0x102,*pc.cursor(),0,self.orbe.h,None)
        menu_fin(m)
        if i==1:
            self.microfono(True)
        elif i==2:
            self.escribir(alternar=False)
        elif i==3:
            self.motor.parar()
        elif i==4:
            self.grabar = not self.grabar
            self.orbe.excluir(not self.grabar)
            self.burbuja.excluir(not self.grabar)
            if self.barra:
                self.barra.permitir_grabacion(self.grabar)
        elif i==5:
            self.juego = not self.juego
        elif i==6:
            u.PostQuitMessage(0)
        elif 10<=i<=12:
            self.motor.manos.velocidad = velocidades[i-10]
        self.guardar()

    def mensajes(self,h,m,a,b):
        if m==0x10:
            u.PostQuitMessage(0)
            return 0
        if m==0x21:
            return 3
        if m==0x113:
            self.cuadro()
            return 0
        if m==0x201:
            self.control.actualizar_ventana(tiempo_doble_clic(u.GetDoubleClickTime()))
            capturar(h)
            self._ejecutar_acciones(self.control.presionar(*pc.cursor(),self.x,self.y,time.monotonic()))
        if m==0x200 and self.control.presionado is not None:
            self._ejecutar_acciones(self.control.mover(*pc.cursor(),time.monotonic()))
        if m==0x202 and self.control.presionado is not None:
            u.ReleaseCapture()
            self._ejecutar_acciones(self.control.soltar(
                *pc.cursor(),time.monotonic(),
                confirmando=bool(self.motor.permiso.texto),
                confirmar_si=(b&65535)>=75,
            ))
        if m==0x215 and b!=h and self.control.presionado is not None:
            arrastraba = self.control.arrastrando
            self.control.presionado = None
            self.control.arrastrando = False
            if arrastraba:
                self.pegar()
                self.guardar()
        if m==0x205:
            self._ejecutar_acciones(self.control.clic_derecho())
        return defecto(h,m,a,b)

    def raton(self,codigo,m,p):
        if codigo==0:
            ev = EventoMouse.from_address(p)
            x,y,flags = ev.pt.x,ev.pt.y,ev.flags
            if (self.motor.activo and self.motor.moviendo and not self.motor.stop.is_set()
                and not self.motor.permiso.texto):
                tipo = "mover" if m==0x200 else "clic" if m in CLICS_MOUSE else None
                if tipo=="clic" and self._en_mi_ui(x,y):
                    tipo = None
                if tipo and self.freno.evento(tipo,x,y,time.monotonic(),flags):
                    self.freno.reiniciar()
                    self.motor.stop.set()
                    hilo(self._frenar_mouse)
            elif m==0x200:
                self.freno.actualizar_reposo(x,y)
        return siguiente(None,codigo,m,p)

    def teclado(self,codigo,m,p):
        if codigo==0 and U.from_address(p).value==27 and not U.from_address(p+8).value & 16:
            if m in (0x100,0x104) and not self.esc_abajo:
                self.esc_abajo = True
                t = time.monotonic()
                if t-self.ultimo_esc<.6:
                    self.motor.stop.set()
                    hilo(self.motor.parar)
                self.ultimo_esc = t
            if m in (0x101,0x105):
                self.esc_abajo = False
        return siguiente(None,codigo,m,p)

    def globo(self,t):
        if t>=self.hasta or self.oculto:
            self.burbuja.ver(False)
            return
        x,y,an,al = monitor((self.x+75,self.y+75),True)
        s = self.burbuja.s
        izq = self.x+137 if self.x+137+s.w<=x+an else self.x-s.w+13
        izq = max(x,min(x+an-s.w,izq))
        arriba = max(y,min(y+al-self.alto,self.y+75-self.alto//2))
        self.burbuja.enviar(izq,arriba)

    def rotulo(self,texto):
        s = self.burbuja.s
        s.limpiar()
        ancho = 26 if texto.startswith(tr("Escribir en terminal\n")) else 37
        lineas = [l for p in texto.split("\n") for l in textwrap.wrap(p,ancho,replace_whitespace=False,
                   drop_whitespace=False) or [""]]
        self.alto = min(s.h,26+24*len(lineas))
        gd.GdipFillRectangleI(s.g,s.brush(0x041426,244),0,0,s.w,self.alto)
        s.linea([(2,0),(2,self.alto)],0x00E5FF,4)
        for i,l in enumerate(lineas):
            s.texto(14,10+i*24,l,16,borde=0)

    def cuadro(self):
        t = time.monotonic()
        if esperar(self.evento,0)==0:
            self.salto = t+.6
            self.oculto = False
        self._ejecutar_acciones(self.control.tick(t))
        while not self.cola.empty():
            estado,texto,self.nivel = self.cola.get()
            if self.estado=="confirmar" and estado!="confirmar":
                self.hasta = 0
            if estado=="escuchando":
                self.micro = True
            elif estado!="escuchando":
                self.micro = self.permanente
            self.estado = estado
            if texto:
                if estado=="hablando":
                    self.frase = texto
                elif estado=="actuando" and self.frase and t<self.hasta:
                    texto = self.frase+"\n· "+texto
                elif estado!="actuando":
                    self.frase = ""
                self.rotulo(texto)
                self.hasta = t+(12 if estado=="confirmar" else max(2.6,len(texto)/13))
        if t>=self.revision:
            self.revision = t+.45
            self.oculto = self.juego and pantalla_completa() and self.salto<t
            if not self.demo:
                self.permanente = bool(oyendo())
                if self.estado!="escuchando":
                    self.micro = self.permanente
        if self.oculto:
            for capa in (self.orbe,self.capa,self.burbuja):
                capa.ver(False)
            if self.barra and self.barra.abierta:
                self.barra.cerrar(restaurar_foco=False)
            return
        if self.lienzo.cuadro(self.capa.s,self.origen):
            if self.lienzo.trazos:
                self.capa.enviar(*self.origen)
            else:
                self.capa.ver(False)
        elif self.lienzo.trazos:
            self.capa.ver(True)
        if self.estado=="dormido" and t<self.proximo and self.salto<t and self.orbe.visible:
            return
        self.proximo = t+.09
        s = self.orbe.s
        if self.estado=="dormido":
            key = (self.micro,int(t*10)%36)
            if key in self.cache:
                c.memmove(s.bits,self.cache[key],90000)
            else:
                pintar(s,self.estado,key[1]/10,self.nivel,self.micro)
                gd.GdipFlush(s.g,1)
                self.cache[key] = c.string_at(s.bits,90000)
        else:
            pintar(s,self.estado,t%360,self.nivel,self.micro)
        dy = round(-18*math.sin((self.salto-t)*math.pi/.6)) if self.salto>t else 0
        self.orbe.enviar(self.x,self.y+dy)
        self.globo(t)

    def ejecutar(self,motor,lienzo,evento_salto):
        self.motor,self.lienzo,self.evento = motor,lienzo,evento_salto
        self.motor.manos.velocidad = self.velocidad
        clase = Clase(0,PROC(self.mensajes),0,0,mod,None,f(u,"LoadCursorW",P,P,P)(None,32512),
                      None,None,"VistaVivo")
        if not u.RegisterClassW(ref(clase)):
            raise c.WinError(c.get_last_error())
        with ExitStack() as pila:
            pila.callback(f(u,"UnregisterClassW",I,w.LPCWSTR,P),"VistaVivo",mod)
            x,y,an,al = ojo.escritorio_virtual()
            self.origen = (x,y)
            self.capa = Capa(pila,an,al)
            self.burbuja = Capa(pila,480,440)
            self.orbe = Capa(pila,150,150,True)
            self.barra = Barra(self._enviar_desde_barra,permitir_grabacion=self.grabar)
            pila.callback(self.barra.detener)
            if self.grabar:
                self.orbe.excluir(False)
                self.burbuja.excluir(False)
            callbacks = (HOOK(self.teclado),HOOK(self.raton))
            for i,callback in enumerate(callbacks,13):
                h = poner_hook(i,callback,mod,0)
                if not h:
                    raise c.WinError(c.get_last_error())
                pila.callback(quitar,h)
            temporizar(self.orbe.h,1,16,None)
            self.cuadro()
            msg = w.MSG()
            while u.GetMessageW(ref(msg),None,0,0)>0:
                u.TranslateMessage(ref(msg))
                u.DispatchMessageW(ref(msg))
