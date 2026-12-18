"""Punto de entrada de EnvíaPro (Flet, escritorio Windows).

    .venv\\Scripts\\flet.exe run src\\main.py          # ventana de escritorio
    $env:ENVIAPRO_WEB = "8570"; .venv\\Scripts\\python.exe src\\main.py   # servidor web local (pruebas)

Solo puede haber una copia abierta por equipo: dos a la vez se pelearían por los mismos teléfonos.
Si la ventana no llega a abrirse (casi siempre porque Windows bloqueó un archivo sin firma digital), se explica por qué
con un mensaje en lugar de cerrarse sin decir nada.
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
_ventana = {"abierta": False, "proceso": None}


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


def _vigilar_ventana():
    """Guarda el proceso de la ventana (el cliente de Flet) para saber con qué código terminó si se cierra sola."""
    try:
        import flet_desktop
    except ImportError:
        return
    original = getattr(flet_desktop, "open_flet_view_async", None)
    if original is None:
        return

    async def abrir(*args, **kwargs):
        resultado = await original(*args, **kwargs)
        _ventana["proceso"] = resultado[0]
        return resultado

    flet_desktop.open_flet_view_async = abrir


def _avisar_que_no_abrio(codigo=None, error=None):
    """La ventana no llegó a abrirse: lo anota en eventos.log y explica a la persona qué hacer."""
    from nucleo import sistema
    estado = sistema.estado_control_inteligente()
    try:
        sistema.preparar_registro().error("La ventana no se abrió (código %s, Control inteligente: %s): %s",
                                          sistema.codigo_visible(codigo), estado, error or "-")
    except OSError:
        pass
    import ctypes
    ctypes.windll.user32.MessageBoxW(None, sistema.mensaje_ventana_bloqueada(codigo, estado), "EnvíaPro",
                                     0x10 | 0x10000)  # MB_ICONERROR | MB_SETFOREGROUND


async def main(page: ft.Page):
    _ventana["abierta"] = True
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
        _vigilar_ventana()
        try:
            ft.run(main, assets_dir=ASSETS, view=ft.AppView.FLET_APP_HIDDEN)
        except OSError as error:                 # Windows no dejó lanzar la ventana
            _avisar_que_no_abrio(getattr(error, "winerror", None), error)
            sys.exit(1)
        if not _ventana["abierta"]:              # la ventana se cerró sola antes de conectarse
            _avisar_que_no_abrio(getattr(_ventana["proceso"], "returncode", None))
            sys.exit(1)
