"""Ventana Win32 oculta, sin leer el escritorio ni tomar el foco."""
import ctypes
from ctypes import wintypes as w

from vigia import ojo, ventana


def main():
    crear = ojo._f(ojo.u32, "CreateWindowExW", w.HWND, w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD,
                   ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, w.HWND, w.HMENU, w.HINSTANCE, w.LPVOID)
    h = crear(0x08000080, "Static", "Prueba Vista", 0x10CF0000, -30000, -30000, 480, 280, None, None, None, None)
    normal = crear(0, "Edit", "Luna ficticia", 0x50000000, 20, 60, 280, 30, h, None, None, None)
    protegido = crear(0, "Edit", "Marcador omitido", 0x50000020, 20, 120, 280, 30, h, None, None, None)
    vacio = crear(0, "Edit", "", 0x50000000, 20, 170, 280, 30, h, None, None, None)
    reservado = crear(0, "Edit", "", 0x50000020, 20, 210, 280, 30, h, None, None, None)
    if not all((h, normal, protegido, vacio, reservado)):
        raise ctypes.WinError(ctypes.get_last_error())
    print(h, normal, protegido, vacio, reservado, flush=True)
    msg = w.MSG()
    while ventana.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
        ojo.u32.DispatchMessageW(ctypes.byref(msg))


if __name__ == "__main__":
    main()
