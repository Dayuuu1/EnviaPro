"""Inicio: el día de un vistazo (enviados, cuentas, lo que aún se puede enviar hoy, respuestas), la actividad de 14
días, el envío en curso o la última campaña, y lo que necesita atención."""

from datetime import timedelta

import flet as ft

from nucleo import config, proteccion
from nucleo.utils import DIAS_CORTOS, ahora, fecha_larga, fh_relativa, plural, saludo

from . import estilo
from .componentes import COLOR_TELEFONO, COLOR_TIPO, ICONO_TIPO, barra_conteo, insignia_campana, leyenda_conteo
from .estilo import Marca, accion, actualizar, boton, secundario, tarjeta

DIAS_GRAFICO = 14


class Inicio:
    def __init__(self, app):
        self.app = app
        self.db = app.db
        self.saludo = estilo.titulo("")
        self.fecha = secundario("", 13)
        self.kpis = {
            "hoy": estilo.kpi("Enviados hoy", "—", ft.Icons.SEND_OUTLINED, Marca.primario),
            "telefonos": estilo.kpi("Cuentas conectadas", "—", ft.Icons.DEVICES_OUTLINED, estilo.AZUL),
            "capacidad": estilo.kpi("Aún puedes enviar hoy", "—", ft.Icons.SHIELD_OUTLINED, estilo.VERDE),
            "respuestas": estilo.kpi("Respuestas hoy", "—", ft.Icons.REPLY_ALL, estilo.CIAN),
            "exito": estilo.kpi("Éxito (7 días)", "—", ft.Icons.TASK_ALT, estilo.VIOLETA),
        }
        self.grafico = ft.Container(height=200, alignment=ft.Alignment.CENTER, content=estilo.girando(22))
        self.campana = ft.Column(spacing=10)
        self.lista_telefonos = ft.Column(spacing=0)
        self.alertas = ft.Column(spacing=8)
        self.zonas = {}

        def z(clave, control):
            return estilo.zona(self.zonas, clave, control)
        filas = [
            estilo.encabezado("", ft.Column([self.saludo, self.fecha], spacing=2), [
                boton("Cuentas", ft.Icons.DEVICES_OUTLINED, accion(app.ir, "telefonos")),
                boton("Nueva campaña", ft.Icons.ADD_COMMENT_OUTLINED, accion(app.nueva_campana), "primario")]),
            z("kpis", ft.Row(list(self.kpis.values()), spacing=14)),
            ft.Row([
                z("grafico", tarjeta(ft.Column([
                    ft.Row([ft.Text(f"Actividad de los últimos {DIAS_GRAFICO} días", size=15,
                                    weight=ft.FontWeight.W_700), ft.Container(expand=True),
                            estilo.punto(Marca.primario), secundario("Enviados", 12),
                            estilo.punto(estilo.ROJO), secundario("No enviados", 12)], spacing=6),
                    self.grafico], spacing=12), expand=True)),
                tarjeta(self.campana, width=360),
            ], spacing=14, vertical_alignment=ft.CrossAxisAlignment.START),
            ft.Row([
                z("telefonos", tarjeta(ft.Column([
                    ft.Row([ft.Text("Tus cuentas", size=15, weight=ft.FontWeight.W_700), ft.Container(expand=True),
                            boton("Administrar", on_click=accion(app.ir, "telefonos"), tipo="fantasma", alto=30)]),
                    self.lista_telefonos], spacing=8), expand=True)),
                z("alertas", tarjeta(ft.Column([ft.Text("Requiere atención", size=15, weight=ft.FontWeight.W_700),
                                                self.alertas], spacing=12), width=430)),
            ], spacing=14, vertical_alignment=ft.CrossAxisAlignment.START),
        ]
        self.control = ft.Container(ft.Column(filas, spacing=18, scroll=ft.ScrollMode.AUTO, expand=True),
                                    padding=ft.Padding.symmetric(horizontal=28, vertical=24), expand=True)
        app.escuchar_motor(self._evento)

    def al_mostrar(self, **_):
        momento = ahora()
        self.saludo.value = saludo(momento)
        self.fecha.value = fecha_larga(momento.date()).capitalize() + " · " + config.APP_DESCRIPCION
        actualizar(self.saludo, self.fecha)
        self.refrescar()

    def telefonos_cambiaron(self, _estados=None):
        self._pintar_telefonos()
        self._pintar_alertas()

    def _evento(self, tipo, _datos):
        if self.app.seccion_viva("inicio") is self and tipo in ("progreso", "fin", "estado", "restringido"):
            self.refrescar()

    def refrescar(self):
        self._pintar_kpis_y_telefonos()
        self._pintar_campana()
        self._pintar_alertas()
        self.app.en_segundo_plano(self._datos_grafico, self._pintar_grafico)

    # ── KPIs y teléfonos ──

    def _pintar_kpis_y_telefonos(self):
        self._pintar_telefonos()
        db = self.db
        dias = db.enviados_por_dia(DIAS_GRAFICO)
        hoy_ok, hoy_mal = dias.get(str(ahora().date()), (0, 0))
        estilo.fijar_kpi(self.kpis["hoy"], hoy_ok, f"{hoy_mal} no se pudieron enviar" if hoy_mal else
                         "Ninguno falló hoy")
        semana = [dias.get(str(ahora().date() - timedelta(days=i)), (0, 0)) for i in range(7)]
        ok, mal = sum(d[0] for d in semana), sum(d[1] for d in semana)
        estilo.fijar_kpi(self.kpis["exito"], f"{100 * ok / (ok + mal):.0f} %" if ok + mal else "—",
                         f"{ok} de {ok + mal} mensajes" if ok + mal else "Aún sin envíos esta semana")
        desde = ahora().replace(hour=0, minute=0, second=0, microsecond=0)
        respuestas, bajas = db.respuestas_desde(desde), db.respuestas_desde(desde, solo_bajas=True)
        estilo.fijar_kpi(self.kpis["respuestas"], respuestas,
                         f"{plural(bajas, 'pidió', 'pidieron')} la baja" if bajas else
                         "Nadie pidió la baja" if respuestas else "Aún sin respuestas hoy")
        actualizar(*self.kpis.values())

    def _pintar_telefonos(self):
        app = self.app
        estados = app.dispositivos.estados()
        listos = [e for e in estados if e.listo]
        reglas = proteccion.Reglas.desde(app.ajustes)
        hoy = self.db.enviados_hoy_por_telefono()
        capacidad = sum(max(0, proteccion.limite_del_telefono(reglas, e.telefono) - hoy.get(e.telefono["id"], 0))
                        for e in listos if not proteccion.restringido(e.telefono))
        estilo.fijar_kpi(self.kpis["telefonos"], f"{len(listos)} de {len(estados)}" if estados else "0",
                         "Listas para enviar" if listos else "Agrega o conecta una para empezar")
        nivel = proteccion.nivel_actual(app.ajustes)
        nombre = config.NIVELES[nivel]["nombre"] if nivel in config.NIVELES else "personalizada"
        estilo.fijar_kpi(self.kpis["capacidad"], plural(capacidad, "mensaje"),
                         f"Protección «{nombre}»")
        filas = []
        for e in estados:
            t = e.telefono
            limite = proteccion.limite_del_telefono(reglas, t)
            enviados = hoy.get(t["id"], 0)
            restringido = proteccion.restringido(t)
            color = (estilo.ROJO if restringido else COLOR_TIPO.get(e.tipo, estilo.VERDE) if e.listo else
                     COLOR_TELEFONO[e.clave])
            plataforma = config.CANALES[config.canal_de(e.tipo)]["nombre"]
            detalle = (f"Restringida por {plataforma} hasta el {proteccion.fin_restriccion(t):%d/%m %H:%M}"
                       if restringido else e.texto)
            calentando = proteccion.dia_calentamiento(t)
            if calentando and not restringido:
                detalle += f" · calentamiento día {calentando[0]} de {calentando[1]}"
            filas.append(ft.Container(ft.Row([
                estilo.icono_caja(ICONO_TIPO.get(e.tipo, ft.Icons.PHONE_ANDROID), color, 34),
                ft.Column([ft.Text(t["nombre"], size=13.5, weight=ft.FontWeight.W_600, max_lines=1,
                                   overflow=ft.TextOverflow.ELLIPSIS),
                           secundario(detalle, 11.5, max_lines=1)], spacing=0, expand=True),
                ft.Column([ft.Text(f"{enviados} / {limite}", size=12.5, weight=ft.FontWeight.W_600),
                           ft.ProgressBar(value=min(1, enviados / max(1, limite)), width=110, bar_height=5,
                                          border_radius=3, color=estilo.AMBAR if enviados >= limite else
                                          Marca.primario, bgcolor=ft.Colors.SURFACE_CONTAINER)],
                          spacing=4, horizontal_alignment=ft.CrossAxisAlignment.END, tooltip="Enviados hoy / límite")],
                spacing=12), padding=ft.Padding.symmetric(vertical=8),
                border=ft.Border(bottom=ft.BorderSide(1, ft.Colors.OUTLINE_VARIANT))))
        if not filas:
            filas = [estilo.estado_vacio(ft.Icons.DEVICES_OUTLINED, "Aún no hay cuentas",
                                         "Conecta un teléfono Android por cable, o vincula tu WhatsApp o tu Telegram "
                                         "con un código QR.",
                                         [boton("Agregar cuenta", ft.Icons.ADD, accion(self._agregar), "primario")],
                                         alto=220)]
        self.lista_telefonos.controls = filas
        actualizar(self.lista_telefonos, *self.kpis.values())

    def _agregar(self):
        self.app.ir("telefonos")
        vista = self.app.secciones.get("telefonos")
        if vista:
            vista.elegir_tipo()

    # ── Campaña ──

    def _pintar_campana(self):
        app = self.app
        motor = app.motor
        campana = app.db.campana(motor.campana_id) if motor.activo else None
        titulo_ = "Envío en curso"
        if not campana:
            recientes = app.db.campanas(limite=1)
            campana = recientes[0] if recientes else None
            titulo_ = "Última campaña"
        if not campana:
            self.campana.controls = [
                ft.Text("Tu primera campaña", size=15, weight=ft.FontWeight.W_700),
                secundario("Carga tu lista de números (Excel, CSV o pegada), escribe el mensaje y elige las "
                           "cuentas. EnvíaPro se encarga del ritmo para cuidar tus números.", 12.5),
                boton("Nueva campaña", ft.Icons.ADD_COMMENT_OUTLINED, accion(app.nueva_campana), "primario")]
            actualizar(self.campana)
            return
        conteo = app.db.conteo(campana["id"])
        total = conteo["total"] or 1
        self.campana.controls = [
            ft.Row([ft.Text(titulo_, size=15, weight=ft.FontWeight.W_700), ft.Container(expand=True),
                    insignia_campana(campana["estado"], motor.estado if motor.activo else None)]),
            ft.Text(campana["nombre"], size=14, weight=ft.FontWeight.W_600, max_lines=2),
            secundario(f"Creada {fh_relativa(campana['creada'])} · {plural(conteo['total'], 'número')}", 12),
            ft.Row([ft.Text(f"{100 * conteo['procesados'] / total:.0f} %", size=28, weight=ft.FontWeight.W_700),
                    secundario("procesado", 12)], spacing=6, vertical_alignment=ft.CrossAxisAlignment.END),
            barra_conteo(conteo), leyenda_conteo(conteo, 11.5, campana.get("canal") or "whatsapp"),
            *([secundario(f"{plural(conteo['respuestas'], 'persona respondió', 'personas respondieron')}", 12)]
              if conteo["respuestas"] else []),
            boton("Ver detalle", ft.Icons.ARROW_FORWARD, accion(app.ver_campana, campana["id"]), "tonal"),
        ]
        actualizar(self.campana)

    # ── Alertas ──

    def _pintar_alertas(self):
        app, db = self.app, self.db
        alertas = []
        estados = app.dispositivos.estados()
        android = [e for e in estados if e.tipo == "android"]
        if not app.adb.ruta and android:
            alertas.append((estilo.ROJO, ft.Icons.BUILD_CIRCLE_OUTLINED, "Falta instalar ADB",
                            "Sin ADB no se puede hablar con los teléfonos. Se instala con un clic.", "ajustes"))
        if not estados:
            alertas.append((estilo.AZUL, ft.Icons.ADD_TO_HOME_SCREEN, "Agrega tu primera cuenta",
                            "Un teléfono Android por cable, o tu WhatsApp o Telegram con un código QR.",
                            "telefonos"))
        sin_permiso = [e for e in android if e.clave == "sin_autorizar"] or \
            (app.adb.ruta and app.dispositivos.sin_autorizar())
        if sin_permiso:
            alertas.append((estilo.AMBAR, ft.Icons.PHONELINK_LOCK, "Un teléfono espera tu permiso",
                            "En la pantalla del teléfono toca «Permitir» (marca «Permitir siempre»).", "telefonos"))
        desconectados = [e.telefono["nombre"] for e in android if e.clave in ("sin_conexion", "offline")
                         and e.telefono.get("activo", 1)]
        if desconectados:
            alertas.append((estilo.GRIS, ft.Icons.LINK_OFF,
                            f"{plural(len(desconectados), 'teléfono desconectado', 'teléfonos desconectados')}",
                            ", ".join(desconectados[:3]) + " · toca para conectar por WiFi", "telefonos"))
        for e in estados:
            if e.tipo == "android" or not e.telefono.get("activo", 1):
                continue
            nombre = e.telefono["nombre"]
            plataforma = config.CANALES[config.canal_de(e.tipo)]["nombre"]
            if e.clave == "suspendida":
                alertas.append((estilo.ROJO, ft.Icons.BLOCK, f"{plataforma} suspendió «{nombre}»",
                                "La cuenta fue bloqueada. Revísala en el teléfono; si la recuperas, vuelve a "
                                "vincularla.", "telefonos"))
            elif e.clave in ("sesion_cerrada", "sin_vincular") and e.telefono.get("cuenta"):
                alertas.append((estilo.AMBAR, ft.Icons.QR_CODE_2, f"«{nombre}» se desvinculó",
                                "La sesión se cerró desde el teléfono o caducó. Vuelve a escanear el QR en Cuentas.",
                                "telefonos"))
            elif e.clave == "necesita_clave":
                alertas.append((estilo.AMBAR, ft.Icons.PASSWORD, f"«{nombre}» pide su contraseña",
                                "Telegram pide la verificación en dos pasos para terminar de vincular.", "telefonos"))
            elif e.clave == "falla":
                sesion = app.sesiones.sesion(e.telefono["id"])
                alertas.append((estilo.ROJO, ft.Icons.ERROR_OUTLINE, f"«{nombre}» no pudo conectarse",
                                ((sesion.detalle if sesion else "") or "Revísala en Cuentas.")[:120], "telefonos"))
        for e in estados:
            if proteccion.restringido(e.telefono):
                plataforma = config.CANALES[config.canal_de(e.tipo)]["nombre"]
                fin = proteccion.fin_restriccion(e.telefono)
                alertas.append((estilo.ROJO, ft.Icons.GPP_BAD_OUTLINED,
                                f"{plataforma} restringió «{e.telefono['nombre']}»",
                                f"Descansa hasta el {fin:%d/%m a las %H:%M}; después vuelve a calentar.",
                                "telefonos"))
        desde = ahora().replace(hour=0, minute=0, second=0, microsecond=0)
        respuestas = db.respuestas_desde(desde)
        if respuestas:
            alertas.append((estilo.CIAN, ft.Icons.REPLY_ALL,
                            f"{plural(respuestas, 'respuesta', 'respuestas')} hoy",
                            "Contesta a quien preguntó algo: una cuenta que conversa es una cuenta sana.",
                            "respuestas"))
        if not app.ajustes.get("baja_activa"):
            alertas.append((estilo.AMBAR, ft.Icons.EXIT_TO_APP, "Los mensajes no dicen cómo darse de baja",
                            "Quien no puede salir de la lista, reporta el número. Actívalo en Ajustes.",
                            "ajustes_bajas"))
        if not app.motor.activo:
            pendientes = [c for c in db.campanas(limite=20) if c["estado"] in ("pausada", "detenida", "lista")
                          and c["conteo"]["pendiente"]]
            if pendientes:
                c = pendientes[0]
                alertas.append((estilo.AMBAR, ft.Icons.PENDING_ACTIONS,
                                f"«{c['nombre']}» tiene {c['conteo']['pendiente']} pendientes",
                                "Ábrela y pulsa «Continuar envío».", ("campana", c["id"])))
        riesgo_, motivos = proteccion.riesgo(app.ajustes)
        if riesgo_ == "alto":
            alertas.append((estilo.ROJO, ft.Icons.SHIELD_OUTLINED, "La protección tiene riesgo alto",
                            motivos[0] if motivos else "Revisa los ajustes de protección.", "ajustes"))
        filas = []
        for color, icono, titulo_, detalle, destino in alertas:
            filas.append(ft.Container(ft.Row([
                estilo.icono_caja(icono, color, 34),
                ft.Column([ft.Text(titulo_, size=13, weight=ft.FontWeight.W_600), secundario(detalle, 12, max_lines=2)],
                          spacing=1, expand=True),
                ft.Icon(ft.Icons.CHEVRON_RIGHT, color=ft.Colors.ON_SURFACE_VARIANT, size=18)], spacing=12),
                padding=10, border_radius=10, bgcolor=ft.Colors.SURFACE_CONTAINER_LOW,
                on_click=accion(self._ir, destino), ink=True))
        if not filas:
            filas = [ft.Container(ft.Row([estilo.icono_caja(ft.Icons.VERIFIED_OUTLINED, estilo.VERDE, 34),
                                          ft.Column([ft.Text("Todo en orden", size=13.5, weight=ft.FontWeight.W_600),
                                                     secundario("Tus cuentas y la protección están listas.", 12)],
                                                    spacing=1, expand=True)], spacing=12), padding=10)]
        self.alertas.controls = filas
        actualizar(self.alertas)

    def _ir(self, destino):
        if isinstance(destino, tuple):
            self.app.ver_campana(destino[1])
        elif destino == "ajustes":
            self.app.ir("ajustes", apartado="herramientas" if not self.app.adb.ruta else "proteccion")
        elif destino == "ajustes_bajas":
            self.app.ir("ajustes", apartado="respuestas")
        elif destino == "respuestas":
            self.app.ir("contactos", pestana="respuestas")
        else:
            self.app.ir(destino)

    # ── Gráfico ──

    def _datos_grafico(self):
        hoy_ = ahora().date()
        desde = hoy_ - timedelta(days=DIAS_GRAFICO - 1)
        datos = self.db.enviados_por_dia(DIAS_GRAFICO)
        return [(desde + timedelta(days=i), *datos.get(str(desde + timedelta(days=i)), (0, 0)))
                for i in range(DIAS_GRAFICO)]

    def _pintar_grafico(self, dias):
        maximo = max([d[1] + d[2] for d in dias] + [1])
        alto = 140
        hoy_ = ahora().date()
        columnas = []
        for dia, ok, mal in dias:
            def barra(valor, color):
                return ft.Container(width=14, height=max(3, alto * valor / maximo) if valor > 0 else 3,
                                    bgcolor=color if valor > 0 else ft.Colors.SURFACE_CONTAINER, border_radius=4)
            columnas.append(ft.Column([
                secundario(str(ok) if ok else "", 10),
                ft.Row([barra(ok, Marca.primario), barra(mal, estilo.suave(estilo.ROJO, 0.7))], spacing=3,
                       vertical_alignment=ft.CrossAxisAlignment.END, height=alto,
                       alignment=ft.MainAxisAlignment.CENTER),
                ft.Text(DIAS_CORTOS[dia.weekday()], size=11.5, weight=ft.FontWeight.W_700 if dia == hoy_ else None),
                secundario(dia.strftime("%d/%m"), 10),
            ], horizontal_alignment=ft.CrossAxisAlignment.CENTER, spacing=3, expand=True,
                tooltip=f"{dia:%d/%m}: {ok} enviados, {mal} no enviados"))
        self.grafico.content = ft.Row(columnas, spacing=2, vertical_alignment=ft.CrossAxisAlignment.END)
        actualizar(self.grafico)
