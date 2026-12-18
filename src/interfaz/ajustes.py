"""Ajustes: protección contra bloqueos, horario de envío, WhatsApp en los teléfonos, cuentas vinculadas con QR y
Telegram, mensajes, respuestas y bajas, herramientas (ADB y scrcpy), apariencia, datos y guías. Cada cambio se guarda
al momento."""

import os

import flet as ft

from nucleo import config, herramientas, proteccion
from nucleo.sesiones import modulo_disponible
from nucleo.utils import ahora, decimal, entero, hora_valida

from . import estilo
from .componentes import COLOR_TIPO, ICONO_TIPO, SelectorColor, aviso_riesgo, medidor_riesgo
from .estilo import (Marca, accion, actualizar, boton, campo, con_evento, desplegable, fila_ajuste, grupo, secundario,
                     tarea, tarjeta)

APARTADOS = [
    ("proteccion", "Protección", ft.Icons.SHIELD_OUTLINED),
    ("horario", "Horario de envío", ft.Icons.SCHEDULE),
    ("whatsapp", "WhatsApp", ft.Icons.CHAT_OUTLINED),
    ("cuentas", "Cuentas QR y Telegram", ft.Icons.QR_CODE_2),
    ("mensajes", "Mensajes", ft.Icons.TEXT_SNIPPET_OUTLINED),
    ("respuestas", "Respuestas y bajas", ft.Icons.REPLY_ALL),
    ("herramientas", "Herramientas", ft.Icons.BUILD_OUTLINED),
    ("apariencia", "Apariencia", ft.Icons.PALETTE_OUTLINED),
    ("datos", "Datos y guías", ft.Icons.FOLDER_OUTLINED),
    ("acerca", "Acerca de", ft.Icons.INFO_OUTLINE),
]
ICONOS_NIVEL = {"seguro": ft.Icons.SHIELD, "equilibrado": ft.Icons.BALANCE, "rapido": ft.Icons.BOLT}
COLOR_RIESGO = {"mínimo": estilo.VERDE, "bajo": estilo.VERDE, "medio": estilo.AMBAR, "alto": estilo.ROJO}


def _titulo(texto_, detalle=None):
    controles = [ft.Text(texto_, size=15, weight=ft.FontWeight.W_700)]
    if detalle:
        controles.append(secundario(detalle, 12.5))
    return ft.Column(controles, spacing=3)


class Ajustes:
    def __init__(self, app):
        self.app = app
        self.db = app.db
        self.apartado = "proteccion"
        self.menu = ft.Column(spacing=2)
        self.cuerpo = ft.Container(expand=True)
        self.zonas = {}
        self.control = ft.Container(ft.Column([
            estilo.encabezado("Ajustes", "Los cambios se guardan al momento y valen para los próximos envíos"),
            ft.Row([estilo.zona(self.zonas, "menu", ft.Container(self.menu, width=220)),
                    estilo.zona(self.zonas, "cuerpo", ft.Container(self.cuerpo, expand=True))], spacing=20,
                   expand=True, vertical_alignment=ft.CrossAxisAlignment.START),
        ], spacing=16, expand=True), padding=ft.Padding.symmetric(horizontal=28, vertical=24), expand=True)

    def al_mostrar(self, apartado=None, **_):
        self.mostrar(apartado or self.apartado)

    def mostrar(self, clave):
        self.apartado = clave
        self.menu.controls = []
        for k, texto_, icono in APARTADOS:
            activo = k == clave
            self.menu.controls.append(ft.Container(
                ft.Row([ft.Icon(icono, size=19, color=ft.Colors.PRIMARY if activo else ft.Colors.ON_SURFACE_VARIANT),
                        ft.Text(texto_, size=13.5, weight=ft.FontWeight.W_600 if activo else None)], spacing=12),
                padding=ft.Padding.symmetric(horizontal=12, vertical=10), border_radius=9, ink=True,
                bgcolor=estilo.suave(Marca.primario, 0.10) if activo else None, on_click=accion(self.mostrar, k)))
        self.cuerpo.content = ft.Column([getattr(self, f"_{clave}")()], scroll=ft.ScrollMode.AUTO, expand=True)
        actualizar(self.menu, self.cuerpo)

    def _guardar(self, **cambios):
        self.db.guardar_ajustes(**cambios)
        self.app.recargar_ajustes()
        if self.app.shell:
            self.app.shell.actualizar_estado()

    def _interruptor(self, clave, al_cambiar=None):
        async def cambiar(e):
            self._guardar(**{clave: bool(e.control.value)})
            if al_cambiar:
                al_cambiar(bool(e.control.value))
        return ft.Switch(value=bool(self.app.ajustes.get(clave)), on_change=cambiar)

    def _opciones(self, clave, opciones, ancho=170, convertir=int, al_cambiar=None):
        async def cambiar(e):
            self._guardar(**{clave: convertir(e.control.value)})
            if al_cambiar:
                al_cambiar()
        valor = self.app.ajustes.get(clave)
        if isinstance(valor, float) and valor.is_integer():
            valor = int(valor)
        return desplegable(None, opciones, valor, on_change=cambiar, ancho=ancho)

    # ── Protección ──

    def _proteccion(self):
        aj = self.app.ajustes
        nivel = proteccion.nivel_actual(aj)
        riesgo_, motivos = proteccion.riesgo(aj)

        def tarjeta_nivel(clave, datos):
            activo = clave == nivel
            color = COLOR_RIESGO[datos["riesgo"]]
            return ft.Container(ft.Column([
                ft.Row([estilo.icono_caja(ICONOS_NIVEL[clave], color, 38), ft.Container(expand=True),
                        ft.Icon(ft.Icons.RADIO_BUTTON_CHECKED if activo else ft.Icons.RADIO_BUTTON_UNCHECKED,
                                color=ft.Colors.PRIMARY if activo else ft.Colors.OUTLINE, size=20)]),
                ft.Text(datos["nombre"], size=15, weight=ft.FontWeight.W_700),
                estilo.insignia(f"Riesgo {datos['riesgo']}", color),
                secundario(datos["descripcion"], 12),
                estilo.separador(),
                secundario(f"Pausa {datos['espera_min']}-{datos['espera_max']} s · {datos['limite_hora']}/hora · "
                           f"{datos['limite_dia']}/día por cuenta", 11.5),
            ], spacing=8), padding=16, border_radius=12, expand=True, ink=True,
                bgcolor=estilo.suave(Marca.primario, 0.06) if activo else ft.Colors.SURFACE,
                border=ft.Border.all(2 if activo else 1, ft.Colors.PRIMARY if activo else ft.Colors.OUTLINE_VARIANT),
                on_click=accion(self._fijar_nivel, clave))

        campos = {}

        def numero(clave, etiqueta_, ancho=110):
            campos[clave] = estilo.campo_numero(etiqueta_, aj.get(clave), decimales=0, ancho=ancho)
            return campos[clave]

        def guardar_personalizado(_=None):
            valores = {k: entero(c.value, entero(aj.get(k), 0), 0) for k, c in campos.items()}
            for a, b in (("espera_min", "espera_max"), ("descanso_cada_min", "descanso_cada_max"),
                         ("descanso_min", "descanso_max")):
                if valores[b] < valores[a]:
                    valores[a], valores[b] = valores[b], valores[a]
            valores["limite_dia"] = max(1, valores["limite_dia"])
            valores["limite_hora"] = max(1, valores["limite_hora"])
            valores["descanso_cada_min"] = max(1, valores["descanso_cada_min"])
            nuevo = dict(aj, **valores)
            self._guardar(**valores, nivel=proteccion.nivel_actual(nuevo))
            self.app.aviso("Valores guardados.", "ok")
            self.mostrar("proteccion")

        personalizado = ft.ExpansionTile(
            title=ft.Text("Personalizar los valores", size=13.5, weight=ft.FontWeight.W_600),
            subtitle=secundario("Solo si sabes lo que haces: valores agresivos aumentan el riesgo.", 12),
            expanded=nivel == "personalizado", tile_padding=ft.Padding.symmetric(horizontal=16),
            controls=[ft.Container(ft.Column([
                ft.Row([numero("espera_min", "Pausa mín. (s)"), numero("espera_max", "Pausa máx. (s)"),
                        numero("limite_hora", "Por hora"), numero("limite_dia", "Por día")], spacing=10, wrap=True),
                ft.Row([numero("descanso_cada_min", "Descanso cada (mín.)", 150),
                        numero("descanso_cada_max", "cada (máx.)", 110),
                        numero("descanso_min", "Descanso mín. (min)", 150),
                        numero("descanso_max", "Descanso máx. (min)", 150)], spacing=10, wrap=True),
                ft.Row([boton("Guardar valores", ft.Icons.SAVE_OUTLINED, accion(guardar_personalizado), "primario")]),
            ], spacing=12), padding=ft.Padding.only(left=16, right=16, bottom=16))])

        return ft.Column([
            ft.Row([_titulo("Protección contra bloqueos",
                            "Qué tan rápido se envía. Más lento = más natural = menos riesgo de que WhatsApp "
                            "restrinja tu número."), ft.Container(expand=True), medidor_riesgo(riesgo_)],
                   vertical_alignment=ft.CrossAxisAlignment.START),
            ft.Row([tarjeta_nivel(k, v) for k, v in config.NIVELES.items()], spacing=12,
                   vertical_alignment=ft.CrossAxisAlignment.START),
            *[aviso_riesgo("medio", m) for m in motivos],
            tarjeta(personalizado, padding=0),
            grupo([
                fila_ajuste(ft.Icons.LOCAL_FIRE_DEPARTMENT_OUTLINED, "Calentar cada cuenta nueva",
                            f"Muy recomendado: una cuenta recién agregada empieza con {config.CALENTAMIENTO_BASE} "
                            f"mensajes al día y sube sola durante {config.CALENTAMIENTO_DIAS} días. Un número nuevo "
                            "que envía mucho de golpe es lo que más bloquean.",
                            self._interruptor("calentar_nuevos")),
                fila_ajuste(ft.Icons.GPP_BAD_OUTLINED, "Si restringen una cuenta, detener todo el envío",
                            "Recomendado: una restricción suele indicar que el ritmo o el mensaje llaman la atención; "
                            "seguir con las otras cuentas las expone igual.",
                            self._interruptor("detener_todo_si_restringe")),
                fila_ajuste(ft.Icons.PLAYLIST_REMOVE, "Pausar el envío si la lista parece mala",
                            f"Si después de {config.LISTA_DUDOSA_MINIMO} números más del "
                            f"{round(config.LISTA_DUDOSA_PROPORCION * 100)} % no tiene la app, el envío se pausa para "
                            "que revises la lista: las listas compradas o viejas son la causa más común de reportes.",
                            self._interruptor("pausar_lista_dudosa")),
                fila_ajuste(ft.Icons.ERROR_OUTLINE, "Fallos seguidos antes de sacar a una cuenta del envío",
                            "Si una cuenta falla varias veces seguidas (sin señal, WhatsApp cerrado, sesión caída…) "
                            "deja de enviar y los números quedan para las demás.",
                            self._opciones("fallos_seguidos", [(n, str(n)) for n in (3, 5, 8, 10)], 100)),
            ]),
            tarjeta(ft.Column([
                ft.Text("Así te protege EnvíaPro", size=14, weight=ft.FontWeight.W_700),
                *[ft.Row([ft.Icon(ft.Icons.CHECK, size=16, color=estilo.VERDE), secundario(t, 12.5, expand=True)],
                         spacing=8, vertical_alignment=ft.CrossAxisAlignment.START) for t in (
                    "En los teléfonos escribe como una persona: abre el chat, espera, escribe letra por letra y "
                    "envía. En las cuentas QR comprueba el número, espera y muestra «escribiendo…» antes de enviar.",
                    "Pausas al azar entre mensajes y descansos largos cada cierto número de envíos.",
                    "Límites por hora y por día para cada cuenta; las cuentas nuevas empiezan con pocos "
                    f"({config.CALENTAMIENTO_BASE} el primer día) y suben solas durante "
                    f"{config.CALENTAMIENTO_DIAS} días.",
                    "Cada mensaje sale distinto (saludo y cierre al azar, {nombre}, variantes).",
                    "Solo envía dentro del horario elegido y nunca repite a quien ya recibió un mensaje hace poco.",
                    "Los números sin la app también cuentan para los límites y llevan su pausa; si son demasiados, "
                    "el envío se pausa para que revises la lista.",
                    "Lee las respuestas: quien responde «NO» o «BAJA» pasa solo a «No contactar».",
                    f"Si detecta una restricción, detiene el envío y deja descansar esa cuenta "
                    f"{config.RESTRICCION_HORAS[0]} horas (más si se repite); después vuelve a calentarla.",
                )]], spacing=8)),
        ], spacing=16)

    def _fijar_nivel(self, clave):
        self._guardar(nivel=clave, **proteccion.parametros_nivel(clave))
        self.app.aviso(f"Protección: {config.NIVELES[clave]['nombre']}.", "ok", duracion=2000)
        self.mostrar("proteccion")

    # ── Horario ──

    def _horario(self):
        aj = self.app.ajustes
        inicio = estilo.campo_hora(aj.get("hora_inicio") or "08:00")
        fin = estilo.campo_hora(aj.get("hora_fin") or "20:00")
        estado = ft.Container()

        def pintar_estado():
            reglas = proteccion.Reglas.desde(self.app.ajustes)
            momento = ahora()
            if not reglas.horario:
                estado.content = aviso_riesgo("medio", "Sin horario: se enviará a cualquier hora, incluso de noche. "
                                                       "Los mensajes de madrugada molestan y generan reportes.")
            elif reglas.en_horario(momento):
                estado.content = estilo.aviso_caja(f"Ahora ({momento:%H:%M}) está dentro del horario: se puede enviar.",
                                                   estilo.VERDE, ft.Icons.CHECK_CIRCLE_OUTLINE)
            else:
                from nucleo.campanas import cuando
                estado.content = estilo.aviso_caja(
                    f"Ahora ({momento:%H:%M}) está fuera del horario. Un envío empezaría "
                    f"{cuando(reglas.proximo_inicio(momento), momento)}.", estilo.AMBAR, ft.Icons.SCHEDULE)
            actualizar(estado)

        async def guardar_horas(_=None):
            if not hora_valida(inicio.value) or not hora_valida(fin.value):
                self.app.aviso("Escribe las horas como 08:00 o 20:30.", "aviso")
                return
            if inicio.value == fin.value:
                self.app.aviso("La hora de inicio y la de fin no pueden ser iguales.", "aviso")
                return
            self._guardar(hora_inicio=inicio.value, hora_fin=fin.value)
            pintar_estado()
            self.app.aviso("Horario guardado.", "ok", duracion=2000)
        inicio.on_blur = guardar_horas
        fin.on_blur = guardar_horas
        inicio.on_submit = guardar_horas
        fin.on_submit = guardar_horas
        pintar_estado()
        return ft.Column([
            _titulo("Horario de envío", "Fuera de este horario los envíos esperan solos y siguen al día siguiente."),
            grupo([
                fila_ajuste(ft.Icons.SCHEDULE, "Enviar solo dentro de un horario",
                            "Nadie quiere recibir publicidad a las 11 de la noche.",
                            self._interruptor("horario_activo", lambda _v: pintar_estado())),
                fila_ajuste(ft.Icons.ACCESS_TIME, "Desde", "Hora en que empiezan los envíos cada día", inicio),
                fila_ajuste(ft.Icons.ACCESS_TIME_FILLED, "Hasta", "Hora en que se detienen", fin),
                fila_ajuste(ft.Icons.WEEKEND_OUTLINED, "Enviar también los domingos", None,
                            self._interruptor("domingos", lambda _v: pintar_estado())),
            ]),
            estado,
        ], spacing=16)

    # ── WhatsApp ──

    def _whatsapp(self):
        aj = self.app.ajustes
        pais = campo(None, aj.get("pais") or "51", ancho=90, max_length=4, prefix="+",
                     input_filter=ft.NumbersOnlyInputFilter())

        async def guardar_pais(_=None):
            valor = (pais.value or "").strip()
            if valor and valor != aj.get("pais"):
                self._guardar(pais=valor)
                self.app.aviso(f"Código de país: +{valor}.", "ok", duracion=2000)
        pais.on_blur = guardar_pais
        pais.on_submit = guardar_pais

        ritmo = aj.get("escritura") if aj.get("escritura") in config.ESCRITURAS else "agil"
        resumen = ft.Column(spacing=12)
        descripcion = secundario(config.ESCRITURAS[ritmo]["descripcion"], 12)

        def pintar_resumen(actualizar_=True):
            a = self.app.ajustes
            reglas = proteccion.Reglas.desde(a)
            trabajo = proteccion.segundos_de_trabajo(a)
            pausa = sum(reglas.espera) / 2
            por_hora = min(reglas.limite_hora, int(3600 / proteccion.segundos_por_mensaje(a)))
            nivel = proteccion.nivel_actual(a)
            nombre_nivel = config.NIVELES[nivel]["nombre"] if nivel in config.NIVELES else "Personalizado"
            humano = a.get("modo") != "enlace"
            tramos = [("Buscar", 8 if humano else 5, estilo.AZUL),
                      ("Pausa de protección", pausa, estilo.CIAN)]
            if humano:
                tramos.append(("Escribir", max(1.0, trabajo - 11), estilo.VIOLETA))
            tramos.append(("Enviar y comprobar", 3, estilo.VERDE))
            total = sum(s for _n, s, _c in tramos)
            barra = ft.Container(ft.Row([ft.Container(bgcolor=c, height=14, expand=max(1, round(1000 * s / total)),
                                                      tooltip=f"{n}: ≈ {s:.0f} s") for n, s, c in tramos],
                                        spacing=2), border_radius=7, clip_behavior=ft.ClipBehavior.ANTI_ALIAS)
            leyenda = ft.Row([ft.Row([estilo.punto(c, 9), secundario(f"{n} ≈ {s:.0f} s", 12)], spacing=6, tight=True)
                              for n, s, c in tramos], spacing=18, wrap=True)

            def dato(valor, texto_, icono, color):
                return ft.Container(ft.Row([estilo.icono_caja(icono, color, 36),
                                            ft.Column([ft.Text(valor, size=18, weight=ft.FontWeight.W_700),
                                                       secundario(texto_, 11.5)], spacing=0, expand=True)],
                                           spacing=10),
                                    padding=12, border_radius=10, bgcolor=ft.Colors.SURFACE_CONTAINER_LOW, expand=True)
            resumen.controls = [tarjeta(ft.Column([
                ft.Row([ft.Column([ft.Text("Así se reparte el tiempo de cada mensaje", size=14,
                                           weight=ft.FontWeight.W_700),
                                   secundario(f"Un mensaje de unas 200 letras, con la protección «{nombre_nivel}».",
                                              12)], spacing=2, expand=True),
                        boton("Cambiar la pausa", ft.Icons.SHIELD_OUTLINED, accion(self.mostrar, "proteccion"),
                              "fantasma")], spacing=10),
                barra,
                leyenda,
                ft.Row([dato(f"≈ {trabajo:.0f} s", "trabajo del teléfono por mensaje", ft.Icons.BOLT, estilo.AZUL),
                        dato(f"{reglas.espera[0]}–{reglas.espera[1]} s", "pausa de protección", ft.Icons.SHIELD_OUTLINED,
                             estilo.CIAN),
                        dato(f"≈ {por_hora}", "mensajes por hora y teléfono", ft.Icons.SPEED, estilo.VERDE)],
                       spacing=10),
                secundario("La pausa entre mensajes es lo que más cuida tu número: el ritmo de escritura solo cambia "
                           "cuánto tarda cada mensaje.", 12),
            ], spacing=14))]
            if actualizar_:
                actualizar(resumen)

        def par(clave_min, clave_max, etiquetas, decimales, al_guardar=None):
            a = estilo.campo_numero(etiquetas[0], aj.get(clave_min), decimales=decimales, ancho=90)
            b = estilo.campo_numero(etiquetas[1], aj.get(clave_max), decimales=decimales, ancho=90)

            async def guardar(_=None):
                va = decimal(a.value, aj.get(clave_min), 1)
                vb = decimal(b.value, aj.get(clave_max), 1)
                if vb < va:
                    va, vb = vb, va
                self._guardar(**{clave_min: va, clave_max: vb})
                if al_guardar:
                    al_guardar()
            for c in (a, b):
                c.on_blur = guardar
                c.on_submit = guardar
            return ft.Row([a, b], spacing=8, tight=True)

        personal = ft.Container(ft.Column([
            estilo.separador(),
            fila_ajuste(ft.Icons.SPEED, "Letras por segundo",
                        "Una persona escribe unas 4 a 8 en el celular; más rápido se nota menos natural.",
                        par("letras_seg_min", "letras_seg_max", ("Mín.", "Máx."), 0, pintar_resumen)),
        ], spacing=0), visible=ritmo == "personalizado")

        def cambiar_ritmo(e):
            clave = e.control.selected[0]
            self._guardar(escritura=clave)
            descripcion.value = config.ESCRITURAS[clave]["descripcion"]
            personal.visible = clave == "personalizado"
            actualizar(descripcion, personal)
            pintar_resumen()

        carga = estilo.campo_numero(None, aj.get("carga_max") or 12, decimales=0, ancho=90)

        async def guardar_carga(_=None):
            valor = min(60, max(3, entero(carga.value, 12)))
            carga.value = str(valor)
            self._guardar(carga_max=valor)
            actualizar(carga)
        carga.on_blur = guardar_carga
        carga.on_submit = guardar_carga

        async def cambiar_modo(e):
            self._guardar(modo=e.control.value)
            pintar_resumen()
        pintar_resumen(actualizar_=False)
        return ft.Column([
            _titulo("WhatsApp", "Qué app usar en los teléfonos y cómo se envía cada mensaje."),
            grupo([
                fila_ajuste(ft.Icons.STOREFRONT_OUTLINED, "Aplicación",
                            "La que tiene la sesión del número que enviará en todos los teléfonos.",
                            estilo.segmentos([(k, v[0]) for k, v in config.WA_APPS.items()],
                                             aj.get("wa_app") or "business",
                                             lambda e: self._guardar(wa_app=e.control.selected[0]))),
                fila_ajuste(ft.Icons.FLAG_OUTLINED, "Código de país",
                            "Se agrega a los números que no lo traen (9 dígitos en Perú).", pais),
            ]),
            tarjeta(ft.Column([
                ft.Text("Forma de envío por defecto", size=14, weight=ft.FontWeight.W_700),
                ft.RadioGroup(value=aj.get("modo") or "humano", on_change=cambiar_modo, content=ft.Column([
                    ft.Column([ft.Radio(value=k, label=v[0]), ft.Container(secundario(v[1], 12),
                                                                           padding=ft.Padding.only(left=40))],
                              spacing=0) for k, v in config.MODOS.items()], spacing=10)),
                secundario("Los mensajes con imagen se envían siempre compartiendo la foto a WhatsApp.", 12),
            ], spacing=10)),
            _titulo("Tiempos de cada mensaje",
                    "Cuánto tarda el teléfono en buscar a la persona, escribir y enviar. Cada paso sigue apenas el "
                    "teléfono está listo."),
            grupo([
                ft.Column([
                    fila_ajuste(ft.Icons.KEYBOARD_OUTLINED, "Ritmo de escritura (en «Como una persona»)", descripcion,
                                estilo.segmentos([(k, v["nombre"]) for k, v in config.ESCRITURAS.items()], ritmo,
                                                 cambiar_ritmo)),
                    personal,
                ], spacing=0),
                fila_ajuste(ft.Icons.HOURGLASS_TOP, "Espera máxima a que abra el chat (segundos)",
                            "No es una espera fija: sigue apenas el chat abre. Súbela solo si los teléfonos son "
                            "lentos o la señal es débil.", carga),
            ]),
            resumen,
        ], spacing=16)

    # ── Mensajes ──

    def _mensajes(self):
        aj = self.app.ajustes
        saludos = campo("Saludos (uno por línea)", "\n".join(aj.get("saludos") or config.SALUDOS), multiline=True,
                        min_lines=8, max_lines=14, text_size=12.5, expand=True)
        cierres = campo("Cierres (uno por línea)", "\n".join(aj.get("cierres") or config.CIERRES), multiline=True,
                        min_lines=8, max_lines=14, text_size=12.5, expand=True)
        baja = campo("Texto para darse de baja", aj.get("baja_texto") or config.AJUSTES_DEFECTO["baja_texto"],
                     max_length=160, expand=True)

        def guardar():
            lineas = lambda c: [l.strip() for l in (c.value or "").splitlines() if l.strip()]   # noqa: E731
            self._guardar(saludos=lineas(saludos) or config.SALUDOS, cierres=lineas(cierres) or config.CIERRES,
                          baja_texto=(baja.value or "").strip() or config.AJUSTES_DEFECTO["baja_texto"])
            self.app.aviso("Textos guardados. Se usarán en las próximas campañas.", "ok")

        def restaurar():
            saludos.value = "\n".join(config.SALUDOS)
            cierres.value = "\n".join(config.CIERRES)
            actualizar(saludos, cierres)
        return ft.Column([
            _titulo("Mensajes", "Textos por defecto de las campañas nuevas y reglas para no insistir."),
            grupo([
                fila_ajuste(ft.Icons.HISTORY, "No volver a escribir a quien recibió un mensaje hace poco",
                            "Al preparar una campaña se separan esos números (puedes incluirlos igual).",
                            self._opciones("no_repetir_dias", [(0, "Desactivado"), (3, "3 días"), (7, "7 días"),
                                                               (15, "15 días"), (30, "30 días")], 150)),
                fila_ajuste(ft.Icons.SHUFFLE, "Variar cada mensaje con saludo y cierre al azar",
                            "Muy recomendado: WhatsApp detecta los mensajes idénticos enviados en masa.",
                            self._interruptor("variar")),
                fila_ajuste(ft.Icons.EXIT_TO_APP, "Agregar el texto para darse de baja",
                            "Valor inicial en las campañas nuevas. Lo que pasa con las respuestas se ajusta en "
                            "«Respuestas y bajas».", self._interruptor("baja_activa")),
            ]),
            tarjeta(ft.Column([
                ft.Row([saludos, cierres], spacing=12, vertical_alignment=ft.CrossAxisAlignment.START),
                secundario("En los saludos puedes usar {saludo} (buenos días / tardes / noches) y {nombre}.", 12),
                ft.Row([baja]),
                ft.Row([boton("Restaurar los de fábrica", ft.Icons.RESTART_ALT, accion(restaurar), "fantasma"),
                        ft.Container(expand=True),
                        boton("Guardar textos", ft.Icons.SAVE_OUTLINED, accion(guardar), "primario")]),
            ], spacing=12)),
        ], spacing=16)

    # ── Cuentas QR y Telegram ──

    def _cuentas(self):
        app = self.app
        aj = app.ajustes
        cuentas = app.db.telefonos()
        por_tipo = {t: sum(1 for c in cuentas if (c.get("tipo") or "android") == t) for t in config.TIPOS_CUENTA}
        api_id = campo("api_id", str(aj.get("tg_api_id") or ""), ancho=160, max_length=12,
                       input_filter=ft.NumbersOnlyInputFilter())
        api_hash = campo("api_hash", str(aj.get("tg_api_hash") or ""), expand=True, max_length=64, contrasena=True)
        estado_tg = ft.Container()
        modulos = ft.Column(spacing=8)

        def pintar_tg(actualizar_=True):
            listo = bool(str(self.app.ajustes.get("tg_api_id") or "").strip() and
                         str(self.app.ajustes.get("tg_api_hash") or "").strip())
            estado_tg.content = (estilo.insignia("Configuradas", estilo.VERDE, ft.Icons.CHECK_CIRCLE) if listo else
                                 estilo.insignia("Faltan", estilo.AMBAR, ft.Icons.INFO_OUTLINE))
            if actualizar_:
                actualizar(estado_tg)

        def guardar_tg():
            id_ = (api_id.value or "").strip()
            hash_ = (api_hash.value or "").strip()
            if (id_ or hash_) and (not id_.isdigit() or len(hash_) < 16):
                app.aviso("El api_id son solo números y el api_hash es un texto largo de letras y números.", "aviso")
                return
            self._guardar(tg_api_id=id_, tg_api_hash=hash_)
            pintar_tg()
            app.aviso("Credenciales de Telegram guardadas." if id_ else "Credenciales de Telegram borradas.", "ok")

        def comprobar():
            modulos.controls = [ft.Row([estilo.girando(16), secundario("Comprobando… (la primera vez tarda unos "
                                                                       "segundos)", 12.5)], spacing=10)]
            actualizar(modulos)

            def trabajo():
                return {t: modulo_disponible(t) for t in ("wa_qr", "telegram")}

            def listo(resultado):
                modulos.controls = [ft.Row([
                    ft.Icon(ft.Icons.CHECK_CIRCLE if ok else ft.Icons.CANCEL, size=18,
                            color=estilo.VERDE if ok else estilo.ROJO),
                    ft.Column([ft.Text(config.TIPOS_CUENTA[t]["nombre"], size=13),
                               *([secundario(falta, 11.5)] if falta else [])], spacing=0, expand=True)],
                    spacing=10, vertical_alignment=ft.CrossAxisAlignment.START) for t, (ok, falta) in resultado.items()]
                actualizar(modulos)
            app.en_segundo_plano(trabajo, listo)
        modulos.controls = [secundario("Revisa que esta instalación pueda vincular cuentas.", 12.5)]
        pintar_tg(actualizar_=False)

        def dato(tipo):
            info = config.TIPOS_CUENTA[tipo]
            return ft.Container(ft.Row([
                estilo.icono_caja(ICONO_TIPO[tipo], COLOR_TIPO[tipo], 36),
                ft.Column([ft.Text(str(por_tipo.get(tipo, 0)), size=18, weight=ft.FontWeight.W_700),
                           secundario(info["nombre"], 11.5)], spacing=0, expand=True)], spacing=10),
                padding=12, border_radius=10, bgcolor=ft.Colors.SURFACE_CONTAINER_LOW, expand=True)

        return ft.Column([
            ft.Row([_titulo("Cuentas vinculadas con QR y Telegram",
                            "Envían sin teléfono conectado a la PC: la sesión queda guardada en esta computadora, "
                            "igual que WhatsApp Web."), ft.Container(expand=True),
                    boton("Ir a Cuentas", ft.Icons.DEVICES, accion(app.ir, "telefonos"), "secundario")],
                   vertical_alignment=ft.CrossAxisAlignment.START),
            ft.Row([dato(t) for t in config.TIPOS_CUENTA], spacing=10),
            grupo([
                fila_ajuste(ft.Icons.MORE_HORIZ, "Mostrar «escribiendo…» antes de cada mensaje",
                            "La persona ve que estás escribiendo unos segundos, como en una conversación normal. "
                            "Hace cada envío un poco más lento y mucho más natural.",
                            self._interruptor("qr_escribiendo")),
            ]),
            tarjeta(ft.Column([
                ft.Row([ft.Text("Credenciales de Telegram", size=14, weight=ft.FontWeight.W_700),
                        ft.Container(expand=True), estado_tg]),
                secundario("Telegram pide que cada programa use credenciales propias. Son gratis y se sacan una sola "
                           "vez: entra a my.telegram.org con tu número, abre «API development tools», crea una "
                           "aplicación (cualquier nombre) y copia aquí el «App api_id» y el «App api_hash».", 12.5),
                ft.Row([api_id, api_hash,
                        boton("Guardar", ft.Icons.SAVE_OUTLINED, accion(guardar_tg), "primario")], spacing=8),
                estilo.aviso_caja("Se guardan solo en esta PC. No las compartas: con ellas se puede usar tu cuenta.",
                                  estilo.AMBAR, ft.Icons.LOCK_OUTLINE, 12),
            ], spacing=10)),
            tarjeta(ft.Column([
                ft.Row([ft.Text("Componentes", size=14, weight=ft.FontWeight.W_700), ft.Container(expand=True),
                        boton("Comprobar", ft.Icons.FACT_CHECK_OUTLINED, accion(comprobar), "fantasma", alto=32)]),
                modulos,
                secundario(f"Las sesiones se guardan en {config.SESIONES_DIR}. Quien tenga esos archivos puede usar "
                           "tus cuentas: no los copies a otras PCs. Al quitar una cuenta en «Cuentas» se cierra la "
                           "sesión en el teléfono y se borran.", 11.5, selectable=True),
            ], spacing=10)),
            tarjeta(ft.Column([
                ft.Text("Buenas prácticas", size=14, weight=ft.FontWeight.W_700),
                *[ft.Row([ft.Icon(ft.Icons.CHECK, size=16, color=estilo.VERDE), secundario(t, 12.5, expand=True)],
                         spacing=8, vertical_alignment=ft.CrossAxisAlignment.START) for t in (
                    "Escribe solo a personas que te dieron su número o ya son clientes: los reportes son lo que más "
                    "bloquea, sin importar la forma de envío.",
                    "Usa una cuenta con nombre y foto de tu negocio. Un perfil vacío genera desconfianza y reportes.",
                    "Deja que cada cuenta nueva se caliente: unos días de pocos mensajes antes de una campaña grande.",
                    "Telegram limita mucho escribir a desconocidos: si la cuenta queda limitada, espera y revisa con "
                    "@SpamBot dentro de Telegram.",
                )]], spacing=8)),
        ], spacing=16)

    # ── Respuestas y bajas ──

    def _respuestas(self):
        app = self.app
        aj = app.ajustes
        palabras = campo("Palabras que cuentan como baja (separadas por coma)",
                         ", ".join(aj.get("baja_palabras") or config.BAJA_PALABRAS), multiline=True, min_lines=2,
                         max_lines=4, text_size=12.5, expand=True)
        desde = ahora().replace(hour=0, minute=0, second=0, microsecond=0)
        hoy = app.db.respuestas_desde(desde)
        bajas_hoy = app.db.respuestas_desde(desde, solo_bajas=True)

        def guardar():
            lista = [p.strip().lower() for p in (palabras.value or "").replace("\n", ",").split(",") if p.strip()]
            self._guardar(baja_palabras=lista or config.BAJA_PALABRAS)
            app.aviso("Palabras guardadas.", "ok", duracion=2000)

        def restaurar():
            palabras.value = ", ".join(config.BAJA_PALABRAS)
            actualizar(palabras)
            guardar()
        return ft.Column([
            ft.Row([_titulo("Respuestas y bajas",
                            "EnvíaPro lee lo que responden a tus campañas y respeta a quien no quiere recibir más."),
                    ft.Container(expand=True),
                    boton("Ver respuestas", ft.Icons.REPLY_ALL, accion(app.ir, "contactos"), "secundario")],
                   vertical_alignment=ft.CrossAxisAlignment.START),
            ft.Row([estilo.kpi("Respuestas hoy", f"{hoy:,}", ft.Icons.REPLY, estilo.AZUL),
                    estilo.kpi("Bajas hoy", f"{bajas_hoy:,}", ft.Icons.PERSON_REMOVE_OUTLINED, estilo.ROJO)],
                   spacing=12),
            grupo([
                fila_ajuste(ft.Icons.EXIT_TO_APP, "Agregar el texto para darse de baja",
                            "Valor inicial en las campañas nuevas. Quien no tiene cómo salirse de la lista, reporta "
                            "el número.", self._interruptor("baja_activa")),
                fila_ajuste(ft.Icons.PERSON_REMOVE_OUTLINED, "Dar de baja sola a quien responde «NO»",
                            "Pasa el número a «No contactar» y lo quita de las campañas pendientes. En las cuentas "
                            "QR y Telegram las respuestas llegan al momento; en los teléfonos Android se leen de las "
                            "notificaciones y de la lista de chats.", self._interruptor("baja_auto")),
            ]),
            tarjeta(ft.Column([
                ft.Row([palabras]),
                secundario("Cuenta como baja una respuesta que es solo una de estas palabras (o casi), y frases como "
                           "«no me escriban más» o «quítenme de la lista». «No me llegó el precio» no cuenta.", 12),
                ft.Row([boton("Restaurar las de fábrica", ft.Icons.RESTART_ALT, accion(restaurar), "fantasma"),
                        ft.Container(expand=True),
                        boton("Guardar palabras", ft.Icons.SAVE_OUTLINED, accion(guardar), "primario")]),
            ], spacing=10)),
            estilo.aviso_caja("Solo se guardan las respuestas de números a los que les escribiste desde EnvíaPro: tus "
                              "chats personales no se leen ni se guardan.", estilo.AZUL, ft.Icons.PRIVACY_TIP_OUTLINED,
                              12.5),
        ], spacing=16)

    # ── Herramientas ──

    def _herramientas(self):
        app = self.app
        estado_adb = ft.Column(spacing=4)
        progreso = ft.ProgressBar(value=0, visible=False, bar_height=6, border_radius=3)
        boton_adb = boton("Descargar ADB" if not app.adb.ruta else "Volver a descargar", ft.Icons.DOWNLOAD,
                          accion(lambda: descargar()), "primario" if not app.adb.ruta else "secundario")
        estado_scrcpy = ft.Column(spacing=4)
        boton_scrcpy = boton("Instalar scrcpy", ft.Icons.DOWNLOAD, accion(lambda: instalar_scrcpy()))

        def pintar():
            if app.adb.ruta:
                estado_adb.controls = [estilo.insignia("Instalado", estilo.VERDE, ft.Icons.CHECK_CIRCLE),
                                       secundario(app.adb.ruta, 11.5, selectable=True)]
            else:
                estado_adb.controls = [estilo.insignia("No instalado", estilo.ROJO, ft.Icons.CANCEL),
                                       secundario("Sin ADB no se puede conectar ningún teléfono.", 12)]
            if app.scrcpy:
                estado_scrcpy.controls = [estilo.insignia("Instalado", estilo.VERDE, ft.Icons.CHECK_CIRCLE),
                                          secundario(app.scrcpy, 11.5, selectable=True)]
                boton_scrcpy.visible = False
            else:
                estado_scrcpy.controls = [estilo.insignia("Opcional", estilo.GRIS)]
            actualizar(estado_adb, estado_scrcpy, boton_scrcpy)

        def descargar():
            boton_adb.disabled = True
            progreso.visible, progreso.value = True, 0
            actualizar(boton_adb, progreso)

            def avance(fraccion):
                def poner():
                    progreso.value = fraccion
                    actualizar(progreso)
                app.despachar(poner)

            def listo(ruta):
                progreso.visible = False
                boton_adb.disabled = False
                app.usar_adb(ruta)
                app.aviso("ADB instalado. Ya puedes conectar tus teléfonos.", "ok")
                app.arrancar_ciclo()
                pintar()
                actualizar(progreso, boton_adb)

            def fallo(error):
                progreso.visible = False
                boton_adb.disabled = False
                actualizar(progreso, boton_adb)
                app.aviso(f"No se pudo descargar ADB: {error}. Revisa tu conexión a internet.", "error",
                          duracion=8000)
            app.en_segundo_plano(lambda: herramientas.descargar_adb(avance), listo, fallo)

        async def elegir_adb():
            ruta = await app.elegir_archivo("Elige adb.exe", ["exe"])
            if ruta:
                if os.path.basename(ruta).lower() != "adb.exe":
                    app.aviso("Elige el archivo adb.exe.", "aviso")
                    return
                app.usar_adb(ruta)
                app.arrancar_ciclo()
                pintar()

        def instalar_scrcpy():
            boton_scrcpy.disabled = True
            boton_scrcpy.content = "Instalando… (puede tardar)"
            actualizar(boton_scrcpy)

            def listo(resultado):
                ok, texto_ = resultado
                app.scrcpy = herramientas.buscar("scrcpy")
                if app.scrcpy:
                    self._guardar(scrcpy=app.scrcpy)
                boton_scrcpy.disabled = False
                boton_scrcpy.content = "Instalar scrcpy"
                app.aviso("scrcpy instalado." if app.scrcpy else f"No se pudo instalar scrcpy: {texto_}",
                          "ok" if app.scrcpy else "aviso", duracion=7000)
                pintar()
            app.en_segundo_plano(herramientas.instalar_scrcpy, listo)
        pintar()
        teclado = os.path.isfile(config.ADBKB_APK)
        return ft.Column([
            _titulo("Herramientas", "Programas que EnvíaPro usa para hablar con los teléfonos."),
            tarjeta(ft.Column([
                ft.Row([estilo.icono_caja(ft.Icons.USB, Marca.primario, 40),
                        ft.Column([ft.Text("ADB (Android Debug Bridge)", size=14, weight=ft.FontWeight.W_700),
                                   secundario("Obligatorio. Es la herramienta oficial de Google para conectar la PC con "
                                              "teléfonos Android. Se descarga del sitio oficial (unos 7 MB).", 12)],
                                  spacing=2, expand=True)], spacing=14,
                       vertical_alignment=ft.CrossAxisAlignment.START),
                estado_adb, progreso,
                ft.Row([boton_adb, boton("Elegir adb.exe…", ft.Icons.FOLDER_OPEN, tarea(elegir_adb), "fantasma")],
                       spacing=8),
            ], spacing=12)),
            tarjeta(ft.Column([
                ft.Row([estilo.icono_caja(ft.Icons.SCREEN_SHARE_OUTLINED, estilo.VIOLETA, 40),
                        ft.Column([ft.Text("scrcpy", size=14, weight=ft.FontWeight.W_700),
                                   secundario("Opcional. Muestra la pantalla del teléfono en grande y permite usarlo con "
                                              "el mouse y el teclado de la PC.", 12)], spacing=2, expand=True)],
                       spacing=14, vertical_alignment=ft.CrossAxisAlignment.START),
                estado_scrcpy, ft.Row([boton_scrcpy]),
            ], spacing=12)),
            tarjeta(ft.Row([estilo.icono_caja(ft.Icons.KEYBOARD_OUTLINED, estilo.CIAN, 40),
                            ft.Column([ft.Text("Teclado ADB", size=14, weight=ft.FontWeight.W_700),
                                       secundario("Permite escribir tildes y emojis. Se instala solo en cada teléfono "
                                                  "y, al terminar, se vuelve a poner el teclado normal.", 12)],
                                      spacing=2, expand=True),
                            estilo.insignia("Incluido" if teclado else "Falta el archivo",
                                            estilo.VERDE if teclado else estilo.ROJO)], spacing=14)),
        ], spacing=16)

    # ── Apariencia ──

    def _apariencia(self):
        aj = self.app.ajustes

        def color(valor):
            self.db.guardar_ajustes(color=valor)
            self.app.aplicar_marca()
        return ft.Column([
            _titulo("Apariencia"),
            grupo([
                fila_ajuste(ft.Icons.DARK_MODE_OUTLINED, "Tema", None,
                            estilo.segmentos([("light", "Claro"), ("dark", "Oscuro")], aj.get("tema") or "light",
                                             self._cambiar_tema, iconos={"light": ft.Icons.LIGHT_MODE_OUTLINED,
                                                                         "dark": ft.Icons.DARK_MODE_OUTLINED})),
            ]),
            tarjeta(ft.Column([ft.Text("Color principal", size=14, weight=ft.FontWeight.W_700),
                               SelectorColor(aj.get("color") or config.AJUSTES_DEFECTO["color"], color).control],
                              spacing=12)),
        ], spacing=16)

    def _cambiar_tema(self, e):
        self.db.guardar_ajustes(tema=e.control.selected[0])
        self.app.aplicar_marca()

    # ── Datos y guías ──

    def _datos(self):
        app = self.app

        async def importar():
            await app.importar_anterior()

        def reiniciar_guias():
            app.guia.reiniciar()
            app.aviso("Las guías se mostrarán otra vez al entrar a cada pantalla.", "ok")

        return ft.Column([
            _titulo("Datos y guías"),
            grupo([
                fila_ajuste(ft.Icons.FOLDER_OPEN, "Carpeta de datos",
                            secundario(config.DATOS_DIR, 12, selectable=True),
                            boton("Abrir", ft.Icons.OPEN_IN_NEW, accion(app.abrir, config.DATOS_DIR), "fantasma")),
                fila_ajuste(ft.Icons.DRIVE_FILE_MOVE_OUTLINED, "Importar del programa anterior",
                            "Elige su config_telefono.json: trae los teléfonos, los saludos y cierres, el país y los "
                            "números que quedaron pendientes.",
                            boton("Importar…", ft.Icons.UPLOAD_FILE, tarea(importar))),
            ]),
            grupo([
                fila_ajuste(ft.Icons.TIPS_AND_UPDATES_OUTLINED, "Mostrar la guía al entrar a una pantalla nueva",
                            None, ft.Switch(value=app.guia.automaticas(),
                                            on_change=con_evento(lambda e: app.guia.fijar_automaticas(
                                                e.control.value)))),
                fila_ajuste(ft.Icons.RESTART_ALT, "Volver a ver todas las guías", None,
                            boton("Reiniciar guías", on_click=accion(reiniciar_guias), tipo="fantasma")),
            ]),
        ], spacing=16)

    # ── Acerca de ──

    def _acerca(self):
        return tarjeta(ft.Column([
            ft.Row([ft.Image(src="icon.png", width=64, height=64),
                    ft.Column([ft.Text(f"{config.APP_NOMBRE} {config.APP_VERSION}", size=20,
                                       weight=ft.FontWeight.W_700),
                               secundario(f"{config.APP_DESCRIPCION} · {config.EDITOR}", 13)], spacing=2)], spacing=16),
            secundario("Envía campañas de WhatsApp desde uno o varios teléfonos Android conectados por cable o WiFi, "
                       "con un ritmo humano, límites por número, horario y variación de mensajes para cuidar tus "
                       "cuentas. Los envíos se pueden pausar y continúan donde quedaron.", 12.5),
            estilo.aviso_caja("Usa EnvíaPro con personas que aceptaron recibir tus mensajes. WhatsApp puede restringir "
                              "o bloquear números que envían mensajes no deseados; ninguna herramienta puede evitarlo "
                              "del todo. El uso responsable es tu mejor protección.", estilo.AMBAR,
                              ft.Icons.WARNING_AMBER_ROUNDED),
            secundario(f"Datos: {config.DATOS_DIR} · Registro de eventos: {config.REGISTRO_PATH}", 12,
                       selectable=True),
            secundario("Atajos: Ctrl+N nueva campaña · F11 pantalla completa. La guía de cada pantalla está en el menú Ayuda.", 12),
        ], spacing=12))
