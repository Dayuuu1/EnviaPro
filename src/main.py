"""Punto de entrada de EnvíaPro (Flet, escritorio Windows).

    .venv\\Scripts\\flet.exe run src\\main.py          # ventana de escritorio
    $env:ENVIAPRO_WEB = "8570"; .venv\\Scripts\\python.exe src\\main.py   # servidor web local (pruebas)

Solo puede haber una copia abierta por equipo: dos a la vez se pelearían por los mismos teléfonos.
"""

import os
import sys

import flet as ft

RAIZ = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, RAIZ)
# En el .exe (PyInstaller) los assets quedan en sys._MEIPASS.
ASSETS = os.path.join(sys._MEIPASS, "assets") if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS") \
    else os.path.join(RAIZ, "assets")
PUERTO_WEB = os.environ.get("ENVIAPRO_WEB")
MUTEX = "EnviaPro-Abierto"
_mutex = []


def _ya_abierto():
    """True si otra copia del programa está abierta (mutex con nombre de Windows)."""
    if os.name != "nt" or PUERTO_WEB:
        return False
    import ctypes
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateMutexW.restype = ctypes.c_void_p
    identificador = kernel32.CreateMutexW(None, False, MUTEX)
    _mutex.append(identificador)  # vive mientras viva el proceso (el instalador lo busca: AppMutex)
    return ctypes.get_last_error() == 183  # ERROR_ALREADY_EXISTS


def _area_de_trabajo():
    import ctypes
    try:
        area = (ctypes.c_long * 4)()
        ctypes.windll.user32.SystemParametersInfoW(0x30, 0, area, 0)  # SPI_GETWORKAREA
        escala = ctypes.windll.user32.GetDpiForSystem() / 96
        return area[0] / escala, area[1] / escala, (area[2] - area[0]) / escala, (area[3] - area[1]) / escala
    except (AttributeError, OSError, ZeroDivisionError):
        return None


async def main(page: ft.Page):
    from interfaz.app import App
    if not page.web:
        area = _area_de_trabajo() if os.name == "nt" else None
        ancho, alto = 1366, 860
        if area:
            ancho, alto = min(ancho, area[2] - 24), min(alto, area[3] - 24)
            page.window.left = area[0] + (area[2] - ancho) / 2
            page.window.top = area[1] + (area[3] - alto) / 2
        page.window.width, page.window.height = ancho, alto
        page.window.min_width, page.window.min_height = min(1150, ancho), min(700, alto)
        icono = os.path.join(ASSETS, "icon.ico")
        if os.path.exists(icono):
            page.window.icon = icono
    app = App(page)
    page.data = app
    if not page.web:
        page.window.maximized = True  # nace oculta: no se ve saltar de tamaño
        page.window.visible = True
        page.update()
    await app.iniciar()


if __name__ == "__main__":
    if _ya_abierto():
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, "EnvíaPro ya está abierto en este equipo.", "EnvíaPro",
                                         0x40 | 0x10000)  # MB_ICONINFORMATION | MB_SETFOREGROUND
        sys.exit(0)
    if PUERTO_WEB:
        os.environ["FLET_FORCE_WEB_SERVER"] = "1"
        ft.run(main, port=int(PUERTO_WEB), view=None, assets_dir=ASSETS, no_cdn=True)
    else:
        ft.run(main, assets_dir=ASSETS, view=ft.AppView.FLET_APP_HIDDEN)
