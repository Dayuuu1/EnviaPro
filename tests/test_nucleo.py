"""Pruebas del motor sin interfaz: números, mensajes, protección, base de datos y el envío con teléfonos falsos."""

import json
import random
from datetime import datetime, timedelta

import pytest
from conftest import DispositivosFalsos, RemitenteFalso

from nucleo import config, mensajes, numeros, proteccion, reportes
from nucleo.adb import buscar_nodo, textos_visibles
from nucleo.campanas import Motor, preparar_contactos
from nucleo.utils import fh_texto, hora_desde
from nucleo.whatsapp import CuentaRestringida, EnvioFallido, Remitente, SinWhatsApp


# ── Números ──

@pytest.mark.parametrize("crudo, esperado", [
    ("987654321", "51987654321"), ("+51 987 654 321", "51987654321"), ("0051987654321", "51987654321"),
    ("51987654321", "51987654321"), ("0987654321", "51987654321"), (987654321.0, "51987654321"),
    ("12345", None), ("812345678", None), ("", None), ("519876543210", None),
])
def test_normalizar(crudo, esperado):
    assert numeros.normalizar(crudo, "51") == esperado


def test_normalizar_sin_pais():
    assert numeros.normalizar("+1 (415) 555-2671", "") == "14155552671"


def test_leer_texto_con_nombres_y_repetidos():
    lectura = numeros.leer_texto("Ana Pérez, 987 654 321\n912345678\nhola\n+51 987-654-321\nLuis 955 111 222")
    assert lectura.numeros == ["51987654321", "51912345678", "51955111222"]
    assert lectura.contactos[0]["nombre"] == "Ana Pérez"
    assert lectura.contactos[2]["nombre"] == "Luis"
    assert lectura.duplicados == 1 and lectura.invalidos == ["hola"]


def test_leer_excel_con_cabecera(tmp_path):
    import openpyxl
    ruta = tmp_path / "lista.xlsx"
    libro = openpyxl.Workbook()
    hoja = libro.active
    hoja.append(["N°", "Nombre completo", "Celular", "Curso"])
    hoja.append([1, "María Quispe", 987654321, "Excel"])
    hoja.append([2, "Jorge Rojas", "+51 912 345 678", "Word"])
    hoja.append([3, "Sin número", "abc", "Word"])
    libro.save(ruta)
    lectura = numeros.leer_archivo(str(ruta), "51")
    assert lectura.numeros == ["51987654321", "51912345678"]
    assert lectura.contactos[0]["nombre"] == "María Quispe"
    assert lectura.columna_nombre == "Nombre completo"
    assert lectura.invalidos == ["abc"]


def test_leer_csv_sin_cabecera(tmp_path):
    ruta = tmp_path / "lista.csv"
    ruta.write_text("987654321;Ana\n912345678;Beto\n", encoding="utf-8")
    lectura = numeros.leer_archivo(str(ruta), "51")
    assert [c["nombre"] for c in lectura.contactos] == ["Ana", "Beto"]


# ── Mensajes ──

def test_componer_variables_y_variantes():
    rng = random.Random(1)
    texto, _ = mensajes.componer("{Hola|Buenas} {nombre}, te escribimos de CEINFO.", [], [], variar=False,
                                 contacto={"nombre": "maría quispe"}, rng=rng)
    assert texto in ("Hola María, te escribimos de CEINFO.", "Buenas María, te escribimos de CEINFO.")
    sin_nombre, _ = mensajes.componer("Hola {nombre}, ¿cómo estás?", [], [], variar=False, contacto={})
    assert sin_nombre == "Hola, ¿cómo estás?"


def test_componer_no_repite_saludo_y_cierre_seguidos():
    rng = random.Random(3)
    anterior = None
    for _ in range(30):
        texto, clave = mensajes.componer("Cuerpo", ["A", "B"], ["x", "y"], True, anterior=anterior, rng=rng)
        assert clave != anterior
        assert texto.split("\n")[1] == "Cuerpo"
        anterior = clave


def test_componer_agrega_texto_de_baja():
    texto, _ = mensajes.componer("Cuerpo", [], [], False, baja="Responde NO para no recibir más.")
    assert texto.endswith("Responde NO para no recibir más.")


def test_revisar_mensaje():
    avisos = mensajes.revisar("Mira esto bit.ly/abc GRATIS", variar=False)
    niveles = [n for n, _ in avisos]
    assert niveles.count("alto") >= 2       # acortador y sin variación
    assert not [a for a in mensajes.revisar("{Hola|Buenas} {nombre}", True, ["a", "b"], ["c", "d"])
                if a[0] == "alto"]


# ── Protección ──

def test_horario_y_domingos():
    reglas = proteccion.Reglas.desde({**config.AJUSTES_DEFECTO, "hora_inicio": "08:00", "hora_fin": "20:00"})
    lunes = datetime(2026, 12, 7, 10, 0)
    assert reglas.en_horario(lunes)
    assert not reglas.en_horario(lunes.replace(hour=21))
    assert reglas.proximo_inicio(lunes.replace(hour=21)) == datetime(2026, 12, 8, 8, 0)
    sabado_noche = datetime(2026, 12, 12, 22, 0)
    assert reglas.proximo_inicio(sabado_noche) == datetime(2026, 12, 14, 8, 0)   # salta el domingo
    nocturno = proteccion.Reglas.desde({**config.AJUSTES_DEFECTO, "hora_inicio": "22:00", "hora_fin": "02:00"})
    assert nocturno.en_horario(lunes.replace(hour=23)) and not nocturno.en_horario(lunes)


def test_calentamiento_de_numero_nuevo():
    reglas = proteccion.Reglas.desde(config.AJUSTES_DEFECTO)
    hoy = datetime(2026, 12, 10, 9, 0)
    nuevo = {"calentamiento_desde": fh_texto(hoy - timedelta(days=2))}
    assert proteccion.limite_del_telefono(reglas, nuevo, hoy) == 15 + 10 * 2
    assert proteccion.dia_calentamiento(nuevo, hoy) == (3, config.CALENTAMIENTO_DIAS)
    viejo = {"calentamiento_desde": fh_texto(hoy - timedelta(days=30))}
    assert proteccion.limite_del_telefono(reglas, viejo, hoy) == reglas.limite_dia
    assert proteccion.dia_calentamiento(viejo, hoy) is None


def test_niveles_y_riesgo():
    for clave in config.NIVELES:
        ajustes = {**config.AJUSTES_DEFECTO, **proteccion.parametros_nivel(clave)}
        assert proteccion.nivel_actual(ajustes) == clave
    assert proteccion.riesgo({**config.AJUSTES_DEFECTO, **proteccion.parametros_nivel("seguro")})[0] == "bajo"
    rapido = {**config.AJUSTES_DEFECTO, **proteccion.parametros_nivel("rapido"), "modo": "enlace",
              "variar": False, "horario_activo": False}
    assert proteccion.riesgo(rapido)[0] == "alto"


def test_estimar_reparte_en_dias():
    ajustes = {**config.AJUSTES_DEFECTO, "limite_dia": 50}
    telefonos = [{"id": 1}, {"id": 2}]
    est = proteccion.estimar(300, telefonos, ajustes)
    assert est["capacidad_hoy"] == 100 and est["dias"] == 3 and est["por_telefono"] == 150
    assert proteccion.estimar(80, telefonos, ajustes)["dias"] == 1


def test_hora_desde():
    assert hora_desde("8:30").hour == 8 and hora_desde("99:00", None) is None


# ── Pantalla de WhatsApp ──

XML = ('<?xml version="1.0"?><hierarchy><node index="0" text="" resource-id="com.whatsapp.w4b:id/entry" '
       'class="android.widget.EditText" bounds="[10,2000][900,2100]" />'
       '<node text="No puedes enviar mensajes. Tu cuenta está restringida" '
       'resource-id="com.whatsapp.w4b:id/read_only_chat_info" class="android.widget.TextView" '
       'bounds="[0,1900][1080,1990]" /></hierarchy>')


def test_lectura_de_pantalla():
    nodo = buscar_nodo(XML, "entry")
    assert nodo["cx"] == 455 and nodo["cy"] == 2050
    assert textos_visibles(XML) == ["No puedes enviar mensajes. Tu cuenta está restringida"]
    with pytest.raises(CuentaRestringida):
        Remitente(None, "X")._revisar_restriccion(XML)


def test_cuadro_tiene_el_mensaje():
    xml = XML.replace('text="" resource-id="com.whatsapp.w4b:id/entry"',
                      'text="Hola María, ¿realizaste un curso?" resource-id="com.whatsapp.w4b:id/entry"')
    assert Remitente._cuadro_tiene(xml, "Hola María, ¿realizaste un curso?")
    assert not Remitente._cuadro_tiene(XML, "Hola María, ¿realizaste un curso?")


# ── Base de datos ──

def test_campana_y_cola(db, telefonos):
    cid = db.crear_campana({"nombre": "Prueba", "mensaje": "Hola"},
                           [{"numero": "51900000001"}, {"numero": "51900000002"}, {"numero": "51900000001"}])
    assert db.conteo(cid)["total"] == 2
    primero = db.tomar_siguiente(cid, telefonos[0])
    assert primero["numero"] == "51900000001" and db.conteo(cid)["enviando"] == 1
    db.marcar(primero["id"], "enviado", telefonos[0], texto="Hola")
    assert db.enviados_hoy(telefonos[0]) == 1 and db.enviados_ultima_hora(telefonos[0]) == 1
    assert db.recientes(["51900000001", "51900000009"], 7) == {"51900000001"}
    segundo = db.tomar_siguiente(cid, telefonos[1])
    db.devolver_en_curso(cid)
    assert db.conteo(cid)["pendiente"] == 1 and segundo
    db.excluir(["51900000002"], "pidió no recibir")
    assert db.quitar_pendientes_excluidos(cid) == 1 and db.conteo(cid)["total"] == 1


def test_preparar_contactos(db, telefonos):
    db.excluir(["51900000003"])
    cid = db.crear_campana({"nombre": "Antes", "mensaje": "x"}, [{"numero": "51900000004"}])
    d = db.tomar_siguiente(cid, telefonos[0])
    db.marcar(d["id"], "enviado", telefonos[0])
    contactos = [{"numero": n} for n in ("51900000003", "51900000004", "51900000005")]
    a_enviar, fuera, repetidos = preparar_contactos(db, contactos)
    assert [c["numero"] for c in a_enviar] == ["51900000005"]
    assert len(fuera) == 1 and len(repetidos) == 1


def test_nombre_libre(db, telefonos):
    assert db.nombre_libre("Moto #1") == "Moto #1 #2"
    assert db.nombre_libre("Galaxy A15") == "Galaxy A15"


# ── Motor de envío ──

def _motor(db, ids, remitentes):
    eventos = []
    motor = Motor(db, DispositivosFalsos(db, ids), lambda t, d=None: eventos.append((t, d)),
                  fabrica=lambda tel, serial: remitentes[tel["id"]], rng=random.Random(7))
    motor.respiro = 0.0
    return motor, eventos


def _campana(db, n, **extra):
    contactos = [{"numero": f"5190000{i:04d}", "nombre": f"Persona {i}"} for i in range(n)]
    return db.crear_campana({"nombre": "Campaña", "mensaje": "{Hola|Buenas} {nombre}", "modo": "enlace",
                             "saludos": ["Hola"], "cierres": ["Saludos"], **extra}, contactos)


def test_motor_envia_con_dos_telefonos(db, telefonos):
    cid = _campana(db, 12)
    enviados = []
    remitentes = {t: RemitenteFalso(registro=enviados, demora=0.01) for t in telefonos}
    motor, eventos = _motor(db, telefonos, remitentes)
    assert len(motor.iniciar(cid)) == 2
    assert motor.esperar_fin(10)
    conteo = db.conteo(cid)
    assert conteo["enviado"] == 12 and conteo["pendiente"] == 0
    assert db.campana(cid)["estado"] == "terminada"
    assert len({n for n, _ in enviados}) == 12                          # nadie recibe dos veces
    assert all("Persona" in texto for _, texto in enviados)             # {nombre} se reemplazó
    assert any(t == "fin" for t, _ in eventos)
    assert sum(d["enviados"] for d in motor.telefonos.values()) == 12


def test_motor_sin_whatsapp_y_fallos(db, telefonos):
    cid = _campana(db, 5)
    guion = {"51900000001": SinWhatsApp("no tiene"), "51900000002": EnvioFallido("no se abrió")}
    motor, _ = _motor(db, telefonos[:1], {telefonos[0]: RemitenteFalso(guion)})
    motor.iniciar(cid)
    assert motor.esperar_fin(10)
    conteo = db.conteo(cid)
    assert (conteo["enviado"], conteo["sin_whatsapp"], conteo["fallido"]) == (3, 1, 1)


def test_motor_se_detiene_si_whatsapp_restringe(db, telefonos):
    cid = _campana(db, 6)
    guion = {"51900000002": CuentaRestringida("Tu cuenta está restringida")}
    motor, eventos = _motor(db, telefonos[:1], {telefonos[0]: RemitenteFalso(guion)})
    motor.iniciar(cid)
    assert motor.esperar_fin(10)
    conteo = db.conteo(cid)
    assert conteo["enviado"] == 2 and conteo["pendiente"] == 4      # el restringido vuelve a la cola
    assert db.campana(cid)["estado"] == "detenida"
    assert db.telefono(telefonos[0])["restringido_en"]
    assert proteccion.restringido(db.telefono(telefonos[0]))
    assert any(t == "restringido" for t, _ in eventos)
    with pytest.raises(ValueError):                                 # un teléfono restringido no puede volver a enviar
        motor.iniciar(cid, [telefonos[0]])


def test_motor_respeta_el_limite_diario(db, telefonos):
    db.guardar_ajustes(limite_dia=3)
    cid = _campana(db, 6)
    motor, _ = _motor(db, telefonos[:1], {telefonos[0]: RemitenteFalso()})
    motor.iniciar(cid)
    import time
    for _ in range(200):
        if motor.telefonos[telefonos[0]]["clave"] == "esperando":
            break
        time.sleep(0.02)
    assert db.conteo(cid)["enviado"] == 3
    assert "Límite de hoy" in motor.telefonos[telefonos[0]]["texto"]
    motor.detener()
    assert motor.esperar_fin(5)
    assert db.campana(cid)["estado"] == "detenida" and db.conteo(cid)["pendiente"] == 3


def test_motor_pausa_y_reanuda(db, telefonos):
    cid = _campana(db, 30)
    motor, _ = _motor(db, telefonos[:1], {telefonos[0]: RemitenteFalso(demora=0.02)})
    motor.iniciar(cid)
    import time
    time.sleep(0.1)
    motor.pausar()
    time.sleep(0.2)
    a = db.conteo(cid)["enviado"]
    time.sleep(0.2)
    assert db.conteo(cid)["enviado"] == a and motor.estado == "pausado"
    motor.reanudar()
    assert motor.esperar_fin(10)
    assert db.conteo(cid)["enviado"] == 30


def test_motor_rechaza_sin_telefonos(db):
    cid = _campana(db, 2)
    motor, _ = _motor(db, [], {})
    with pytest.raises(ValueError):
        motor.iniciar(cid)


# ── Reportes e importación ──

def test_exportar_e_importar(db, telefonos, tmp_path):
    cid = _campana(db, 3)
    motor, _ = _motor(db, telefonos[:1], {telefonos[0]: RemitenteFalso()})
    motor.iniciar(cid)
    motor.esperar_fin(10)
    ruta = reportes.exportar_excel(db, cid, str(tmp_path / "r.xlsx"))
    import openpyxl
    hoja = openpyxl.load_workbook(ruta).active
    assert hoja.max_row == 4 + 3 and hoja["C5"].value == "Enviado"

    viejo = {"phones": [{"name": "moto g77 #9", "model": "moto g77", "usb": "ZY22", "ip": "192.168.250.26",
                         "hw": "ZY22"}, {"name": "Moto #1", "hw": "AAA"}],
             "wa_app": "WhatsApp Business", "wa_country": "51", "wa_saludos": "🎓 ¿Realizaste un curso?",
             "wa_cierres": "Saludos 👋\n¡Gracias! 🙏", "wa_human": False}
    (tmp_path / "config_telefono.json").write_text(json.dumps(viejo), encoding="utf-8")
    (tmp_path / "pendientes_ultimo.txt").write_text("51914883095\n940027390\n", encoding="utf-8")
    resumen = reportes.importar_configuracion_anterior(db, str(tmp_path / "config_telefono.json"))
    assert resumen["telefonos"] == 1 and resumen["cierres"] == 2
    assert resumen["pendientes"] == ["51914883095", "51940027390"]
    assert db.ajuste("saludos") == ["🎓 ¿Realizaste un curso?"] and db.ajuste("modo") == "enlace"
    assert len(db.telefonos()) == 3


def test_avisa_saludo_doble():
    from nucleo import mensajes
    avisos = lambda cuerpo, variar=True: " ".join(t for _n, t in mensajes.revisar(cuerpo, variar, ["Hola"], ["Chau"]))  # noqa: E731
    assert "saludo doble" in avisos("{saludo} {nombre}, tu certificado está listo.")
    assert "saludo doble" in avisos("Buenas tardes, tu certificado está listo.")
    assert "saludo doble" not in avisos("Tu certificado está listo, {nombre}.")
    assert "saludo doble" not in avisos("Hola {nombre}, tu certificado está listo.", variar=False)


# ── Teléfonos por WiFi ──

class AdbRed:
    """ADB falso con una red: qué IPs responden, qué teléfono hay en cada una y qué comandos se pidieron."""
    disponible = True

    def __init__(self):
        self.conectados = {}
        self.encendidos = {"192.168.250.29": ("JDY-LX3", "HONOR1"), "192.168.250.26": ("moto g77", "MOTO1")}
        self.llamadas = []
        self.vinculado = False

    @staticmethod
    def _ip(serial):
        return serial.split(":")[0]

    def dispositivos(self):
        return dict(self.conectados)

    def prop(self, serial, nombre):
        modelo, serie = self.encendidos.get(self._ip(serial), ("?", ""))
        return {"ro.product.model": modelo, "ro.serialno": serie}.get(nombre, "")

    def alcanzable(self, ip, puerto=5555, espera=1.5):
        return ip in self.encendidos

    def conectar(self, destino):
        self.llamadas.append(("connect", destino))
        if self._ip(destino) not in self.encendidos:
            return False, f"cannot connect to {destino}"
        self.conectados[destino] = "device"
        return True, f"connected to {destino}"

    def desconectar(self, destino):
        self.llamadas.append(("disconnect", destino))
        self.conectados.pop(destino, None)

    def activar_tcpip(self, serial, puerto=5555):
        self.llamadas.append(("tcpip", serial))

    def ip_wifi(self, serial):
        return self._ip(serial) if ":" in serial else None

    def vincular(self, destino, codigo):
        self.vinculado = codigo == "482913"
        return (True, "Successfully paired") if self.vinculado else (False, "Failed: Wrong password or connection")

    def servicios_mdns(self):
        return [("adb-HONOR1-x", "_adb-tls-connect._tcp", "192.168.250.29:38211")] if self.vinculado else []


@pytest.fixture
def red(monkeypatch):
    from nucleo import dispositivos
    monkeypatch.setattr(dispositivos.time, "sleep", lambda _s: None)
    return AdbRed()


def test_reconecta_solos_los_telefonos_wifi(db, red):
    from nucleo.dispositivos import Dispositivos
    honor = db.guardar_telefono({"nombre": "Honor", "ip": "192.168.250.29", "hw": "HONOR1"})
    db.guardar_telefono({"nombre": "Apagado", "ip": "192.168.250.77"})
    d = Dispositivos(db, red)
    assert not any(e.listo for e in d.refrescar())                  # sin reconectar no se toca la red
    estados = {e.telefono["nombre"]: e for e in d.refrescar(reconectar=True)}
    assert estados["Honor"].listo and estados["Honor"].via == "WiFi"
    assert not estados["Apagado"].listo
    assert red.llamadas == [("connect", "192.168.250.29:5555")]     # al apagado ni se le intenta (no responde)
    d.refrescar(reconectar=True)
    assert len(red.llamadas) == 1                                  # el apagado espera su turno; el Honor ya está
    d.desconectar(db.telefono(honor))
    d.refrescar(reconectar=True)
    assert not d.estado(db.telefono(honor)).listo                  # desconectado a propósito: no vuelve solo


def test_conectar_por_ip_con_o_sin_puerto(db, red):
    from nucleo.dispositivos import Dispositivos
    d = Dispositivos(db, red)
    assert d.conectar_ip("hola")[0] is False
    ok, texto = d.conectar_ip("192.168.250.77")
    assert not ok and "no responde" in texto
    ok, texto = d.conectar_ip("192.168.250.26")
    assert ok and "moto g77" in texto
    # Con el puerto de la depuración inalámbrica: se conecta y queda en el 5555 para la próxima vez.
    ok, _ = d.conectar_ip("192.168.250.29:41234")
    assert ok and ("tcpip", "192.168.250.29:41234") in red.llamadas
    assert set(red.conectados) == {"192.168.250.26:5555", "192.168.250.29:5555"}
    honor = db.telefono_por_hw("HONOR1")
    assert honor["ip"] == "192.168.250.29" and d.estado(honor).listo


def test_estado_acepta_cualquier_puerto(db, red):
    from nucleo.dispositivos import Dispositivos
    honor = db.telefono(db.guardar_telefono({"nombre": "Honor", "ip": "192.168.250.29", "hw": "HONOR1"}))
    d = Dispositivos(db, red)
    red.conectados = {"192.168.250.29:38211": "device"}
    d.refrescar(registrar=False)
    estado = d.estado(honor)
    assert estado.listo and estado.serial == "192.168.250.29:38211"


def test_vincular_con_codigo(db, red):
    from nucleo.dispositivos import Dispositivos
    d = Dispositivos(db, red)
    assert d.vincular("192.168.250.29", "482913")[0] is False                 # falta el puerto
    assert d.vincular("192.168.250.29:37105", "12")[0] is False               # el código tiene 6 números
    ok, texto = d.vincular("192.168.250.29:37105", "111111")
    assert not ok and "código" in texto
    ok, texto = d.vincular("192.168.250.29:37105", "482 913")
    assert ok and "JDY-LX3" in texto
    honor = db.telefono_por_hw("HONOR1")
    assert honor["ip"] == "192.168.250.29" and d.estado(honor).serial == "192.168.250.29:5555"
    assert "192.168.250.29:38211" not in red.conectados


# ── Envío «como una persona» en un teléfono simulado ──

class _Reloj:
    """Reloj virtual: dormir no espera de verdad (la prueba es instantánea)."""

    def __init__(self):
        self.t = 0.0

    def monotonic(self):
        return self.t

    def sleep(self, segundos):
        self.t += max(0.0, segundos)


@pytest.mark.parametrize("escritura", [("palabra", (6, 10)), ("frase", (15, 25)), ("todo", None)])
def test_envio_como_persona_llega_a_quien_corresponde(monkeypatch, escritura):
    from nucleo import whatsapp
    from nucleo.simulador import AdbSimulado
    reloj = _Reloj()
    monkeypatch.setattr(whatsapp, "time", reloj)
    adb, serial = AdbSimulado(rapidez=0), "192.168.250.26:5555"
    mensaje = ("Hola Ana 👋, tu certificado ya está listo.\nPuedes pedirlo aquí: https://ejemplo.pe/c?id=1 "
               "¡Gracias! 🙏")
    assert "".join(whatsapp.trozos(mensaje, escritura[0], random.Random(1))) == mensaje
    pasos = []
    r = whatsapp.Remitente(adb, serial, pais="51", escritura=escritura, rng=random.Random(2),
                           avisar=lambda texto, paso=None: pasos.append(paso))
    assert r.enviar("51987654321", mensaje) == "enviado"            # número no guardado: «Chatear»
    assert r.enviar("51988000005", mensaje) == "enviado"            # contacto guardado: su fila
    assert [(a, texto) for _s, a, texto in adb.enviados] == [("987654321", mensaje), ("Ana Pérez", mensaje)]
    assert {"buscando", "escribiendo", "enviando"} <= set(pasos)
    with pytest.raises(whatsapp.SinWhatsApp):                       # el simulador: termina en 0 = sin WhatsApp
        r.enviar("51987654320", mensaje)
    assert len(adb.enviados) == 2                                   # a nadie más
