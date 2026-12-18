"""Pruebas de la interfaz para las cuentas vinculadas con QR (WhatsApp y Telegram), las respuestas y las bajas.

Usan la sesión simulada (sin internet ni cuentas reales): se «vincula» cuando la prueba simula el escaneo y envía al
instante; los números que terminan en 7 responden «NO» al rato."""

import time

import flet as ft
import pytest

from nucleo import config
from nucleo.basedatos import BaseDatos
from nucleo.simulador import SesionSimulada
from test_interfaz import _crear_app, _problemas_de_diseno, app, clic, textos_avisos, ultimo_dialogo  # noqa: F401


def _esperar(condicion, segundos=8):
    fin = time.monotonic() + segundos
    while time.monotonic() < fin:
        if condicion():
            return True
        time.sleep(0.02)
    return condicion()


@pytest.fixture
def con_qr(app):
    """La app con sesiones simuladas que esperan a que la prueba «escanee» el QR."""
    app.sesiones.fabrica = lambda cuenta, gestor: SesionSimulada(cuenta, gestor, segundos_qr=30)
    yield app
    app.sesiones.detener_todas()


def _marco_qr(dialogo):
    """El recuadro donde se dibuja el QR en el diálogo de vincular."""
    return dialogo.content.content.controls[0].controls[0].controls[0]


def _vincular(app, db, tipo):
    """Agrega una cuenta del tipo desde «Agregar cuenta», simula el escaneo y pulsa «Listo». Devuelve su id."""
    t = app.secciones["telefonos"]
    t.elegir_tipo()
    opciones = ultimo_dialogo(app).content.content.controls[1:]
    assert len(opciones) == 3                                 # teléfono, WhatsApp con QR y Telegram
    clic(app, opciones[list(config.TIPOS_CUENTA).index(tipo)])
    dialogo = ultimo_dialogo(app)
    cuenta = db.telefonos(tipo=tipo)[-1]
    sesion = app.sesiones.sesion(cuenta["id"])
    assert _esperar(lambda: sesion.estado == "esperando_qr")
    app.vaciar()
    assert isinstance(_marco_qr(dialogo).content, ft.Image)   # el QR ya se ve
    assert dialogo.actions[-1].disabled                       # «Listo» espera a que se vincule
    sesion.simular_escaneo()
    assert _esperar(lambda: sesion.listo)
    app.vaciar()
    assert not dialogo.actions[-1].disabled
    clic(app, dialogo.actions[-1])
    return cuenta["id"]


def test_vincular_whatsapp_con_qr_enviar_y_recibir_la_baja(con_qr, db, telefonos):
    app = con_qr
    db.guardar_ajustes(qr_escribiendo=False)          # sin los segundos de «escribiendo…»
    app.recargar_ajustes()
    app.ir("telefonos")
    t = app.secciones["telefonos"]
    cid_qr = _vincular(app, db, "wa_qr")
    cuenta = db.telefono(cid_qr)
    # Toma el nombre de su perfil y empieza calentando.
    assert "Cuenta de prueba" in cuenta["nombre"] and cuenta["cuenta"].startswith("51999")
    assert cuenta["calentamiento_desde"]
    assert app.dispositivos.estado(cuenta).listo
    assert len(t.lista.controls) == 3
    assert not _problemas_de_diseno(t.control)

    # Nueva campaña solo con la cuenta vinculada: no hace falta ADB ni preparar un teléfono.
    app.nueva_campana()
    n = app.secciones["nueva"]
    n.nombre.value = "Clientes QR"
    n.pegados.value = "987 111 221\n987 111 227"
    n._procesar()
    n.mensaje.value = "Hola {nombre}, te escribimos de la tienda."
    n._mover(1)
    n._mover(1)
    assert n.paso == 2 and n.canal == "whatsapp"
    assert n.elegidos == set(telefonos) | {cid_qr}            # teléfonos y cuenta QR, juntos
    n.elegidos = {cid_qr}
    n._pintar_telefonos()
    n._pintar_proteccion()
    assert not _problemas_de_diseno(n.control)
    n._mover(1)
    assert n.paso == 3 and not n.boton_iniciar.disabled
    app.motor.respiro = 0
    n._iniciar()
    assert app.motor.esperar_fin(15)
    app.vaciar()
    campana = db.campanas()[0]
    assert campana["canal"] == "whatsapp" and campana["conteo"]["enviado"] == 2
    assert all(d["mensaje_id"].startswith("SIM") for d in db.destinatarios(campana["id"], ["enviado"]))

    # El que termina en 7 responde «NO»: pasa solo a «No contactar» y la app avisa.
    assert _esperar(lambda: "51987111227" in db.excluidos())
    assert _esperar(lambda: (app.vaciar(), any("pasó a «No contactar»" in x for x in textos_avisos(app)))[1])
    app.ver_campana(campana["id"])
    d = app.secciones["detalle"]
    d.refrescar()
    assert d.kpis["respuestas"].data[0].value == "1"
    d._filtrar("respondieron")
    assert len(d.tabla.lista.controls) == 1
    assert not _problemas_de_diseno(d.control)
    app.ir("contactos", pestana="respuestas")
    v = app.secciones["contactos"]
    assert v.pestana == "respuestas" and len(v.tabla_respuestas.lista.controls) == 1
    assert not _problemas_de_diseno(v.control)


def test_mensaje_de_prueba_y_quitar_cuenta_qr(con_qr, db):
    app = con_qr
    db.guardar_ajustes(qr_escribiendo=False)
    app.recargar_ajustes()
    app.ir("telefonos")
    t = app.secciones["telefonos"]
    cid_qr = _vincular(app, db, "wa_qr")
    sesion = app.sesiones.sesion(cid_qr)
    t._prueba(cid_qr)
    dialogo = ultimo_dialogo(app)
    dialogo.content.content.controls[1].value = "987 555 444"
    clic(app, dialogo.actions[-1])
    assert sesion.enviados and sesion.enviados[-1][0].startswith("51987555444")
    assert any("Prueba enviada" in x for x in textos_avisos(app))
    # Quitar: cierra la sesión y la cuenta desaparece.
    t._quitar(cid_qr)
    clic(app, ultimo_dialogo(app).actions[-1])
    assert db.telefono(cid_qr) is None and app.sesiones.sesion(cid_qr) is None


def test_telegram_pide_credenciales_y_cancelar_no_deja_la_cuenta(con_qr, db):
    app = con_qr
    db.guardar_ajustes(tg_api_id="", tg_api_hash="")
    app.recargar_ajustes()
    app.ir("telefonos")
    t = app.secciones["telefonos"]
    t.vincular_qr("telegram")
    dialogo = ultimo_dialogo(app)
    api_id, api_hash = dialogo.content.content.controls[2].controls
    error = dialogo.content.content.controls[3]
    api_id.value, api_hash.value = "abc", "corto"
    clic(app, dialogo.actions[-1])
    assert error.visible and not db.telefonos(tipo="telegram")
    api_id.value, api_hash.value = "123456", "0123456789abcdef0123456789abcdef"
    clic(app, dialogo.actions[-1])
    assert db.ajuste("tg_api_id") == "123456"
    qr = ultimo_dialogo(app)                                  # sigue solo con el QR de Telegram
    assert qr is not dialogo and len(db.telefonos(tipo="telegram")) == 1
    clic(app, qr.actions[0])                                  # «Cancelar» antes de vincular
    assert not db.telefonos(tipo="telegram")


def test_campana_de_telegram_elige_solo_cuentas_de_telegram(con_qr, db, telefonos):
    app = con_qr
    db.guardar_ajustes(tg_api_id="123456", tg_api_hash="0123456789abcdef0123456789abcdef")
    app.recargar_ajustes()
    app.ir("telefonos")
    cid_tg = _vincular(app, db, "telegram")
    app.nueva_campana()
    n = app.secciones["nueva"]
    n.pegados.value = "987 111 221"
    n._procesar()
    n.mensaje.value = "Hola {nombre}"
    n._mover(1)
    n._mover(1)
    assert n.canal == "whatsapp" and cid_tg not in n.elegidos
    control = ft.SegmentedButton(segments=[ft.Segment(value="telegram", label=ft.Text("x"))], selected=["telegram"])

    class Evento:
        def __init__(self, c):
            self.control = c
    n._cambiar_canal(Evento(control))
    assert n.canal == "telegram" and n.elegidos == {cid_tg}
    assert not _problemas_de_diseno(n.control)
    n._mover(1)
    assert not n.boton_iniciar.disabled
    n._guardar()
    assert db.campanas()[0]["canal"] == "telegram"


def test_limite_propio_de_una_cuenta(app, db, telefonos):
    app.ir("telefonos")
    t = app.secciones["telefonos"]
    t._limite_propio(telefonos[0])
    dialogo = ultimo_dialogo(app)
    dialogo.content.content.controls[1].value = "40"
    clic(app, dialogo.actions[-1])
    assert db.telefono(telefonos[0])["limite_propio"] == 40
    t._limite_propio(telefonos[0])
    dialogo = ultimo_dialogo(app)
    dialogo.content.content.controls[1].value = ""
    clic(app, dialogo.actions[-1])
    assert not db.telefono(telefonos[0])["limite_propio"]


def test_avisos_de_lista_dudosa_y_respuestas(app, db):
    cid = app.campana_ejemplo
    app._aplicar_evento("lista_dudosa", {"campana_id": cid, "plataforma": "WhatsApp", "intentos": 20,
                                         "sin_cuenta": 9, "porcentaje": 45})
    dialogo = ultimo_dialogo(app)
    assert dialogo.title.controls[1].value == "Muchos números no tienen WhatsApp"
    clic(app, dialogo.actions[1])                            # «Ver la campaña»
    assert app.seccion == "detalle"
    app._aplicar_evento("respuesta", {"numero": "51987654300", "texto": "¿Cuánto cuesta?", "baja": 0})
    assert "respondió" in textos_avisos(app)[-1]
    app._aplicar_evento("respuesta", {"numero": "51987654301", "texto": "NO", "baja": 1, "excluido": True})
    assert "pasó a «No contactar»" in textos_avisos(app)[-1]


def test_respuestas_dar_de_baja_a_mano(app, db, telefonos):
    cid = app.campana_ejemplo
    db.registrar_respuesta(telefonos[0], "51987654300", "Por favor ya no me manden esto")
    app.ir("contactos", pestana="respuestas")
    v = app.secciones["contactos"]
    assert len(v.tabla_respuestas.lista.controls) == 1
    v._dar_de_baja(db.respuestas()[0])
    clic(app, ultimo_dialogo(app).actions[-1])
    assert "51987654300" in db.excluidos()
    assert db.conteo(cid)["respuestas"] == 1
    v.solo_bajas = True
    v.refrescar()
    assert not v.tabla_respuestas.lista.controls             # la respuesta no era un «NO» detectado solo
    v._cambiar_pestana(type("E", (), {"control": type("C", (), {"selected": ["bajas"]})()})())
    assert v.pestana == "bajas" and len(v.tabla.lista.controls) == 2


def test_ajustes_de_cuentas_y_respuestas(app, db):
    app.ir("ajustes", apartado="cuentas")
    a = app.secciones["ajustes"]
    tarjeta_tg = a.cuerpo.content.controls[0].controls[3].content
    api_id, api_hash, guardar = tarjeta_tg.controls[2].controls
    api_id.value, api_hash.value = "777", "0123456789abcdef0123456789abcdef"
    clic(app, guardar)
    assert db.ajuste("tg_api_id") == "777"
    app.ir("ajustes", apartado="respuestas")
    tarjeta_palabras = a.cuerpo.content.controls[0].controls[3].content
    palabras = tarjeta_palabras.controls[0].controls[0]
    palabras.value = "no, baja, ya no gracias"
    clic(app, tarjeta_palabras.controls[2].controls[-1])
    assert db.ajuste("baja_palabras") == ["no", "baja", "ya no gracias"]


def test_bienvenida_sin_adb_para_quien_solo_usa_qr(tmp_path, monkeypatch):
    from test_interfaz import AdbFalso
    db = BaseDatos(str(tmp_path / "nuevo.db"))
    adb = AdbFalso()
    adb.disponible, adb.ruta, adb.conectados = False, None, {}
    aplicacion = _crear_app(db, monkeypatch, adb)
    from interfaz.bienvenida import Bienvenida
    asistente = Bienvenida(aplicacion)
    assert asistente.nivel == "seguro"                       # el nivel por defecto es el más cuidadoso
    asistente._mover(1)
    assert asistente.paso == 0 and asistente.error.visible   # sin ADB no sigue…
    asistente._solo_qr()                                     # …salvo que solo use cuentas QR o Telegram
    assert asistente.paso == 2
    assert not _problemas_de_diseno(asistente.control)
    asistente._mover(-1)
    assert asistente.paso == 0
    asistente._mover(1)
    asistente._mover(1)
    asistente.compromiso.value = True
    asistente._finalizar()
    assert db.ajuste("configurado") and aplicacion.vista == "principal"
    assert not aplicacion.errores, aplicacion.errores
    db.cerrar()
    aplicacion.page.loop.close()
