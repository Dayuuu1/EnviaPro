"""Prueba de humo de la interfaz: construye cada pantalla y diálogo con datos de ejemplo (sin ventana ni teléfonos
reales: un ADB simulado responde por ellos) y recorre los flujos principales (asistente de primer uso, nueva campaña
hasta el envío, detalle, teléfonos, «No contactar», ajustes y guías).

Detecta parámetros inválidos de Flet, errores de nombres y fallas al pintar con datos reales.
"""

import asyncio
import io
import threading
from datetime import timedelta

import flet as ft
import pytest
from conftest import RemitenteFalso

from nucleo import config
from nucleo.basedatos import BaseDatos
from nucleo.utils import ahora, fh_texto


def _png():
    from PIL import Image
    salida = io.BytesIO()
    Image.new("RGB", (108, 234), "#4F46E5").save(salida, "PNG")
    return salida.getvalue()


class AdbFalso:
    """Responde como si hubiera dos teléfonos conectados: uno por USB y otro por WiFi."""

    def __init__(self):
        self.ruta = "C:/herramientas/adb.exe"
        self.disponible = True
        self.conectados = {"SERIE1": "device", "192.168.1.20:5555": "device"}
        self.ime_original = {}
        self.tocados = []
        self.teclas = []
        self.png = _png()
        self.otros = {}            # ip -> (modelo, serie) de teléfonos que se agregan durante la prueba
        self.apagados = set()      # IPs que no responden en la red

    def dispositivos(self):
        return dict(self.conectados)

    def prop(self, serial, nombre):
        otro = self.otros.get(serial.split(":")[0])
        modelo, serie = otro or (("moto g77", "AAA") if serial == "SERIE1" else ("JDY-LX3", "BBB"))
        datos = {"ro.product.model": modelo, "ro.serialno": serie, "ro.product.manufacturer": "motorola",
                 "ro.build.version.release": "13"}
        return datos.get(nombre, "")

    def alcanzable(self, ip, puerto=5555, espera=1.5):
        return ip not in self.apagados

    def vincular(self, destino, codigo):
        return (True, f"Successfully paired to {destino}") if codigo == "123456" else (False, "Wrong password")

    def servicios_mdns(self):
        return [(f"adb-{serie}", "_adb-tls-connect._tcp", f"{ip}:41000") for ip, (_m, serie) in self.otros.items()]

    def en_linea(self, serial):
        return True

    def shell(self, *args, serial=None, timeout=30):
        return ""

    def bateria(self, serial):
        return 76

    def paquete_instalado(self, serial, paquete):
        return True

    def instalar(self, serial, apk):
        return "Success"

    def ip_wifi(self, serial):
        return "192.168.1.30"

    def activar_tcpip(self, serial, puerto=5555):
        return ""

    def conectar(self, destino):
        self.conectados[destino] = "device"
        return True, f"connected to {destino}"

    def desconectar(self, destino):
        self.conectados.pop(destino, None)
        return ""

    def tamano_pantalla(self, serial):
        return 1080, 2340

    def captura(self, serial):
        return self.png

    def tocar(self, serial, x, y):
        self.tocados.append((round(x), round(y)))

    def tecla(self, serial, codigo):
        self.teclas.append(codigo)

    def despertar(self, serial):
        pass


class _Ventana:
    def __init__(self):
        self.full_screen = False
        self.maximized = False
        self.prevent_close = False
        self.on_event = None

    async def destroy(self):
        pass


class PaginaFalsa:
    """Lo mínimo de ft.Page que usa la app."""

    def __init__(self):
        self.web = True
        self.window = _Ventana()
        self.dialogos = []
        self.loop = asyncio.new_event_loop()
        self.tareas = []
        self.theme_mode = ft.ThemeMode.LIGHT
        self.overlay = []
        self.bgcolor = None
        self.height = 900

    def add(self, *controles):
        self.controles = controles

    def update(self, *_):
        pass

    def show_dialog(self, dialogo):
        assert isinstance(dialogo, (ft.AlertDialog, ft.SnackBar)), type(dialogo)
        dialogo.open = True
        self.dialogos.append(dialogo)

    def run_task(self, funcion, *args):
        self.tareas.append((funcion, args))


class _Evento:
    """Lo que Flet entrega a un manejador on_change / on_select."""

    def __init__(self, control):
        self.control = control


def correr(app, corrutina):
    return app.page.loop.run_until_complete(corrutina)


def clic(app, control):
    return correr(app, control.on_click())


def ultimo_dialogo(app):
    abiertos = [d for d in app.page.dialogos if isinstance(d, ft.AlertDialog) and d.open]
    return abiertos[-1] if abiertos else None


def textos_avisos(app):
    return [d.content.controls[1].value for d in app.page.dialogos if isinstance(d, ft.SnackBar)]


def _crear_app(db, monkeypatch, adb=None):
    import interfaz.app as modulo
    from interfaz import estilo
    monkeypatch.setattr(modulo, "BaseDatos", lambda *a, **k: db)
    pagina = PaginaFalsa()
    adb = adb or AdbFalso()
    aplicacion = modulo.App(pagina, adb=adb)

    def sincronico(trabajo, al_terminar=None, al_fallar=None):
        try:
            resultado = trabajo()
        except Exception as e:
            if al_fallar:
                al_fallar(e)
            else:
                raise
            return
        if al_terminar:
            al_terminar(resultado)
    aplicacion.en_segundo_plano = sincronico
    # Lo que llega desde los hilos del motor espera a `vaciar()`, como en la app real espera al bucle de Flet.
    pendientes = []

    def despachar(funcion, *args):
        if threading.current_thread() is threading.main_thread():
            funcion(*args)
        else:
            pendientes.append((funcion, args))

    def vaciar():
        while pendientes:
            funcion, args = pendientes.pop(0)
            funcion(*args)
    aplicacion.despachar = despachar
    aplicacion.vaciar = vaciar
    aplicacion._refrescando = False
    aplicacion.dispositivos.refrescar()
    aplicacion.errores = []
    estilo.al_error = aplicacion.errores.append       # un manejador que falla hace fallar la prueba
    return aplicacion


@pytest.fixture
def app(db, telefonos, monkeypatch):
    db.guardar_ajustes(nivel="equilibrado", **{k: config.NIVELES["equilibrado"][k] for k in config.CLAVES_NIVEL})
    db.guardar_ajustes(espera_min=0, espera_max=0, horario_activo=False, guias_automaticas=False)
    db.excluir(["51900000001"], "Pidió no ser contactado")
    cid = db.crear_campana({"nombre": "Certificados noviembre", "mensaje": "Hola {nombre}, tu certificado está listo.",
                            "saludos": ["Hola"], "cierres": ["Saludos"], "modo": "enlace", "telefonos": telefonos},
                           [{"numero": f"5198765430{i}", "nombre": f"Persona {i}"} for i in range(6)])
    destinatarios = db.destinatarios(cid)
    db.marcar(destinatarios[0]["id"], "enviado", telefonos[0], texto="Hola Persona 0")
    db.marcar(destinatarios[1]["id"], "fallido", telefonos[1], "No se encontró el botón Enviar")
    db.marcar(destinatarios[2]["id"], "sin_whatsapp", telefonos[0], "El número no tiene WhatsApp")
    db.actualizar_campana(cid, estado="detenida", iniciada=fh_texto(ahora()))
    db.anotar("Envío iniciado", cid, "Moto #1")
    db.anotar("Mensaje enviado a +51 987 654 300", cid, "Moto #1", "ok")
    aplicacion = _crear_app(db, monkeypatch)
    aplicacion.campana_ejemplo = cid
    aplicacion.vista = "principal"
    aplicacion.mostrar_principal("inicio")
    yield aplicacion
    if aplicacion.motor.activo:
        aplicacion.motor.detener()
        aplicacion.motor.esperar_fin(10)
    assert not aplicacion.errores, aplicacion.errores
    for dialogo in aplicacion.page.dialogos:
        if isinstance(dialogo, ft.AlertDialog):
            assert not _problemas_de_diseno(dialogo.content), dialogo.title
    aplicacion.page.loop.close()


def _problemas_de_diseno(control, ruta="", vistos=None, sin_alto=False):
    """Combinaciones que Flutter no puede dibujar (área gris o vacía):

    - una fila con wrap y un hijo expandible;
    - dentro de una columna con scroll (alto infinito): un hijo que se expande a lo alto, o una fila que estira a
      sus hijos a lo alto (vertical_alignment=STRETCH). Un Container con alto fijo vuelve a dar un alto finito.
    """
    vistos = vistos if vistos is not None else set()
    if control is None or id(control) in vistos or not isinstance(control, ft.Control):
        return []
    vistos.add(id(control))
    problemas = []
    nombre = type(control).__name__
    hijos = list(getattr(control, "controls", None) or [])
    if isinstance(control, ft.Row) and control.wrap and any(getattr(h, "expand", None) for h in hijos):
        problemas.append(f"{ruta}/Row(wrap) con hijo expand")
    if isinstance(control, ft.Container) and control.height is not None:
        sin_alto = False
    con_scroll = isinstance(control, ft.ListView) or (isinstance(control, ft.Column) and control.scroll)
    if sin_alto and isinstance(control, ft.Row) and control.vertical_alignment == ft.CrossAxisAlignment.STRETCH:
        problemas.append(f"{ruta}/Row(STRETCH) sin alto")
    if (sin_alto or con_scroll) and isinstance(control, ft.Column) and \
            any(getattr(h, "expand", None) and getattr(h, "visible", True) for h in hijos):
        problemas.append(f"{ruta}/{nombre} con hijo expand sin alto")
    hijos_sin_alto = sin_alto or bool(con_scroll)
    for atributo in ("content", "title"):
        hijo = getattr(control, atributo, None)
        if isinstance(hijo, ft.Control):
            hijos.append(hijo)
    for n, hijo in enumerate(hijos):
        problemas += _problemas_de_diseno(hijo, f"{ruta}/{nombre}[{n}]", vistos, hijos_sin_alto)
    return problemas


# ── Primer arranque ──

def test_asistente_de_primer_arranque(tmp_path, monkeypatch):
    db = BaseDatos(str(tmp_path / "nuevo.db"))
    aplicacion = _crear_app(db, monkeypatch)
    correr(aplicacion, aplicacion.iniciar())
    assert aplicacion.vista == "bienvenida"
    from interfaz.bienvenida import Bienvenida
    asistente = Bienvenida(aplicacion)
    assert not _problemas_de_diseno(asistente.control)
    asistente._mover(1)                           # ADB «instalado» (simulado)
    assert asistente.paso == 1
    assert not _problemas_de_diseno(asistente.control)
    textos = [c.controls[0].controls[1].controls[0].value for c in
              (f.content for f in asistente.estado_telefonos.controls)]
    assert textos == ["moto g77", "JDY-LX3"]      # se registraron solos al detectarlos
    asistente._mover(1)
    asistente._elegir_wa("normal")
    asistente._preparar()
    assert "teclado ADB listo" in asistente.revision_wa.controls[0].content.controls[1].value
    assert not _problemas_de_diseno(asistente.control)
    asistente._mover(1)
    asistente._elegir_nivel("seguro")
    assert not _problemas_de_diseno(asistente.control)
    asistente._finalizar()
    assert asistente.error.visible                # falta el compromiso de uso responsable
    asistente.compromiso.value = True
    asistente.hora_inicio.value, asistente.hora_fin.value = "09:00", "19:30"
    asistente._finalizar()
    aj = db.ajustes()
    assert aj["configurado"] and aj["wa_app"] == "normal" and aj["nivel"] == "seguro"
    assert aj["limite_dia"] == config.NIVELES["seguro"]["limite_dia"] and aj["hora_fin"] == "19:30"
    assert aplicacion.vista == "principal" and aplicacion.seccion == "inicio"
    assert not aplicacion.errores, aplicacion.errores
    db.cerrar()
    aplicacion.page.loop.close()


# ── Vistas ──

def test_todas_las_secciones(app):
    from interfaz.app import SECCIONES
    for clave, *_ in SECCIONES:
        app.ir(clave)
        assert app.seccion == clave
        assert not _problemas_de_diseno(app.secciones[clave].control), clave
    app.nueva_campana()
    app.ver_campana(app.campana_ejemplo)
    for clave in ("nueva", "detalle"):
        assert not _problemas_de_diseno(app.secciones[clave].control), clave
    app.ir("inicio")
    inicio = app.secciones["inicio"]
    assert inicio.kpis["telefonos"].data[0].value.startswith("2")


def test_sin_importaciones_dinamicas():
    """PyInstaller solo empaqueta los módulos que ve importados: importlib o __import__ rompen el .exe."""
    import pathlib
    raiz = pathlib.Path(__file__).resolve().parent.parent / "src"
    dinamicas = [f"{ruta.relative_to(raiz)}:{n}" for ruta in raiz.rglob("*.py")
                 for n, linea in enumerate(ruta.read_text(encoding="utf-8").splitlines(), 1)
                 if "importlib" in linea or "__import__(" in linea]
    assert not dinamicas, dinamicas


def test_campanas_filtra_y_abre(app):
    app.ir("campanas")
    vista = app.secciones["campanas"]
    assert len(vista.tabla.lista.controls) == 1
    vista._filtrar("terminadas")
    assert vista.tabla.cuerpo.content is vista.tabla.vacio
    vista._filtrar("pendientes")
    correr(app, vista.tabla.lista.controls[0].on_click())
    assert app.seccion == "detalle"


# ── Nueva campaña ──

def test_nueva_campana_de_principio_a_fin(app, db, telefonos):
    app.nueva_campana()
    n = app.secciones["nueva"]
    n._mover(1)
    assert n.error.visible and n.paso == 0                         # sin contactos no avanza
    n.pegados.value = ("Ana Pérez, 987 111 222\n912 333 444\n987111222\nno es un número\n"
                       "900 000 001\n987 654 300")                  # repetido, inválido, excluido y reciente
    n._procesar()
    assert [c["numero"] for c in n.a_enviar] == ["51987111222", "51912333444"]
    assert len(n.excluidos) == 1 and len(n.recientes) == 1
    assert n.lectura.duplicados == 1 and n.lectura.invalidos == ["no es un número"]
    n.incluir_recientes.value = True
    n._procesar()
    assert len(n._a_enviar_final()) == 3
    n.nombre.value = "Promoción diciembre"
    n._mover(1)
    assert n.paso == 1
    n._mover(1)
    assert n.error.visible                                          # falta el mensaje
    n._insertar("{nombre}")
    n.mensaje.value = "Hola {nombre}, te escribimos de CEINFO por tu certificado. {Gracias|Muchas gracias}"
    n._vista_previa()
    assert len(n.previa.controls) == 2
    assert not _problemas_de_diseno(n.control)
    pruebas = []
    app.motor.enviar_prueba = lambda *datos: pruebas.append(datos) or True
    n.prueba_numero.value = "999 888 777"
    n._enviar_prueba()
    assert "Prueba enviada" in textos_avisos(app)[-1]
    assert pruebas[0][1] == "51999888777" and "CEINFO" in pruebas[0][2]
    n._mover(1)
    assert n.paso == 2
    assert n.elegidos == set(telefonos)
    control = ft.SegmentedButton(segments=[ft.Segment(value="seguro", label=ft.Text("x"))], selected=["seguro"])
    n._cambiar_nivel(_Evento(control))
    assert db.ajuste("nivel") == "seguro"
    radio = ft.RadioGroup(value="enlace", content=ft.Column([]))
    n._cambiar_modo(_Evento(radio))
    assert n.modo == "enlace"
    n._elegir(telefonos[1], False)
    assert n.elegidos == {telefonos[0]}
    assert not _problemas_de_diseno(n.control)
    n._mover(1)
    assert n.paso == 3 and not n.boton_iniciar.disabled            # la revisión de los teléfonos salió bien
    assert not _problemas_de_diseno(n.control)
    db.guardar_ajustes(espera_min=0, espera_max=0)       # «Muy seguro» espera minutos entre mensajes
    app.recargar_ajustes()
    app.motor.fabrica = lambda telefono, serial: RemitenteFalso()
    app.motor.respiro = 0
    n._iniciar()
    assert app.seccion == "detalle" and "nueva" not in app.secciones
    assert app.motor.esperar_fin(15)
    app.vaciar()
    campana = db.campanas()[0]
    assert campana["nombre"] == "Promoción diciembre" and campana["estado"] == "terminada"
    assert campana["conteo"]["enviado"] == 3 and campana["modo"] == "enlace"
    detalle = app.secciones["detalle"]
    detalle.refrescar()
    assert detalle.porcentaje.value == "100 %"


def test_nueva_campana_guardar_y_duplicar(app, db):
    app.nueva_campana(base=app.campana_ejemplo)
    n = app.secciones["nueva"]
    assert n.nombre.value == "Certificados noviembre (copia)" and n.hay_cambios()
    assert len(n.lectura.contactos) == 6
    n.paso = 3
    n._pintar()
    n._guardar()
    assert len(db.campanas()) == 2 and db.campanas()[0]["estado"] == "lista"
    assert app.seccion == "detalle"


# ── Detalle ──

def test_detalle_de_campana(app, db, tmp_path):
    cid = app.campana_ejemplo
    app.ver_campana(cid)
    d = app.secciones["detalle"]
    assert d.titulo.value == "Certificados noviembre"
    assert d.kpis["enviado"].data[0].value == "1" and d.kpis["pendiente"].data[0].value == "3"
    assert len(d.tabla.lista.controls) == 6
    d._filtrar("fallido")
    assert len(d.tabla.lista.controls) == 1
    assert not _problemas_de_diseno(d.control)
    d.pestana = "actividad"
    d._pintar_pestanas()
    assert len(d.actividad.controls) == 2
    assert not _problemas_de_diseno(d.control)
    d._evento("registro", {"fecha": fh_texto(ahora()), "telefono": "Moto #1", "nivel": "ok", "texto": "Otro"})
    d._editar_mensaje()
    dialogo = ultimo_dialogo(app)
    dialogo.content.content.controls[1].value = "Hola {nombre}, nuevo texto."
    clic(app, dialogo.actions[-1])
    assert db.campana(cid)["mensaje"] == "Hola {nombre}, nuevo texto."
    d._excluir_sin_wa()
    assert "51987654302" in db.excluidos()
    d._reintentar()
    clic(app, ultimo_dialogo(app).actions[-1])
    assert db.conteo(cid)["fallido"] == 0 and db.conteo(cid)["pendiente"] == 4

    async def guardar_como(*_):
        return str(tmp_path / "resultado.xlsx")
    app.guardar_como = guardar_como
    correr(app, d._exportar())
    assert (tmp_path / "resultado.xlsx").exists()
    d._eliminar()
    clic(app, ultimo_dialogo(app).actions[-1])
    assert db.campana(cid) is None and app.seccion == "campanas"
    assert db.recientes(["51987654300"], 7) == {"51987654300"}   # lo enviado sigue contando


def test_detalle_en_vivo_pausa_y_detiene(app, db, telefonos):
    cid = app.campana_ejemplo
    app.motor.fabrica = lambda telefono, serial: RemitenteFalso(demora=0.3)
    app.motor.respiro = 0
    app.ver_campana(cid)
    d = app.secciones["detalle"]
    d._iniciar()
    dialogo = ultimo_dialogo(app)                 # dos teléfonos conectados: pregunta con cuáles
    assert dialogo is not None
    clic(app, dialogo.actions[-1])
    assert app.motor.activo and d.panel_telefonos.visible
    assert len(d.telefonos.controls) == 2
    assert not _problemas_de_diseno(d.control)
    # Cada paso del mensaje se ve en la tarjeta del teléfono, y el reloj de animación mueve lo que corresponde.
    tid = next(iter(app.motor.telefonos))
    tarjeta_ = d.tarjetas[tid]
    for paso, texto_ in (("buscando", "Buscando a"), ("escribiendo", "Escribiendo a"), ("enviado", "¡Enviado a")):
        tarjeta_.pintar({**app.motor.telefonos[tid], "clave": "enviando", "paso": paso, "destino": "Ana Pérez"})
        assert tarjeta_.accion.value.startswith(texto_) and tarjeta_.pasos.visible
    assert tarjeta_.paso(1, ahora()) == []                    # «enviado» no anima los puntos
    tarjeta_.pintar({**app.motor.telefonos[tid], "clave": "pausa", "paso": "leyendo", "destino": "Ana",
                     "desde": ahora(), "hasta": ahora() + timedelta(seconds=30)})
    assert tarjeta_.paso(3, ahora())                          # la cuenta regresiva corre
    assert d._animar(3) and app._animaciones.keys() >= {"shell", "detalle"}
    d._pausar()
    assert app.motor.estado == "pausado"
    assert d.controles.controls[0].content == "Reanudar"
    d._reanudar()
    d._detener()
    clic(app, ultimo_dialogo(app).actions[-1])
    assert app.motor.esperar_fin(10)
    app.vaciar()
    assert any("Envío detenido." in t for t in textos_avisos(app))
    assert db.campana(cid)["estado"] == "detenida" and not d.panel_telefonos.visible


# ── Teléfonos ──

def test_telefonos(app, db, telefonos, monkeypatch):
    app.ir("telefonos")
    t = app.secciones["telefonos"]
    assert len(t.lista.controls) == 2
    assert t.baterias[telefonos[0]][0] == 76
    t._renombrar(telefonos[0])
    dialogo = ultimo_dialogo(app)
    dialogo.content.content.controls[0].value = "Ventas 1"
    clic(app, dialogo.actions[-1])
    assert db.telefono(telefonos[0])["nombre"] == "Ventas 1"
    t._calentamiento(telefonos[1])
    clic(app, ultimo_dialogo(app).actions[-1])
    assert db.telefono(telefonos[1])["calentamiento_desde"]
    t._preparar(telefonos[0])
    filas = ultimo_dialogo(app).content.content.controls
    assert len(filas) > 4
    app.cerrar_dialogos()
    db.guardar_telefono({"id": telefonos[1], "restringido_en": fh_texto(ahora()), "restringido_detalle": "Prueba"})
    t._pintar()
    t._quitar_restriccion(telefonos[1])
    clic(app, ultimo_dialogo(app).actions[-1])
    assert db.telefono(telefonos[1])["restringido_en"] is None

    # Ver pantalla: muestra la captura y un toque en la imagen toca el teléfono en la misma posición.
    capturas = []

    def captura(serial):
        capturas.append(serial)
        if len(capturas) > 1:
            app.cerrar_dialogos()
        return app.adb.png
    app.adb.captura = captura
    original = asyncio.sleep

    async def sin_espera(_s):
        await original(0)
    monkeypatch.setattr(asyncio, "sleep", sin_espera)
    correr(app, t._pantalla(telefonos[0]))
    monkeypatch.setattr(asyncio, "sleep", original)
    assert len(capturas) == 2
    pantalla = [c for c in app.page.dialogos if isinstance(c, ft.AlertDialog)][-1]
    detector = pantalla.content.content.controls[0].content
    assert isinstance(detector.content.controls[0], ft.Image)

    class _Toque:
        local_position = ft.Offset(130, 280)
    correr(app, detector.on_tap_down(_Toque()))
    assert app.adb.tocados and app.adb.tocados[-1][0] == round(130 * 1080 / detector.content.width)
    t.agregar()
    assert "Agregar un teléfono" in ultimo_dialogo(app).title.controls[1].value
    app.cerrar_dialogos()
    t._quitar(telefonos[1])
    clic(app, ultimo_dialogo(app).actions[-1])
    assert db.telefono(telefonos[1]) is None


# ── No contactar ──

def test_no_contactar(app, db):
    app.ir("contactos", pestana="bajas")
    v = app.secciones["contactos"]
    assert len(v.tabla.lista.controls) == 1
    v._agregar()
    dialogo = ultimo_dialogo(app)
    dialogo.content.content.controls[0].value = "987 000 111\n+51 912 000 222\nhola"
    clic(app, dialogo.actions[-1])
    assert {"51987000111", "51912000222"} <= db.excluidos()
    assert len(v.tabla.lista.controls) == 3
    v.buscar.value = "912"
    v.refrescar()
    assert len(v.tabla.lista.controls) == 1
    v._quitar("51912000222")
    clic(app, ultimo_dialogo(app).actions[-1])
    assert "51912000222" not in db.excluidos()


# ── Ajustes ──

def test_ajustes_cada_apartado(app, db):
    from interfaz.ajustes import APARTADOS
    app.ir("ajustes")
    a = app.secciones["ajustes"]
    for clave, *_ in APARTADOS:
        a.mostrar(clave)
        assert not _problemas_de_diseno(a.control), clave
    a.mostrar("proteccion")
    a._fijar_nivel("rapido")
    assert db.ajuste("limite_dia") == config.NIVELES["rapido"]["limite_dia"]
    app.ir("ajustes", apartado="horario")
    assert a.apartado == "horario"
    app.ir("ajustes", apartado="apariencia")
    control = ft.SegmentedButton(segments=[ft.Segment(value="dark", label=ft.Text("x"))], selected=["dark"])
    a._cambiar_tema(_Evento(control))
    assert db.ajuste("tema") == "dark" and app.page.theme_mode == ft.ThemeMode.DARK


def test_agregar_por_wifi_y_del_programa_anterior(app, db, tmp_path, monkeypatch):
    import json
    from nucleo import dispositivos
    monkeypatch.setattr(dispositivos.time, "sleep", lambda _s: None)
    app.adb.otros = {"192.168.1.40": ("HONOR X6", "CCC"), "192.168.1.41": ("moto g9", "DDD")}
    app.ir("telefonos")
    t = app.secciones["telefonos"]
    t.agregar()
    dialogo = ultimo_dialogo(app)
    selector, cuerpo = dialogo.content.content.controls[:2]
    assert isinstance(selector, ft.SegmentedButton)
    selector.selected = ["wifi"]
    correr(app, selector.on_change(type("E", (), {"control": selector})()))
    por_wifi = cuerpo.content
    fila_ip, fila_vinculo = por_wifi.controls[1], por_wifi.controls[-1]

    # Por IP, como lo dejaba el programa anterior (puerto 5555).
    fila_ip.controls[0].value = "192.168.1.41"
    clic(app, fila_ip.controls[1])
    assert db.telefono_por_hw("DDD")["ip"] == "192.168.1.41"

    # Sin cable: depuración inalámbrica con el código; un código errado no conecta.
    fila_vinculo.controls[0].value, fila_vinculo.controls[1].value = "192.168.1.40:37105", "999999"
    clic(app, fila_vinculo.controls[2])
    assert db.telefono_por_hw("CCC") is None
    fila_vinculo.controls[1].value = "123 456"
    clic(app, fila_vinculo.controls[2])
    honor = db.telefono_por_hw("CCC")
    assert honor["ip"] == "192.168.1.40" and app.dispositivos.estado(honor).listo
    assert "192.168.1.40:41000" not in app.adb.conectados     # quedó en el puerto fijo 5555
    app.cerrar_dialogos()

    # Del programa anterior: sus teléfonos con IP se conectan solos (el apagado, no).
    viejo = tmp_path / "config_telefono.json"
    viejo.write_text(json.dumps({"phones": [
        {"name": "Honor viejo", "model": "JDY-LX3", "usb": None, "ip": "192.168.1.50", "hw": "EEE"},
        {"name": "Apagado", "model": "moto", "usb": None, "ip": "192.168.1.51", "hw": "FFF"}]}), encoding="utf-8")
    app.adb.otros["192.168.1.50"] = ("JDY-LX3", "EEE")
    app.adb.apagados.add("192.168.1.51")

    async def elegir(*_):
        return str(viejo)
    app.elegir_archivo = elegir
    correr(app, app.importar_anterior())
    estados = {e.telefono["nombre"]: e for e in app.dispositivos.estados()}
    assert estados["Honor viejo"].listo and estados["Honor viejo"].via == "WiFi"
    assert not estados["Apagado"].listo


def test_importar_configuracion_anterior_desde_ajustes(app, db, tmp_path):
    import json
    viejo = tmp_path / "config_telefono.json"
    viejo.write_text(json.dumps({"phones": [{"name": "Moto viejo", "model": "moto g9", "hw": "ZZZ",
                                             "ip": "192.168.1.99"}], "wa_country": "51", "wa_app": "WhatsApp",
                                 "wa_saludos": "Hola\nBuenas"}), encoding="utf-8")
    (tmp_path / "pendientes_ultimo.txt").write_text("987123456\n912345678\n", encoding="utf-8")

    async def elegir(*_):
        return str(viejo)
    app.elegir_archivo = elegir
    app.ir("ajustes", apartado="datos")
    a = app.secciones["ajustes"]
    boton_importar = a.cuerpo.content.controls[0].controls[1].content.controls[2].content.controls[2]
    correr(app, boton_importar.on_click())
    assert db.ajuste("wa_app") == "normal" and db.telefono_por_hw("ZZZ")
    aviso = [d for d in app.page.dialogos if isinstance(d, ft.SnackBar)][-1]
    correr(app, aviso.on_action())
    n = app.secciones["nueva"]
    assert app.seccion == "nueva" and len(n.lectura.contactos) == 2


# ── Eventos del motor y guías ──

def test_restriccion_muestra_aviso(app):
    app._aplicar_evento("restringido", {"telefono": "Moto #1", "detalle": "Tu cuenta está restringida"})
    assert ultimo_dialogo(app).title.controls[1].value == "WhatsApp restringió una cuenta"


def test_al_terminar_muestra_un_resumen(app, db):
    cid = app.campana_ejemplo
    db.actualizar_campana(cid, estado="terminada", iniciada="2026-12-11 09:00:00", terminada="2026-12-11 11:30:00")
    conteo = db.conteo(cid)
    app._aplicar_evento("fin", {"campana_id": cid, "estado": "terminada", "conteo": conteo, "motivo": ""})
    dialogo = ultimo_dialogo(app)
    assert dialogo.title.controls[1].value == "¡Campaña terminada!"
    assert "Duró 2 h 30 min" in dialogo.content.content.controls[0].value
    clic(app, dialogo.actions[-1])                       # «Ver resultados»
    assert app.seccion == "detalle"
    # Detenida: solo un aviso, sin ventana.
    app._aplicar_evento("fin", {"campana_id": cid, "estado": "detenida", "conteo": conteo, "motivo": ""})
    app.vaciar()
    assert any("Envío detenido." in t for t in textos_avisos(app))


def test_cada_vista_tiene_su_guia_y_sus_zonas(app):
    from interfaz.app import SECCIONES
    from interfaz.guia import GUIAS
    claves = [c for c, *_ in SECCIONES]
    for clave in claves + ["nueva", "detalle"]:
        if clave == "nueva":
            app.nueva_campana()
        elif clave == "detalle":
            app.ver_campana(app.campana_ejemplo)
        else:
            app.ir(clave)
        vista = app.secciones[clave]
        assert clave in GUIAS, clave
        zonas = getattr(vista, "zonas", {})
        faltan = [p.zona for p in GUIAS[clave][2] if p.zona and p.zona not in zonas]
        assert not faltan, (clave, faltan)
        assert all(isinstance(c, ft.Container) for c in zonas.values()), clave


def _foto(raiz):
    from interfaz.guia import _hijos
    foto, pila, vistos = {}, [raiz], set()
    while pila:
        nodo = pila.pop()
        if id(nodo) in vistos:
            continue
        vistos.add(id(nodo))
        foto[id(nodo)] = tuple(repr(getattr(nodo, a, None)) for a in ("opacity", "bgcolor", "shadow"))
        pila.extend(_hijos(nodo))
    return foto


def test_la_guia_resalta_y_deja_todo_como_estaba(app, db):
    from interfaz.app import SECCIONES
    for clave in ["general"] + [c for c, *_ in SECCIONES]:
        if clave != "general":
            app.ir(clave)
        antes = _foto(app.raiz)
        assert app.guia.iniciar(clave), clave
        assert app.guia.activa and app.page.overlay == [app.guia.capa]
        while app.guia.activa:
            app.guia.siguiente()
        assert app.page.overlay == []
        assert _foto(app.raiz) == antes, clave
        assert clave in db.ajuste("guias_vistas")


def test_sin_telefonos_ni_campanas(db, monkeypatch):
    """La primera vez: sin teléfonos ni campañas cada vista muestra su estado vacío (y se puede dibujar)."""
    aplicacion = _crear_app(db, monkeypatch)
    aplicacion.adb.conectados = {}
    aplicacion.dispositivos.refrescar()
    aplicacion.vista = "principal"
    aplicacion.mostrar_principal("inicio")
    from interfaz.app import SECCIONES
    for clave, *_ in SECCIONES:
        aplicacion.ir(clave)
        assert not _problemas_de_diseno(aplicacion.secciones[clave].control), clave
    aplicacion.secciones["telefonos"].agregar()
    for dialogo in aplicacion.page.dialogos:
        if isinstance(dialogo, ft.AlertDialog):
            assert not _problemas_de_diseno(dialogo.content), dialogo.title
    aplicacion.nueva_campana()
    n = aplicacion.secciones["nueva"]
    for paso in range(4):
        n.paso = paso
        n._pintar()
        assert not _problemas_de_diseno(n.control), paso
    assert not aplicacion.errores, aplicacion.errores
    aplicacion.page.loop.close()


def test_sin_adb_todo_se_puede_abrir(db, telefonos, monkeypatch):
    """Como en una PC recién instalada: sin ADB, cada vista se abre y lleva a instalarlo."""
    adb = AdbFalso()
    adb.disponible, adb.ruta, adb.conectados = False, None, {}
    aplicacion = _crear_app(db, monkeypatch, adb)
    aplicacion.vista = "principal"
    aplicacion.mostrar_principal("inicio")
    from interfaz.app import SECCIONES
    for clave, *_ in SECCIONES:
        aplicacion.ir(clave)
    aplicacion.ir("telefonos")
    t = aplicacion.secciones["telefonos"]
    instalar = t.avisos.controls[0].content.controls[-1]
    clic(aplicacion, instalar)
    assert aplicacion.seccion == "ajustes" and aplicacion.secciones["ajustes"].apartado == "herramientas"
    aplicacion.nueva_campana()
    n = aplicacion.secciones["nueva"]
    n.pegados.value = "987 111 222"
    n._procesar()
    n.mensaje.value = "Hola {nombre}"
    for _ in range(3):
        n._mover(1)
    assert n.paso == 3 and n.boton_iniciar.disabled      # sin ADB ni teléfonos no se puede iniciar…
    n._guardar()                                         # …pero sí guardar para después
    assert db.campanas()[0]["conteo"]["total"] == 1
    assert not aplicacion.errores, aplicacion.errores
    aplicacion.page.loop.close()
