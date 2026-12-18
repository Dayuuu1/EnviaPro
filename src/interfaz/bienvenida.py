"""Primer arranque: deja todo listo en cuatro pasos.

1. Herramientas: descarga ADB (o importa la configuración del programa anterior). Quien solo usará cuentas
   vinculadas con QR o Telegram puede saltarlo: no necesita ADB ni el paso del teléfono.
2. Teléfono: cómo activar la depuración USB, detección en vivo y conexión por WiFi.
3. WhatsApp: qué app se usa, el código de país y la preparación de los teléfonos (teclado ADB).
4. Protección: nivel, horario y el compromiso de uso responsable.
"""

import asyncio
import os

import flet as ft

from nucleo import config, herramientas, proteccion, reportes
from nucleo.utils import hora_valida, plural

from . import estilo
from .estilo import Marca, accion, actualizar, boton, campo, secundario, tarea, tarjeta

PASOS = [("Herramientas", ft.Icons.BUILD_OUTLINED), ("Teléfono", ft.Icons.PHONE_ANDROID),
         ("WhatsApp", ft.Icons.CHAT_OUTLINED), ("Protección", ft.Icons.SHIELD_OUTLINED)]
ICONOS_NIVEL = {"seguro": ft.Icons.SHIELD, "equilibrado": ft.Icons.BALANCE, "rapido": ft.Icons.BOLT}
COLOR_RIESGO = {"mínimo": estilo.VERDE, "bajo": estilo.VERDE, "medio": estilo.AMBAR, "alto": estilo.ROJO}


class Bienvenida:
    def __init__(self, app):
        self.app = app
        self.paso = 0
        aj = app.ajustes
        self.wa_app = aj.get("wa_app") or "business"
        self.nivel = proteccion.nivel_actual(aj) if proteccion.nivel_actual(aj) in config.NIVELES else "seguro"
        self.solo_qr = False             # no usará teléfonos por ADB: solo cuentas vinculadas con QR o Telegram
        self.pais = campo("Código de país", aj.get("pais") or "51", ancho=150, max_length=4, prefix="+",
                          input_filter=ft.NumbersOnlyInputFilter())
        self.hora_inicio = estilo.campo_hora(aj.get("hora_inicio") or "08:00")
        self.hora_fin = estilo.campo_hora(aj.get("hora_fin") or "20:00")
        self.domingos = ft.Switch(label="Enviar también los domingos", value=bool(aj.get("domingos")))
        self.compromiso = ft.Checkbox(label="Enviaré mensajes solo a personas que me dieron su número o aceptaron "
                                            "recibirlos, y respetaré a quien pida no recibir más.", value=False)
        self.estado_adb = ft.Column(spacing=8)
        self.progreso = ft.ProgressBar(value=0, visible=False, bar_height=6, border_radius=3)
        self.estado_telefonos = ft.Column(spacing=8)
        self.revision_wa = ft.Column(spacing=8)
        self.importado = None
        self._vigilando = False
        self.error = ft.Text("", color=estilo.ROJO, size=12.5, visible=False)
        self.cuerpo = ft.Container(expand=True)
        self.indicador = ft.Row(spacing=0)
        self.botones = ft.Row(spacing=10, alignment=ft.MainAxisAlignment.END)
        caja = ft.Container(
            ft.Column([
                ft.Row([ft.Image(src="icon.png", width=46, height=46),
                        ft.Column([ft.Text(f"Bienvenido a {config.APP_NOMBRE}", size=22, weight=ft.FontWeight.W_700),
                                   secundario("Envía campañas de WhatsApp y Telegram desde tus teléfonos Android o "
                                              "tus cuentas vinculadas con QR, cuidando tus números. Déjalo listo en "
                                              "cuatro pasos; todo se puede cambiar después en Ajustes.", 13)],
                                  spacing=2, expand=True)], spacing=14),
                ft.Container(self.indicador, padding=ft.Padding.symmetric(vertical=12)),
                self.cuerpo, self.error, self.botones,
            ], spacing=10, expand=True),
            width=920, height=680, padding=32, bgcolor=ft.Colors.SURFACE, border_radius=18,
            shadow=ft.BoxShadow(blur_radius=40, spread_radius=-10, color=ft.Colors.with_opacity(0.25, "#0F172A")))
        self.control = ft.Container(
            ft.Column([caja], horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                      alignment=ft.MainAxisAlignment.CENTER, scroll=ft.ScrollMode.AUTO),
            expand=True, alignment=ft.Alignment.CENTER,
            gradient=ft.LinearGradient(begin=ft.Alignment.TOP_LEFT, end=ft.Alignment.BOTTOM_RIGHT,
                                       colors=["#E0E7FF", "#F8FAFC", "#DCFCE7"]))
        self._pintar()

    # ── Pasos ──

    def _pintar(self):
        self.indicador.controls = []
        for i, (nombre, icono) in enumerate(PASOS):
            hecho, actual = i < self.paso, i == self.paso
            color = Marca.primario if (hecho or actual) else ft.Colors.OUTLINE
            self.indicador.controls.append(ft.Row([
                ft.Container(width=30, height=30, border_radius=15, alignment=ft.Alignment.CENTER,
                             bgcolor=Marca.boton if (hecho or actual) else ft.Colors.SURFACE_CONTAINER,
                             content=ft.Icon(ft.Icons.CHECK if hecho else icono, size=16,
                                             color="#FFFFFF" if (hecho or actual) else ft.Colors.ON_SURFACE_VARIANT)),
                ft.Text(nombre, size=13, weight=ft.FontWeight.W_600 if actual else None,
                        color=ft.Colors.ON_SURFACE if actual else ft.Colors.ON_SURFACE_VARIANT)], spacing=8))
            if i < len(PASOS) - 1:
                self.indicador.controls.append(ft.Container(height=2, width=60, bgcolor=color,
                                                            margin=ft.Margin.symmetric(horizontal=10)))
        self.cuerpo.content = [self._paso_herramientas, self._paso_telefono, self._paso_whatsapp,
                               self._paso_proteccion][self.paso]()
        atras = boton("Atrás", on_click=accion(self._mover, -1), tipo="fantasma") if self.paso else ft.Container()
        ultimo = self.paso == len(PASOS) - 1
        extra = []
        if self.paso == 0 and not self.app.adb.disponible:
            extra = [boton("Solo usaré cuentas QR o Telegram", ft.Icons.QR_CODE_2, accion(self._solo_qr), "fantasma")]
        if self.paso == 1:
            extra = [boton("Lo haré después", on_click=accion(self._mover, 1), tipo="fantasma")]
        self.botones.controls = [atras, ft.Container(expand=True), *extra,
                                 boton("Empezar" if ultimo else "Continuar",
                                       ft.Icons.CHECK if ultimo else ft.Icons.ARROW_FORWARD,
                                       accion(self._finalizar) if ultimo else accion(self._mover, 1), "primario")]
        self.error.visible = False
        actualizar(self.control)
        if self.paso == 1:
            self._vigilar()

    def _error(self, texto_):
        self.error.value, self.error.visible = texto_, True
        actualizar(self.error)

    def _validar(self):
        if self.paso == 0 and not self.app.adb.disponible and not self.solo_qr:
            return ("Descarga ADB (o elige tu adb.exe) para continuar: sin él no se pueden conectar los teléfonos. "
                    "Si solo usarás cuentas vinculadas con QR o Telegram, pulsa «Solo usaré cuentas QR o Telegram».")
        if self.paso == 2:
            pais = (self.pais.value or "").strip()
            if not pais:
                return "Escribe el código de país (51 para Perú)."
        if self.paso == 3:
            if not hora_valida(self.hora_inicio.value) or not hora_valida(self.hora_fin.value):
                return "Escribe las horas como 08:00 o 20:30."
            if self.hora_inicio.value == self.hora_fin.value:
                return "La hora de inicio y la de fin no pueden ser iguales."
            if not self.compromiso.value:
                return "Marca el compromiso de uso responsable para empezar."
        return None

    def _mover(self, delta):
        if delta > 0 and (problema := self._validar()):
            self._error(problema)
            return
        self.paso += delta
        if self.paso == 1 and self.solo_qr:        # sin ADB no hay teléfono que conectar
            self.paso += delta
        self.paso = max(0, self.paso)
        self._pintar()

    def _solo_qr(self):
        self.solo_qr = True
        self._mover(1)

    # ── 1. Herramientas ──

    def _paso_herramientas(self):
        self._pintar_adb(actualizar_=False)
        return ft.Column([
            tarjeta(ft.Column([
                ft.Row([estilo.icono_caja(ft.Icons.USB, Marca.primario, 44),
                        ft.Column([ft.Text("ADB: la herramienta que conecta la PC con tus teléfonos", size=15,
                                           weight=ft.FontWeight.W_700),
                                   secundario("Es la herramienta oficial de Google para Android. Se descarga una sola "
                                              "vez (unos 7 MB) y no necesita permisos de administrador.", 12.5)],
                                  spacing=2, expand=True)], spacing=14),
                self.estado_adb, self.progreso,
            ], spacing=14)),
            tarjeta(ft.Row([
                estilo.icono_caja(ft.Icons.DRIVE_FILE_MOVE_OUTLINED, estilo.VIOLETA, 40),
                ft.Column([ft.Text("¿Usabas el programa anterior de envíos?", size=14, weight=ft.FontWeight.W_600),
                           secundario("Importa su config_telefono.json: trae los teléfonos, los saludos y cierres, el "
                                      "país y los números que quedaron pendientes.", 12)], spacing=2, expand=True),
                boton("Importar…", ft.Icons.UPLOAD_FILE, tarea(self._importar)),
            ], spacing=14)),
        ], spacing=14, scroll=ft.ScrollMode.AUTO)

    def _pintar_adb(self, actualizar_=True):
        app = self.app
        if app.adb.disponible:
            self.estado_adb.controls = [
                estilo.aviso_caja(f"ADB está listo ({app.adb.ruta}).", estilo.VERDE, ft.Icons.CHECK_CIRCLE_OUTLINE)]
        else:
            self.estado_adb.controls = [ft.Row([
                boton("Descargar ADB", ft.Icons.DOWNLOAD, accion(self._descargar_adb), "primario"),
                boton("Ya lo tengo: elegir adb.exe…", ft.Icons.FOLDER_OPEN, tarea(self._elegir_adb), "fantasma"),
            ], spacing=8)]
        if actualizar_:
            actualizar(self.estado_adb)

    def _descargar_adb(self):
        app = self.app
        self.progreso.visible, self.progreso.value = True, 0
        self.estado_adb.controls = [ft.Row([estilo.girando(16), secundario("Descargando ADB…", 13)], spacing=10)]
        actualizar(self.progreso, self.estado_adb)

        def avance(fraccion):
            def poner():
                self.progreso.value = fraccion
                actualizar(self.progreso)
            app.despachar(poner)

        def listo(ruta):
            self.progreso.visible = False
            app.usar_adb(ruta)
            self._pintar_adb()
            actualizar(self.progreso)
            app.aviso("ADB instalado.", "ok")

        def fallo(error):
            self.progreso.visible = False
            actualizar(self.progreso)
            self._pintar_adb()
            self._error(f"No se pudo descargar ADB: {error}. Revisa la conexión a internet y vuelve a intentar.")
        app.en_segundo_plano(lambda: herramientas.descargar_adb(avance), listo, fallo)

    async def _elegir_adb(self):
        ruta = await self.app.elegir_archivo("Elige adb.exe", ["exe"])
        if ruta and os.path.basename(ruta).lower() == "adb.exe":
            self.app.usar_adb(ruta)
            self._pintar_adb()
        elif ruta:
            self._error("Elige el archivo adb.exe.")

    async def _importar(self):
        app = self.app
        ruta = await app.elegir_archivo("config_telefono.json del programa anterior", ["json"])
        if not ruta:
            return
        try:
            resumen = reportes.importar_configuracion_anterior(app.db, ruta)
        except Exception as e:
            self._error(f"No se pudo leer el archivo: {e}")
            return
        app.recargar_ajustes()
        aj = app.ajustes
        self.wa_app = aj.get("wa_app") or self.wa_app
        self.pais.value = aj.get("pais") or self.pais.value
        self.importado = resumen
        texto_ = (f"Se importó: {plural(resumen['telefonos'], 'teléfono')}, {plural(resumen['saludos'], 'saludo')} y "
                  f"{plural(resumen['cierres'], 'cierre')}.")
        if resumen["pendientes"]:
            texto_ += f" Al terminar podrás crear una campaña con los {len(resumen['pendientes'])} números pendientes."
        app.aviso(texto_, "ok", duracion=8000)
        if app.adb.disponible:
            app.refrescar_telefonos()

    # ── 2. Teléfono ──

    def _paso_telefono(self):
        def paso(numero, titulo_, texto_):
            return ft.Row([
                ft.Container(ft.Text(str(numero), size=13, weight=ft.FontWeight.W_700, color="#FFFFFF"), width=26,
                             height=26, border_radius=13, bgcolor=Marca.boton, alignment=ft.Alignment.CENTER),
                ft.Column([ft.Text(titulo_, size=13.5, weight=ft.FontWeight.W_600), secundario(texto_, 12.5)],
                          spacing=2, expand=True)], spacing=12, vertical_alignment=ft.CrossAxisAlignment.START)
        self._pintar_telefonos(actualizar_=False)
        return ft.Row([
            ft.Column([
                paso(1, "Activa las «Opciones de desarrollador»",
                     "En el teléfono: Ajustes › Acerca del teléfono › toca 7 veces «Número de compilación» (en Xiaomi: "
                     "«Versión de MIUI/HyperOS»). Puede pedir tu PIN."),
                paso(2, "Activa la «Depuración USB»",
                     "Ajustes › Sistema › Opciones de desarrollador › Depuración USB. En Xiaomi activa también "
                     "«Depuración USB (ajustes de seguridad)»."),
                paso(3, "Conéctalo con un cable de datos",
                     "Desbloquea el teléfono y toca «Permitir». Marca «Permitir siempre desde esta computadora»."),
                paso(4, "Opcional: úsalo sin cable",
                     "Con el teléfono y la PC en la misma red WiFi, pulsa «Activar WiFi». Después puedes quitar el "
                     "cable."),
                estilo.aviso_caja("¿La PC no reconoce el teléfono por cable (pasa con algunos Honor y Huawei)? Pulsa "
                                  "«Lo haré después»: en Teléfonos › Agregar teléfono › «Por WiFi» se conecta sin "
                                  "cable, con la «Depuración inalámbrica».", tam=12),
                estilo.aviso_caja("Puedes conectar varios teléfonos: cada uno envía con su propio número y el trabajo "
                                  "se reparte entre todos.", Marca.acento_claro, ft.Icons.LIGHTBULB_OUTLINE, 12),
            ], spacing=16, expand=True, scroll=ft.ScrollMode.AUTO),
            ft.Container(tarjeta(ft.Column([ft.Text("Teléfonos detectados", size=14, weight=ft.FontWeight.W_700),
                                            self.estado_telefonos], spacing=12, scroll=ft.ScrollMode.AUTO),
                                 bgcolor=ft.Colors.SURFACE_CONTAINER_LOW, expand=True), width=360),
        ], spacing=20, vertical_alignment=ft.CrossAxisAlignment.STRETCH)

    def _pintar_telefonos(self, actualizar_=True):
        app = self.app
        filas = []
        if not app.adb.disponible:
            filas.append(estilo.aviso_caja("Falta ADB: vuelve al paso anterior para descargarlo.", estilo.AMBAR,
                                           ft.Icons.WARNING_AMBER_ROUNDED))
        for serial in app.dispositivos.sin_autorizar():
            filas.append(ft.Row([estilo.girando(16, estilo.AMBAR),
                                 ft.Text(f"Detectado ({serial}). Toca «Permitir» en la pantalla del teléfono.", size=13,
                                         expand=True)], spacing=10))
        for e in app.dispositivos.estados():
            t = e.telefono
            color = estilo.VERDE if e.listo else estilo.GRIS
            filas.append(ft.Container(ft.Column([
                ft.Row([estilo.icono_caja(ft.Icons.PHONE_ANDROID, color, 34),
                        ft.Column([ft.Text(t["nombre"], size=13.5, weight=ft.FontWeight.W_600),
                                   secundario(e.texto, 12)], spacing=0, expand=True)], spacing=10),
                boton("Activar WiFi", ft.Icons.WIFI, accion(self._activar_wifi, e.serial), "tonal", alto=32)
                if e.listo and e.via == "USB" else ft.Container(),
            ], spacing=8), padding=12, border_radius=10, bgcolor=ft.Colors.SURFACE,
                border=ft.Border.all(1, ft.Colors.OUTLINE_VARIANT)))
        if app.adb.disponible and not filas:
            filas.append(ft.Row([estilo.girando(16), secundario("Esperando un teléfono por cable USB…", 13)],
                                spacing=10))
        self.estado_telefonos.controls = filas
        if actualizar_:
            actualizar(self.estado_telefonos)

    def _activar_wifi(self, serial):
        app = self.app
        app.aviso("Activando WiFi…", "info", duracion=2500)

        def listo(resultado):
            ok, texto_ = resultado
            app.aviso(texto_, "ok" if ok else "aviso", duracion=7000)
            self._pintar_telefonos()
        app.en_segundo_plano(lambda: app.dispositivos.activar_wifi(serial), listo)

    def _vigilar(self):
        """Mientras se ve el paso 2, busca teléfonos cada 2 segundos."""
        if self._vigilando or not self.app.adb.disponible:
            return
        self._vigilando = True
        app = self.app

        async def bucle():
            try:
                while app.vista == "bienvenida" and self.paso == 1:
                    await asyncio.to_thread(app.dispositivos.refrescar, True,
                                            lambda texto_: app.despachar(app.aviso, texto_, "ok"))
                    if app.vista != "bienvenida" or self.paso != 1:
                        break
                    self._pintar_telefonos()
                    await asyncio.sleep(2)
            finally:
                self._vigilando = False
        app.page.run_task(bucle)

    # ── 3. WhatsApp ──

    def _paso_whatsapp(self):
        def opcion(clave):
            nombre, paquete = config.WA_APPS[clave]
            activo = clave == self.wa_app
            return ft.Container(ft.Row([
                estilo.icono_caja(ft.Icons.STOREFRONT_OUTLINED if clave == "business" else ft.Icons.CHAT_OUTLINED,
                                  "#25D366" if clave == "normal" else "#128C7E", 40),
                ft.Column([ft.Text(nombre, size=14.5, weight=ft.FontWeight.W_700),
                           secundario("Recomendado para negocios: perfil de empresa y mensajes de ausencia."
                                      if clave == "business" else "La app personal de WhatsApp.", 12)],
                          spacing=2, expand=True),
                ft.Icon(ft.Icons.RADIO_BUTTON_CHECKED if activo else ft.Icons.RADIO_BUTTON_UNCHECKED,
                        color=ft.Colors.PRIMARY if activo else ft.Colors.OUTLINE)], spacing=12),
                padding=16, border_radius=12, expand=True, ink=True, on_click=accion(self._elegir_wa, clave),
                bgcolor=estilo.suave(Marca.primario, 0.06) if activo else ft.Colors.SURFACE,
                border=ft.Border.all(2 if activo else 1, ft.Colors.PRIMARY if activo else ft.Colors.OUTLINE_VARIANT))
        listos = [e for e in self.app.dispositivos.listos() if e.tipo == "android"]
        if not self.revision_wa.controls:
            self.revision_wa.controls = [secundario(
                "Conecta un teléfono para revisarlo." if not listos else
                f"{plural(len(listos), 'teléfono conectado', 'teléfonos conectados')}. Pulsa «Revisar y preparar» "
                "para comprobar WhatsApp e instalar el teclado ADB.", 12.5)]
        qr = tarjeta(ft.Row([
            estilo.icono_caja(ft.Icons.QR_CODE_2, "#0F766E", 40),
            ft.Column([ft.Text("Cuentas vinculadas con QR y Telegram", size=14, weight=ft.FontWeight.W_700),
                       secundario("Al terminar, en Cuentas › «Agregar cuenta» vinculas tu WhatsApp con un código QR "
                                  "(como WhatsApp Web) o tu Telegram. Envían sin teléfono conectado a la PC.", 12)],
                      spacing=2, expand=True)], spacing=14))
        if self.solo_qr:
            return ft.Column([
                ft.Text("Tus cuentas", size=15, weight=ft.FontWeight.W_700),
                ft.Row([self.pais, secundario("Se agrega a los números que no lo traen. Perú: 51 (números de 9 "
                                              "dígitos).", 12.5, expand=True)], spacing=12),
                qr,
                estilo.aviso_caja("Si más adelante quieres enviar también desde teléfonos Android, instala ADB en "
                                  "Ajustes › Herramientas.", estilo.AZUL, ft.Icons.INFO_OUTLINE),
            ], spacing=16, scroll=ft.ScrollMode.AUTO)
        return ft.Column([
            ft.Text("¿Qué WhatsApp usan tus teléfonos?", size=15, weight=ft.FontWeight.W_700),
            ft.Row([opcion("business"), opcion("normal")], spacing=12),
            ft.Row([self.pais, secundario("Se agrega a los números que no lo traen. Perú: 51 (números de 9 dígitos).",
                                          12.5, expand=True)], spacing=12),
            qr,
            tarjeta(ft.Column([
                ft.Row([ft.Column([ft.Text("Preparar los teléfonos", size=14, weight=ft.FontWeight.W_700),
                                   secundario("Instala el «teclado ADB» (para escribir tildes y emojis) y deja la "
                                              "pantalla encendida mientras cargan.", 12)], spacing=2, expand=True),
                        boton("Revisar y preparar", ft.Icons.BUILD_OUTLINED, accion(self._preparar), "tonal",
                              disabled=not listos)]),
                self.revision_wa,
            ], spacing=12)),
        ], spacing=16, scroll=ft.ScrollMode.AUTO)

    def _elegir_wa(self, clave):
        self.wa_app = clave
        self.app.db.guardar_ajustes(wa_app=clave)
        self.app.recargar_ajustes()
        self.revision_wa.controls = []
        self._pintar()

    def _preparar(self):
        app = self.app
        listos = [e for e in app.dispositivos.listos() if e.tipo == "android"]
        nombre_wa, paquete = config.WA_APPS[self.wa_app]
        self.revision_wa.controls = [ft.Row([estilo.girando(16), secundario("Revisando…", 13)], spacing=10)]
        actualizar(self.revision_wa)

        def trabajo():
            resultado = []
            for e in listos:
                try:
                    pasos = app.dispositivos.preparar(e.serial)
                    info = app.dispositivos.revisar(e.serial, paquete)
                    resultado.append((e.telefono["nombre"], info, pasos, None))
                except Exception as error:
                    resultado.append((e.telefono["nombre"], None, [], str(error)))
            return resultado

        def listo(resultado):
            filas = []
            for nombre, info, pasos, error in resultado:
                if error:
                    filas.append(estilo.aviso_caja(f"{nombre}: {error}", estilo.ROJO, ft.Icons.ERROR_OUTLINE, 12))
                    continue
                problemas = []
                if not info["whatsapp"]:
                    problemas.append(f"no tiene {nombre_wa}")
                problemas += [f"{p.lower()}: {d}" for p, ok, d in pasos if not ok]
                if problemas:
                    filas.append(estilo.aviso_caja(f"{nombre}: {'; '.join(problemas)}.", estilo.AMBAR,
                                                   ft.Icons.WARNING_AMBER_ROUNDED, 12))
                else:
                    filas.append(estilo.aviso_caja(f"{nombre}: {nombre_wa} instalado y teclado ADB listo.",
                                                   estilo.VERDE, ft.Icons.CHECK_CIRCLE_OUTLINE, 12))
            self.revision_wa.controls = filas or [secundario("No hay teléfonos conectados.", 12.5)]
            actualizar(self.revision_wa)
        app.en_segundo_plano(trabajo, listo)

    # ── 4. Protección ──

    def _paso_proteccion(self):
        def tarjeta_nivel(clave, datos):
            activo = clave == self.nivel
            color = COLOR_RIESGO[datos["riesgo"]]
            return ft.Container(ft.Column([
                ft.Row([estilo.icono_caja(ICONOS_NIVEL[clave], color, 36), ft.Container(expand=True),
                        ft.Icon(ft.Icons.RADIO_BUTTON_CHECKED if activo else ft.Icons.RADIO_BUTTON_UNCHECKED,
                                color=ft.Colors.PRIMARY if activo else ft.Colors.OUTLINE, size=20)]),
                ft.Text(datos["nombre"], size=14.5, weight=ft.FontWeight.W_700),
                secundario(datos["descripcion"], 11.5),
                secundario(f"Hasta {datos['limite_dia']} por día y cuenta", 11.5, weight=ft.FontWeight.W_600),
            ], spacing=6), padding=14, border_radius=12, expand=True, ink=True,
                bgcolor=estilo.suave(Marca.primario, 0.06) if activo else ft.Colors.SURFACE,
                border=ft.Border.all(2 if activo else 1, ft.Colors.PRIMARY if activo else ft.Colors.OUTLINE_VARIANT),
                on_click=accion(self._elegir_nivel, clave))
        return ft.Column([
            ft.Text("¿Qué tan rápido enviar?", size=15, weight=ft.FontWeight.W_700),
            ft.Row([tarjeta_nivel(k, v) for k, v in config.NIVELES.items()], spacing=12,
                   vertical_alignment=ft.CrossAxisAlignment.START),
            ft.Row([ft.Text("Horario de envío:", size=13.5, weight=ft.FontWeight.W_600), secundario("de", 13),
                    self.hora_inicio, secundario("a", 13), self.hora_fin, ft.Container(width=12), self.domingos],
                   spacing=10),
            ft.Container(self.compromiso, padding=14, border_radius=10, bgcolor=estilo.suave(estilo.AMBAR, 0.08),
                         border=ft.Border.all(1, estilo.suave(estilo.AMBAR, 0.45))),
        ], spacing=14, scroll=ft.ScrollMode.AUTO)

    def _elegir_nivel(self, clave):
        self.nivel = clave
        self._pintar()

    # ── Terminar ──

    def _finalizar(self):
        if problema := self._validar():
            self._error(problema)
            return
        app = self.app
        app.db.guardar_ajustes(configurado=True, wa_app=self.wa_app, pais=(self.pais.value or "51").strip(),
                               nivel=self.nivel, **proteccion.parametros_nivel(self.nivel),
                               horario_activo=True, hora_inicio=self.hora_inicio.value, hora_fin=self.hora_fin.value,
                               domingos=bool(self.domingos.value))
        app.recargar_ajustes()
        app.mostrar_principal("inicio")
        app.arrancar_ciclo()
        pendientes = (self.importado or {}).get("pendientes") or []
        if pendientes:
            app.secciones.pop("nueva", None)
            app.ir("nueva", contactos=[{"numero": n, "nombre": ""} for n in pendientes])
            app.aviso(f"Se cargaron los {len(pendientes)} números pendientes del programa anterior.", "ok",
                      duracion=7000)
        else:
            app.aviso("¡Listo! Vincula tu WhatsApp o tu Telegram en Cuentas y crea tu primera campaña." if self.solo_qr
                      else "¡Listo! Crea tu primera campaña con «Nueva campaña».", "ok", duracion=7000)
        app.guia.al_iniciar()
