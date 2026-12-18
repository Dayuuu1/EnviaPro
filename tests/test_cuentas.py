"""Pruebas de las protecciones nuevas y de las cuentas vinculadas con QR: baja automática, respuestas, calentamiento
de cuentas nuevas, restricciones que se alargan, pausas tras números sin la app, lista dudosa, migración de la base
y las sesiones (con una sesión simulada: sin internet ni cuentas reales)."""

import random
import sqlite3
import time
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from conftest import DispositivosFalsos, RemitenteFalso

from nucleo import bajas, config, proteccion, reportes
from nucleo.basedatos import BaseDatos
from nucleo.campanas import Motor
from nucleo.dispositivos import Dispositivos
from nucleo.sesiones import RemitenteSesion, Sesion, Sesiones, ruta_sesion
from nucleo.simulador import AdbSimulado, SesionSimulada
from nucleo.utils import fh_desde, fh_texto
from nucleo.whatsapp import CuentaRestringida, Detenido, EsperaForzada, SinWhatsApp


def _esperar(condicion, segundos=5.0):
    fin = time.monotonic() + segundos
    while time.monotonic() < fin:
        if condicion():
            return True
        time.sleep(0.02)
    return condicion()


def _campana(db, numeros, **extra):
    return db.crear_campana({"nombre": "Campaña", "mensaje": "Hola {nombre}", "modo": "enlace", **extra},
                            [{"numero": n, "nombre": f"Persona {i}"} for i, n in enumerate(numeros)])


def _motor(db, ids, remitentes, eventos=None):
    eventos = [] if eventos is None else eventos
    motor = Motor(db, DispositivosFalsos(db, ids), lambda t, d=None: eventos.append((t, d)),
                  fabrica=lambda tel, serial: remitentes[tel["id"]], rng=random.Random(3))
    motor.respiro = 0.0
    return motor, eventos


# ── Baja ──

@pytest.mark.parametrize("texto", ["NO", "no.", "No!!", "No, gracias", "BAJA", "Stop", "no me escriban más",
                                   "Quiero darme de baja", "No me interesa 🙏", "Elimíname de la lista",
                                   "Ya no deseo recibir mensajes", "spam"])
def test_reconoce_pedidos_de_baja(texto):
    assert bajas.es_baja(texto)


@pytest.mark.parametrize("texto", ["no sé", "No puedo hoy", "Hola, ¿cuánto cuesta?", "Sí", "no me envió el precio",
                                   "No me mandaste la info", "ok no hay problema", "nono"])
def test_no_confunde_respuestas_normales(texto):
    assert not bajas.es_baja(texto)


def test_palabras_de_baja_propias():
    assert bajas.es_baja("CHAU", ["chau"]) and not bajas.es_baja("NO", ["chau"])


def test_respuesta_de_baja_pasa_a_no_contactar(db, telefonos):
    enviada = _campana(db, ["51911111111", "51922222222"])
    d = db.tomar_siguiente(enviada, telefonos[0])
    db.marcar(d["id"], "enviado", telefonos[0], texto="Hola")
    otra = _campana(db, ["51911111111", "51933333333"])                      # el mismo número en otra campaña
    assert bajas.procesar_respuesta(db, telefonos[0], "51900000000", "NO") is None     # nunca se le escribió
    respuesta = bajas.procesar_respuesta(db, telefonos[0], "+51 911 111 111", "NO")
    assert respuesta["baja"] and respuesta["excluido"] and respuesta["campana_id"] == enviada
    assert "51911111111" in db.excluidos()
    assert [x["numero"] for x in db.destinatarios(otra)] == ["51933333333"]     # salió de la cola pendiente
    assert db.destinatarios(enviada, ["enviado"])[0]["respuesta"] == "NO"
    assert db.conteo(enviada)["respuestas"] == 1
    assert bajas.procesar_respuesta(db, telefonos[0], "51911111111", "NO") is None     # ya leída
    assert len(db.respuestas()) == 1


def test_respuesta_normal_no_da_de_baja(db, telefonos):
    cid = _campana(db, ["51944444444"])
    d = db.tomar_siguiente(cid, telefonos[0])
    db.marcar(d["id"], "enviado", telefonos[0])
    respuesta = bajas.procesar_respuesta(db, telefonos[0], "51944444444", "¿Cuál es el precio?")
    assert respuesta and not respuesta["baja"] and "51944444444" not in db.excluidos()
    db.guardar_ajustes(baja_auto=False)
    respuesta = bajas.procesar_respuesta(db, telefonos[0], "51944444444", "NO")
    assert respuesta["baja"] and not respuesta["excluido"]                  # se anota, pero no se excluye solo


def test_baja_activa_por_defecto():
    assert config.AJUSTES_DEFECTO["baja_activa"] and config.AJUSTES_DEFECTO["baja_auto"]
    assert config.AJUSTES_DEFECTO["calentar_nuevos"] and config.AJUSTES_DEFECTO["nivel"] == "seguro"
    sin_baja = {**config.AJUSTES_DEFECTO, "baja_activa": False}
    assert any("dejar de recibir" in m for m in proteccion.riesgo(sin_baja)[1])


# ── Calentamiento y restricciones ──

def test_restriccion_se_alarga_si_se_repite():
    hoy = datetime(2026, 12, 10, 9, 0)
    primera = proteccion.nueva_restriccion({}, "restringida", hoy)
    assert primera["restricciones"] == 1
    assert fh_desde(primera["calentamiento_desde"]) == hoy + timedelta(hours=48)
    assert proteccion.restringido(primera, hoy + timedelta(hours=47))
    assert not proteccion.restringido(primera, hoy + timedelta(hours=49))
    segunda = proteccion.nueva_restriccion(primera, "otra vez", hoy + timedelta(days=5))
    assert segunda["restricciones"] == 2
    assert proteccion.fin_restriccion(segunda) == hoy + timedelta(days=5, hours=96)
    tercera = proteccion.nueva_restriccion(segunda, "", hoy + timedelta(days=12))
    assert proteccion.horas_restriccion(tercera["restricciones"]) == 168
    lejana = proteccion.nueva_restriccion(segunda, "", hoy + timedelta(days=60))
    assert lejana["restricciones"] == 1                     # pasó más de un mes: vuelve a contar desde cero


def test_al_volver_de_una_restriccion_calienta_desde_cero():
    reglas = proteccion.Reglas.desde(config.AJUSTES_DEFECTO)
    hoy = datetime(2026, 12, 10, 9, 0)
    datos = proteccion.nueva_restriccion({}, "", hoy)
    vuelta = hoy + timedelta(hours=49)
    assert proteccion.limite_del_telefono(reglas, datos, vuelta) == config.CALENTAMIENTO_BASE
    assert proteccion.dia_calentamiento(datos, vuelta)[0] == 1
    assert proteccion.dia_calentamiento(datos, hoy)[0] == 1          # mientras espera, nunca un día negativo


def test_limite_propio_de_una_cuenta():
    reglas = proteccion.Reglas.desde(config.AJUSTES_DEFECTO)
    assert proteccion.limite_del_telefono(reglas, {"limite_propio": 25}) == 25
    assert proteccion.limite_del_telefono(reglas, {"limite_propio": None}) == reglas.limite_dia
    calentando = {"limite_propio": 400, "calentamiento_desde": fh_texto(datetime.now())}
    assert proteccion.limite_del_telefono(reglas, calentando) == config.CALENTAMIENTO_BASE


def test_telefono_nuevo_empieza_calentando(db):
    adb = AdbSimulado(rapidez=0)
    Dispositivos(db, adb).refrescar()
    nuevos = db.telefonos()
    assert len(nuevos) == 2 and all(t["calentamiento_desde"] and t["tipo"] == "android" for t in nuevos)
    for t in nuevos:
        db.borrar_telefono(t["id"])
    db.guardar_ajustes(calentar_nuevos=False)
    Dispositivos(db, adb).refrescar()
    assert not any(t["calentamiento_desde"] for t in db.telefonos())


def test_motor_alarga_la_restriccion_y_recalienta(db, telefonos):
    cid = _campana(db, [f"5190000{i:04d}" for i in range(4)])
    guion = {"51900000001": CuentaRestringida("Tu cuenta está restringida")}
    motor, eventos = _motor(db, telefonos[:1], {telefonos[0]: RemitenteFalso(guion)})
    motor.iniciar(cid)
    assert motor.esperar_fin(10)
    telefono = db.telefono(telefonos[0])
    assert telefono["restricciones"] == 1
    assert fh_desde(telefono["calentamiento_desde"]) == fh_desde(telefono["restringido_en"]) + timedelta(hours=48)
    dato = next(d for t, d in eventos if t == "restringido")
    assert dato["veces"] == 1 and dato["hasta"] and dato["plataforma"] == "WhatsApp"


# ── Números sin la app y lista dudosa ──

def test_pausa_y_cuenta_tras_un_numero_sin_whatsapp(db, telefonos):
    db.guardar_ajustes(espera_min=7, espera_max=7)
    cid = _campana(db, ["51900000001", "51900000002"])
    guion = {"51900000001": SinWhatsApp("no tiene")}
    motor, _ = _motor(db, telefonos[:1], {telefonos[0]: RemitenteFalso(guion)})
    esperas = []
    motor._esperar = lambda s: esperas.append(round(s, 1)) or True
    motor.iniciar(cid)
    assert motor.esperar_fin(10)
    assert 7.0 in esperas                                   # hubo pausa de protección tras el número sin WhatsApp
    assert db.enviados_hoy(telefonos[0]) == 2               # la consulta también cuenta para el límite diario


def test_lista_dudosa_pausa_el_envio(db, telefonos):
    numeros = [f"5190000{i:04d}" for i in range(40)]
    guion = {n: SinWhatsApp("no tiene") for n in numeros[:12]}
    cid = _campana(db, numeros)
    motor, eventos = _motor(db, telefonos[:1], {telefonos[0]: RemitenteFalso(guion)})
    motor.iniciar(cid)
    assert _esperar(lambda: motor.estado == "pausado")
    dato = next(d for t, d in eventos if t == "lista_dudosa")
    assert dato["intentos"] == config.LISTA_DUDOSA_MINIMO and dato["porcentaje"] >= 30
    assert db.conteo(cid)["pendiente"] > 0
    motor.reanudar()                                         # quien decide seguir, sigue: no vuelve a avisar
    assert motor.esperar_fin(10)
    assert sum(1 for t, _ in eventos if t == "lista_dudosa") == 1
    assert db.conteo(cid)["pendiente"] == 0


def test_espera_forzada_devuelve_el_numero_y_espera(db, telefonos):
    cid = _campana(db, ["51900000001"])

    class UnaEspera(RemitenteFalso):
        veces = 0

        def enviar(self, numero, texto, **kw):
            UnaEspera.veces += 1
            if UnaEspera.veces == 1:
                raise EsperaForzada(1, "pide esperar")
            return super().enviar(numero, texto, **kw)
    motor, _ = _motor(db, telefonos[:1], {telefonos[0]: UnaEspera()})
    motor.iniciar(cid)
    assert motor.esperar_fin(10)
    assert db.conteo(cid)["enviado"] == 1 and UnaEspera.veces == 2


def test_motor_lee_las_respuestas_del_telefono(db, telefonos):
    cid = _campana(db, ["51900000001", "51900000002", "51900000003"])

    class ConRespuestas(RemitenteFalso):
        def tomar_respuestas(self):
            return [("51900000001", "NO")] if self.registro else []
    motor, eventos = _motor(db, telefonos[:1], {telefonos[0]: ConRespuestas()})
    motor.iniciar(cid)
    assert motor.esperar_fin(10)
    assert "51900000001" in db.excluidos()
    assert any(t == "respuesta" and d["baja"] for t, d in eventos)


# ── Base de datos ──

def test_migra_una_base_anterior(tmp_path):
    ruta = str(tmp_path / "vieja.db")
    con = sqlite3.connect(ruta)
    con.executescript("""
        CREATE TABLE telefonos (id INTEGER PRIMARY KEY, nombre TEXT NOT NULL, modelo TEXT DEFAULT '', hw TEXT DEFAULT '',
            usb TEXT DEFAULT '', ip TEXT DEFAULT '', boton_x INTEGER, boton_y INTEGER, calentamiento_desde TEXT,
            restringido_en TEXT, restringido_detalle TEXT DEFAULT '', activo INTEGER NOT NULL DEFAULT 1,
            creado TEXT NOT NULL);
        CREATE TABLE campanas (id INTEGER PRIMARY KEY, nombre TEXT NOT NULL, creada TEXT NOT NULL, mensaje TEXT NOT NULL,
            saludos TEXT NOT NULL DEFAULT '[]', cierres TEXT NOT NULL DEFAULT '[]', variar INTEGER NOT NULL DEFAULT 1,
            baja TEXT DEFAULT '', imagen TEXT DEFAULT '', modo TEXT NOT NULL DEFAULT 'humano',
            telefonos TEXT NOT NULL DEFAULT '[]', estado TEXT NOT NULL DEFAULT 'lista', iniciada TEXT, terminada TEXT,
            nota TEXT DEFAULT '');
        CREATE TABLE destinatarios (id INTEGER PRIMARY KEY, campana_id INTEGER NOT NULL, orden INTEGER NOT NULL,
            numero TEXT NOT NULL, nombre TEXT DEFAULT '', estado TEXT NOT NULL DEFAULT 'pendiente', telefono_id INTEGER,
            hora TEXT, detalle TEXT DEFAULT '', texto TEXT DEFAULT '', intentos INTEGER NOT NULL DEFAULT 0,
            UNIQUE (campana_id, numero));
        INSERT INTO telefonos (nombre, creado) VALUES ('Moto viejo', '2026-01-01 10:00:00');
        INSERT INTO campanas (nombre, creada, mensaje) VALUES ('Vieja', '2026-01-01 10:00:00', 'Hola');
        INSERT INTO destinatarios (campana_id, orden, numero, estado) VALUES (1, 0, '51911111111', 'enviado');
    """)
    con.commit()
    con.close()
    db = BaseDatos(ruta)
    try:
        telefono = db.telefonos()[0]
        assert telefono["nombre"] == "Moto viejo" and telefono["tipo"] == "android" and telefono["restricciones"] == 0
        assert db.campana(1)["canal"] == "whatsapp"
        assert db.conteo(1)["enviado"] == 1 and db.conteo(1)["respuestas"] == 0
        assert db.destinatarios(1)[0]["respuesta"] == ""
    finally:
        db.cerrar()
    BaseDatos(ruta).cerrar()                                 # abrirla de nuevo no vuelve a migrar ni falla


def test_cuentas_por_canal(db, telefonos):
    tg = db.guardar_telefono({"nombre": "Mi Telegram", "tipo": "telegram"})
    assert [t["id"] for t in db.telefonos(canal="telegram")] == [tg]
    assert len(db.telefonos(canal="whatsapp")) == 2 and len(db.telefonos(tipo="android")) == 2


def test_lecturas_de_whatsapp_y_telegram(db, telefonos):
    cid = _campana(db, ["51911111111", "51922222222"])
    for d, mid in zip(db.destinatarios(cid), ("ABC", "XYZ")):
        db.tomar_siguiente(cid, telefonos[0])
        db.marcar(d["id"], "enviado", telefonos[0], mensaje_id=mid)
    assert db.marcar_leidos(telefonos[0], ["ABC", "OTRO"]) == 1
    assert db.marcar_leido_numero(telefonos[0], "51922222222") == 1
    assert db.conteo(cid)["leidos"] == 2


def test_reporte_incluye_respuesta_y_canal(db, telefonos):
    cid = _campana(db, ["51911111111"], canal="telegram")
    d = db.tomar_siguiente(cid, telefonos[0])
    db.marcar(d["id"], "sin_whatsapp", telefonos[0])
    fila = reportes.filas_campana(db, cid)[0]
    assert fila[2] == "Sin Telegram" and len(fila) == len(reportes.COLUMNAS)


# ── Cuentas vinculadas con QR ──

class SesionFalsa(Sesion):
    tipo = "wa_qr"
    plataforma = "WhatsApp"

    def __init__(self, cuenta=None, gestor=None):
        super().__init__(cuenta or {"id": 9, "nombre": "QR"}, gestor or _GestorMudo())
        self.estado = "conectada"
        self.escrituras, self.enviados = [], []

    def _buscar(self, numero):
        if numero.endswith("0"):
            raise SinWhatsApp("no tiene")
        return f"{numero}@s.whatsapp.net"

    def _escribiendo(self, destino, activo):
        self.escrituras.append(activo)

    def _mandar(self, destino, texto, imagen):
        self.enviados.append((destino, texto))
        return "MSG1"


class _GestorMudo:
    def _emitir(self, *args):
        pass


def test_remitente_qr_comprueba_espera_y_escribe():
    sesion = SesionFalsa()
    esperas = []
    remitente = RemitenteSesion(sesion, escribiendo=True, esperar=lambda s: esperas.append(s) or True,
                                dormir=lambda s: True, rng=random.Random(1))
    assert remitente.enviar("51911111111", "Hola, ¿cómo estás?", espera=12) == "enviado"
    assert esperas == [12] and True in sesion.escrituras and remitente.ultimo_id == "MSG1"
    with pytest.raises(SinWhatsApp):
        remitente.enviar("51911111110", "Hola")
    assert len(sesion.enviados) == 1
    detenido = RemitenteSesion(sesion, escribiendo=True, esperar=lambda s: True, dormir=lambda s: False)
    with pytest.raises(Detenido):
        detenido.enviar("51911111111", "Hola")
    assert sesion.escrituras[-1] is False                   # al detener se quita el «escribiendo…»


def test_sesion_restringida_no_envia():
    sesion = SesionFalsa()
    sesion.restringida_hasta = datetime.now() + timedelta(hours=5)
    with pytest.raises(CuentaRestringida):
        RemitenteSesion(sesion, escribiendo=False).enviar("51911111111", "Hola")


@pytest.fixture
def sesiones(db):
    eventos = []
    gestor = Sesiones(db, lambda t, d=None: eventos.append((t, d)),
                      fabrica=lambda cuenta, g: SesionSimulada(cuenta, g, segundos_qr=0.1))
    gestor.eventos = eventos
    yield gestor
    gestor.detener_todas()


def test_vincular_cuenta_qr_y_enviar(db, sesiones, tmp_path, monkeypatch):
    monkeypatch.setattr(config, "SESIONES_DIR", str(tmp_path / "sesiones"))
    sesion = sesiones.crear("wa_qr")
    assert _esperar(lambda: sesion.listo)
    assert any(t == "sesion" and d.get("qr") for t, d in sesiones.eventos)      # primero mostró el QR
    cuenta = db.telefono(sesion.id)
    assert cuenta["tipo"] == "wa_qr" and cuenta["cuenta"].startswith("51999") and cuenta["calentamiento_desde"]
    assert "+51999" in cuenta["nombre"]                       # el nombre pasa a ser el de la cuenta vinculada
    dispositivos = Dispositivos(db, None, sesiones)
    assert [e.telefono["id"] for e in dispositivos.listos("whatsapp")] == [sesion.id]
    assert dispositivos.listos("telegram") == []
    assert dispositivos.estado(cuenta).texto == "Conectada por QR"

    cid = _campana(db, ["51911111117", "51911111110", "51911111112"])
    eventos = []
    motor = Motor(db, dispositivos, lambda t, d=None: eventos.append((t, d)), rng=random.Random(2))
    motor.respiro = 0.0
    db.guardar_ajustes(qr_escribiendo=False)
    motor.iniciar(cid)
    assert motor.esperar_fin(10)
    conteo = db.conteo(cid)
    assert (conteo["enviado"], conteo["sin_whatsapp"]) == (2, 1)
    assert all(d["mensaje_id"].startswith("SIM") for d in db.destinatarios(cid, ["enviado"]))
    # El número que termina en 7 responde «NO» al rato: pasa solo a «No contactar».
    assert _esperar(lambda: "51911111117" in db.excluidos())
    assert _esperar(lambda: any(t == "respuesta" and d["baja"] for t, d in list(sesiones.eventos)))


def test_quitar_cuenta_qr_borra_la_sesion(db, sesiones, tmp_path, monkeypatch):
    monkeypatch.setattr(config, "SESIONES_DIR", str(tmp_path / "sesiones"))
    db.guardar_ajustes(tg_api_id="123", tg_api_hash="abc")
    sesion = sesiones.crear("telegram")
    assert _esperar(lambda: sesion.listo)
    ruta = Path(ruta_sesion(db.telefono(sesion.id)) + ".session")
    assert ruta.name.startswith(f"tg_{sesion.id}_")                # nombre único: nunca hereda otra sesión
    ruta.parent.mkdir(exist_ok=True)
    ruta.write_text("x")
    huerfano = ruta.parent / "wa_99_00000000.db"                     # de una cuenta quitada con el archivo abierto
    huerfano.write_text("x")
    sesiones.quitar(sesion.id)
    assert db.telefono(sesion.id) is None and not ruta.exists()
    sesiones.iniciar_todas()
    assert not huerfano.exists()


def test_telegram_pide_credenciales(db, sesiones):
    with pytest.raises(ValueError, match="api_id"):
        sesiones.crear("telegram")


def test_restriccion_avisada_por_la_sesion(db, sesiones, tmp_path, monkeypatch):
    monkeypatch.setattr(config, "SESIONES_DIR", str(tmp_path / "sesiones"))
    sesion = sesiones.crear("wa_qr")
    assert _esperar(lambda: sesion.listo)
    sesion._restriccion("WhatsApp limitó los mensajes a chats nuevos", datetime.now() + timedelta(hours=10))
    cuenta = db.telefono(sesion.id)
    assert proteccion.restringido(cuenta) and cuenta["restricciones"] == 1
    sesion._restriccion("otra vez", None)                    # el mismo aviso repetido no suma otra restricción
    assert db.telefono(sesion.id)["restricciones"] == 1
    assert any(t == "restringido" for t, _ in sesiones.eventos)
