"""Aplicación: arranque, navegación, servicios comunes (diálogos, avisos, archivos) y el puente con el motor.

- Primer arranque: asistente (ADB, conectar el teléfono, WhatsApp y teclado, protección).
- Un ciclo de fondo consulta los teléfonos cada pocos segundos (conectados, desconectados, nuevos).
- El motor de envío trabaja en hilos; sus avisos llegan aquí y se pasan al bucle de Flet con `despachar`.
- Si el programa se cerró a mitad de un envío, al abrirlo se ofrece continuar la campaña donde quedó.
"""

import asyncio
import logging
import os
import threading
import time
from logging.handlers import RotatingFileHandler

import flet as ft

from nucleo import config, herramientas, reportes
from nucleo.adb import Adb
from nucleo.basedatos import BaseDatos
from nucleo.campanas import Motor
from nucleo.dispositivos import Dispositivos
from nucleo.utils import abrir_con_sistema, duracion, fh_desde, plural

from . import estilo
from .estilo import Marca, accion, actualizar, boton, secundario
from .guia import Guia

log = logging.getLogger("enviapro")

# (clave, texto, icono, icono activo, grupo)
SECCIONES = [
    ("inicio", "Inicio", ft.Icons.SPACE_DASHBOARD_OUTLINED, ft.Icons.SPACE_DASHBOARD, ""),
    ("campanas", "Campañas", ft.Icons.CAMPAIGN_OUTLINED, ft.Icons.CAMPAIGN, "Envíos"),
    ("telefonos", "Teléfonos", ft.Icons.PHONE_ANDROID_OUTLINED, ft.Icons.PHONE_ANDROID, "Envíos"),
    ("contactos", "No contactar", ft.Icons.PERSON_OFF_OUTLINED, ft.Icons.PERSON_OFF, "Envíos"),
    ("ajustes", "Ajustes", ft.Icons.SETTINGS_OUTLINED, ft.Icons.SETTINGS, "Sistema"),
]
ANCHO_LATERAL = 236
CICLO_SEGUNDOS = 6


def _registro_de_eventos():
    os.makedirs(config.DATOS_DIR, exist_ok=True)
    raiz = logging.getLogger("enviapro")
    if not raiz.handlers:
        manejador = RotatingFileHandler(config.REGISTRO_PATH, maxBytes=1_000_000, backupCount=3, encoding="utf-8")
        manejador.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
        raiz.addHandler(manejador)
        raiz.setLevel(logging.INFO)


class App:
    def __init__(self, page: ft.Page, db=None, adb=None):
        _registro_de_eventos()
        self.page = page
        self.db = db or BaseDatos()
        self.ajustes = self.db.ajustes()
        if adb is None and os.environ.get("ENVIAPRO_SIMULAR"):          # solo para desarrollar y demostrar
            from nucleo.simulador import AdbSimulado
            adb = AdbSimulado()
        self.adb = adb or Adb(herramientas.buscar("adb", self.ajustes.get("adb")))
        self.scrcpy = herramientas.buscar("scrcpy", self.ajustes.get("scrcpy"))
        self.dispositivos = Dispositivos(self.db, self.adb)
        self.motor = Motor(self.db, self.dispositivos, self._evento_motor)
        self.vista = None                   # "bienvenida" | "principal"
        self.seccion = "inicio"
        self.secciones = {}
        self.shell = None
        self._cerrando = False
        self._ciclo_activo = False
        self._refrescando = False
        self._pila = []                     # diálogos abiertos por la app (los avisos van aparte)
        self._animaciones = {}              # clave -> funcion(tic) que devuelve los controles que cambiaron
        self._animando = False
        self._oyentes = []                  # funciones que quieren enterarse de los eventos del motor

        estilo.al_error = self._error_inesperado
        self.selector = ft.FilePicker()
        self.guia = Guia(self)
        Marca.fijar(self.ajustes.get("color") or config.AJUSTES_DEFECTO["color"])
        page.title = config.APP_NOMBRE
        page.padding = 0
        page.spacing = 0
        page.theme = estilo.tema(Marca.primario)
        page.dark_theme = estilo.tema(Marca.primario, oscuro=True)
        page.theme_mode = ft.ThemeMode.DARK if self.ajustes.get("tema") == "dark" else ft.ThemeMode.LIGHT
        page.bgcolor = ft.Colors.SURFACE_CONTAINER_LOW
        try:
            page.locale_configuration = ft.LocaleConfiguration(
                supported_locales=[ft.Locale("es", "PE"), ft.Locale("es"), ft.Locale("en", "US")],
                current_locale=ft.Locale("es", "PE"))
        except (AttributeError, TypeError):
            pass
        page.on_keyboard_event = self._tecla
        page.on_disconnect = self._desconectado
        if not page.web:
            page.window.prevent_close = True
            page.window.on_event = self._evento_ventana
        self.raiz = ft.Container(expand=True)
        page.add(self.raiz)

    # ── Arranque ──

    async def iniciar(self):
        self.db.devolver_en_curso()
        self.db.limpiar_registro()
        if not self.ajustes.get("configurado"):
            from .bienvenida import Bienvenida
            self.vista = "bienvenida"
            self.raiz.content = Bienvenida(self).control
            self.page.update()
            return
        self.mostrar_principal()
        self.arrancar_ciclo()
        self.page.run_task(self._ofrecer_continuar)
        self.guia.al_iniciar()

    def arrancar_ciclo(self):
        if not self._ciclo_activo:
            self._ciclo_activo = True
            self.page.run_task(self._ciclo)

    def recargar_ajustes(self):
        self.ajustes = self.db.ajustes()
        return self.ajustes

    def aplicar_marca(self):
        """Cambió el color o el tema: se vuelve a pintar todo."""
        self.recargar_ajustes()
        Marca.fijar(self.ajustes.get("color") or config.AJUSTES_DEFECTO["color"])
        self.page.theme = estilo.tema(Marca.primario)
        self.page.dark_theme = estilo.tema(Marca.primario, oscuro=True)
        self.page.theme_mode = ft.ThemeMode.DARK if self.ajustes.get("tema") == "dark" else ft.ThemeMode.LIGHT
        nueva = self.secciones.get("nueva")
        self.secciones = {"nueva": nueva} if nueva is not None and nueva.hay_cambios() else {}
        if self.vista == "principal":
            self.mostrar_principal(self.seccion)
        self.page.update()

    def usar_adb(self, ruta):
        """Se instaló o eligió otro adb.exe."""
        self.adb.ruta = ruta
        self.db.guardar_ajustes(adb=ruta or "")
        self.recargar_ajustes()
        self.refrescar_telefonos()

    # ── Vistas ──

    def mostrar_principal(self, seccion=None):
        from .shell import Shell
        self.guia.cerrar(marcar=False)
        self.vista = "principal"
        self.shell = Shell(self)
        self.raiz.content = self.shell.control
        self.ir(seccion or self.seccion or "inicio")

    def ir(self, seccion, **opciones):
        if self.vista != "principal":
            return
        self.seccion = seccion
        if seccion not in self.secciones:
            self.secciones[seccion] = self._crear_seccion(seccion)
        vista = self.secciones[seccion]
        marcada = "campanas" if seccion in ("nueva", "detalle") else seccion
        self.shell.mostrar(marcada, vista.control)
        self.page.update()
        if hasattr(vista, "al_mostrar"):
            vista.al_mostrar(**opciones)
        self.guia.al_entrar(seccion)

    def _crear_seccion(self, clave):
        # Importaciones explícitas (nada de importación dinámica): PyInstaller solo empaqueta lo que ve importado.
        if clave == "inicio":
            from .inicio import Inicio
            return Inicio(self)
        if clave == "campanas":
            from .campanas import Campanas
            return Campanas(self)
        if clave == "nueva":
            from .nueva import NuevaCampana
            return NuevaCampana(self)
        if clave == "detalle":
            from .detalle import DetalleCampana
            return DetalleCampana(self)
        if clave == "telefonos":
            from .telefonos import Telefonos
            return Telefonos(self)
        if clave == "contactos":
            from .contactos import NoContactar
            return NoContactar(self)
        if clave == "ajustes":
            from .ajustes import Ajustes
            return Ajustes(self)
        raise ValueError(f"Sección desconocida: {clave}")

    def ver_campana(self, campana_id):
        self.ir("detalle", campana_id=campana_id)

    def nueva_campana(self, base=None):
        """Abre el asistente de campaña. `base`: una campaña anterior para duplicarla."""
        actual = self.secciones.get("nueva")
        if actual is None or not actual.hay_cambios() or base is not None:
            self.secciones.pop("nueva", None)
        self.ir("nueva", base=base)

    def seccion_viva(self, clave):
        if self.vista == "principal" and self.seccion == clave:
            return self.secciones.get(clave)
        return None

    # ── Teléfonos ──

    def refrescar_telefonos(self, al_terminar=None):
        """Consulta los teléfonos en segundo plano y avisa a las vistas que los muestran."""
        if self._refrescando:
            return
        self._refrescando = True

        def trabajo():
            try:
                return self.dispositivos.refrescar(registrar=True, reconectar=True,
                                                   avisar=lambda t: self.despachar(self.aviso, t, "ok"))
            finally:
                self._refrescando = False

        def listo(estados):
            self._al_cambiar_telefonos(estados)
            if al_terminar:
                al_terminar(estados)
        self.en_segundo_plano(trabajo, listo, lambda e: None)

    def _al_cambiar_telefonos(self, estados):
        if self.shell:
            self.shell.actualizar_estado()
        for clave in ("telefonos", "inicio", "nueva"):
            vista = self.seccion_viva(clave)
            if vista is not None and hasattr(vista, "telefonos_cambiaron"):
                vista.telefonos_cambiaron(estados)

    # ── Motor de envío ──

    def escuchar_motor(self, funcion):
        if funcion not in self._oyentes:
            self._oyentes.append(funcion)

    def dejar_de_escuchar(self, funcion):
        if funcion in self._oyentes:
            self._oyentes.remove(funcion)

    def _evento_motor(self, tipo, datos=None):
        """Llega desde los hilos de envío."""
        self.despachar(self._aplicar_evento, tipo, datos)

    def _aplicar_evento(self, tipo, datos):
        for funcion in list(self._oyentes):
            try:
                funcion(tipo, datos)
            except Exception:
                log.exception("Oyente del motor")
        if tipo in ("estado", "progreso", "fin") and self.shell:
            self.shell.actualizar_envio()
        if tipo == "estado":
            self._arrancar_animacion()
        if tipo == "restringido":
            self.dialogo("WhatsApp restringió una cuenta", ft.Column([
                ft.Text(f"La cuenta de «{datos['telefono']}» fue restringida por WhatsApp:", size=13.5),
                estilo.aviso_caja(datos.get("detalle") or "Sin detalle", estilo.ROJO, ft.Icons.BLOCK),
                secundario("Ese teléfono queda fuera de los envíos por 24 horas. Una restricción suele durar de "
                           "horas a días; si se repite puede volverse permanente. Cuando vuelvas a enviar con él, "
                           "usa el nivel «Muy seguro» y menos números por día.", 12.5),
            ], tight=True, spacing=12), [boton("Entendido", on_click=accion(self.cerrar_dialogo), tipo="primario")],
                icono=ft.Icons.GPP_BAD_OUTLINED, color_icono=estilo.ROJO, ancho=480)
        if tipo == "fin":
            self._avisar_fin(datos)

    def _avisar_fin(self, datos):
        """Al terminar: un resumen claro, un sonido y la ventana al frente (el envío pudo durar horas)."""
        conteo, cid = datos["conteo"], datos["campana_id"]
        if not self.page.web:
            try:
                import winsound
                winsound.MessageBeep(winsound.MB_ICONASTERISK if datos["estado"] == "terminada" else
                                     winsound.MB_ICONEXCLAMATION)
            except Exception:
                pass
            try:
                self.page.run_task(self.page.window.to_front)
            except Exception:
                pass
        if datos["estado"] != "terminada":
            textos = {"detenida": ("Envío detenido.", "info"),
                      "pausada": ("Ningún teléfono pudo continuar; quedaron números pendientes.", "aviso")}
            texto, nivel = textos.get(datos["estado"], ("Envío finalizado.", "info"))
            self.aviso(f"{texto} {conteo['enviado']} enviados.", nivel, "Ver", lambda: self.ver_campana(cid),
                       duracion=8000)
            return
        campana = self.db.campana(cid) or {}
        inicio, fin = fh_desde(campana.get("iniciada")), fh_desde(campana.get("terminada"))
        duro = f"Duró {duracion((fin - inicio).total_seconds())}." if inicio and fin and fin > inicio else ""

        def cifra(valor, texto_, color):
            return ft.Container(ft.Column([ft.Text(f"{valor:,}", size=24, weight=ft.FontWeight.W_700, color=color),
                                           secundario(texto_, 12)], spacing=0,
                                          horizontal_alignment=ft.CrossAxisAlignment.CENTER),
                                expand=True, padding=12, border_radius=10, bgcolor=estilo.suave(color, 0.08))

        def ver():
            self.cerrar_dialogo()
            self.ver_campana(cid)
        self.dialogo("¡Campaña terminada!", ft.Column([
            ft.Text(f"«{campana.get('nombre', '')}» llegó al final. {duro}", size=13.5),
            ft.Row([cifra(conteo["enviado"], "enviados", estilo.VERDE),
                    cifra(conteo["fallido"], "no enviados", estilo.ROJO),
                    cifra(conteo["sin_whatsapp"], "sin WhatsApp", estilo.AMBAR)], spacing=10),
            secundario("Si alguien responde pidiendo no recibir más mensajes, agrégalo a «No contactar».", 12),
        ], spacing=14, tight=True), [boton("Cerrar", on_click=accion(self.cerrar_dialogo), tipo="fantasma"),
                                     boton("Ver resultados", ft.Icons.INSIGHTS, accion(ver), "primario")],
            icono=ft.Icons.TASK_ALT, color_icono=estilo.VERDE, ancho=480)

    # ── Animaciones del envío ──

    def animar(self, clave, funcion):
        """Registra `funcion(tic)`, que devuelve los controles que cambiaron; corre mientras haya un envío."""
        self._animaciones[clave] = funcion
        self._arrancar_animacion()

    def _arrancar_animacion(self):
        if self.motor.activo and not self._animando and not self._cerrando:
            self._animando = True
            self.page.run_task(self._animar)

    async def _animar(self):
        tic = 0
        try:
            while self.motor.activo and not self._cerrando:
                tic += 1
                cambios = []
                for clave, funcion in list(self._animaciones.items()):
                    try:
                        cambios += funcion(tic) or []
                    except Exception:
                        log.exception("Animación %s", clave)
                if cambios:
                    actualizar(*cambios)
                await asyncio.sleep(0.33)
        finally:
            self._animando = False

    async def _ofrecer_continuar(self):
        """Si el programa se cerró a mitad de un envío, ofrece continuar."""
        campana = self.db.campana_activa()
        if not campana:
            return
        await asyncio.sleep(2.5)            # que el ciclo de fondo detecte los teléfonos
        if self.motor.activo or self.hay_dialogo():
            return
        conteo = self.db.conteo(campana["id"])
        if not conteo["pendiente"]:
            self.db.actualizar_campana(campana["id"], estado="terminada")
            return
        self.db.actualizar_campana(campana["id"], estado="pausada")

        def continuar():
            try:
                self.motor.iniciar(campana["id"])
                self.ver_campana(campana["id"])
            except ValueError as e:
                self.aviso(str(e), "aviso", duracion=7000)
                self.ver_campana(campana["id"])
        self.confirmar("¿Continuar la campaña que quedó a medias?",
                       f"«{campana['nombre']}» se interrumpió (el programa se cerró o se cortó la luz). Quedan "
                       f"{conteo['pendiente']} números pendientes; ya se enviaron {conteo['enviado']}. Nadie "
                       "recibirá el mensaje dos veces.", "Continuar envío", continuar, peligro=False,
                       icono=ft.Icons.PLAY_CIRCLE_OUTLINE)

    # ── Ciclo de fondo ──

    async def _ciclo(self):
        while not self._cerrando:
            try:
                if self.adb.ruta:
                    self.refrescar_telefonos()
            except Exception:
                log.exception("Ciclo de fondo")
            await asyncio.sleep(CICLO_SEGUNDOS)

    # ── Ventana y teclado ──

    async def _evento_ventana(self, e):
        if e.type != ft.WindowEventType.CLOSE:
            return
        if self.motor.activo:
            self.confirmar("¿Cerrar con un envío en curso?",
                           "El envío se detendrá. No se pierde nada: los números pendientes quedan guardados y al "
                           "volver a abrir el programa podrás continuar donde quedó.", "Detener y cerrar",
                           lambda: self.page.run_task(self.salir), icono=ft.Icons.LOGOUT)
            return
        await self.salir()

    async def _desconectado(self, _=None):
        self._cerrando = True

    async def salir(self):
        self._cerrando = True
        try:
            if self.motor.activo:
                self.motor.detener("cierre")
                await asyncio.to_thread(self.motor.esperar_fin, 8)
            self.db.cerrar()
        except Exception:
            log.exception("Cerrar")
        await self.page.window.destroy()

    async def _tecla(self, e: ft.KeyboardEvent):
        if self.vista != "principal":
            return
        if self.guia.activa:
            await self.guia.tecla(e)
            return
        if e.key == "F11":
            self.page.window.full_screen = not self.page.window.full_screen
            self.page.update()
            return
        if e.ctrl and e.key == "N" and not self._pila:
            self.nueva_campana()
            return
        vista = self.secciones.get(self.seccion)
        if vista and hasattr(vista, "tecla"):
            resultado = vista.tecla(e)
            if asyncio.iscoroutine(resultado):
                await resultado

    # ── Diálogos y avisos ──

    def dialogo(self, titulo, contenido, acciones, ancho=460, icono=None, color_icono=None, modal=True,
                alto_maximo=None):
        color = color_icono if isinstance(color_icono, str) and color_icono.startswith("#") else Marca.primario
        cabecera = ft.Row([estilo.icono_caja(icono, color, 34),
                           ft.Text(titulo, size=17, weight=ft.FontWeight.W_700, expand=True)],
                          spacing=12) if icono else ft.Text(titulo, size=17, weight=ft.FontWeight.W_700)
        if isinstance(contenido, ft.Column) and contenido.horizontal_alignment in (None,
                                                                              ft.CrossAxisAlignment.START):
            contenido.horizontal_alignment = ft.CrossAxisAlignment.STRETCH
        cuerpo = ft.Container(contenido, width=ancho, height=alto_maximo)
        dialogo = ft.AlertDialog(
            modal=modal, title=cabecera, content=cuerpo, actions=acciones,
            shape=ft.RoundedRectangleBorder(radius=14), bgcolor=ft.Colors.SURFACE,
            title_padding=ft.Padding.only(left=24, right=24, top=22, bottom=4),
            content_padding=ft.Padding.only(left=24, right=24, top=12, bottom=6),
            actions_padding=ft.Padding.only(left=24, right=24, top=10, bottom=20))
        self.page.show_dialog(dialogo)
        self._pila.append(dialogo)
        return dialogo

    def cerrar_dialogo(self):
        while self._pila:
            dialogo = self._pila.pop()
            if dialogo.open:
                dialogo.open = False
                actualizar(dialogo)
                return

    def cerrar_dialogos(self):
        while self._pila:
            self.cerrar_dialogo()

    def hay_dialogo(self):
        return any(d.open for d in self._pila)

    def _error_inesperado(self, error):
        if isinstance(error, ValueError):   # validaciones del motor: el mensaje ya es para el usuario
            self.aviso(str(error), tipo="aviso", duracion=6000)
            return
        self.aviso(f"Ocurrió un error inesperado ({type(error).__name__}). Se guardó el detalle en el registro; "
                   "puedes seguir trabajando.", tipo="error", duracion=7000)

    def confirmar(self, titulo, texto_, texto_boton, al_si, peligro=True, icono=ft.Icons.HELP_OUTLINE):
        async def si(_=None):
            self.cerrar_dialogo()
            al_si()
        self.dialogo(titulo, ft.Text(texto_, size=13.5), [
            boton("Cancelar", on_click=accion(self.cerrar_dialogo), tipo="fantasma"),
            boton(texto_boton, on_click=si, tipo="peligro" if peligro else "primario"),
        ], icono=icono, color_icono=estilo.ROJO if peligro else Marca.primario)

    def aviso(self, texto_, tipo="info", accion_texto=None, al_accion=None, duracion=4000):
        colores = {"ok": estilo.VERDE, "error": estilo.ROJO, "aviso": estilo.AMBAR, "info": Marca.acento_oscuro}
        iconos = {"ok": ft.Icons.CHECK_CIRCLE, "error": ft.Icons.ERROR, "aviso": ft.Icons.WARNING_AMBER_ROUNDED,
                  "info": ft.Icons.INFO}
        snack = ft.SnackBar(
            content=ft.Row([ft.Icon(iconos[tipo], color=colores[tipo], size=20),
                            ft.Text(texto_, size=13.5, color="#F8FAFC", expand=True)], spacing=10),
            duration=duracion, behavior=ft.SnackBarBehavior.FLOATING, width=560, bgcolor="#1E293B",
            shape=ft.RoundedRectangleBorder(radius=10), show_close_icon=accion_texto is None,
            close_icon_color="#CBD5E1")
        if accion_texto:
            snack.action = accion_texto

            async def ejecutar(_=None):
                al_accion()
            snack.on_action = ejecutar
        try:
            self.page.show_dialog(snack)
        except Exception:
            log.exception("Aviso")

    def despachar(self, funcion, *args):
        """Ejecuta `funcion` en el bucle de Flet (los hilos de trabajo llaman aquí)."""
        def envolver():
            try:
                funcion(*args)
            except Exception:
                log.exception("Tarea de interfaz")
        try:
            self.page.loop.call_soon_threadsafe(envolver)
        except (RuntimeError, AttributeError):
            pass

    def en_segundo_plano(self, trabajo, al_terminar=None, al_fallar=None):
        """Corre `trabajo()` en un hilo y entrega el resultado (o el error) en el bucle de la interfaz."""
        def correr():
            try:
                resultado = trabajo()
            except Exception as e:
                log.exception("Trabajo en segundo plano")
                if al_fallar:
                    self.despachar(al_fallar, e)
                else:
                    self.despachar(self.aviso, f"Error: {e}", "error", None, None, 6000)
                return
            if al_terminar:
                self.despachar(al_terminar, resultado)
        threading.Thread(target=correr, daemon=True).start()

    # ── Archivos ──

    async def elegir_archivo(self, titulo, extensiones):
        try:
            archivos = await self.selector.pick_files(dialog_title=titulo, file_type=ft.FilePickerFileType.CUSTOM,
                                                      allowed_extensions=list(extensiones), allow_multiple=False)
        except Exception as e:
            self.aviso(f"No se pudo abrir el selector: {e}", tipo="error")
            return None
        return archivos[0].path if archivos and archivos[0].path else None

    async def importar_anterior(self):
        """Trae del programa anterior (config_telefono.json) los teléfonos con su IP, los saludos, los cierres y los
        números pendientes; los teléfonos se conectan solos por WiFi enseguida."""
        ruta = await self.elegir_archivo("config_telefono.json del programa anterior", ["json"])
        if not ruta:
            return
        try:
            resumen = reportes.importar_configuracion_anterior(self.db, ruta)
        except Exception as e:
            self.aviso(f"No se pudo leer el archivo: {e}", "error", duracion=7000)
            return
        self.recargar_ajustes()
        self.refrescar_telefonos()
        partes = [plural(resumen["telefonos"], "teléfono nuevo", "teléfonos nuevos"),
                  plural(resumen["saludos"], "saludo"), plural(resumen["cierres"], "cierre")]
        texto_ = f"Se importó: {', '.join(partes)}. Los teléfonos con IP se conectan solos por WiFi."
        pendientes = resumen["pendientes"]
        if pendientes:
            def crear():
                self.secciones.pop("nueva", None)
                self.ir("nueva", contactos=[{"numero": n, "nombre": ""} for n in pendientes])
            self.aviso(texto_ + f" Había {len(pendientes)} números pendientes.", "ok", "Crear campaña", crear,
                       duracion=12000)
        else:
            self.aviso(texto_, "ok", duracion=7000)

    async def guardar_como(self, titulo, nombre, extensiones):
        os.makedirs(config.DOCUMENTOS_DIR, exist_ok=True)
        try:
            ruta = await self.selector.save_file(dialog_title=titulo, file_name=nombre,
                                                 initial_directory=config.DOCUMENTOS_DIR,
                                                 file_type=ft.FilePickerFileType.CUSTOM,
                                                 allowed_extensions=list(extensiones))
        except Exception as e:
            self.aviso(f"No se pudo abrir el selector: {e}", tipo="error")
            return None
        if ruta and not os.path.splitext(ruta)[1]:
            ruta += "." + extensiones[0]
        return ruta

    def abrir(self, ruta):
        if not self.page.web and not abrir_con_sistema(ruta):
            self.aviso(f"Se guardó en {ruta}", tipo="info", duracion=7000)

    @staticmethod
    def monotono():
        return time.monotonic()
