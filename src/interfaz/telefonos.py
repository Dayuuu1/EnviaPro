"""Cuentas: por donde salen los mensajes.

- Teléfonos Android: agregar uno paso a paso (cable o WiFi), ver y tocar su pantalla desde la PC y prepararlo
  (teclado ADB, pantalla encendida).
- WhatsApp vinculado con QR (como WhatsApp Web, o con un código si no se puede escanear) y Telegram vinculado con QR.
- Para todas: calentamiento de cuentas nuevas, límite diario propio, restricciones (con su fecha de vuelta), mensaje
  de prueba y quitar.
"""

import asyncio
import io
import time
from datetime import datetime

import flet as ft

try:
    import segno                       # dibuja el QR (viene con el programa)
except ImportError:                    # pragma: no cover
    segno = None

from nucleo import config, herramientas, numeros, proteccion
from nucleo.adb import ATRAS, INICIO, RECIENTES
from nucleo.utils import ahora, entero, fh_relativa, fh_texto, numero_visible, plural

from . import estilo
from .componentes import COLOR_TELEFONO, COLOR_TIPO, ICONO_TIPO, insignia_tipo
from .estilo import Marca, accion, actualizar, boton, campo, con_evento, secundario, tarea, tarjeta

ANCHO_TARJETA = 360
VIGENCIA_BATERIA = 90          # segundos
FILTROS = [("todas", "Todas"), ("android", "Android"), ("wa_qr", "WhatsApp QR"), ("telegram", "Telegram")]
PASOS_QR = {
    "wa_qr": ["Abre WhatsApp en el teléfono de la cuenta que enviará.",
              "Toca los tres puntos (Menú) o Ajustes y entra a «Dispositivos vinculados».",
              "Toca «Vincular un dispositivo» y apunta la cámara a este código."],
    "telegram": ["Abre Telegram en el teléfono de la cuenta que enviará.",
                 "Entra a Ajustes › Dispositivos.",
                 "Toca «Vincular un dispositivo» (o «Escanear QR») y apunta la cámara a este código."],
}


def png_qr(texto_):
    """El QR de `texto_` como imagen PNG (bytes)."""
    salida = io.BytesIO()
    segno.make_qr(texto_, error="l").save(salida, kind="png", scale=7, border=2, dark="#111827", light="#FFFFFF")
    return salida.getvalue()


class Telefonos:
    def __init__(self, app):
        self.app = app
        self.zonas = {}
        self.baterias = {}         # telefono_id -> (porcentaje, momento)
        self._leyendo = set()
        self._vivos = {}           # telefono_id -> texto de lo que hace mientras envía
        self.resumen = ft.Row(spacing=12)
        self.filtro = "todas"
        self.filtros = ft.Row(spacing=8, wrap=True)
        self.subtitulo = secundario("", 13)
        self.avisos = ft.Column(spacing=8)
        self.lista = ft.Row(spacing=14, run_spacing=14, wrap=True, vertical_alignment=ft.CrossAxisAlignment.START)
        self.cuerpo = ft.Container(self.lista)
        self.boton_wifi = boton("Conectar todos por WiFi", ft.Icons.WIFI, accion(self._conectar_todos))
        app.animar("telefonos", self._animar)
        self.control = ft.Container(ft.Column([
            estilo.encabezado("Cuentas", self.subtitulo, [estilo.zona(self.zonas, "acciones", ft.Row([
                boton("Actualizar", ft.Icons.REFRESH, accion(self._actualizar), "fantasma"),
                self.boton_wifi,
                boton("Agregar cuenta", ft.Icons.ADD, accion(self.elegir_tipo), "primario"),
            ], spacing=8))]),
            self.avisos,
            self.resumen,
            self.filtros,
            estilo.zona(self.zonas, "lista", self.cuerpo),
        ], spacing=16, scroll=ft.ScrollMode.AUTO, expand=True),
            padding=ft.Padding.symmetric(horizontal=28, vertical=24), expand=True)

    def al_mostrar(self, **_):
        self._pintar()
        self.app.refrescar_telefonos()

    def telefonos_cambiaron(self, _estados=None):
        self._pintar()

    def _actualizar(self):
        self.baterias.clear()
        self.app.refrescar_telefonos(lambda _e: self.app.aviso("Lista actualizada.", "info", duracion=1500))

    # ── Lista ──

    def _pintar(self):
        app = self.app
        todos = app.dispositivos.estados()
        tipos = {e.tipo for e in todos}
        if self.filtro != "todas" and self.filtro not in tipos:
            self.filtro = "todas"
        estados = [e for e in todos if self.filtro == "todas" or e.tipo == self.filtro]
        conectados = [e for e in todos if e.listo]
        self.subtitulo.value = (f"{plural(len(todos), 'cuenta registrada', 'cuentas registradas')} · "
                                f"{len(conectados)} conectada{'s' if len(conectados) != 1 else ''}"
                                if todos else "Teléfonos Android, WhatsApp vinculado con QR o Telegram")
        self.boton_wifi.visible = "android" in tipos or not todos
        self.boton_wifi.disabled = not any(e.tipo == "android" and not e.listo and e.telefono.get("ip") for e in todos)
        self.filtros.visible = len(tipos) > 1
        self.filtros.controls = [
            estilo.chip(f"{texto_} ({sum(1 for e in todos if clave == 'todas' or e.tipo == clave)})",
                        self.filtro == clave, accion(self._filtrar, clave),
                        COLOR_TIPO.get(clave) if clave != "todas" else None)
            for clave, texto_ in FILTROS if clave == "todas" or clave in tipos]
        avisos = []
        if not app.adb.disponible and ("android" in tipos or not todos):
            avisos.append(tarjeta(ft.Row([
                estilo.icono_caja(ft.Icons.BUILD_CIRCLE_OUTLINED, estilo.AMBAR, 40),
                ft.Column([ft.Text("Falta ADB, la herramienta que conecta la PC con los teléfonos Android", size=14,
                                   weight=ft.FontWeight.W_600),
                           secundario("Se descarga gratis del sitio oficial de Android en menos de un minuto. Las "
                                      "cuentas vinculadas con QR no lo necesitan.", 12.5)],
                          spacing=2, expand=True),
                boton("Instalar ADB", ft.Icons.DOWNLOAD, accion(app.ir, "ajustes", apartado="herramientas"),
                      "primario")], spacing=14), padding=16))
        for serial in app.dispositivos.sin_autorizar():
            avisos.append(estilo.aviso_caja(f"Hay un teléfono conectado ({serial}) esperando permiso. Desbloquéalo y "
                                            "toca «Permitir» (marca «Permitir siempre desde esta computadora»).",
                                            estilo.AMBAR, ft.Icons.TOUCH_APP_OUTLINED))
        self.avisos.controls = avisos
        self._vivos = {}
        self._pintar_resumen(todos)
        if estados:
            self.lista.controls = [self._tarjeta(e) for e in estados]
            self.cuerpo.content = self.lista
            self._leer_baterias([e for e in conectados if e.tipo == "android"])
        else:
            self.cuerpo.content = estilo.estado_vacio(
                ft.Icons.DEVICES_OTHER_OUTLINED, "Todavía no hay cuentas",
                "Agrega por dónde saldrán los mensajes: un teléfono Android conectado por cable o WiFi, tu WhatsApp "
                "vinculado con un código QR (como WhatsApp Web) o tu cuenta de Telegram. Puedes combinar varias.",
                [boton("Teléfono Android", ft.Icons.PHONE_ANDROID, accion(self.agregar), "primario"),
                 boton("WhatsApp con QR", ft.Icons.QR_CODE_2, accion(self.vincular_qr, "wa_qr"), "tonal"),
                 boton("Telegram", ft.Icons.SEND, accion(self.vincular_qr, "telegram"), "tonal"),
                 boton("Traer del programa anterior", ft.Icons.HISTORY, tarea(app.importar_anterior), "fantasma")],
                alto=380)
        actualizar(self.control)

    def _filtrar(self, clave):
        self.filtro = clave
        self._pintar()

    def _pintar_resumen(self, estados):
        app = self.app
        self.resumen.visible = bool(estados)
        if not estados:
            return
        reglas = proteccion.Reglas.desde(app.ajustes)
        hoy = app.db.enviados_hoy_por_telefono()
        conectados = [e for e in estados if e.listo]
        utiles = [e for e in conectados if e.telefono.get("activo", 1) and not proteccion.restringido(e.telefono)]
        capacidad = sum(max(0, proteccion.limite_del_telefono(reglas, e.telefono) - hoy.get(e.telefono["id"], 0))
                        for e in utiles)
        enviando = len(app.motor.telefonos) if app.motor.activo else 0
        bajas = app.db.respuestas_desde(datetime.combine(ahora().date(), datetime.min.time()), solo_bajas=True)
        respuestas = app.db.respuestas_desde(datetime.combine(ahora().date(), datetime.min.time()))
        self.resumen.controls = [
            estilo.kpi("Conectadas", f"{len(conectados)} de {len(estados)}", ft.Icons.PHONELINK_RING_OUTLINED,
                       estilo.VERDE if conectados else estilo.GRIS, "Listas para enviar"),
            estilo.kpi("Enviando ahora", enviando, ft.Icons.SEND, Marca.primario,
                       "En una campaña" if enviando else "Ninguna campaña en curso"),
            estilo.kpi("Aún pueden enviar hoy", f"{capacidad:,}", ft.Icons.SHIELD_OUTLINED, estilo.CIAN,
                       "Según tu nivel de protección"),
            estilo.kpi("Enviados hoy", f"{sum(hoy.values()):,}", ft.Icons.DONE_ALL, estilo.VIOLETA,
                       f"{plural(respuestas, 'respuesta')} · {plural(bajas, 'baja')}"),
        ]

    def _tarjeta(self, e):
        app, t = self.app, e.telefono
        tipo, android = e.tipo, e.tipo == "android"
        plataforma = config.CANALES[config.canal_de(tipo)]["nombre"]
        reglas = proteccion.Reglas.desde(app.ajustes)
        hoy = app.db.enviados_hoy(t["id"])
        limite = proteccion.limite_del_telefono(reglas, t)
        restringido = proteccion.restringido(t)
        calentando = proteccion.dia_calentamiento(t)
        inactivo = not t.get("activo", 1)
        enviando = app.motor.activo and t["id"] in app.motor.telefonos
        color = (estilo.ROJO if restringido else Marca.primario if enviando else
                 COLOR_TELEFONO.get(e.clave, estilo.GRIS))
        color_tipo = COLOR_TIPO.get(tipo, estilo.GRIS)
        sesion = app.sesiones.sesion(t["id"]) if not android else None

        # Cabecera: el ícono de su tipo con el punto de estado, nombre, qué es y cómo está conectada.
        punto_ = ft.Container(width=14, height=14, border_radius=7, bgcolor=color, right=0, bottom=0,
                              border=ft.Border.all(2.5, ft.Colors.SURFACE))
        equipo = ft.Stack([
            ft.Container(ft.Icon(ICONO_TIPO.get(tipo, ft.Icons.SMARTPHONE), size=26, color=color_tipo), width=50,
                         height=50, border_radius=14, bgcolor=estilo.suave(color_tipo, 0.12),
                         alignment=ft.Alignment.CENTER),
            punto_], width=52, height=52)
        if android and e.listo:
            conexion = (ft.Icons.WIFI if e.via == "WiFi" else ft.Icons.USB,
                        f"{e.via} · {t['ip']}" if e.via == "WiFi" and t.get("ip") else e.via)
        elif e.listo:
            conexion = (ft.Icons.LINK, f"Vinculada · {self._cuenta_visible(t)}" if t.get("cuenta") else "Vinculada")
        else:
            conexion = (ft.Icons.LINK_OFF, e.texto)
        detalle_tipo = (t["modelo"] or "Android") if android else config.TIPOS_CUENTA[tipo]["nombre"]
        cabecera = ft.Row([
            equipo,
            ft.Column([
                ft.Text(t["nombre"], size=15.5, weight=ft.FontWeight.W_700, max_lines=1,
                        overflow=ft.TextOverflow.ELLIPSIS),
                secundario(detalle_tipo, 12, max_lines=1),
                ft.Row([ft.Icon(conexion[0], size=13, color=ft.Colors.ON_SURFACE_VARIANT),
                        secundario(conexion[1], 11.5, max_lines=1, overflow=ft.TextOverflow.ELLIPSIS, expand=True)],
                       spacing=4),
            ], spacing=0, expand=True),
            self._menu(e),
        ], spacing=12, vertical_alignment=ft.CrossAxisAlignment.START)

        # Estado principal y marcas.
        if restringido:
            estado = estilo.insignia(f"Restringida por {plataforma}", estilo.ROJO, ft.Icons.GPP_BAD_OUTLINED)
        elif enviando:
            estado = estilo.insignia("Enviando ahora", Marca.primario, ft.Icons.SEND)
        elif inactivo:
            estado = estilo.insignia("No se usa para enviar", estilo.GRIS, ft.Icons.DO_NOT_DISTURB_ON_OUTLINED)
        elif e.listo:
            estado = estilo.insignia("Lista para enviar", estilo.VERDE, ft.Icons.CHECK_CIRCLE_OUTLINE)
        else:
            estado = estilo.insignia(e.texto, COLOR_TELEFONO.get(e.clave, estilo.GRIS))
        marcas = [estado, insignia_tipo(tipo)]
        if calentando and not restringido:
            marcas.append(ft.Container(
                estilo.insignia(f"Calentamiento · día {calentando[0]} de {calentando[1]}", estilo.CIAN,
                                ft.Icons.LOCAL_FIRE_DEPARTMENT_OUTLINED),
                tooltip=f"Cuenta nueva (o que vuelve de una restricción): hoy puede enviar hasta {limite}; el límite "
                        "sube solo cada día hasta llegar al de tu nivel de protección."))
        if t.get("limite_propio"):
            marcas.append(estilo.insignia(f"Límite propio: {t['limite_propio']}/día", estilo.VIOLETA,
                                          ft.Icons.TUNE))

        # Cifras del día.
        disponibles = max(0, limite - hoy)

        def cifra(titulo_, valor, icono, color_=None):
            return ft.Column([
                ft.Row([ft.Icon(icono, size=14, color=color_ or ft.Colors.ON_SURFACE_VARIANT),
                        secundario(titulo_, 11.5)], spacing=4),
                ft.Text(valor, size=16, weight=ft.FontWeight.W_700, color=color_),
            ], spacing=2, expand=True)
        if android:
            bateria = self.baterias.get(t["id"], (None, 0))[0] if e.listo else None
            tercera = cifra("Batería", f"{bateria} %" if bateria is not None else "—", self._icono_bateria(bateria),
                            estilo.ROJO if bateria is not None and bateria < 20 else None)
        else:
            respuestas = app.db.respuestas_desde(datetime.combine(ahora().date(), datetime.min.time()), t["id"])
            tercera = cifra("Respuestas hoy", f"{respuestas}", ft.Icons.FORUM_OUTLINED)
        cifras = ft.Container(ft.Column([
            ft.Row([
                cifra("Hoy", f"{hoy} de {limite}", ft.Icons.SEND_OUTLINED),
                cifra("Disponibles", f"{disponibles}", ft.Icons.EVENT_AVAILABLE_OUTLINED,
                      estilo.AMBAR if not disponibles else None),
                tercera,
            ], spacing=10),
            ft.ProgressBar(value=min(1, hoy / max(1, limite)), bar_height=6, border_radius=3,
                           color=estilo.AMBAR if hoy >= limite else Marca.primario,
                           bgcolor=ft.Colors.SURFACE_CONTAINER_HIGHEST),
        ], spacing=10), padding=12, border_radius=10, bgcolor=ft.Colors.SURFACE_CONTAINER_LOW)

        partes = [cabecera, ft.Row(marcas, spacing=6, wrap=True), cifras]
        if enviando:
            vivo = ft.Text(self._que_hace(t["id"]), size=12.5, weight=ft.FontWeight.W_600, color=Marca.acento_claro,
                           max_lines=1, overflow=ft.TextOverflow.ELLIPSIS, expand=True)
            self._vivos[t["id"]] = vivo
            partes.append(ft.Container(ft.Row([ft.ProgressRing(width=14, height=14, stroke_width=2,
                                                               color=Marca.primario), vivo], spacing=8),
                                       padding=ft.Padding.symmetric(horizontal=12, vertical=9), border_radius=10,
                                       bgcolor=estilo.suave(Marca.primario, 0.08)))
        if restringido:
            libre = proteccion.fin_restriccion(t)
            veces = entero(t.get("restricciones"), 1, 1)
            partes.append(estilo.aviso_caja(
                f"{plataforma} restringió esta cuenta {fh_relativa(t['restringido_en'])}. No se usará hasta el "
                f"{libre:%d/%m a las %H:%M} y al volver calentará desde cero."
                + (f" Es su restricción número {veces} en poco tiempo: usa menos mensajes al día." if veces > 1 else "")
                + (f" Detalle: {t['restringido_detalle']}" if t["restringido_detalle"] else ""),
                estilo.ROJO, ft.Icons.GPP_BAD_OUTLINED, 12))
        elif e.clave == "sin_autorizar":
            partes.append(estilo.aviso_caja("Desbloquea el teléfono y toca «Permitir» (marca «Permitir siempre»).",
                                            estilo.AMBAR, ft.Icons.TOUCH_APP_OUTLINED, 12))
        elif e.clave in ("sesion_cerrada", "suspendida", "falla") and sesion is not None:
            textos = {"sesion_cerrada": "La sesión se cerró (desde el teléfono o porque el teléfono pasó muchos días "
                                        "sin internet). Vuelve a vincularla con el QR.",
                      "suspendida": f"{plataforma} suspendió la cuenta. {sesion.detalle}",
                      "falla": f"No se pudo iniciar: {sesion.detalle}"}
            partes.append(estilo.aviso_caja(textos[e.clave], estilo.ROJO, ft.Icons.ERROR_OUTLINE, 12))

        acciones = []
        if android and e.listo:
            acciones += [boton("Ver pantalla", ft.Icons.SCREEN_SHARE_OUTLINED, tarea(self._pantalla, t["id"]),
                               "tonal", alto=34),
                         boton("Preparar", ft.Icons.BUILD_OUTLINED, accion(self._preparar, t["id"]), alto=34)]
        elif android and t.get("ip") and app.adb.disponible:
            acciones.append(boton("Conectar por WiFi", ft.Icons.WIFI, accion(self._conectar, t["id"]), "tonal",
                                  alto=34))
        elif android:
            acciones.append(secundario("Conéctalo por cable o agrégalo por WiFi.", 12))
        elif e.listo:
            acciones.append(boton("Mensaje de prueba", ft.Icons.SEND_OUTLINED, accion(self._prueba, t["id"]), "tonal",
                                  alto=34))
        elif e.clave == "conectando":
            acciones.append(ft.Row([estilo.girando(14), secundario("Conectando…", 12)], spacing=8))
        elif e.clave == "sin_conexion" and t.get("cuenta"):
            acciones.append(boton("Conectar", ft.Icons.LINK, accion(self._iniciar_sesion, t["id"]), "tonal", alto=34))
        elif e.clave != "suspendida":
            acciones.append(boton("Vincular con QR", ft.Icons.QR_CODE_SCANNER, accion(self.vincular_qr, tipo, t["id"]),
                                  "primario", alto=34))
        partes += [estilo.separador(), ft.Row(acciones, spacing=8)]
        return tarjeta(ft.Column(partes, spacing=12), padding=16, width=ANCHO_TARJETA)

    @staticmethod
    def _cuenta_visible(t):
        cuenta = t.get("cuenta") or ""
        return numero_visible(cuenta) if cuenta.isdigit() else cuenta

    def _que_hace(self, telefono_id):
        t = self.app.motor.telefonos.get(telefono_id) or {}
        destino = t.get("destino") or ""
        if t.get("clave") == "enviando":
            return {"escribiendo": f"Escribiendo a {destino}", "buscando": f"Buscando a {destino}",
                    "enviando": "Enviando…", "enviado": f"Enviado a {destino}"}.get(t.get("paso"), t.get("texto") or "")
        return {"pausa": "Pausa de protección", "descanso": "Descanso de protección", "pausado": "En pausa",
                "iniciando": "Preparando…"}.get(t.get("clave"), t.get("texto") or "")

    def _animar(self, tic):
        """Lo que hace cada teléfono que está enviando, al día (una vez por segundo)."""
        if tic % 3 or self.app.seccion_viva("telefonos") is not self:
            return []
        cambios = []
        for tid, texto_ in list(self._vivos.items()):
            nuevo = self._que_hace(tid)
            if texto_.value != nuevo:
                texto_.value = nuevo
                cambios.append(texto_)
        return cambios

    @staticmethod
    def _icono_bateria(valor):
        if valor is None:
            return ft.Icons.BATTERY_UNKNOWN
        if valor >= 90:
            return ft.Icons.BATTERY_FULL
        if valor >= 50:
            return ft.Icons.BATTERY_5_BAR
        if valor >= 20:
            return ft.Icons.BATTERY_3_BAR
        return ft.Icons.BATTERY_ALERT

    def _menu(self, e):
        t, android = e.telefono, e.tipo == "android"
        restringido = proteccion.restringido(t)
        items = [
            ft.PopupMenuItem(content="Cambiar nombre", icon=ft.Icons.EDIT_OUTLINED,
                             on_click=accion(self._renombrar, t["id"])),
            ft.PopupMenuItem(content="Quitar calentamiento" if t.get("calentamiento_desde") else
                             "Es una cuenta nueva (calentar)", icon=ft.Icons.LOCAL_FIRE_DEPARTMENT_OUTLINED,
                             on_click=accion(self._calentamiento, t["id"])),
            ft.PopupMenuItem(content="Límite diario propio…", icon=ft.Icons.TUNE,
                             on_click=accion(self._limite_propio, t["id"])),
        ]
        if restringido:
            items.append(ft.PopupMenuItem(content="Ya no está restringida", icon=ft.Icons.VERIFIED_USER_OUTLINED,
                                          on_click=accion(self._quitar_restriccion, t["id"])))
        items.append(ft.PopupMenuItem(content="Volver a usar para enviar" if not t.get("activo", 1) else
                                      "No usar para enviar", icon=ft.Icons.DO_NOT_DISTURB_ON_OUTLINED,
                                      on_click=accion(self._alternar_activo, t["id"])))
        if android and e.listo and e.via == "USB":
            items.append(ft.PopupMenuItem(content="Activar WiFi (usar sin cable)", icon=ft.Icons.WIFI,
                                          on_click=accion(self._activar_wifi, e.serial)))
        if android and e.listo and e.via == "WiFi":
            items.append(ft.PopupMenuItem(content="Desconectar WiFi", icon=ft.Icons.WIFI_OFF,
                                          on_click=accion(self._desconectar, t["id"])))
        if android and e.listo:
            items.append(ft.PopupMenuItem(content="Controlar con scrcpy" if self.app.scrcpy else
                                          "Controlar con scrcpy (instálalo en Ajustes)",
                                          icon=ft.Icons.OPEN_IN_NEW, disabled=not self.app.scrcpy,
                                          on_click=accion(self._scrcpy, e.serial, t["nombre"])))
        if not android:
            if e.listo or e.clave == "conectando":
                items.append(ft.PopupMenuItem(content="Desconectar (sin cerrar la sesión)", icon=ft.Icons.LINK_OFF,
                                              on_click=accion(self._detener_sesion, t["id"])))
            elif t.get("cuenta") and e.clave == "sin_conexion":
                items.append(ft.PopupMenuItem(content="Conectar", icon=ft.Icons.LINK,
                                              on_click=accion(self._iniciar_sesion, t["id"])))
            items.append(ft.PopupMenuItem(content="Volver a vincular con QR", icon=ft.Icons.QR_CODE_SCANNER,
                                          on_click=accion(self.vincular_qr, e.tipo, t["id"])))
        items += [ft.PopupMenuItem(),
                  ft.PopupMenuItem(content="Quitar de la lista" if android else "Cerrar sesión y quitar",
                                   icon=ft.Icons.DELETE_OUTLINE, on_click=accion(self._quitar, t["id"]))]
        return ft.PopupMenuButton(items=items, icon=ft.Icons.MORE_VERT, tooltip="Más opciones",
                                  menu_position=ft.PopupMenuPosition.UNDER)

    def _leer_baterias(self, conectados):
        ahora_ = time.monotonic()
        faltan = [e for e in conectados if e.telefono["id"] not in self._leyendo and
                  ahora_ - self.baterias.get(e.telefono["id"], (None, -999))[1] > VIGENCIA_BATERIA]
        if not faltan:
            return
        for e in faltan:
            self._leyendo.add(e.telefono["id"])

        def trabajo():
            resultado = {}
            for e in faltan:
                try:
                    resultado[e.telefono["id"]] = self.app.adb.bateria(e.serial)
                except Exception:
                    resultado[e.telefono["id"]] = None
            return resultado

        def listo(resultado):
            momento = time.monotonic()
            for tid, valor in resultado.items():
                self._leyendo.discard(tid)
                self.baterias[tid] = (valor, momento)
            if self.app.seccion_viva("telefonos") is self:
                self._pintar()
        self.app.en_segundo_plano(trabajo, listo, lambda e: self._leyendo.difference_update(
            t.telefono["id"] for t in faltan))

    # ── Acciones de un teléfono ──

    def _telefono(self, telefono_id):
        return self.app.db.telefono(telefono_id)

    def _renombrar(self, telefono_id):
        app, t = self.app, self._telefono(telefono_id)
        nombre = campo("Nombre", t["nombre"], max_length=40, autofocus=True)

        def guardar(_=None):
            valor = (nombre.value or "").strip()
            if not valor:
                return
            app.db.guardar_telefono({"id": telefono_id, "nombre": valor})
            app.cerrar_dialogo()
            self._pintar()
        nombre.on_submit = accion(guardar)
        app.dialogo("Cambiar nombre", ft.Column([nombre, secundario("Por ejemplo «Ventas 1» o «Moto de Ana».", 12)],
                                                tight=True, spacing=8),
                    [boton("Cancelar", on_click=accion(app.cerrar_dialogo), tipo="fantasma"),
                     boton("Guardar", on_click=accion(guardar), tipo="primario")], icono=ft.Icons.EDIT_OUTLINED)

    def _calentamiento(self, telefono_id):
        app, t = self.app, self._telefono(telefono_id)
        if t.get("calentamiento_desde"):
            app.db.guardar_telefono({"id": telefono_id, "calentamiento_desde": None})
            app.aviso(f"{t['nombre']} usa el límite normal del nivel de protección.", "ok")
            self._pintar()
            return

        def si():
            app.db.guardar_telefono({"id": telefono_id, "calentamiento_desde": fh_texto(ahora())})
            app.aviso(f"{t['nombre']} empieza su calentamiento de {config.CALENTAMIENTO_DIAS} días.", "ok")
            self._pintar()
        app.confirmar("¿Es una cuenta nueva?",
                      "WhatsApp y Telegram vigilan más a las cuentas recién creadas. Durante "
                      f"{config.CALENTAMIENTO_DIAS} días esta cuenta empezará con {config.CALENTAMIENTO_BASE} "
                      f"mensajes al día y sumará {config.CALENTAMIENTO_PASO} cada día. Consejo: esos días úsala "
                      "también para conversar normalmente (recibir y responder mensajes).",
                      "Activar calentamiento", si, peligro=False, icono=ft.Icons.LOCAL_FIRE_DEPARTMENT_OUTLINED)

    def _quitar_restriccion(self, telefono_id):
        def si():
            # Se quita la espera, pero no el calentamiento: al volver, la cuenta sube poco a poco.
            datos = {"id": telefono_id, "restringido_en": None, "restringido_detalle": ""}
            if not self._telefono(telefono_id).get("calentamiento_desde"):
                datos["calentamiento_desde"] = fh_texto(ahora())
            self.app.db.guardar_telefono(datos)
            self._pintar()
        self.app.confirmar("¿Ya se levantó la restricción?",
                           "Ábrelo en el teléfono y comprueba que puedes enviar un mensaje a mano. La cuenta vuelve "
                           "a los envíos con el calentamiento (pocos mensajes al día al principio).",
                           "Sí, ya puede enviar", si, peligro=False, icono=ft.Icons.VERIFIED_USER_OUTLINED)

    def _limite_propio(self, telefono_id):
        app, t = self.app, self._telefono(telefono_id)
        nivel = proteccion.Reglas.desde(app.ajustes).limite_dia
        valor = campo("Mensajes al día", str(t.get("limite_propio") or ""), ancho=200, pista=str(nivel),
                      max_length=4, autofocus=True)

        def guardar(_=None):
            numero = entero(valor.value, 0, 0, 1000)
            app.db.guardar_telefono({"id": telefono_id, "limite_propio": numero or None})
            app.cerrar_dialogo()
            app.aviso(f"{t['nombre']}: {numero} mensajes al día como máximo." if numero else
                      f"{t['nombre']} usa el límite de tu nivel de protección ({nivel}).", "ok")
            self._pintar()
        valor.on_submit = accion(guardar)
        app.dialogo("Límite diario propio", ft.Column([
            secundario(f"Cuántos mensajes al día puede enviar «{t['nombre']}», sin importar el nivel de protección "
                       f"(hoy: {nivel}). Déjalo vacío para usar el del nivel. El calentamiento sigue mandando: una "
                       "cuenta nueva no pasa de su límite del día.", 12.5),
            valor,
            estilo.aviso_caja("Útil para una cuenta antigua y con buena reputación (algo más) o para una que ya tuvo "
                              "una restricción (bastante menos).", Marca.acento_claro, ft.Icons.LIGHTBULB_OUTLINE, 12),
        ], tight=True, spacing=12), [boton("Cancelar", on_click=accion(app.cerrar_dialogo), tipo="fantasma"),
                                     boton("Guardar", on_click=accion(guardar), tipo="primario")],
            icono=ft.Icons.TUNE)

    def _alternar_activo(self, telefono_id):
        t = self._telefono(telefono_id)
        self.app.db.guardar_telefono({"id": telefono_id, "activo": 0 if t.get("activo", 1) else 1})
        self._pintar()

    def _conectar(self, telefono_id):
        t = self._telefono(telefono_id)
        self.app.aviso(f"Conectando con {t['nombre']}…", "info", duracion=2000)
        self.app.en_segundo_plano(lambda: self.app.dispositivos.conectar(t), self._resultado)

    def _conectar_todos(self):
        self.app.aviso("Conectando por WiFi…", "info", duracion=2000)

        def listo(resultados):
            buenos = sum(1 for _n, ok, _t in resultados if ok)
            malos = [n for n, ok, _t in resultados if not ok]
            texto_ = f"{plural(buenos, 'teléfono conectado', 'teléfonos conectados')}."
            if malos:
                texto_ += f" No respondieron: {', '.join(malos)}. ¿Están encendidos y en la misma red WiFi?"
            self.app.aviso(texto_, "ok" if not malos else "aviso", duracion=7000)
            self.app.refrescar_telefonos()
        self.app.en_segundo_plano(self.app.dispositivos.conectar_todos, listo)

    def _activar_wifi(self, serial):
        self.app.aviso("Activando la conexión por WiFi…", "info", duracion=3000)
        self.app.en_segundo_plano(lambda: self.app.dispositivos.activar_wifi(serial), self._resultado)

    def _desconectar(self, telefono_id):
        t = self._telefono(telefono_id)
        if self.app.motor.activo and telefono_id in self.app.motor.telefonos:
            self.app.aviso("Ese teléfono está enviando. Pausa o detén el envío primero.", "aviso")
            return
        self.app.en_segundo_plano(lambda: self.app.dispositivos.desconectar(t),
                                  lambda _r: self.app.refrescar_telefonos())

    def _resultado(self, resultado):
        ok, texto_ = resultado
        self.app.aviso(texto_, "ok" if ok else "aviso", duracion=7000)
        self.app.refrescar_telefonos()

    def _scrcpy(self, serial, nombre):
        try:
            herramientas.abrir_scrcpy(self.app.scrcpy, serial, nombre)
        except Exception as e:
            self.app.aviso(f"No se pudo abrir scrcpy: {e}", "error")

    def _quitar(self, telefono_id):
        t = self._telefono(telefono_id)
        if self.app.motor.activo and telefono_id in self.app.motor.telefonos:
            self.app.aviso("Esa cuenta está enviando. Detén el envío primero.", "aviso")
            return
        if (t.get("tipo") or "android") != "android":
            def cerrar_sesion():
                self.app.en_segundo_plano(lambda: self.app.sesiones.quitar(telefono_id),
                                          lambda _r: (self._pintar(), self.app.refrescar_telefonos()))
                self.app.aviso(f"Se cerró la sesión de «{t['nombre']}» y se quitó de la lista.", "ok")
            self.app.confirmar("¿Cerrar la sesión y quitar esta cuenta?",
                               f"«{t['nombre']}» deja de aparecer en «Dispositivos vinculados» de tu teléfono y se "
                               "borra del programa. Lo que ya envió sigue en el historial de las campañas.",
                               "Cerrar sesión y quitar", cerrar_sesion, icono=ft.Icons.DELETE_OUTLINE)
            return

        def si():
            self.app.db.borrar_telefono(telefono_id)
            self.app.en_segundo_plano(lambda: self.app.dispositivos.desconectar(t),
                                      lambda _r: self.app.refrescar_telefonos())
            self.app.aviso(f"Se quitó «{t['nombre']}».", "ok")
            self._pintar()
        self.app.confirmar("¿Quitar este teléfono?", f"«{t['nombre']}» deja de aparecer en la lista. Si lo vuelves a "
                                                    "conectar por cable, se agrega otra vez.", "Quitar", si,
                           icono=ft.Icons.DELETE_OUTLINE)

    # ── Cuentas vinculadas con QR ──

    def _iniciar_sesion(self, telefono_id):
        try:
            self.app.sesiones.iniciar(telefono_id)
        except ValueError as e:
            self.app.aviso(str(e), "aviso")
        self._pintar()

    def _detener_sesion(self, telefono_id):
        if self.app.motor.activo and telefono_id in self.app.motor.telefonos:
            self.app.aviso("Esa cuenta está enviando. Pausa o detén el envío primero.", "aviso")
            return
        self.app.en_segundo_plano(lambda: self.app.sesiones.detener(telefono_id), lambda _r: self._pintar())

    def elegir_tipo(self):
        """Qué cuenta agregar: un teléfono Android, WhatsApp con QR o Telegram."""
        app = self.app

        def elegir(funcion, *args):
            app.cerrar_dialogo()
            funcion(*args)

        def opcion(tipo, funcion, *args, nota=""):
            datos = config.TIPOS_CUENTA[tipo]
            color = COLOR_TIPO[tipo]
            textos = [ft.Text(datos["nombre"], size=14.5, weight=ft.FontWeight.W_700),
                      secundario(datos["descripcion"], 12.5)]
            if nota:
                textos.append(secundario(nota, 11.5, color=estilo.AMBAR, weight=ft.FontWeight.W_600))
            return tarjeta(ft.Row([estilo.icono_caja(ICONO_TIPO[tipo], color, 44),
                                   ft.Column(textos, spacing=3, expand=True),
                                   ft.Icon(ft.Icons.CHEVRON_RIGHT, color=ft.Colors.ON_SURFACE_VARIANT)],
                                  spacing=14), padding=16, on_click=accion(elegir, funcion, *args))
        sin_adb = "" if app.adb.disponible else "Necesita ADB (se instala gratis desde Ajustes › Herramientas)."
        sin_api = ("" if str(app.ajustes.get("tg_api_id") or "").strip() else
                   "Te pediremos tu api_id y api_hash de Telegram (gratis, en my.telegram.org).")
        app.dialogo("Agregar una cuenta", ft.Column([
            secundario("Puedes combinar varias: cada una tiene sus propios límites y la campaña reparte los números "
                       "entre todas.", 12.5),
            opcion("android", self.agregar, nota=sin_adb),
            opcion("wa_qr", self.vincular_qr, "wa_qr"),
            opcion("telegram", self.vincular_qr, "telegram", nota=sin_api),
        ], spacing=12, tight=True), [boton("Cancelar", on_click=accion(app.cerrar_dialogo), tipo="fantasma")],
            ancho=560, icono=ft.Icons.ADD_CIRCLE_OUTLINE)

    def _credenciales_telegram(self, luego):
        """Pide el api_id y el api_hash de Telegram (de la propia persona) y sigue con `luego()`."""
        app = self.app
        api_id = campo("api_id", str(app.ajustes.get("tg_api_id") or ""), ancho=160, max_length=12, autofocus=True)
        api_hash = campo("api_hash", str(app.ajustes.get("tg_api_hash") or ""), expand=True, max_length=64,
                         contrasena=True)
        error = ft.Text("", color=estilo.ROJO, size=12.5, visible=False)

        def guardar(_=None):
            id_ = (api_id.value or "").strip()
            hash_ = (api_hash.value or "").strip()
            if not id_.isdigit() or len(hash_) < 16:
                error.value = "El api_id son solo números y el api_hash es un texto largo de letras y números."
                error.visible = True
                actualizar(error)
                return
            app.db.guardar_ajustes(tg_api_id=id_, tg_api_hash=hash_)
            app.recargar_ajustes()
            app.cerrar_dialogo()
            luego()
        app.dialogo("Tus credenciales de Telegram", ft.Column([
            secundario("Telegram pide que cada programa use credenciales propias. Son gratis y se sacan una sola vez:",
                       12.5),
            ft.Column([secundario("1. Entra a my.telegram.org con tu número de Telegram.", 12.5),
                       secundario("2. Abre «API development tools» y crea una aplicación (cualquier nombre).", 12.5),
                       secundario("3. Copia aquí el «App api_id» y el «App api_hash».", 12.5)], spacing=4),
            ft.Row([api_id, api_hash], spacing=8),
            error,
            estilo.aviso_caja("Se guardan solo en esta PC. No las compartas: con ellas se puede usar tu cuenta.",
                              estilo.AMBAR, ft.Icons.LOCK_OUTLINE, 12),
        ], spacing=12, tight=True), [boton("Cancelar", on_click=accion(app.cerrar_dialogo), tipo="fantasma"),
                                     boton("Guardar y seguir", on_click=accion(guardar), tipo="primario")],
            ancho=520, icono=ft.Icons.KEY_OUTLINED)

    def vincular_qr(self, tipo, telefono_id=None):
        """Vincula una cuenta nueva (o vuelve a vincular una) con el QR. El diálogo muestra el QR al instante y se
        renueva solo; WhatsApp también se puede vincular con un código y Telegram puede pedir la contraseña de dos
        pasos. Si se cancela antes de vincular, la cuenta nueva no queda registrada."""
        app = self.app
        if tipo == "telegram" and not (str(app.ajustes.get("tg_api_id") or "").strip() and
                                       str(app.ajustes.get("tg_api_hash") or "").strip()):
            self._credenciales_telegram(lambda: self.vincular_qr(tipo, telefono_id))
            return
        if segno is None:
            app.aviso("Falta el componente que dibuja el QR. Reinstala EnvíaPro.", "error")
            return
        app.aviso("Preparando el código QR…", "info", duracion=2500)

        def crear():
            return app.sesiones.iniciar(telefono_id) if telefono_id else app.sesiones.crear(tipo)
        app.en_segundo_plano(crear, lambda sesion: self._dialogo_qr(sesion, tipo, telefono_id is None),
                             lambda e: app.aviso(str(e), "aviso", duracion=9000))

    def _dialogo_qr(self, sesion, tipo, nueva):
        app = self.app
        plataforma = config.CANALES[config.canal_de(tipo)]["nombre"]
        abierto = {"si": True, "qr": None}
        marco = ft.Container(estilo.girando(30), width=280, height=280, alignment=ft.Alignment.CENTER,
                             bgcolor="#FFFFFF", border_radius=14, border=ft.Border.all(1, ft.Colors.OUTLINE_VARIANT))
        estado = ft.Text("Conectando…", size=13.5, weight=ft.FontWeight.W_600, text_align=ft.TextAlign.CENTER)
        detalle = secundario("", 12, text_align=ft.TextAlign.CENTER)
        boton_listo = boton("Listo", ft.Icons.CHECK, None, "primario", disabled=True)

        def paso(numero, texto_):
            return ft.Row([ft.Container(ft.Text(str(numero), size=12, weight=ft.FontWeight.W_700, color="#FFFFFF"),
                                        width=22, height=22, border_radius=11, bgcolor=Marca.boton,
                                        alignment=ft.Alignment.CENTER),
                           secundario(texto_, 12.5, expand=True)], spacing=10,
                          vertical_alignment=ft.CrossAxisAlignment.START)
        pasos = ft.Column([paso(n, t) for n, t in enumerate(PASOS_QR[tipo], 1)], spacing=10)

        # WhatsApp: vincular con el número, sin escanear.
        numero = campo("Número de la cuenta", pista="51 987 654 321", expand=True, max_length=20)
        codigo = ft.Text("", size=26, weight=ft.FontWeight.W_800, selectable=True, color=Marca.primario,
                         visible=False)

        def pedir_codigo():
            valor = numeros.normalizar(numero.value, app.ajustes.get("pais", "51"))
            if not valor:
                app.aviso("Escribe el número completo de la cuenta (con el código de país).", "aviso")
                return

            def listo(texto_):
                codigo.value = texto_
                codigo.visible = True
                actualizar(codigo)
            app.en_segundo_plano(lambda: sesion.pedir_codigo(valor), listo,
                                 lambda e: app.aviso(f"No se pudo pedir el código: {e}", "aviso", duracion=7000))
        por_numero = ft.Column([
            ft.Text("¿No puedes escanear?", size=13, weight=ft.FontWeight.W_600),
            secundario("Pide un código y escríbelo en el teléfono: Dispositivos vinculados › Vincular un dispositivo "
                       "› «Vincular con el número de teléfono».", 12),
            ft.Row([numero, boton("Pedir código", ft.Icons.PIN_OUTLINED, accion(pedir_codigo), "tonal")], spacing=8),
            codigo,
        ], spacing=8, visible=tipo == "wa_qr" and hasattr(sesion, "pedir_codigo"))

        # Telegram: contraseña de verificación en dos pasos.
        clave = campo("Contraseña de verificación en dos pasos", contrasena=True, expand=True)

        def enviar_clave(_=None):
            try:
                sesion.enviar_clave(clave.value or "")
                clave.value = ""
                estado.value = "Comprobando la contraseña…"
                actualizar(clave, estado)
            except ValueError as e:
                app.aviso(str(e), "aviso")
        clave.on_submit = accion(enviar_clave)
        fila_clave = ft.Row([clave, boton("Continuar", ft.Icons.ARROW_FORWARD, accion(enviar_clave), "primario")],
                            spacing=8, visible=False)

        def pintar():
            if not abierto["si"]:
                return
            fila_clave.visible = False
            if sesion.estado == "esperando_qr" and sesion.qr:
                if abierto["qr"] != sesion.qr:
                    abierto["qr"] = sesion.qr
                    marco.content = ft.Image(src=png_qr(sesion.qr), width=264, height=264, fit=ft.BoxFit.CONTAIN,
                                             gapless_playback=True)
                estado.value = f"Escanea el código con {plataforma}"
                detalle.value = (sesion.detalle or "El código se renueva solo cada pocos segundos.")
            elif sesion.estado == "conectada":
                marco.content = ft.Column([ft.Icon(ft.Icons.CHECK_CIRCLE, size=72, color=estilo.VERDE),
                                           ft.Text("¡Vinculada!", size=16, weight=ft.FontWeight.W_700)],
                                          horizontal_alignment=ft.CrossAxisAlignment.CENTER, tight=True)
                cuenta = self._cuenta_visible({"cuenta": sesion.cuenta}) if sesion.cuenta else ""
                estado.value = f"Lista para enviar{f' como {cuenta}' if cuenta else ''}."
                detalle.value = ("Empieza con el calentamiento: pocos mensajes al día al principio."
                                 if app.ajustes.get("calentar_nuevos", True) else "")
                boton_listo.disabled = False
            elif sesion.estado == "necesita_clave":
                marco.content = ft.Icon(ft.Icons.LOCK_OUTLINE, size=72, color=Marca.primario)
                estado.value = "Tu cuenta tiene verificación en dos pasos"
                detalle.value = sesion.detalle or "Escribe la contraseña para terminar de vincularla."
                fila_clave.visible = True
            elif sesion.estado in ("error", "sin_modulo", "baneada", "cerrada"):
                marco.content = ft.Icon(ft.Icons.ERROR_OUTLINE, size=72, color=estilo.ROJO)
                estado.value = "No se pudo vincular"
                detalle.value = sesion.texto
            else:
                marco.content = estilo.girando(30)
                estado.value = "Conectando…"
                detalle.value = ""
            actualizar(marco, estado, detalle, fila_clave, boton_listo)

        def oyente(tipo_evento, datos):
            if tipo_evento == "sesion" and (datos or {}).get("id") == sesion.id:
                pintar()

        def cerrar(cancelar):
            abierto["si"] = False
            app.dejar_de_escuchar(oyente)
            app.cerrar_dialogo()
            if cancelar and not sesion.listo:
                if nueva:
                    app.en_segundo_plano(lambda: app.sesiones.quitar(sesion.id), lambda _r: self._pintar())
                else:
                    app.en_segundo_plano(lambda: app.sesiones.detener(sesion.id), lambda _r: self._pintar())
            self._pintar()
            app.refrescar_telefonos()
        boton_listo.on_click = estilo.seguro(accion(cerrar, False))
        app.escuchar_motor(oyente)
        app.dialogo(f"Vincular {config.TIPOS_CUENTA[tipo]['nombre'].replace(' con QR', '')}", ft.Column([
            ft.Row([
                ft.Column([marco, estado, detalle], spacing=8, width=290,
                          horizontal_alignment=ft.CrossAxisAlignment.CENTER),
                ft.Column([pasos, estilo.separador(), por_numero, fila_clave,
                           estilo.aviso_caja("Usa una cuenta que ya tenga conversaciones normales. Una cuenta recién "
                                             "creada que escribe a desconocidos es lo que más se bloquea.",
                                             estilo.AMBAR, ft.Icons.SHIELD_OUTLINED, 12)],
                          spacing=14, expand=True),
            ], spacing=22, vertical_alignment=ft.CrossAxisAlignment.START),
        ], tight=True), [boton("Cancelar", on_click=accion(cerrar, True), tipo="fantasma"), boton_listo],
            ancho=760, icono=ICONO_TIPO[tipo], color_icono=COLOR_TIPO[tipo])
        pintar()

    def _prueba(self, telefono_id):
        """Un mensaje suelto desde una cuenta vinculada, para ver que funciona."""
        app, t = self.app, self._telefono(telefono_id)
        numero = campo("Enviar a", pista="987 654 321", ancho=200, max_length=20, autofocus=True)
        texto_ = campo("Mensaje", "Hola, este es un mensaje de prueba.", expand=True, multiline=True, min_lines=2,
                       max_lines=4, max_length=1000)

        def enviar(_=None):
            valor = numeros.normalizar(numero.value, app.ajustes.get("pais", "51"))
            if not valor or not (texto_.value or "").strip():
                app.aviso("Escribe un número válido y el mensaje.", "aviso")
                return
            app.cerrar_dialogo()
            app.aviso(f"Enviando la prueba a {numero_visible(valor)}…", "info", duracion=2500)
            app.en_segundo_plano(lambda: app.motor.enviar_prueba(telefono_id, valor, texto_.value.strip()),
                                 lambda _r: app.aviso(f"Prueba enviada a {numero_visible(valor)}.", "ok"),
                                 lambda e: app.aviso(f"No se envió: {e}", "aviso", duracion=8000))
        app.dialogo(f"Mensaje de prueba desde «{t['nombre']}»", ft.Column([
            secundario("Mándalo a tu propio número para ver cómo llega. No usa la cola ni las pausas de protección.",
                       12.5),
            numero, ft.Row([texto_]),
        ], spacing=12, tight=True), [boton("Cancelar", on_click=accion(app.cerrar_dialogo), tipo="fantasma"),
                                     boton("Enviar prueba", ft.Icons.SEND, accion(enviar), "primario")],
            icono=ft.Icons.SEND_OUTLINED)

    # ── Preparar ──

    def _preparar(self, telefono_id):
        app, t = self.app, self._telefono(telefono_id)
        serial = app.dispositivos.serial_de(telefono_id)
        if not serial:
            app.aviso("El teléfono no está conectado.", "aviso")
            return
        lista = ft.Column([ft.Row([estilo.girando(18), secundario("Revisando el teléfono…", 13)], spacing=10)],
                          spacing=10, tight=True)
        wa_app = app.ajustes.get("wa_app", "business")
        nombre_wa, paquete = config.WA_APPS.get(wa_app, config.WA_APPS["business"])
        app.dialogo(f"Preparar «{t['nombre']}»", lista,
                    [boton("Cerrar", on_click=accion(app.cerrar_dialogo), tipo="primario")], ancho=520,
                    icono=ft.Icons.BUILD_OUTLINED)

        def trabajo():
            pasos = app.dispositivos.preparar(serial)
            info = app.dispositivos.revisar(serial, paquete)
            if info.get("modelo") and not t.get("modelo"):
                app.db.guardar_telefono({"id": telefono_id, "modelo": info["modelo"]})
            return pasos, info

        def fila(ok, texto_, ayuda=""):
            icono, color = ((ft.Icons.CHECK_CIRCLE, estilo.VERDE) if ok is True else
                            (ft.Icons.CANCEL, estilo.ROJO) if ok is False else (ft.Icons.INFO_OUTLINE, estilo.AMBAR))
            columna = [ft.Text(texto_, size=13.5)]
            if ayuda:
                columna.append(secundario(ayuda, 12))
            return ft.Row([ft.Icon(icono, size=18, color=color), ft.Column(columna, spacing=1, expand=True)],
                          spacing=10, vertical_alignment=ft.CrossAxisAlignment.START)

        def listo(resultado):
            pasos, info = resultado
            filas = [secundario(f"{info['marca']} {info['modelo']} · Android {info['android']}", 12.5)]
            filas.append(fila(info["whatsapp"], f"{nombre_wa} instalado",
                              "" if info["whatsapp"] else
                              ("Tiene la otra versión de WhatsApp: cámbiala en Ajustes › WhatsApp."
                               if info["wa_business"] or info["wa_normal"] else
                               "Instálalo desde Play Store e inicia sesión con el número que enviará.")))
            for paso, ok, detalle in pasos:
                filas.append(fila(ok, paso, "" if ok else detalle))
            if info["bateria"] is not None:
                filas.append(fila(info["bateria"] >= 20 or None, f"Batería al {info['bateria']} %",
                                  "Déjalo conectado al cargador durante los envíos largos." if info["bateria"] < 50
                                  else ""))
            filas.append(fila(bool(info["ip"]) or None, f"WiFi: {info['ip']}" if info["ip"] else "Sin WiFi",
                              "" if info["ip"] else "Conéctalo a la misma red WiFi que la PC para usarlo sin cable."))
            filas.append(estilo.separador())
            filas.append(estilo.aviso_caja(
                "Para enviar sin supervisión: quita el bloqueo con PIN o patrón (o alarga el tiempo de bloqueo), "
                "desactiva el ahorro de batería para WhatsApp y no uses el teléfono mientras envía.",
                Marca.acento_claro, ft.Icons.LIGHTBULB_OUTLINE, 12))
            lista.controls = filas
            actualizar(lista)
            self.baterias[telefono_id] = (info["bateria"], time.monotonic())

        def fallo(error):
            lista.controls = [fila(False, "No se pudo revisar el teléfono", str(error))]
            actualizar(lista)
        app.en_segundo_plano(trabajo, listo, fallo)

    # ── Ver pantalla ──

    async def _pantalla(self, telefono_id):
        app, t = self.app, self._telefono(telefono_id)
        serial = app.dispositivos.serial_de(telefono_id)
        if not serial:
            app.aviso("El teléfono no está conectado.", "aviso")
            return
        adb = app.adb
        ancho_tel, alto_tel = await asyncio.to_thread(adb.tamano_pantalla, serial)
        alto_vista = 560
        ancho_vista = round(alto_vista * ancho_tel / max(1, alto_tel))
        imagen = None            # se crea con la primera captura
        cargando = ft.Container(estilo.girando(28), alignment=ft.Alignment.CENTER, width=ancho_vista,
                                height=alto_vista)
        lienzo = ft.Stack([cargando], width=ancho_vista, height=alto_vista)
        estado = secundario("Toca la imagen para tocar el teléfono.", 12)
        abierto = {"si": True, "ocupado": False}

        def tocar(e):
            x = e.local_position.x * ancho_tel / ancho_vista
            y = e.local_position.y * alto_tel / alto_vista
            app.en_segundo_plano(lambda: adb.tocar(serial, x, y), lambda _r: None, lambda _e: None)

        def tecla(codigo):
            app.en_segundo_plano(lambda: adb.tecla(serial, codigo), lambda _r: None, lambda _e: None)

        def despertar():
            app.en_segundo_plano(lambda: adb.despertar(serial), lambda _r: None, lambda _e: None)

        def cerrar():
            abierto["si"] = False
            app.cerrar_dialogo()
        dialogo = app.dialogo(t["nombre"], ft.Column([
            ft.Container(ft.GestureDetector(content=lienzo, on_tap_down=con_evento(tocar),
                                            mouse_cursor=ft.MouseCursor.CLICK),
                         border_radius=18, clip_behavior=ft.ClipBehavior.ANTI_ALIAS, bgcolor="#000000",
                         border=ft.Border.all(6, "#1F2937"), alignment=ft.Alignment.CENTER),
            ft.Row([estilo.boton_icono(ft.Icons.ARROW_BACK, "Atrás", accion(tecla, ATRAS)),
                    estilo.boton_icono(ft.Icons.CIRCLE_OUTLINED, "Inicio", accion(tecla, INICIO)),
                    estilo.boton_icono(ft.Icons.CROP_SQUARE, "Recientes", accion(tecla, RECIENTES)),
                    estilo.boton_icono(ft.Icons.LIGHT_MODE_OUTLINED, "Encender y desbloquear", accion(despertar))],
                   alignment=ft.MainAxisAlignment.CENTER, spacing=12),
            estado,
        ], spacing=10, tight=True, horizontal_alignment=ft.CrossAxisAlignment.CENTER),
            [boton("Cerrar", on_click=accion(cerrar), tipo="primario")], ancho=ancho_vista + 24,
            icono=ft.Icons.SCREEN_SHARE_OUTLINED)
        while abierto["si"] and dialogo.open:
            try:
                png = await asyncio.to_thread(adb.captura, serial)
            except Exception:
                png = b""
            if not abierto["si"] or not dialogo.open:
                break
            if png:
                if imagen is None:
                    imagen = ft.Image(src=png, width=ancho_vista, height=alto_vista, fit=ft.BoxFit.CONTAIN,
                                      gapless_playback=True)
                    lienzo.controls = [imagen]
                else:
                    imagen.src = png
                actualizar(lienzo)
            else:
                estado.value = "No se pudo leer la pantalla. ¿Sigue conectado?"
                actualizar(estado)
            await asyncio.sleep(1.2)

    # ── Agregar un teléfono ──

    def agregar(self, modo="usb"):
        app = self.app
        if not app.adb.disponible:
            app.aviso("Primero instala ADB (Ajustes › Herramientas).", "aviso", "Ir", lambda: app.ir(
                "ajustes", apartado="herramientas"))
            return
        conocidos = {t["id"] for t in app.db.telefonos()}
        estado = ft.Column(spacing=8, tight=True)
        ip = campo("IP del teléfono", ancho=230, pista="192.168.1.25", max_length=21)
        vinculo = campo("IP y puerto", ancho=230, pista="192.168.1.25:37105", max_length=21)
        codigo = campo("Código", ancho=110, pista="123456", max_length=6)
        abierto = {"si": True, "modo": modo}
        cuerpo = ft.Container()

        def paso(numero, titulo_, texto_):
            return ft.Row([
                ft.Container(ft.Text(str(numero), size=13, weight=ft.FontWeight.W_700, color="#FFFFFF"), width=26,
                             height=26, border_radius=13, bgcolor=Marca.boton, alignment=ft.Alignment.CENTER),
                ft.Column([ft.Text(titulo_, size=13.5, weight=ft.FontWeight.W_600), secundario(texto_, 12.5)],
                          spacing=2, expand=True)], spacing=12, vertical_alignment=ft.CrossAxisAlignment.START)

        def resultado(r):
            ok, texto_ = r
            app.aviso(texto_, "ok" if ok else "aviso", duracion=9000)
            pintar_estado()

        def conectar_ip():
            valor = (ip.value or "").strip()
            app.aviso(f"Conectando con {valor}…", "info", duracion=2500)
            app.en_segundo_plano(lambda: app.dispositivos.conectar_ip(valor), resultado)

        def vincular():
            direccion, numero = vinculo.value, codigo.value
            app.aviso("Vinculando…", "info", duracion=4000)
            app.en_segundo_plano(lambda: app.dispositivos.vincular(direccion, numero), resultado)

        def activar_wifi(serial):
            app.aviso("Activando WiFi…", "info", duracion=2500)
            app.en_segundo_plano(lambda: app.dispositivos.activar_wifi(serial), self._resultado)

        def titulo_seccion(texto_, detalle):
            return ft.Column([ft.Text(texto_, size=14, weight=ft.FontWeight.W_600), secundario(detalle, 12.5)],
                             spacing=3)

        por_cable = ft.Column([
            paso(1, "Activa las «Opciones de desarrollador»",
                 "En el teléfono: Ajustes › Acerca del teléfono › toca 7 veces «Número de compilación» (en Xiaomi: "
                 "«Versión de MIUI/HyperOS»)."),
            paso(2, "Activa la «Depuración USB»",
                 "Ajustes › Sistema › Opciones de desarrollador › Depuración USB. En Xiaomi activa también «Depuración "
                 "USB (ajustes de seguridad)»."),
            paso(3, "Conecta el cable y toca «Permitir»",
                 "Usa un cable de datos (no solo de carga). Marca «Permitir siempre desde esta computadora»."),
            estilo.aviso_caja("¿Honor o Huawei? Al conectar el cable elige «Transferir archivos» y en Opciones de "
                              "desarrollador activa «Permitir depuración ADB en modo solo carga». Si la PC no lo "
                              "reconoce, agrégalo «Por WiFi»: no necesita cable ni controladores.", tam=12),
            paso(4, "Opcional: úsalo sin cable",
                 "Con el teléfono y la PC en la misma red WiFi, pulsa «Activar WiFi». Después ya puedes desconectar "
                 "el cable."),
        ], spacing=14, tight=True)

        por_wifi = ft.Column([
            titulo_seccion("¿Ya lo usabas por WiFi?",
                           "El programa anterior lo dejaba listo en el puerto 5555 hasta que el teléfono se reinicia. "
                           "Escribe su IP (en el teléfono: Ajustes › WiFi › tu red)."),
            ft.Row([ip, boton("Conectar", ft.Icons.LINK, accion(conectar_ip), "primario")], spacing=8),
            ft.Row([ft.Icon(ft.Icons.HISTORY, size=16, color=ft.Colors.PRIMARY),
                    ft.TextButton("Traer los teléfonos y sus IP del programa anterior",
                                  on_click=tarea(app.importar_anterior))], spacing=0),
            estilo.separador(),
            titulo_seccion("Sin cable: «Depuración inalámbrica» (Android 11 o más)",
                           "Ideal si la PC no reconoce el teléfono por cable (por ejemplo, algunos Honor)."),
            paso(1, "Actívala", "Opciones de desarrollador › «Depuración inalámbrica». El teléfono y la PC deben "
                                "estar en la misma red WiFi."),
            paso(2, "Pide el código", "Entra a «Depuración inalámbrica» y toca «Vincular dispositivo con código "
                                      "de vinculación»."),
            paso(3, "Escribe lo que muestra", "La IP y puerto y el código de 6 números de esa ventana."),
            ft.Row([vinculo, codigo, boton("Vincular", ft.Icons.PHONELINK_SETUP, accion(vincular), "primario")],
                   spacing=8),
        ], spacing=12, tight=True)

        def mostrar_modo(nuevo):
            abierto["modo"] = nuevo
            cuerpo.content = por_cable if nuevo == "usb" else por_wifi
            pintar_estado()
            actualizar(cuerpo)

        def pintar_estado():
            filas = []
            for serial in app.dispositivos.sin_autorizar():
                filas.append(ft.Row([estilo.girando(16, estilo.AMBAR),
                                     ft.Text(f"Detectado ({serial}). Toca «Permitir» en el teléfono.", size=13,
                                             expand=True)], spacing=10))
            for e in app.dispositivos.estados():
                if e.listo and (e.telefono["id"] not in conocidos or e.via == "USB"):
                    nuevo = e.telefono["id"] not in conocidos
                    filas.append(ft.Row([
                        ft.Icon(ft.Icons.CHECK_CIRCLE, color=estilo.VERDE, size=18),
                        ft.Text(f"{e.telefono['nombre']} {'agregado' if nuevo else 'conectado'} por {e.via}", size=13,
                                weight=ft.FontWeight.W_600, expand=True),
                        boton("Activar WiFi", ft.Icons.WIFI, accion(activar_wifi, e.serial), "tonal", alto=32)
                        if e.via == "USB" else ft.Container()], spacing=10))
            if not filas:
                espera = ("Esperando un teléfono por cable USB…" if abierto["modo"] == "usb" else
                          "Escribe la IP o vincúlalo con el código: aquí verás cuando se conecte.")
                filas.append(ft.Row([estilo.girando(16), secundario(espera, 13, expand=True)], spacing=10))
            estado.controls = filas
            actualizar(estado)

        def cerrar():
            abierto["si"] = False
            app.cerrar_dialogo()
            self._pintar()
        cuerpo.content = por_cable if modo == "usb" else por_wifi
        dialogo = app.dialogo("Agregar un teléfono", ft.Column([
            estilo.segmentos([("usb", "Por cable USB"), ("wifi", "Por WiFi, sin cable")], modo,
                             lambda e: mostrar_modo(e.control.selected[0]),
                             iconos={"usb": ft.Icons.USB, "wifi": ft.Icons.WIFI}),
            cuerpo,
            tarjeta(estado, padding=14, bgcolor=ft.Colors.SURFACE_CONTAINER_LOW),
        ], spacing=16, tight=True, horizontal_alignment=ft.CrossAxisAlignment.STRETCH),
            [boton("Listo", on_click=accion(cerrar), tipo="primario")], ancho=600, icono=ft.Icons.ADD_TO_HOME_SCREEN)
        pintar_estado()

        async def vigilar():
            while abierto["si"] and dialogo.open:
                await asyncio.to_thread(app.dispositivos.refrescar, True,
                                        lambda texto_: app.despachar(app.aviso, texto_, "ok"))
                if not abierto["si"] or not dialogo.open:
                    break
                pintar_estado()
                await asyncio.sleep(2)
            abierto["si"] = False
            if app.seccion_viva("telefonos") is self:
                self._pintar()
        app.page.run_task(vigilar)
