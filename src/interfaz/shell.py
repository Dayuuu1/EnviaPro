"""Marco del programa: barra lateral (marca, secciones, «Nueva campaña», envío en curso y nivel de protección)
y barra de estado (ayuda, ADB, cuentas conectadas y versión)."""

import flet as ft

from nucleo import config, proteccion

from . import estilo
from .app import ANCHO_LATERAL, SECCIONES
from .estilo import Marca, accion, actualizar


class Shell:
    def __init__(self, app):
        self.app = app
        self.items = {}
        self.zonas = {}                 # componentes que explica el recorrido general (guia.py)
        self.y_menu = {}
        self.area = ft.Container(expand=True, bgcolor=ft.Colors.SURFACE_CONTAINER_LOW)
        self.adb_punto = estilo.punto(estilo.GRIS)
        self.adb_texto = ft.Text("", size=11.5, color=ft.Colors.ON_SURFACE_VARIANT)
        self.tel_punto = estilo.punto(estilo.GRIS)
        self.tel_texto = ft.Text("", size=11.5, color=ft.Colors.ON_SURFACE_VARIANT)
        barra_estado = ft.Container(
            height=28, bgcolor=ft.Colors.SURFACE, padding=ft.Padding.only(left=6, right=16),
            border=ft.Border(top=ft.BorderSide(1, ft.Colors.OUTLINE_VARIANT)),
            content=ft.Row([
                estilo.zona(self.zonas, "ayuda", self._menu_ayuda()),
                ft.Container(width=1, height=12, bgcolor=ft.Colors.OUTLINE_VARIANT),
                ft.Container(ft.Row([self.adb_punto, self.adb_texto], spacing=6), on_click=accion(
                    self.app.ir, "ajustes"), tooltip="Herramientas: Ajustes › Herramientas"),
                ft.Container(width=1, height=12, bgcolor=ft.Colors.OUTLINE_VARIANT),
                ft.Container(ft.Row([self.tel_punto, self.tel_texto], spacing=6),
                             on_click=accion(self.app.ir, "telefonos"), tooltip="Ver las cuentas"),
                ft.Container(expand=True),
                estilo.secundario(f"{config.APP_NOMBRE} {config.APP_VERSION}", 11.5),
            ], spacing=10, vertical_alignment=ft.CrossAxisAlignment.CENTER))
        self.zonas["estado"] = barra_estado
        self.lateral = ft.Container(width=ANCHO_LATERAL, bgcolor=Marca.lateral, content=self._lateral())
        self.control = ft.Row([
            self.lateral,
            ft.Column([self.area, barra_estado], expand=True, spacing=0),
        ], expand=True, spacing=0, vertical_alignment=ft.CrossAxisAlignment.STRETCH)
        self.actualizar_estado()
        self.actualizar_envio()
        self.app.animar("shell", self._animar_envio)

    def _lateral(self):
        claro = "#F8FAFC"
        cabecera = ft.Container(ft.Row([
            ft.Container(ft.Image(src="icon.png", width=40, height=40), width=40, height=40),
            ft.Column([
                ft.Text(config.APP_NOMBRE, size=16, weight=ft.FontWeight.W_700, color=claro),
                ft.Text("WhatsApp y Telegram", size=11.5, color=Marca.lateral_texto),
            ], spacing=1, expand=True, tight=True),
        ], spacing=12), padding=ft.Padding.only(left=18, right=12, top=20, bottom=12))

        items, grupo_actual, y = [], None, 72
        for clave, texto_, icono, icono_activo, grupo in SECCIONES:
            if grupo != grupo_actual and grupo:
                y += 30
                items.append(ft.Container(
                    ft.Text(grupo.upper(), size=10, weight=ft.FontWeight.W_600,
                            color=ft.Colors.with_opacity(0.45, "#FFFFFF"), style=ft.TextStyle(letter_spacing=1)),
                    padding=ft.Padding.only(left=22, top=12, bottom=4)))
            grupo_actual = grupo
            items.append(self._item(clave, texto_, icono, icono_activo))
            self.zonas[f"menu:{clave}"] = items[-1]
            self.y_menu[f"menu:{clave}"] = y + 20
            y += 42

        nueva = ft.Container(
            ft.Row([ft.Icon(ft.Icons.ADD_COMMENT_OUTLINED, size=19, color="#FFFFFF"),
                    ft.Text("Nueva campaña", size=13.5, weight=ft.FontWeight.W_600, color="#FFFFFF"),
                    ft.Text("Ctrl+N", size=10.5, color=ft.Colors.with_opacity(0.7, "#FFFFFF"))], spacing=10,
                   alignment=ft.MainAxisAlignment.CENTER),
            bgcolor=Marca.boton, border_radius=10, height=42, on_click=accion(self.app.nueva_campana), ink=True,
            tooltip="Preparar un envío nuevo (Ctrl+N)", margin=ft.Margin.symmetric(horizontal=14))
        self.zonas["nueva"] = nueva

        # Tarjeta del envío en curso (solo se ve mientras hay uno)
        self.envio_titulo = ft.Text("", size=12.5, weight=ft.FontWeight.W_600, color=claro, max_lines=1,
                                    overflow=ft.TextOverflow.ELLIPSIS, expand=True)
        self.envio_detalle = ft.Text("", size=11, color=Marca.lateral_texto)
        self.envio_barra = ft.ProgressBar(value=0, bar_height=5, border_radius=3, color=Marca.acento_oscuro,
                                          bgcolor=ft.Colors.with_opacity(0.12, "#FFFFFF"))
        self.envio_icono = ft.Icon(ft.Icons.SEND, size=15, color=Marca.acento_oscuro)
        self.envio_avion = ft.Container(self.envio_icono, offset=ft.Offset(0, 0),
                                        animate_offset=ft.Animation(600, ft.AnimationCurve.EASE_IN_OUT))
        self.envio_ahora = ft.Text("", size=11, color=claro, max_lines=1, overflow=ft.TextOverflow.ELLIPSIS,
                                   italic=True)
        self.envio = ft.Container(ft.Column([
            ft.Row([self.envio_avion, self.envio_titulo], spacing=8),
            self.envio_barra, self.envio_detalle, self.envio_ahora], spacing=6, tight=True),
            padding=12, border_radius=10, margin=ft.Margin.symmetric(horizontal=14), visible=False, ink=True,
            bgcolor=ft.Colors.with_opacity(0.07, "#FFFFFF"), on_click=accion(self._ver_envio),
            tooltip="Ver el envío en curso")
        self.zonas["envio"] = self.envio

        self.proteccion_texto = ft.Text("", size=12, weight=ft.FontWeight.W_600, color=claro, max_lines=1,
                                        overflow=ft.TextOverflow.ELLIPSIS)
        self.proteccion_riesgo = ft.Text("Protección", size=10.5, color=Marca.lateral_texto, max_lines=1)
        self.proteccion_icono = ft.Icon(ft.Icons.SHIELD_OUTLINED, size=18, color=estilo.VERDE)
        proteccion_ = ft.Container(ft.Row([
            self.proteccion_icono,
            ft.Column([self.proteccion_riesgo, self.proteccion_texto],
                      spacing=0, expand=True, tight=True),
            ft.Icon(ft.Icons.CHEVRON_RIGHT, size=16, color=Marca.lateral_texto)], spacing=10),
            padding=ft.Padding.only(left=18, right=12, top=10, bottom=12), ink=True,
            on_click=accion(self._ir_proteccion), tooltip="Cambiar el nivel de protección",
            border=ft.Border(top=ft.BorderSide(1, ft.Colors.with_opacity(0.08, "#FFFFFF"))))
        self.zonas["proteccion"] = proteccion_
        self._pintar_proteccion()

        return ft.Column([
            cabecera,
            ft.Column(items, spacing=2, scroll=ft.ScrollMode.AUTO, expand=True),
            self.envio,
            ft.Container(height=10),
            nueva,
            ft.Container(height=12),
            proteccion_,
        ], spacing=0, expand=True)

    def _pintar_proteccion(self):
        ajustes = self.app.ajustes
        nivel = proteccion.nivel_actual(ajustes)
        riesgo_, _ = proteccion.riesgo(ajustes)
        nombre = config.NIVELES[nivel]["nombre"] if nivel in config.NIVELES else "Personalizada"
        self.proteccion_texto.value = nombre
        self.proteccion_riesgo.value = f"Protección · riesgo {riesgo_}"
        self.proteccion_icono.color = {"bajo": estilo.VERDE, "medio": estilo.AMBAR, "alto": estilo.ROJO}[riesgo_]
        self.proteccion_icono.name = ft.Icons.VERIFIED_USER_OUTLINED if riesgo_ == "bajo" else ft.Icons.SHIELD_OUTLINED

    def _ir_proteccion(self):
        self.app.ir("ajustes", apartado="proteccion")

    def _ver_envio(self):
        if self.app.motor.campana_id:
            self.app.ver_campana(self.app.motor.campana_id)

    def _menu_ayuda(self):
        app = self.app
        self.item_automaticas = ft.PopupMenuItem(content="Mostrar la guía al entrar a cada vista por primera vez",
                                                 checked=app.guia.automaticas(),
                                                 on_click=accion(self._alternar_automaticas))
        return ft.PopupMenuButton(
            content=ft.Container(ft.Row([ft.Icon(ft.Icons.HELP_OUTLINE, size=15, color=Marca.acento_claro),
                                         ft.Text("Ayuda", size=11.5, weight=ft.FontWeight.W_600,
                                                 color=Marca.acento_claro)], spacing=5, tight=True),
                                 padding=ft.Padding.symmetric(horizontal=8, vertical=3), border_radius=6),
            tooltip="Guías de uso y consejos", menu_position=ft.PopupMenuPosition.OVER,
            items=[
                ft.PopupMenuItem(content="Guía de esta vista", icon=ft.Icons.TOUR_OUTLINED,
                                 on_click=accion(self._guia_de_esta_vista)),
                ft.PopupMenuItem(content="Recorrido por el programa", icon=ft.Icons.EXPLORE_OUTLINED,
                                 on_click=accion(app.guia.iniciar, "general")),
                ft.PopupMenuItem(content="Cómo evitar bloqueos de WhatsApp", icon=ft.Icons.SHIELD_OUTLINED,
                                 on_click=accion(self._consejos)),
                ft.PopupMenuItem(content="Atajos de teclado", icon=ft.Icons.KEYBOARD_OUTLINED,
                                 on_click=accion(self._atajos)),
                ft.PopupMenuItem(),
                self.item_automaticas,
                ft.PopupMenuItem(content="Volver a mostrar todas las guías", icon=ft.Icons.RESTART_ALT,
                                 on_click=accion(self._reiniciar_guias)),
            ])

    def _guia_de_esta_vista(self):
        if not self.app.guia.iniciar(self.app.seccion):
            self.app.aviso("Esta vista no tiene una guía.", tipo="info")

    def _atajos(self):
        from .guia import dialogo_atajos
        dialogo_atajos(self.app)

    def _consejos(self):
        from .guia import dialogo_consejos
        dialogo_consejos(self.app)

    def _alternar_automaticas(self):
        valor = not self.app.guia.automaticas()
        self.app.guia.fijar_automaticas(valor)
        self.item_automaticas.checked = valor
        self.app.aviso("Las guías se mostrarán al entrar por primera vez a cada vista." if valor else
                       "Las guías ya no se mostrarán solas; las tienes aquí, en «Ayuda».", tipo="info")

    def _reiniciar_guias(self):
        self.app.guia.reiniciar()
        self.item_automaticas.checked = True
        self.app.guia.iniciar("general", automatica=True)

    def _item(self, clave, texto_, icono, icono_activo):
        indicador = ft.Container(width=3, height=20, border_radius=2, bgcolor=None)
        icono_c = ft.Icon(icono, size=20, color=Marca.lateral_texto)
        texto_c = ft.Text(texto_, size=13.5, color=Marca.lateral_texto, weight=ft.FontWeight.W_500)
        fila = ft.Container(
            ft.Row([indicador, icono_c, texto_c], spacing=12),
            height=40, border_radius=9, padding=ft.Padding.only(left=4, right=12),
            margin=ft.Margin.symmetric(horizontal=12), on_click=accion(self.app.ir, clave), ink=True)

        async def hover(e):
            if self.app.seccion != clave:
                fila.bgcolor = ft.Colors.with_opacity(0.06, "#FFFFFF") if e.data in (True, "true") else None
                actualizar(fila)
        fila.on_hover = hover
        self.items[clave] = (fila, indicador, icono_c, texto_c, icono, icono_activo)
        return fila

    def mostrar(self, clave, contenido):
        for k, (fila, indicador, icono_c, texto_c, icono, icono_activo) in self.items.items():
            activo = k == clave
            fila.bgcolor = ft.Colors.with_opacity(0.13, "#FFFFFF") if activo else None
            indicador.bgcolor = Marca.acento_oscuro if activo else None
            icono_c.name = icono_activo if activo else icono
            icono_c.color = "#FFFFFF" if activo else Marca.lateral_texto
            texto_c.color = "#FFFFFF" if activo else Marca.lateral_texto
            texto_c.weight = ft.FontWeight.W_600 if activo else ft.FontWeight.W_500
        self.area.content = contenido

    def actualizar_estado(self):
        app = self.app
        estados = app.dispositivos.estados()
        con_android = any(e.tipo == "android" for e in estados) or not estados
        if app.adb.ruta:
            self.adb_punto.bgcolor, self.adb_texto.value = estilo.VERDE, "ADB listo"
        elif con_android:
            self.adb_punto.bgcolor, self.adb_texto.value = estilo.ROJO, "Falta instalar ADB"
        else:
            self.adb_punto.bgcolor, self.adb_texto.value = estilo.GRIS, "Sin ADB (no hace falta con QR)"
        listos = sum(1 for e in estados if e.listo)
        if not estados:
            self.tel_punto.bgcolor, self.tel_texto.value = estilo.GRIS, "Sin cuentas registradas"
        else:
            self.tel_punto.bgcolor = estilo.VERDE if listos else estilo.AMBAR
            self.tel_texto.value = f"{listos} de {len(estados)} cuentas conectadas"
        self._pintar_proteccion()
        actualizar(self.adb_punto, self.adb_texto, self.tel_punto, self.tel_texto, self.proteccion_texto,
                   self.proteccion_riesgo, self.proteccion_icono)

    def _animar_envio(self, tic):
        """El avión «vuela» mientras se envía y abajo se lee qué está haciendo algún teléfono."""
        motor = self.app.motor
        if not self.envio.visible:
            return []
        cambios = []
        if tic % 2 == 0:
            vuela = motor.estado == "enviando" and (tic // 2) % 2 == 0
            self.envio_avion.offset = ft.Offset(0.35, -0.2) if vuela else ft.Offset(0, 0)
            cambios.append(self.envio_avion)
        if tic % 3 == 0:
            self.envio_ahora.value = self._que_hace()
            cambios.append(self.envio_ahora)
        return cambios

    def _que_hace(self):
        motor = self.app.motor
        if motor.estado == "pausado":
            return "En pausa: pulsa para reanudar"
        orden = {"escribiendo": 0, "enviando": 1, "enviado": 1, "buscando": 2}
        trabajando = sorted(((orden.get(t.get("paso"), 3), t) for t in list(motor.telefonos.values())
                             if t.get("clave") == "enviando"), key=lambda par: par[0])
        if trabajando:
            t = trabajando[0][1]
            destino = t.get("destino") or ""
            return {"escribiendo": f"Escribiendo a {destino}", "buscando": f"Buscando a {destino}",
                    "enviando": "Enviando…", "enviado": f"Enviado a {destino}"}.get(t.get("paso"), t.get("texto") or "")
        if any(t.get("clave") == "pausa" for t in motor.telefonos.values()):
            return "Pausa de protección entre mensajes"
        if any(t.get("clave") == "descanso" for t in motor.telefonos.values()):
            return "Descanso de protección"
        return ""

    def actualizar_envio(self):
        motor = self.app.motor
        if not motor.activo or not motor.campana_id:
            self.envio.visible = False
            actualizar(self.envio)
            return
        conteo = self.app.db.conteo(motor.campana_id)
        total = conteo["total"] or 1
        pausado = motor.estado == "pausado"
        self.envio.visible = True
        self.envio_titulo.value = ("En pausa · " if pausado else "Enviando · ") + (motor.campana or {}).get(
            "nombre", "")
        self.envio_icono.name = ft.Icons.PAUSE_CIRCLE if pausado else ft.Icons.SEND
        self.envio_icono.color = estilo.AMBAR if pausado else Marca.acento_oscuro
        self.envio_barra.value = conteo["procesados"] / total
        self.envio_detalle.value = f"{conteo['enviado']} enviados de {conteo['total']} · {conteo['pendiente']} en cola"
        actualizar(self.envio)
