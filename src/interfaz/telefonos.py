"""Teléfonos: los equipos Android que envían. Agregar uno nuevo paso a paso, conectarlo por WiFi, ver y tocar su
pantalla desde la PC, prepararlo (teclado ADB, pantalla encendida) y cuidar cada cuenta (número nuevo en
calentamiento, restricciones de WhatsApp)."""

import asyncio
import time

import flet as ft

from nucleo import config, herramientas, proteccion
from nucleo.adb import ATRAS, INICIO, RECIENTES
from datetime import timedelta

from nucleo.utils import ahora, fh_desde, fh_relativa, fh_texto, plural

from . import estilo
from .componentes import COLOR_TELEFONO
from .estilo import Marca, accion, actualizar, boton, campo, con_evento, secundario, tarea, tarjeta

ANCHO_TARJETA = 360
VIGENCIA_BATERIA = 90          # segundos


class Telefonos:
    def __init__(self, app):
        self.app = app
        self.zonas = {}
        self.baterias = {}         # telefono_id -> (porcentaje, momento)
        self._leyendo = set()
        self._vivos = {}           # telefono_id -> texto de lo que hace mientras envía
        self.resumen = ft.Row(spacing=12)
        self.subtitulo = secundario("", 13)
        self.avisos = ft.Column(spacing=8)
        self.lista = ft.Row(spacing=14, run_spacing=14, wrap=True, vertical_alignment=ft.CrossAxisAlignment.START)
        self.cuerpo = ft.Container(self.lista)
        self.boton_wifi = boton("Conectar todos por WiFi", ft.Icons.WIFI, accion(self._conectar_todos))
        app.animar("telefonos", self._animar)
        self.control = ft.Container(ft.Column([
            estilo.encabezado("Teléfonos", self.subtitulo, [estilo.zona(self.zonas, "acciones", ft.Row([
                boton("Actualizar", ft.Icons.REFRESH, accion(self._actualizar), "fantasma"),
                self.boton_wifi,
                boton("Agregar teléfono", ft.Icons.ADD, accion(self.agregar), "primario"),
            ], spacing=8))]),
            self.avisos,
            self.resumen,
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
        estados = app.dispositivos.estados()
        conectados = [e for e in estados if e.listo]
        self.subtitulo.value = (f"{plural(len(estados), 'teléfono registrado', 'teléfonos registrados')} · "
                                f"{len(conectados)} conectado{'s' if len(conectados) != 1 else ''}"
                                if estados else "Conecta tus teléfonos Android para enviar desde ellos")
        self.boton_wifi.disabled = not any(not e.listo and e.telefono.get("ip") for e in estados)
        avisos = []
        if not app.adb.disponible:
            avisos.append(tarjeta(ft.Row([
                estilo.icono_caja(ft.Icons.BUILD_CIRCLE_OUTLINED, estilo.AMBAR, 40),
                ft.Column([ft.Text("Falta ADB, la herramienta que conecta la PC con los teléfonos", size=14,
                                   weight=ft.FontWeight.W_600),
                           secundario("Se descarga gratis del sitio oficial de Android en menos de un minuto.", 12.5)],
                          spacing=2, expand=True),
                boton("Instalar ADB", ft.Icons.DOWNLOAD, accion(app.ir, "ajustes", apartado="herramientas"),
                      "primario")], spacing=14), padding=16))
        for serial in app.dispositivos.sin_autorizar():
            avisos.append(estilo.aviso_caja(f"Hay un teléfono conectado ({serial}) esperando permiso. Desbloquéalo y "
                                            "toca «Permitir» (marca «Permitir siempre desde esta computadora»).",
                                            estilo.AMBAR, ft.Icons.TOUCH_APP_OUTLINED))
        self.avisos.controls = avisos
        self._vivos = {}
        self._pintar_resumen(estados)
        if estados:
            self.lista.controls = [self._tarjeta(e) for e in estados]
            self.cuerpo.content = self.lista
            self._leer_baterias(conectados)
        else:
            self.cuerpo.content = estilo.estado_vacio(
                ft.Icons.PHONE_ANDROID_OUTLINED, "Todavía no hay teléfonos",
                "Conecta un teléfono Android por cable USB o por WiFi. Te guiamos paso a paso. Si usabas el programa "
                "anterior, trae sus teléfonos: se conectan solos por WiFi.",
                [boton("Agregar teléfono", ft.Icons.ADD, accion(self.agregar), "primario"),
                 boton("Traer del programa anterior", ft.Icons.HISTORY, tarea(app.importar_anterior))], alto=380)
        actualizar(self.control)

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
        self.resumen.controls = [
            estilo.kpi("Conectados", f"{len(conectados)} de {len(estados)}", ft.Icons.PHONELINK_RING_OUTLINED,
                       estilo.VERDE if conectados else estilo.GRIS, "Listos por cable o WiFi"),
            estilo.kpi("Enviando ahora", enviando, ft.Icons.SEND, Marca.primario,
                       "En una campaña" if enviando else "Ninguna campaña en curso"),
            estilo.kpi("Aún pueden enviar hoy", f"{capacidad:,}", ft.Icons.SHIELD_OUTLINED, estilo.CIAN,
                       "Según tu nivel de protección"),
            estilo.kpi("Enviados hoy", f"{sum(hoy.values()):,}", ft.Icons.DONE_ALL, estilo.VIOLETA,
                       "Entre todos los teléfonos"),
        ]

    def _tarjeta(self, e):
        app, t = self.app, e.telefono
        reglas = proteccion.Reglas.desde(app.ajustes)
        hoy = app.db.enviados_hoy(t["id"])
        limite = proteccion.limite_del_telefono(reglas, t)
        restringido = proteccion.restringido(t)
        calentando = proteccion.dia_calentamiento(t)
        inactivo = not t.get("activo", 1)
        enviando = app.motor.activo and t["id"] in app.motor.telefonos
        color = (estilo.ROJO if restringido else Marca.primario if enviando else
                 COLOR_TELEFONO.get(e.clave, estilo.GRIS))

        # Cabecera: el equipo con su punto de estado, nombre, modelo y conexión.
        punto_ = ft.Container(width=14, height=14, border_radius=7, bgcolor=color, right=0, bottom=0,
                              border=ft.Border.all(2.5, ft.Colors.SURFACE))
        equipo = ft.Stack([
            ft.Container(ft.Icon(ft.Icons.SMARTPHONE, size=26, color=color), width=50, height=50, border_radius=14,
                         bgcolor=estilo.suave(color, 0.12), alignment=ft.Alignment.CENTER),
            punto_], width=52, height=52)
        if e.listo:
            conexion = (ft.Icons.WIFI if e.via == "WiFi" else ft.Icons.USB,
                        f"{e.via} · {t['ip']}" if e.via == "WiFi" and t.get("ip") else e.via)
        else:
            conexion = (ft.Icons.LINK_OFF, e.texto)
        cabecera = ft.Row([
            equipo,
            ft.Column([
                ft.Text(t["nombre"], size=15.5, weight=ft.FontWeight.W_700, max_lines=1,
                        overflow=ft.TextOverflow.ELLIPSIS),
                secundario(t["modelo"] or "Android", 12, max_lines=1),
                ft.Row([ft.Icon(conexion[0], size=13, color=ft.Colors.ON_SURFACE_VARIANT),
                        secundario(conexion[1], 11.5, max_lines=1, overflow=ft.TextOverflow.ELLIPSIS, expand=True)],
                       spacing=4),
            ], spacing=0, expand=True),
            self._menu(e),
        ], spacing=12, vertical_alignment=ft.CrossAxisAlignment.START)

        # Estado principal y marcas.
        if restringido:
            estado = estilo.insignia("Restringido por WhatsApp", estilo.ROJO, ft.Icons.GPP_BAD_OUTLINED)
        elif enviando:
            estado = estilo.insignia("Enviando ahora", Marca.primario, ft.Icons.SEND)
        elif inactivo:
            estado = estilo.insignia("No se usa para enviar", estilo.GRIS, ft.Icons.DO_NOT_DISTURB_ON_OUTLINED)
        elif e.listo:
            estado = estilo.insignia("Listo para enviar", estilo.VERDE, ft.Icons.CHECK_CIRCLE_OUTLINE)
        else:
            estado = estilo.insignia(e.texto, COLOR_TELEFONO.get(e.clave, estilo.GRIS))
        marcas = [estado]
        if calentando and not restringido:
            marcas.append(ft.Container(
                estilo.insignia(f"Calentamiento · día {calentando[0]} de {calentando[1]}", estilo.CIAN,
                                ft.Icons.LOCAL_FIRE_DEPARTMENT_OUTLINED),
                tooltip=f"Número nuevo: hoy puede enviar hasta {limite}; el límite sube solo cada día hasta llegar "
                        f"al de tu nivel de protección."))

        # Cifras del día.
        bateria = self.baterias.get(t["id"], (None, 0))[0] if e.listo else None
        disponibles = max(0, limite - hoy)

        def cifra(titulo_, valor, icono, color_=None):
            return ft.Column([
                ft.Row([ft.Icon(icono, size=14, color=color_ or ft.Colors.ON_SURFACE_VARIANT),
                        secundario(titulo_, 11.5)], spacing=4),
                ft.Text(valor, size=16, weight=ft.FontWeight.W_700, color=color_),
            ], spacing=2, expand=True)
        cifras = ft.Container(ft.Column([
            ft.Row([
                cifra("Hoy", f"{hoy} de {limite}", ft.Icons.SEND_OUTLINED),
                cifra("Disponibles", f"{disponibles}", ft.Icons.EVENT_AVAILABLE_OUTLINED,
                      estilo.AMBAR if not disponibles else None),
                cifra("Batería", f"{bateria} %" if bateria is not None else "—", self._icono_bateria(bateria),
                      estilo.ROJO if bateria is not None and bateria < 20 else None),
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
            marca = fh_desde(t["restringido_en"])
            libre = marca + timedelta(hours=config.RESTRICCION_HORAS) if marca else None
            partes.append(estilo.aviso_caja(
                f"WhatsApp restringió esta cuenta {fh_relativa(t['restringido_en'])}. No se usará hasta "
                f"{libre:%d/%m %H:%M}." + (f" Detalle: {t['restringido_detalle']}" if t["restringido_detalle"] else ""),
                estilo.ROJO, ft.Icons.GPP_BAD_OUTLINED, 12))
        elif e.clave == "sin_autorizar":
            partes.append(estilo.aviso_caja("Desbloquea el teléfono y toca «Permitir» (marca «Permitir siempre»).",
                                            estilo.AMBAR, ft.Icons.TOUCH_APP_OUTLINED, 12))

        acciones = []
        if e.listo:
            acciones += [boton("Ver pantalla", ft.Icons.SCREEN_SHARE_OUTLINED, tarea(self._pantalla, t["id"]),
                               "tonal", alto=34),
                         boton("Preparar", ft.Icons.BUILD_OUTLINED, accion(self._preparar, t["id"]), alto=34)]
        elif t.get("ip") and app.adb.disponible:
            acciones.append(boton("Conectar por WiFi", ft.Icons.WIFI, accion(self._conectar, t["id"]), "tonal",
                                  alto=34))
        else:
            acciones.append(secundario("Conéctalo por cable o agrégalo por WiFi.", 12))
        partes += [estilo.separador(), ft.Row(acciones, spacing=8)]
        return tarjeta(ft.Column(partes, spacing=12), padding=16, width=ANCHO_TARJETA)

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
        t = e.telefono
        restringido = proteccion.restringido(t)
        items = [
            ft.PopupMenuItem(content="Cambiar nombre", icon=ft.Icons.EDIT_OUTLINED,
                             on_click=accion(self._renombrar, t["id"])),
            ft.PopupMenuItem(content="Quitar calentamiento" if t.get("calentamiento_desde") else
                             "Es un número nuevo (calentar)", icon=ft.Icons.LOCAL_FIRE_DEPARTMENT_OUTLINED,
                             on_click=accion(self._calentamiento, t["id"])),
        ]
        if restringido:
            items.append(ft.PopupMenuItem(content="Ya no está restringido", icon=ft.Icons.VERIFIED_USER_OUTLINED,
                                          on_click=accion(self._quitar_restriccion, t["id"])))
        items.append(ft.PopupMenuItem(content="Volver a usar para enviar" if not t.get("activo", 1) else
                                      "No usar para enviar", icon=ft.Icons.DO_NOT_DISTURB_ON_OUTLINED,
                                      on_click=accion(self._alternar_activo, t["id"])))
        if e.listo and e.via == "USB":
            items.append(ft.PopupMenuItem(content="Activar WiFi (usar sin cable)", icon=ft.Icons.WIFI,
                                          on_click=accion(self._activar_wifi, e.serial)))
        if e.listo and e.via == "WiFi":
            items.append(ft.PopupMenuItem(content="Desconectar WiFi", icon=ft.Icons.WIFI_OFF,
                                          on_click=accion(self._desconectar, t["id"])))
        if e.listo:
            items.append(ft.PopupMenuItem(content="Controlar con scrcpy" if self.app.scrcpy else
                                          "Controlar con scrcpy (instálalo en Ajustes)",
                                          icon=ft.Icons.OPEN_IN_NEW, disabled=not self.app.scrcpy,
                                          on_click=accion(self._scrcpy, e.serial, t["nombre"])))
        items += [ft.PopupMenuItem(),
                  ft.PopupMenuItem(content="Quitar de la lista", icon=ft.Icons.DELETE_OUTLINE,
                                   on_click=accion(self._quitar, t["id"]))]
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
        app.confirmar("¿Es un número nuevo?",
                      "WhatsApp vigila más a las cuentas recién creadas. Durante "
                      f"{config.CALENTAMIENTO_DIAS} días este teléfono empezará con {config.CALENTAMIENTO_BASE} "
                      f"mensajes al día y sumará {config.CALENTAMIENTO_PASO} cada día. Consejo: esos días úsalo "
                      "también para conversar normalmente (recibir y responder mensajes).",
                      "Activar calentamiento", si, peligro=False, icono=ft.Icons.LOCAL_FIRE_DEPARTMENT_OUTLINED)

    def _quitar_restriccion(self, telefono_id):
        def si():
            self.app.db.guardar_telefono({"id": telefono_id, "restringido_en": None, "restringido_detalle": ""})
            self._pintar()
        self.app.confirmar("¿WhatsApp ya levantó la restricción?",
                           "Ábrelo en el teléfono y comprueba que puedes enviar un mensaje a mano. Al volver, usa el "
                           "nivel «Muy seguro» unos días.", "Sí, ya puede enviar", si, peligro=False,
                           icono=ft.Icons.VERIFIED_USER_OUTLINED)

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
            self.app.aviso("Ese teléfono está enviando. Detén el envío primero.", "aviso")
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
                estados = await asyncio.to_thread(app.dispositivos.refrescar, True,
                                                  lambda texto_: app.despachar(app.aviso, texto_, "ok"))
                if not abierto["si"] or not dialogo.open:
                    break
                pintar_estado()
                del estados
                await asyncio.sleep(2)
            abierto["si"] = False
            if app.seccion_viva("telefonos") is self:
                self._pintar()
        app.page.run_task(vigilar)
