"""Síntesis adelantada y reproducción interrumpible. Sin abrir ningún micrófono."""
from ..idioma import ingles, sapi, t as tr
import base64
import ctypes as c
import io
from pathlib import Path
import queue
import subprocess
import threading
import time
import wave

from .. import convoz, ojo
from .sesion import hilo

SAPI = """
Add-Type -AssemblyName System.Speech
$voz = New-Object System.Speech.Synthesis.SpeechSynthesizer
while ($null -ne ($linea=[Console]::ReadLine())) {
  try {
    $m = New-Object IO.MemoryStream
    $voz.SetOutputToWaveStream($m)
    $voz.Speak([Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($linea)))
    $voz.SetOutputToNull()
    [Console]::WriteLine([Convert]::ToBase64String($m.ToArray()))
    $m.Dispose()
  } catch { [Console]::WriteLine('') }
}
"""
sonar = ojo._f(c.WinDLL("winmm"),"PlaySoundW",c.c_int,c.c_void_p,c.c_void_p,c.c_uint)


class Voz:
    def __init__(self,aj):
        self.comun = None if ingles(aj) else convoz.comun(aj)
        self.p = None
        self.lock = threading.Lock()
        if not self.comun:
            guion = SAPI.replace("while (", sapi("$voz") + "while (", 1) if ingles(aj) else SAPI
            self.p = subprocess.Popen(["powershell.exe","-NoProfile","-NonInteractive","-Command",guion],
                creationflags=ojo.OCULTO,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL)
        hilo(self.calentar)

    def calentar(self):
        """Carga la voz al abrir y no con tu primera pregunta. No suena nada."""
        try:
            self.preparar(tr("Listo."))
        except Exception:
            pass

    def preparar(self,texto):
        with self.lock:
            if self.comun:
                ruta = Path(self.comun.sintetizar(texto))
                try:
                    return ruta.read_bytes()
                finally:
                    ruta.unlink(missing_ok=True)
            self.p.stdin.write(base64.b64encode(texto.encode())+b"\n")
            self.p.stdin.flush()
            return base64.b64decode(self.p.stdout.readline())

    def reproducir(self,datos,inicio,parar,nivel):
        with wave.open(io.BytesIO(datos)) as wav:
            paso = max(1,wav.getframerate()//30)
            duracion = wav.getnframes()/wav.getframerate()
            valores = []
            while trozo := wav.readframes(paso):
                pico = max(map(abs,memoryview(trozo).cast("h")[::5]),default=0) if wav.getsampwidth()==2 else 10000
                valores.append(min(1,pico/18000))
        if parar.is_set():
            return
        # Mantener vivos los bytes hasta detener PlaySound asíncrono.
        if not sonar(datos,None,7):
            raise OSError()
        try:
            t = time.monotonic()
            inicio()
            while (dt:=time.monotonic()-t)<duracion and not parar.wait(.02):
                nivel(valores[min(int(dt*30),len(valores)-1)])
        finally:
            self.callar()

    def callar(self):
        sonar(None,None,0)

    def cerrar(self):
        self.callar()
        if self.p:
            self.p.kill()


class Carril:
    def __init__(self,voz,parar,fase):
        self.voz,self.parar,self.fase = voz,parar,fase
        self.frases,self.audio = queue.Queue(),queue.Queue()
        self.fin = threading.Event()
        self.sonando = threading.Event()
        hilo(self.preparar)
        hilo(self.reproducir)

    def poner(self,t):
        empieza = threading.Event()
        turno = threading.Event()
        self.frases.put((t,empieza,turno))
        return empieza,turno

    def preparar(self):
        while (item := self.frases.get()) is not None:
            if self.parar.is_set():
                break
            t,evento,turno = item
            try:
                wav = self.voz.preparar(t)
            except Exception:
                wav = None
            self.audio.put((t,evento,turno,wav))
        self.audio.put(None)

    def reproducir(self):
        try:
            while (item := self.audio.get()) is not None and not self.parar.is_set():
                t,evento,turno,wav = item
                while not turno.wait(.02):
                    if self.parar.is_set():
                        return

                def inicio():
                    self.sonando.set()
                    self.fase("hablando",t,.45)
                    evento.set()

                try:
                    self.voz.reproducir(wav,inicio,self.parar,lambda n:self.fase("hablando","",n))
                except Exception:
                    self.fase("hablando",t+tr(" (sin audio)"),0)
                finally:
                    evento.set()
                    self.sonando.clear()
        finally:
            self.fin.set()
