"""Bienvenida visual de Vigía. La presencia de una cara no acredita identidad."""
from .idioma import t as tr
import argparse
import json
import math
import subprocess
import threading
import time
import tkinter as tk

from . import puntero as hud


# Windows PowerShell 5.1 proyecta WinRT sin paquetes de Python. Los nombres
# llegan por stdin como datos. De la cámara solo sale un sí o un no al proceso padre.
_DETECTOR = r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$asTask = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and
    $_.GetGenericArguments().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
}
function Esperar-Resultado($op, [type]$tipo) {
    $tarea = $asTask.MakeGenericMethod($tipo).Invoke($null, @($op))
    return ,$tarea.GetAwaiter().GetResult()
}
function Esperar-Accion($op) {
    [System.WindowsRuntimeSystemExtensions]::AsTask($op).GetAwaiter().GetResult() | Out-Null
}

$fd = [Windows.Media.FaceAnalysis.FaceDetector,Windows.Media.FaceAnalysis,ContentType=WindowsRuntime]
if (!$fd::IsSupported) { exit }
$detector = Esperar-Resultado ($fd::CreateAsync()) $fd
$di = [Windows.Devices.Enumeration.DeviceInformation,Windows.Devices.Enumeration,ContentType=WindowsRuntime]
$lista = [Windows.Devices.Enumeration.DeviceInformationCollection,Windows.Devices.Enumeration,ContentType=WindowsRuntime]
$dispositivos = Esperar-Resultado ($di::FindAllAsync([Windows.Devices.Enumeration.DeviceClass]::VideoCapture)) $lista
$camara = $null
foreach ($nombre in ([Console]::ReadLine() | ConvertFrom-Json)) {
    $camara = $dispositivos | Where-Object {
        $_.IsEnabled -and $_.Name.IndexOf($nombre, [StringComparison]::OrdinalIgnoreCase) -ge 0
    } | Select-Object -First 1
    if ($camara) { break }
}
if (!$camara -or !$camara.Id) { exit }

$cfg = [Windows.Media.Capture.MediaCaptureInitializationSettings,Windows.Media.Capture,ContentType=WindowsRuntime]::new()
$cfg.VideoDeviceId = $camara.Id
$cfg.StreamingCaptureMode = [Windows.Media.Capture.StreamingCaptureMode]::Video
$captura = [Windows.Media.Capture.MediaCapture,Windows.Media.Capture,ContentType=WindowsRuntime]::new()
try {
    Esperar-Accion ($captura.InitializeAsync($cfg))
    $mem = [Windows.Storage.Streams.InMemoryRandomAccessStream,Windows.Storage.Streams,ContentType=WindowsRuntime]::new()
    $jpeg = [Windows.Media.MediaProperties.ImageEncodingProperties,Windows.Media.MediaProperties,ContentType=WindowsRuntime]::CreateJpeg()
    Esperar-Accion ($captura.CapturePhotoToStreamAsync($jpeg, $mem))
    $mem.Seek(0)
    $bd = [Windows.Graphics.Imaging.BitmapDecoder,Windows.Graphics.Imaging,ContentType=WindowsRuntime]
    $decoder = Esperar-Resultado ($bd::CreateAsync($mem)) $bd
    $sb = [Windows.Graphics.Imaging.SoftwareBitmap]
    $color = Esperar-Resultado ($decoder.GetSoftwareBitmapAsync()) $sb
    $bitmap = $sb::Convert($color, [Windows.Graphics.Imaging.BitmapPixelFormat]::Gray8)
    $tipo = [System.Collections.Generic.IList[Windows.Media.FaceAnalysis.DetectedFace]]
    $caras = Esperar-Resultado ($detector.DetectFacesAsync($bitmap)) $tipo
    if (@($caras).Length -gt 0) { '1' }
} finally {
    if ($bitmap) { $bitmap.Dispose() }
    if ($color) { $color.Dispose() }
    if ($mem) { $mem.Dispose() }
    $captura.Dispose()
}
"""


def _detectar(camaras, presente):
    try:
        resultado = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", _DETECTOR],
            input=json.dumps(camaras).encode("ascii") + b"\n", capture_output=True,
            timeout=2.6, creationflags=subprocess.CREATE_NO_WINDOW)
        if resultado.returncode == 0 and resultado.stdout.strip() == b"1":
            presente.set()
    except (OSError, subprocess.TimeoutExpired):
        pass


def _estado(segundos, cara):
    if segundos < 2:
        return tr("ESCANEANDO…")
    if segundos < 3:
        return tr("ROSTRO DETECTADO") if cara else tr("SISTEMAS EN LÍNEA")
    return tr("BIENVENIDO")


def _dibujar(c, lado, t, cara):
    """Coordenadas relativas al centro del óvalo. La rejilla sigue su curvatura."""
    s = lado / 520
    cx, cy = lado / 2, 225 * s

    def xy(x, y):
        return cx + x * s, cy + y * s

    def linea(puntos, color=hud.CIAN_OSCURO, ancho=1):
        c.create_line(*(xy(x, y) for x, y in puntos), fill=color, width=max(1, ancho*s))

    c.delete("all")
    for radio, color, giro in [(200, hud.CIAN_OSCURO, 12), (194, hud.CIAN, -25)]:
        for angulo in range(0, 360, 90):
            c.create_arc(xy(-radio, -radio), xy(radio, radio), style=tk.ARC,
                         start=angulo + giro*t, extent=62 if radio == 200 else 22,
                         outline=color, width=max(1, 2*s))
    for i in range(120):
        a = i * math.pi / 60
        linea([(r*math.cos(a), r*math.sin(a)) for r in (204, 214 if i % 5 == 0 else 208)],
              hud.CIAN_MEDIO if i % 5 == 0 else hud.CIAN_OSCURO)
    rx, ry = 116, 164
    c.create_oval(xy(-rx, -ry), xy(rx, ry), outline=hud.CIAN_MEDIO, width=max(1, 2*s))
    for i in range(-8, 9):
        k = i / 9
        borde = math.sqrt(1 - k*k)
        linea([(-rx*borde, ry*k), (rx*borde, ry*k)])
        linea([(rx*k*math.cos(a), ry*math.sin(a))
               for a in (j*math.pi/36 for j in range(-18, 19))])

    barrido = -ry + 2*ry*min(1, t/2)
    for signo in (-1, 1):
        for cadena in [
            [(16, -44), (46, -57), (78, -46)],
            [(22, -24), (48, -32), (72, -24), (46, -16), (22, -24)],
            [(16, -12), (23, 30), (0, 38)],
            [(0, 70), (14, 66), (40, 72), (0, 83)],
            [(86, 14), (73, 76), (38, 124), (0, 133)],
        ]:
            puntos = [(signo*x, y) for x, y in cadena]
            linea(puntos, hud.CIAN_MEDIO, 1.5)
            for x, y in puntos:
                if y <= barrido:
                    c.create_oval(xy(x-2.5, y-2.5), xy(x+2.5, y+2.5), fill=hud.CIAN_CLARO, outline="")
    if t < 2:
        for dy, color, ancho in [(-6, hud.CIAN_OSCURO, 6), (-2, hud.CIAN, 3), (0, hud.CIAN_CLARO, 2)]:
            linea([(-152, barrido+dy), (152, barrido+dy)], color, ancho)

    c.create_rectangle(xy(-164, 228), xy(164, 278), fill=hud.FONDO_HUD, outline=hud.CIAN_MEDIO)
    c.create_text(xy(0, 253), text=_estado(t, cara), fill=hud.CIAN,
                  font=("Consolas", -max(10, round(23*s)), "bold"))
    linea([(-164, 278), (-164 + 328*t/4, 278)], hud.CIAN, 3)


def mostrar(camaras=(), parar=None):
    api = hud._win32()
    hud._activar_dpi_hilo(api)
    _, (x, y, ancho, alto) = hud._geometria_pantalla(api)
    lado = round(min(ancho, alto)*.72)
    x, y = x + (ancho-lado)//2, y + (alto-lado)//2
    root = tk.Tk()
    try:
        root.title(tr("Vigía · Bienvenida"))
        root.overrideredirect(True)
        root.configure(bg=hud.TRANSPARENTE)
        root.attributes("-topmost", True, "-transparentcolor", hud.TRANSPARENTE)
        root.geometry(f"{lado}x{lado}{x:+d}{y:+d}")
        c = tk.Canvas(root, bg=hud.TRANSPARENTE, highlightthickness=0, bd=0)
        c.pack(fill="both", expand=True)
        root.update_idletasks()
        hwnd = api["GetAncestor"](root.winfo_id(), hud.GA_ROOT)
        estilo = api["GetWindowLongW"](hwnd, hud.GWL_EXSTYLE)
        estilo = ((estilo & ~hud.WS_EX_APPWINDOW) | hud.WS_EX_LAYERED | hud.WS_EX_TRANSPARENT
                  | hud.WS_EX_TOOLWINDOW | hud.WS_EX_NOACTIVATE)
        api["SetWindowLongW"](hwnd, hud.GWL_EXSTYLE, estilo)
        api["SetWindowPos"](hwnd, hud.HWND_TOPMOST, x, y, lado, lado,
                            hud.SWP_NOACTIVATE | hud.SWP_SHOWWINDOW | hud.SWP_FRAMECHANGED)
        presente = threading.Event()
        if isinstance(camaras, (tuple, list)):
            nombres = [n.strip() for n in camaras if isinstance(n, str) and n.strip()]
            if nombres:
                threading.Thread(target=_detectar, args=(nombres, presente), daemon=True).start()
        inicio = time.monotonic()
        while (t := time.monotonic() - inicio) < 4 and not (parar and parar.is_set()):
            _dibujar(c, lado, t, presente.is_set())
            root.update()
            time.sleep(.025)
    finally:
        root.destroy()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--demo", required=True, action="store_true", help=tr("Solo animación, sin cámara"))
    parser.parse_args()
    mostrar()
