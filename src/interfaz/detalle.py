"""Detalle de una campaña: avance en vivo, controles del envío, cada cuenta trabajando (teléfonos Android y cuentas
vinculadas con QR), la actividad y la lista de destinatarios con su resultado y lo que respondieron."""

import asyncio

import flet as ft

from nucleo import config, mensajes, proteccion, reportes
from nucleo.reportes import estado_visible
from nucleo.utils import ahora, duracion, fh_desde, fh_relativa, nombre_archivo, numero_visible, plural

from . import estilo
from .componentes import (COLOR_TRABAJO, ICONO_TIPO, ICONO_TRABAJO, PASOS_ENVIO, Cuenta, Escribiendo, Pulso,
                          barra_conteo, burbuja, fondo_chat, insignia_campana, insignia_destinatario, insignia_tipo,
                          leyenda_conteo, pasos_envio)
from .estilo import Marca, Tabla, accion, actualizar, boton, campo, con_evento, secundario, tarea, tarjeta

FILTROS = [("todos", "Todos", None), ("pendiente", "Pendientes", ("pendiente", "enviando")),
           ("enviado", "Enviados", ("enviado",)), ("fallido", "No enviados", ("fallido",)),
           ("sin_whatsapp", "Sin WhatsApp", ("sin_whatsapp",)), ("respondieron", "Respondieron", None)]
LIMITE_FILAS = 400
COLOR_NIVEL = {"ok": estilo.VERDE, "aviso": estilo.AMBAR, "error": estilo.ROJO, "info": estilo.GRIS}
ICONO_NIVEL = {"ok": ft.Icons.CHECK_CIRCLE_OUTLINE, "aviso": ft.Icons.WARNING_AMBER_ROUNDED,
               "error": ft.Icons.ERROR_OUTLINE, "info": ft.Icons.CIRCLE_OUTLINED}


class TarjetaEnvio:
    """Una cuenta durante el envío: en qué paso va, a quién le escribe, cuánto falta de la pausa, cómo salió el
    último mensaje y su avance de hoy. Se actualiza con los avisos del motor; las animaciones, con el reloj."""

    ANCHO = 340

    def __init__(self, tid, canal="whatsapp"):
        self.tid = tid
        self.canal = canal or "whatsapp"
        self.t = {}
        self.color = estilo.VERDE
        self.avatar_icono = ft.Icon(ft.Icons.PHONE_ANDROID, size=20, color="#FFFFFF")
        self.avatar = ft.Container(self.avatar_icono, width=40, height=40, border_radius=12,
                                   alignment=ft.Alignment.CENTER, bgcolor=estilo.VERDE)
        self.vivo = ft.Container(width=12, height=12, border_radius=6, bgcolor=estilo.VERDE, right=-2, bottom=-2,
                                 border=ft.Border.all(2, ft.Colors.SURFACE), opacity=1,
                                 animate_opacity=ft.Animation(500, ft.AnimationCurve.EASE_IN_OUT))
        self.nombre = ft.Text("", size=14, weight=ft.FontWeight.W_700, max_lines=1, overflow=ft.TextOverflow.ELLIPSIS)
        self.via = ft.Container()
        self.estado = ft.Container()
        self.pasos = ft.Container()
        self.escribiendo = Escribiendo(estilo.VERDE)
        self.cuenta = Cuenta(estilo.CIAN)
        self.girando = ft.ProgressRing(width=26, height=26, stroke_width=3)
        self.indicador = ft.Container(width=46, height=46, alignment=ft.Alignment.CENTER)
        self.accion = ft.Text("", size=13.5, weight=ft.FontWeight.W_600, max_lines=1, overflow=ft.TextOverflow.ELLIPSIS)
        self.detalle = secundario("", 12, max_lines=2, overflow=ft.TextOverflow.ELLIPSIS)
        self.ultimo = ft.Row(spacing=6)
        self.barra = ft.ProgressBar(value=0, bar_height=6, border_radius=3, bgcolor=ft.Colors.SURFACE_CONTAINER_HIGHEST)
        self.cifras = ft.Row(spacing=6)
        self.control = tarjeta(ft.Column([
            ft.Row([ft.Stack([self.avatar, self.vivo], width=42, height=42),
                    ft.Column([self.nombre, ft.Row([self.via, self.estado], spacing=6)], spacing=3, expand=True)],
                   spacing=12),
            self.pasos,
            ft.Container(ft.Row([self.indicador, ft.Column([self.accion, self.detalle], spacing=1, expand=True,
                                                           alignment=ft.MainAxisAlignment.CENTER)], spacing=12),
                         padding=10, height=72, border_radius=10, bgcolor=ft.Colors.SURFACE_CONTAINER_LOW),
            self.ultimo,
            estilo.separador(),
            self.cifras,
            self.barra,
        ], spacing=10), padding=16, width=self.ANCHO)

    def pintar(self, t):
        self.t = t
        clave, paso = t.get("clave"), t.get("paso")
        color = COLOR_TRABAJO.get(clave, estilo.GRIS)
        if clave == "enviando" and paso == "enviado":
            color = estilo.VERDE
        self.color = color
        trabajando = clave in ("iniciando", "enviando", "pausa")
        tipo = t.get("tipo") or "android"
        self.avatar.bgcolor = color
        self.avatar_icono.name = ICONO_TRABAJO.get(clave, ft.Icons.PHONE_ANDROID) if not trabajando \
            else ICONO_TIPO.get(tipo, ft.Icons.PHONE_ANDROID)
        self.vivo.visible = trabajando
        self.vivo.bgcolor = color
        self.nombre.value = t.get("nombre", "")
        self.via.content = (estilo.insignia(f"Por {t.get('via') or 'USB'}", estilo.GRIS,
                                            ft.Icons.WIFI if t.get("via") == "WiFi" else ft.Icons.USB, 11)
                            if tipo == "android" else insignia_tipo(tipo))
        textos_estado = {"iniciando": "Preparando", "enviando": "Enviando", "pausa": "Pausa de protección",
                         "descanso": "Descanso", "esperando": "En espera", "pausado": "En pausa",
                         "fuera": "Fuera del envío", "restringido": "Restringido", "terminado": "Terminó"}
        self.estado.content = estilo.insignia(textos_estado.get(clave, clave or ""), color, tam=11)

        con_pasos = clave in ("enviando", "pausa") and (paso in [c for c, _t, _i in PASOS_ENVIO] or paso == "enviado")
        self.pasos.content = pasos_envio(paso, color) if con_pasos else None
        self.pasos.visible = con_pasos

        destino = t.get("destino") or "el siguiente número"
        accion_, detalle_, indicador = self._actividad(clave, paso, destino, t.get("texto") or "", color, tipo)
        self.accion.value, self.detalle.value = accion_, detalle_
        self.indicador.content = indicador

        ultimo = t.get("ultimo")
        if ultimo:
            iconos = {"enviado": (ft.Icons.CHECK_CIRCLE, estilo.VERDE, "Enviado a"),
                      "fallido": (ft.Icons.ERROR, estilo.ROJO, "No se envió a"),
                      "sin_whatsapp": (ft.Icons.PHONELINK_OFF, estilo.AMBAR,
                                       estado_visible("sin_whatsapp", self.canal) + ":")}
            icono, color_u, texto_u = iconos.get(ultimo["estado"], iconos["fallido"])
            self.ultimo.controls = [ft.Icon(icono, size=15, color=color_u),
                                    ft.Text(f"{texto_u} {ultimo['a']}", size=12, expand=True, max_lines=1,
                                            overflow=ft.TextOverflow.ELLIPSIS),
                                    secundario(self._hace(ultimo["hora"]), 11.5)]
        else:
            self.ultimo.controls = [secundario("Todavía no envió en esta campaña", 12)]
        self.ultimo.visible = True

        hoy, limite = t.get("hoy", 0), t.get("limite") or 1
        self.cifras.controls = [ft.Text(f"{t.get('enviados', 0)}", size=13, weight=ft.FontWeight.W_700),
                                secundario("enviados ahora", 12), ft.Container(expand=True),
                                secundario(f"hoy {hoy} de {limite}", 12)]
        self.barra.value = min(1, hoy / limite)
        self.barra.color = color

    def _actividad(self, clave, paso, destino, texto_, color, tipo="android"):
        def icono(nombre, color_=None):
            return estilo.icono_caja(nombre, color_ or color, 40, radio=20)
        self.girando.color = color
        self.escribiendo = Escribiendo(color)
        app_ = config.CANALES[self.canal]["nombre"]
        if tipo != "android":
            return self._actividad_vinculada(clave, paso, destino, texto_, app_, icono)
        if clave == "iniciando":
            return "Preparando el teléfono", "Revisa WhatsApp y activa el teclado ADB", self.girando
        if clave == "pausa":
            return (f"Chat abierto con {destino}", "Pausa de protección: espera como quien lee antes de escribir",
                    self.cuenta.control)
        if clave == "enviando":
            if paso == "escribiendo":
                return f"Escribiendo a {destino}", "Al ritmo elegido en Ajustes › WhatsApp", self.escribiendo.control
            if paso == "enviando":
                return "Enviando…", "Toca Enviar y comprueba que el mensaje salió", self.girando
            if paso == "enviado":
                return f"¡Enviado a {destino}!", "Sigue con el próximo número", icono(ft.Icons.DONE_ALL, estilo.VERDE)
            return f"Buscando a {destino}", "Abre WhatsApp y busca el número", self.girando
        if clave in ("descanso", "esperando"):
            return ("Descanso de protección" if clave == "descanso" else "En espera"), texto_, self.cuenta.control
        if clave == "pausado":
            return "En pausa", "Pulsa «Reanudar» para seguir", icono(ft.Icons.PAUSE)
        if clave == "terminado":
            return "Terminó su parte", "Ya no quedan números para este teléfono", icono(ft.Icons.DONE_ALL)
        if clave == "restringido":
            return "Cuenta restringida", texto_, icono(ft.Icons.GPP_BAD_OUTLINED)
        return "Salió del envío", texto_, icono(ft.Icons.LINK_OFF)

    def _actividad_vinculada(self, clave, paso, destino, texto_, app_, icono):
        """Lo mismo para una cuenta vinculada con QR: no hay pantalla, el envío va directo por la conexión."""
        if clave == "iniciando":
            return "Preparando la cuenta", f"Comprueba que la sesión de {app_} siga conectada", self.girando
        if clave == "pausa":
            return (f"Siguiente: {destino}", "Pausa de protección entre un mensaje y otro", self.cuenta.control)
        if clave == "enviando":
            if paso == "escribiendo":
                return (f"Escribiendo a {destino}", "Se ve «escribiendo…» en su chat unos segundos",
                        self.escribiendo.control)
            if paso == "enviando":
                return "Enviando…", f"Por la conexión de {app_}", self.girando
            if paso == "enviado":
                return f"¡Enviado a {destino}!", "Sigue con el próximo número", icono(ft.Icons.DONE_ALL, estilo.VERDE)
            return f"Buscando a {destino}", f"Comprueba que el número tenga {app_}", self.girando
        if clave in ("descanso", "esperando"):
            return ("Descanso de protección" if clave == "descanso" else "En espera"), texto_, self.cuenta.control
        if clave == "pausado":
            return "En pausa", "Pulsa «Reanudar» para seguir", icono(ft.Icons.PAUSE)
        if clave == "terminado":
            return "Terminó su parte", "Ya no quedan números para esta cuenta", icono(ft.Icons.DONE_ALL)
        if clave == "restringido":
            return "Cuenta restringida", texto_, icono(ft.Icons.GPP_BAD_OUTLINED)
        return "Salió del envío", texto_, icono(ft.Icons.LINK_OFF)

    @staticmethod
    def _hace(momento):
        if not momento:
            return ""
        segundos = max(0, (ahora() - momento).total_seconds())
        return "recién" if segundos < 5 else (f"hace {int(segundos)} s" if segundos < 60 else
                                              f"hace {duracion(segundos)}")

    def paso(self, tic, momento):
        """Lo que se mueve: los puntos de «escribiendo», la cuenta regresiva, el punto «en vivo» y «hace N s»."""
        t, cambios = self.t, []
        clave, paso = t.get("clave"), t.get("paso")
        if clave == "enviando" and paso == "escribiendo":
            cambios += self.escribiendo.paso(tic)
        if tic % 3 == 0:
            if clave in ("pausa", "descanso", "esperando") and t.get("hasta"):
                cambios += self.cuenta.fijar(t.get("desde"), t["hasta"], momento, self.color)
            if self.vivo.visible:
                self.vivo.opacity = 0.25 if self.vivo.opacity == 1 else 1
                cambios.append(self.vivo)
            ultimo = t.get("ultimo")
            if ultimo and len(self.ultimo.controls) == 3:
                self.ultimo.controls[2].value = self._hace(ultimo["hora"])
                cambios.append(self.ultimo.controls[2])
        return cambios


class DetalleCampana:
    def __init__(self, app):
        self.app = app
        self.campana_id = None
        self.campana = None
        self.zonas = {}
        self.filtro = "todos"
        self.pestana = "destinatarios"
        self._pendiente_tabla = False

        self.titulo = ft.Text("", size=22, weight=ft.FontWeight.W_700, max_lines=1, overflow=ft.TextOverflow.ELLIPSIS)
        self.subtitulo = secundario("", 13)
        self.insignia = ft.Container()
        self.controles = ft.Row(spacing=8)
        # Resumen
        self.porcentaje = ft.Text("0 %", size=34, weight=ft.FontWeight.W_700)
        self.pulso = Pulso(ft.Icons.SEND, Marca.primario, 44)
        self.pulso.control.visible = False
        self.avance_texto = secundario("", 13)
        self.barra = ft.Container()
        self.leyenda = ft.Row()
        self.restante = secundario("", 12.5)
        self.kpis = {
            "enviado": estilo.kpi("Enviados", 0, ft.Icons.DONE_ALL, estilo.VERDE),
            "fallido": estilo.kpi("No enviados", 0, ft.Icons.ERROR_OUTLINE, estilo.ROJO),
            "sin_whatsapp": estilo.kpi("Sin WhatsApp", 0, ft.Icons.PHONELINK_OFF, estilo.AMBAR),
            "pendiente": estilo.kpi("Pendientes", 0, ft.Icons.HOURGLASS_EMPTY, estilo.GRIS),
            "respuestas": estilo.kpi("Respondieron", 0, ft.Icons.REPLY, estilo.AZUL),
        }
        # Título del KPI «Sin WhatsApp», que cambia a «Sin Telegram» según el canal de la campaña.
        self._titulo_sin_cuenta = self.kpis["sin_whatsapp"].content.controls[0].controls[0]
        self.mensaje = ft.Column(spacing=8, scroll=ft.ScrollMode.AUTO)
        # Cuentas trabajando
        self.telefonos = ft.Row(spacing=14, wrap=True, run_spacing=14)
        self.tarjetas = {}           # telefono_id -> TarjetaEnvio
        self.panel_telefonos = ft.Container(ft.Column([
            ft.Row([ft.Text("Cuentas enviando", size=15, weight=ft.FontWeight.W_700), ft.Container(expand=True),
                    secundario("Cada uno toma el siguiente número en cuanto termina el suyo.", 12)]),
            self.telefonos], spacing=10), visible=False)
        # Destinatarios y actividad
        self.chips = ft.Row(spacing=6, wrap=True)
        self.buscar = campo(None, pista="Buscar número o nombre", icono=ft.Icons.SEARCH, ancho=260,
                            on_change=con_evento(lambda e: self._pintar_tabla()))
        self.nota_tabla = secundario("", 12)
        self.tabla = Tabla([("Número", 150), ("Nombre", None), ("Estado", 120), ("Cuenta", 130),
                            ("Hora", 110), ("Detalle o respuesta", 260)], alto_fila=44,
                           vacio=estilo.estado_vacio(ft.Icons.FILTER_LIST_OFF, "Nada por aquí",
                                                     "No hay destinatarios con este filtro.", alto=220))
        self.actividad = ft.ListView(spacing=0, expand=True)
        self.cuerpo_pestana = ft.Container(expand=True)
        self.selector_pestana = ft.Container()

        self.control = ft.Container(ft.Column([
            ft.Row([boton("Campañas", ft.Icons.ARROW_BACK, accion(app.ir, "campanas"), "fantasma", alto=32)]),
            ft.Row([ft.Column([ft.Row([ft.Container(self.titulo, expand=True), self.insignia], spacing=12),
                               self.subtitulo], spacing=2, expand=True),
                    estilo.zona(self.zonas, "controles", self.controles)], spacing=16),
            estilo.zona(self.zonas, "resumen", ft.Row(list(self.kpis.values()), spacing=12)),
            ft.Row([
                tarjeta(ft.Column([
                    ft.Row([self.pulso.control, self.porcentaje,
                            ft.Column([self.avance_texto, self.restante], spacing=2, expand=True)], spacing=16),
                    self.barra, self.leyenda,
                ], spacing=12), expand=True),
                tarjeta(ft.Column([ft.Text("Así llega (un ejemplo)", size=14, weight=ft.FontWeight.W_700),
                                   fondo_chat(self.mensaje, alto=170)], spacing=10), width=380),
            ], spacing=16, vertical_alignment=ft.CrossAxisAlignment.START),
            estilo.zona(self.zonas, "telefonos", self.panel_telefonos),
            ft.Row([estilo.zona(self.zonas, "registro", self.selector_pestana), ft.Container(expand=True),
                    self.buscar], spacing=12),
            estilo.zona(self.zonas, "destinatarios", ft.Container(self.cuerpo_pestana, height=460)),
        ], spacing=16, scroll=ft.ScrollMode.AUTO, expand=True),
            padding=ft.Padding.symmetric(horizontal=28, vertical=20), expand=True)
        app.escuchar_motor(self._evento)
        app.animar("detalle", self._animar)

    @property
    def canal(self):
        return (self.campana or {}).get("canal") or "whatsapp"

    # ── Ciclo de vida ──

    def al_mostrar(self, campana_id=None, **_):
        if campana_id is not None:
            self.campana_id = campana_id
            self.filtro = "todos"
            self.buscar.value = ""
        self.refrescar()

    def _visible(self):
        return self.app.seccion_viva("detalle") is self

    def _en_curso(self):
        motor = self.app.motor
        return motor.activo and motor.campana_id == self.campana_id

    def _animar(self, tic):
        """Lo que se mueve mientras se envía: el latido del resumen y cada tarjeta de teléfono."""
        if not self._visible() or not self._en_curso():
            return []
        momento = ahora()
        cambios = self.pulso.paso(tic)
        for tarjeta_ in list(self.tarjetas.values()):
            cambios += tarjeta_.paso(tic, momento)
        return cambios

    def _evento(self, tipo, datos):
        if not self._visible() or self.app.motor.campana_id != self.campana_id:
            return
        if tipo == "telefono":
            self._pintar_telefono(datos)
        elif tipo == "progreso":
            self._pintar_resumen()
            self._tabla_luego()
        elif tipo == "registro":
            self._agregar_actividad(datos, arriba=True)
        elif tipo == "respuesta":
            self._pintar_resumen()
            self._tabla_luego()
        elif tipo in ("estado", "fin"):
            self.refrescar()

    def _tabla_luego(self):
        """Repinta la tabla como mucho cada 2 s (con varios teléfonos llegan muchos avisos seguidos)."""
        if self._pendiente_tabla:
            return
        self._pendiente_tabla = True

        async def luego():
            await asyncio.sleep(2)
            self._pendiente_tabla = False
            if self._visible():
                self._pintar_tabla()
        self.app.page.run_task(luego)

    # ── Pintar ──

    def refrescar(self):
        self.campana = self.app.db.campana(self.campana_id) if self.campana_id else None
        if not self.campana:
            self.titulo.value = "La campaña ya no existe"
            actualizar(self.titulo)
            return
        c = self.campana
        self.titulo.value = c["nombre"]
        forma = "Imagen con texto" if c["imagen"] else config.MODOS.get(c["modo"], (c["modo"],))[0]
        partes = [f"Creada {fh_relativa(c['creada'])}", config.CANALES[self.canal]["nombre"], forma]
        if c["iniciada"]:
            partes.append(f"empezó {fh_relativa(c['iniciada'])}")
        if c["terminada"]:
            partes.append(f"terminó {fh_relativa(c['terminada'])}")
        self.subtitulo.value = " · ".join(partes)
        self.insignia.content = insignia_campana(c["estado"], self.app.motor.estado if self._en_curso() else None)
        self._pintar_controles()
        self._pintar_resumen()
        self._pintar_mensaje()
        self._pintar_telefonos()
        self._pintar_pestanas()
        actualizar(self.control)

    def _pintar_controles(self):
        app, c = self.app, self.campana
        conteo = app.db.conteo(c["id"])
        motor = app.motor
        botones = []
        if self._en_curso():
            if motor.estado == "pausado":
                botones.append(boton("Reanudar", ft.Icons.PLAY_ARROW, accion(self._reanudar), "primario"))
            elif motor.estado == "enviando":
                botones.append(boton("Pausar", ft.Icons.PAUSE, accion(self._pausar)))
            botones.append(boton("Detener", ft.Icons.STOP, accion(self._detener), "peligro",
                                 disabled=motor.estado == "deteniendo"))
        elif conteo["pendiente"]:
            texto_ = "Iniciar envío" if c["estado"] == "lista" else "Continuar envío"
            botones.append(boton(texto_, ft.Icons.SEND, accion(self._iniciar), "primario", disabled=motor.activo,
                                 tooltip="Ya hay otra campaña enviando" if motor.activo else None))
        elif conteo["fallido"]:
            botones.append(boton("Reintentar no enviados", ft.Icons.REPLAY, accion(self._reintentar), "primario",
                                 disabled=motor.activo))
        botones.append(boton("Exportar", ft.Icons.DOWNLOAD_OUTLINED, tarea(self._exportar)))
        en_curso = self._en_curso()
        menu = [
            ft.PopupMenuItem(content="Duplicar (nueva campaña con estos datos)", icon=ft.Icons.COPY_ALL_OUTLINED,
                             on_click=accion(app.nueva_campana, c["id"])),
            ft.PopupMenuItem(content="Editar el mensaje", icon=ft.Icons.EDIT_OUTLINED,
                             on_click=accion(self._editar_mensaje), disabled=en_curso),
        ]
        if conteo["fallido"] and conteo["pendiente"] and not en_curso:
            menu.append(ft.PopupMenuItem(content="Reintentar no enviados", icon=ft.Icons.REPLAY,
                                         on_click=accion(self._reintentar)))
        if conteo["sin_whatsapp"]:
            menu.append(ft.PopupMenuItem(content=f"Pasar «{estado_visible('sin_whatsapp', self.canal).lower()}» "
                                                 "a No contactar",
                                         icon=ft.Icons.PERSON_OFF_OUTLINED, on_click=accion(self._excluir_sin_wa)))
        menu += [ft.PopupMenuItem(),
                 ft.PopupMenuItem(content="Eliminar campaña", icon=ft.Icons.DELETE_OUTLINE,
                                  on_click=accion(self._eliminar), disabled=en_curso)]
        botones.append(ft.PopupMenuButton(items=menu, icon=ft.Icons.MORE_VERT, tooltip="Más opciones",
                                          menu_position=ft.PopupMenuPosition.UNDER))
        self.controles.controls = botones
        actualizar(self.controles)

    def _pintar_resumen(self):
        if not self.campana:
            return
        conteo = self.app.db.conteo(self.campana_id)
        total = conteo["total"] or 1
        self.porcentaje.value = f"{round(100 * conteo['procesados'] / total)} %"
        self.avance_texto.value = f"{conteo['procesados']:,} de {conteo['total']:,} números procesados"
        if self._en_curso():
            telefonos = [self.app.db.telefono(t) for t in self.app.motor.telefonos]
            telefonos = [t for t in telefonos if t]
            est = proteccion.estimar(conteo["pendiente"] + conteo["enviando"], telefonos, self.app.ajustes,
                                     len(self.campana["mensaje"]) + 40, bool(self.campana["imagen"]),
                                     self.app.db.enviados_hoy_por_telefono())
            self.restante.value = f"Falta aproximadamente {est['texto']}" if est["segundos"] else ""
        elif conteo["pendiente"] and self.campana["estado"] != "lista":
            self.restante.value = "Envío detenido. Pulsa «Continuar envío» para seguir donde quedó."
        else:
            self.restante.value = ""
        self.barra.content = barra_conteo(conteo, 10)
        self.leyenda.controls = [leyenda_conteo(conteo, 12.5, self.canal)]
        if conteo["leidos"]:
            self.leyenda.controls.append(ft.Row([ft.Icon(ft.Icons.DONE_ALL, size=14, color="#53BDEB"),
                                                 secundario(f"{conteo['leidos']:,} leídos", 12.5)], spacing=4))
        self._titulo_sin_cuenta.value = estado_visible("sin_whatsapp", self.canal)
        for clave, control in self.kpis.items():
            valor = conteo[clave] + (conteo["enviando"] if clave == "pendiente" else 0)
            detalle = None
            if clave == "respuestas":
                bajas = self.app.db.bajas_de_campana(self.campana_id)
                detalle = f"{plural(bajas, 'pidió', 'pidieron')} la baja" if bajas else ""
            estilo.fijar_kpi(control, f"{valor:,}", detalle)
        self.insignia.content = insignia_campana(self.campana["estado"] if not self._en_curso() else "enviando",
                                                 self.app.motor.estado if self._en_curso() else None)
        actualizar(self.porcentaje, self.avance_texto, self.restante, self.barra, self.leyenda, self.insignia,
                   *self.kpis.values())

    def _pintar_mensaje(self):
        c = self.campana
        contactos = [{"numero": d["numero"], "nombre": d["nombre"]}
                     for d in self.app.db.destinatarios(c["id"], limite=6)]
        ejemplo = mensajes.ejemplos(c["mensaje"], c["saludos"], c["cierres"], c["variar"], contactos,
                                    c["baja"] or None, n=1)[0]
        controles = [ft.Row([burbuja(ejemplo, 300)], alignment=ft.MainAxisAlignment.END)]
        detalles = []
        if c["variar"]:
            detalles.append(f"Con {plural(len(c['saludos']), 'saludo')} y {plural(len(c['cierres']), 'cierre')} "
                            "al azar")
        if c["baja"]:
            detalles.append("Con texto para darse de baja")
        if c["imagen"]:
            detalles.append("Con imagen")
        if detalles:
            controles.append(secundario(" · ".join(detalles), 11.5, color="#54656F"))
        self.mensaje.controls = controles

    def _pintar_telefonos(self):
        motor = self.app.motor
        en_curso = self._en_curso()
        self.panel_telefonos.visible = en_curso and bool(motor.telefonos)
        if not en_curso:
            self.tarjetas = {}
            self.telefonos.controls = []
        else:
            for tid, t in list(motor.telefonos.items()):
                if tid not in self.tarjetas:
                    self.tarjetas[tid] = TarjetaEnvio(tid, self.canal)
                self.tarjetas[tid].pintar(dict(t))
            self.telefonos.controls = [self.tarjetas[tid].control for tid in motor.telefonos if tid in self.tarjetas]
        self._pintar_pulso()
        actualizar(self.panel_telefonos)

    def _pintar_telefono(self, tid):
        """Un aviso del motor sobre una cuenta: solo se repinta su tarjeta."""
        t = self.app.motor.telefonos.get(tid)
        tarjeta_ = self.tarjetas.get(tid)
        if t is None or tarjeta_ is None or not self.panel_telefonos.visible:
            self._pintar_telefonos()
            return
        tarjeta_.pintar(dict(t))
        actualizar(tarjeta_.control)

    def _pintar_pulso(self):
        en_curso = self._en_curso()
        pausado = en_curso and self.app.motor.estado == "pausado"
        self.pulso.control.visible = en_curso
        self.pulso.fijar(en_curso and not pausado, estilo.AMBAR if pausado else Marca.primario,
                         ft.Icons.PAUSE if pausado else ft.Icons.SEND)
        actualizar(self.pulso.control)

    def _pintar_pestanas(self):
        conteo = self.app.db.conteo(self.campana_id)
        self.selector_pestana.content = estilo.segmentos(
            [("destinatarios", f"Destinatarios ({conteo['total']:,})"), ("actividad", "Actividad")], self.pestana,
            self._cambiar_pestana, iconos={"destinatarios": ft.Icons.PEOPLE_OUTLINE,
                                           "actividad": ft.Icons.HISTORY})
        self.buscar.visible = self.pestana == "destinatarios"
        if self.pestana == "destinatarios":
            textos = {"sin_whatsapp": estado_visible("sin_whatsapp", self.canal),
                      "respondieron": f"Respondieron ({conteo['respuestas']:,})"}
            self.chips.controls = [estilo.chip(textos.get(k, t), k == self.filtro, accion(self._filtrar, k))
                                   for k, t, _ in FILTROS]
            self.cuerpo_pestana.content = ft.Column([ft.Row([self.chips, ft.Container(expand=True), self.nota_tabla]),
                                                     self.tabla.control], spacing=10, expand=True)
            self._pintar_tabla()
        else:
            self._pintar_actividad()
            self.cuerpo_pestana.content = tarjeta(self.actividad, padding=0, expand=True)
        actualizar(self.selector_pestana, self.buscar, self.cuerpo_pestana)

    def _cambiar_pestana(self, e):
        self.pestana = e.control.selected[0]
        self._pintar_pestanas()

    def _filtrar(self, clave):
        self.filtro = clave
        self._pintar_pestanas()

    def _pintar_tabla(self):
        if not self.campana_id or self.pestana != "destinatarios":
            return
        estados = next(e for k, _, e in FILTROS if k == self.filtro)
        texto_ = (self.buscar.value or "").strip()
        filas = self.app.db.destinatarios(self.campana_id, estados, LIMITE_FILAS + 1, texto_ or None,
                                          respondieron=self.filtro == "respondieron")
        nombres = {t["id"]: t["nombre"] for t in self.app.db.telefonos()}
        self.nota_tabla.value = (f"Se muestran los primeros {LIMITE_FILAS}. Usa «Exportar» para verlos todos."
                                 if len(filas) > LIMITE_FILAS else "")
        self.tabla.filas([(d["id"], [
            ft.Text(numero_visible(d["numero"]), size=13, selectable=True),
            estilo.celda_texto(d["nombre"]),
            self._estado_fila(d),
            estilo.celda_texto(nombres.get(d["telefono_id"], "") if d["estado"] != "pendiente" else "",
                               secundario_=True),
            estilo.celda_texto(fh_relativa(d["hora"]) if d["hora"] else "", 12.5, secundario_=True),
            self._detalle_fila(d),
        ]) for d in filas[:LIMITE_FILAS]])
        actualizar(self.nota_tabla)

    def _estado_fila(self, d):
        insignia = insignia_destinatario(d["estado"], self.canal)
        if d.get("leido") and d["estado"] == "enviado":
            return ft.Row([insignia, ft.Icon(ft.Icons.DONE_ALL, size=15, color="#53BDEB", tooltip="Leído")],
                          spacing=4, tight=True)
        return insignia

    @staticmethod
    def _detalle_fila(d):
        """El detalle del envío o, si la persona respondió, su respuesta (lo más útil de ver)."""
        if d.get("respuesta"):
            return ft.Row([ft.Icon(ft.Icons.REPLY, size=14, color=estilo.AZUL),
                           ft.Text(d["respuesta"], size=12, max_lines=1, overflow=ft.TextOverflow.ELLIPSIS,
                                   expand=True, tooltip=d["respuesta"], selectable=True)], spacing=4)
        return ft.Text(d["detalle"] or "", size=12, color=ft.Colors.ON_SURFACE_VARIANT, max_lines=1,
                       overflow=ft.TextOverflow.ELLIPSIS, tooltip=d["detalle"] or None)

    def _pintar_actividad(self):
        self.actividad.controls = []
        for fila in self.app.db.registro(self.campana_id, 300):
            self._agregar_actividad(fila, arriba=False, pintar=False)
        if not self.actividad.controls:
            self.actividad.controls = [estilo.estado_vacio(ft.Icons.HISTORY, "Sin actividad",
                                                           "Aquí verás cada mensaje enviado, las pausas y los "
                                                           "descansos.", alto=240)]

    def _agregar_actividad(self, fila, arriba=True, pintar=True):
        if self.pestana != "actividad" and pintar:
            return
        if self.actividad.controls and isinstance(self.actividad.controls[0], ft.Container) and \
                self.actividad.controls[0].data != "fila":
            self.actividad.controls = []
        nivel = fila.get("nivel") or "info"
        momento = fh_desde(fila.get("fecha"))
        control = ft.Container(ft.Row([
            ft.Icon(ICONO_NIVEL.get(nivel), size=16, color=COLOR_NIVEL.get(nivel)),
            secundario(f"{momento:%d/%m %H:%M:%S}" if momento else "", 11.5, width=96),
            secundario(fila.get("telefono") or "", 11.5, width=120, max_lines=1),
            ft.Text(fila.get("texto") or "", size=12.5, expand=True, selectable=True),
        ], spacing=10, vertical_alignment=ft.CrossAxisAlignment.START),
            padding=ft.Padding.symmetric(horizontal=16, vertical=8),
            border=ft.Border(bottom=ft.BorderSide(1, ft.Colors.OUTLINE_VARIANT)), data="fila")
        if arriba:
            self.actividad.controls.insert(0, control)
            del self.actividad.controls[400:]
        else:
            self.actividad.controls.append(control)
        if pintar:
            actualizar(self.actividad)

    # ── Acciones ──

    def _iniciar(self):
        app = self.app
        listos = [e for e in app.dispositivos.listos(self.canal) if not proteccion.restringido(e.telefono)]
        if not listos:
            app.aviso(f"No hay cuentas de {config.CANALES[self.canal]['nombre']} conectadas y disponibles. "
                      "Revísalas en «Cuentas».", "aviso", "Ir a Cuentas", lambda: app.ir("telefonos"),
                      duracion=7000)
            return
        if len(listos) == 1:
            self._arrancar([listos[0].telefono["id"]])
            return
        previos = set(self.campana["telefonos"] or [])
        elegidos = {e.telefono["id"] for e in listos if not previos or e.telefono["id"] in previos} or \
            {e.telefono["id"] for e in listos}

        def marcar(tid, valor):
            (elegidos.add if valor else elegidos.discard)(tid)

        def aceptar():
            if not elegidos:
                app.aviso("Elige al menos una cuenta.", "aviso")
                return
            app.cerrar_dialogo()
            self._arrancar(sorted(elegidos))
        conteo = app.db.conteo(self.campana_id)
        app.dialogo("¿Con qué cuentas?", ft.Column([
            secundario(f"Quedan {plural(conteo['pendiente'], 'número pendiente', 'números pendientes')}. Se reparten "
                       "entre las cuentas elegidas.", 12.5),
            *[ft.Checkbox(label=f"{e.telefono['nombre']} "
                                f"({e.via if e.tipo == 'android' else config.TIPOS_CUENTA[e.tipo]['corto']})",
                          value=e.telefono["id"] in elegidos,
                          on_change=con_evento(lambda ev, t=e.telefono["id"]: marcar(t, ev.control.value)))
              for e in listos]], spacing=6, tight=True),
            [boton("Cancelar", on_click=accion(app.cerrar_dialogo), tipo="fantasma"),
             boton("Iniciar envío", ft.Icons.SEND, accion(aceptar), "primario")], icono=ft.Icons.DEVICES)

    def _arrancar(self, telefono_ids):
        try:
            nombres = self.app.motor.iniciar(self.campana_id, telefono_ids)
        except ValueError as e:
            self.app.aviso(str(e), "aviso", duracion=7000)
            self.refrescar()
            return
        self.app.aviso(f"Envío iniciado con {', '.join(nombres)}.", "ok")
        self.pestana = "actividad"
        self.refrescar()

    def _pausar(self):
        self.app.motor.pausar()
        self.refrescar()

    def _reanudar(self):
        self.app.motor.reanudar()
        self.refrescar()

    def _detener(self):
        def si():
            self.app.motor.detener("usuario")
            self.refrescar()
        self.app.confirmar("¿Detener el envío?", "Los números que faltan quedan guardados: podrás continuar la "
                                                 "campaña cuando quieras.", "Detener", si, icono=ft.Icons.STOP)

    def _reintentar(self):
        def si():
            n = self.app.db.reintentar(self.campana_id)
            if self.campana["estado"] == "terminada":
                self.app.db.actualizar_campana(self.campana_id, estado="pausada", terminada=None)
            self.app.aviso(f"{plural(n, 'número volvió', 'números volvieron')} a la cola. Pulsa «Continuar envío».",
                           "ok")
            self.filtro = "pendiente"
            self.refrescar()
        conteo = self.app.db.conteo(self.campana_id)
        self.app.confirmar("¿Reintentar los no enviados?",
                           f"{plural(conteo['fallido'], 'número', 'números')} volverán a la cola. Los que no tienen "
                           f"{config.CANALES[self.canal]['nombre']} no se reintentan.", "Reintentar", si,
                           peligro=False, icono=ft.Icons.REPLAY)

    def _excluir_sin_wa(self):
        numeros_ = [d["numero"] for d in self.app.db.destinatarios(self.campana_id, ("sin_whatsapp",))]
        n = self.app.db.excluir(numeros_, f"{estado_visible('sin_whatsapp', self.canal)} ({self.campana['nombre']})")
        self.app.aviso(f"{plural(n, 'número agregado', 'números agregados')} a «No contactar».", "ok")

    async def _exportar(self):
        c = self.campana
        ruta = await self.app.guardar_como("Guardar resultado de la campaña",
                                           f"{nombre_archivo(c['nombre'])}.xlsx", ["xlsx", "csv"])
        if not ruta:
            return
        exportar = reportes.exportar_csv if ruta.lower().endswith(".csv") else reportes.exportar_excel
        self.app.en_segundo_plano(lambda: exportar(self.app.db, c["id"], ruta),
                                  lambda r: (self.app.aviso("Resultado guardado.", "ok", "Abrir",
                                                            lambda: self.app.abrir(r)), None))

    def _editar_mensaje(self):
        app, c = self.app, self.campana
        texto_ = campo("Mensaje", c["mensaje"], multiline=True, min_lines=6, max_lines=12)
        conteo = app.db.conteo(c["id"])

        def guardar():
            valor = (texto_.value or "").strip()
            if not valor:
                app.aviso("El mensaje no puede quedar vacío.", "aviso")
                return
            app.db.actualizar_campana(c["id"], mensaje=valor)
            app.cerrar_dialogo()
            app.aviso("Mensaje actualizado.", "ok")
            self.refrescar()
        aviso = ([estilo.aviso_caja(f"Ya se enviaron {conteo['enviado']} mensajes con el texto anterior. El cambio "
                                    "vale para los que faltan.", estilo.AMBAR)] if conteo["enviado"] else [])
        app.dialogo("Editar el mensaje", ft.Column([*aviso, texto_,
                                                    secundario("Puedes usar {nombre}, {saludo} y {a|b|c}.", 12)],
                                                   spacing=12, tight=True),
                    [boton("Cancelar", on_click=accion(app.cerrar_dialogo), tipo="fantasma"),
                     boton("Guardar", ft.Icons.SAVE_OUTLINED, accion(guardar), "primario")],
                    ancho=560, icono=ft.Icons.EDIT_OUTLINED)

    def _eliminar(self):
        c = self.campana

        def si():
            self.app.db.borrar_campana(c["id"])
            self.app.secciones.pop("detalle", None)
            self.app.dejar_de_escuchar(self._evento)
            self.app.aviso(f"Se eliminó «{c['nombre']}».", "ok")
            self.app.ir("campanas")
        conteo = self.app.db.conteo(c["id"])
        self.app.confirmar("¿Eliminar la campaña?",
                           f"Se borrará «{c['nombre']}» con sus {conteo['total']:,} números y su resultado. Los "
                           "mensajes ya enviados siguen contando para no repetir a las mismas personas.",
                           "Eliminar", si, icono=ft.Icons.DELETE_OUTLINE)
