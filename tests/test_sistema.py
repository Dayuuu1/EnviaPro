"""Bloqueos de Windows (Control inteligente de aplicaciones) y el aviso cuando la ventana no llega a abrirse."""

import asyncio
import sys

import pytest

from nucleo import sesiones, sistema


def test_codigos_de_bloqueo():
    assert sistema.es_bloqueo_de_windows(0xC0E90002)          # «Imagen incorrecta … 0xc0e90002»
    assert sistema.es_bloqueo_de_windows(-1058471934)          # el mismo NTSTATUS con signo
    assert sistema.es_bloqueo_de_windows(3236495362)           # y como código de salida de un proceso
    assert sistema.es_bloqueo_de_windows(0xC0E9000A)           # sin conexión con el servicio de reputación
    assert sistema.es_bloqueo_de_windows(4551)                 # OSError.winerror
    assert sistema.es_bloqueo_de_windows(0xC0000428)           # firma que no se pudo comprobar
    for otro in (None, 0, 1, 0xC0000135, "texto"):
        assert not sistema.es_bloqueo_de_windows(otro)


def test_mensajes_de_ventana_bloqueada():
    con_control = sistema.mensaje_ventana_bloqueada(0xC0E90002, sistema.SAC_ACTIVADO)
    assert "Control inteligente de aplicaciones" in con_control and "Desactivado" in con_control
    # Aunque no se sepa el código: con el control activado es casi seguro la causa.
    assert "Desactivado" in sistema.mensaje_ventana_bloqueada(None, sistema.SAC_ACTIVADO)
    directiva = sistema.mensaje_ventana_bloqueada(3236495362, sistema.SAC_EVALUACION)
    assert "directiva de seguridad" in directiva and "Desactivado" not in directiva
    otro = sistema.mensaje_ventana_bloqueada(0xC0000135, sistema.SAC_APAGADO)
    assert "0xC0000135" in otro and "eventos.log" in otro
    assert "código" not in sistema.mensaje_ventana_bloqueada(None, None)
    assert sistema.codigo_visible(3236495362) == "0xC0E90002" and sistema.codigo_visible(2) == "2"
    assert sistema.codigo_visible(None) == "-"


def test_estado_control_inteligente():
    assert sistema.estado_control_inteligente() in (None, sistema.SAC_APAGADO, sistema.SAC_ACTIVADO,
                                                     sistema.SAC_EVALUACION)


@pytest.mark.skipif(sys.platform != "win32", reason="usa los mensajes de error de Windows")
def test_error_es_bloqueo():
    import ctypes
    assert sistema.error_es_bloqueo(OSError(None, "bloqueado", None, 4551))
    # Al importar un .pyd bloqueado, Python solo deja el texto de Windows (en el idioma del equipo).
    assert sistema.error_es_bloqueo(ImportError(f"DLL load failed while importing _x: {ctypes.FormatError(4551)}"))
    assert not sistema.error_es_bloqueo(ImportError("No module named 'neonize'"))
    assert not sistema.error_es_bloqueo(OSError(None, "otro", None, 2))


@pytest.mark.skipif(sys.platform != "win32", reason="usa los mensajes de error de Windows")
def test_modulo_bloqueado_lo_explica(monkeypatch):
    import ctypes
    texto = ctypes.FormatError(4551)

    class Bloqueador:                                  # «neonize» no carga: Windows bloqueó su DLL
        def find_spec(self, nombre, ruta=None, objetivo=None):
            if nombre == "neonize":
                raise ImportError(f"DLL load failed while importing neonize: {texto}")
            return None

    monkeypatch.delitem(sys.modules, "neonize", raising=False)
    monkeypatch.setattr(sys, "meta_path", [Bloqueador(), *sys.meta_path])
    monkeypatch.setattr(sesiones, "estado_control_inteligente", lambda: sistema.SAC_ACTIVADO)
    ok, detalle = sesiones.modulo_disponible("wa_qr")
    assert not ok and "Control inteligente de aplicaciones" in detalle and "neonize" in detalle

    monkeypatch.setattr(sesiones, "estado_control_inteligente", lambda: sistema.SAC_APAGADO)
    ok, detalle = sesiones.modulo_disponible("wa_qr")
    assert not ok and "directiva de seguridad" in detalle


def test_main_vigila_la_ventana(monkeypatch):
    """main.py guarda el proceso de la ventana de Flet para saber con qué código se cerró."""
    import flet_desktop
    import main

    async def abrir_falso(url, assets, oculta):
        return "proceso", "pid"

    monkeypatch.setattr(flet_desktop, "open_flet_view_async", abrir_falso)
    monkeypatch.setitem(main._ventana, "proceso", None)
    main._vigilar_ventana()
    assert asyncio.run(flet_desktop.open_flet_view_async("url", None, True)) == ("proceso", "pid")
    assert main._ventana["proceso"] == "proceso"
