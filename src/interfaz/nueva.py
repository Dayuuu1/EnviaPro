"""Nueva campaña: asistente en cuatro pasos.

1. Contactos: cargar Excel / CSV / TXT o pegar números (con nombre, si se quiere). Se limpian, se quitan los
   repetidos, los de «No contactar» y los que ya recibieron un mensaje hace pocos días.
2. Mensaje: el texto con {nombre} y variantes, saludos y cierres al azar, texto para darse de baja, imagen
   opcional, vista previa en vivo, revisión de riesgos y un mensaje de prueba.
3. Cuentas y protección: por dónde sale (WhatsApp o Telegram), qué cuentas envían (teléfonos Android y cuentas
   vinculadas con QR, juntas), el nivel de protección, la forma de envío y cuánto tardará.
4. Revisar e iniciar.
"""

import os

import flet as ft

from nucleo import config, mensajes, numeros, proteccion
from nucleo.campanas import preparar_contactos
from nucleo.utils import ahora, numero_visible, plural

from . import estilo
from .componentes import COLOR_TIPO, ICONO_TIPO, aviso_riesgo, burbuja, fondo_chat, medidor_riesgo
from .estilo import Marca, accion, actualizar, boton, campo, con_evento, secundario, tarea, tarjeta

PASOS = [("Contactos", ft.Icons.CONTACTS_OUTLINED), ("Mensaje", ft.Icons.CHAT_OUTLINED),
         ("Cuentas y protección", ft.Icons.SHIELD_OUTLINED), ("Revisar e iniciar", ft.Icons.ROCKET_LAUNCH_OUTLINED)]
MAX_LINEAS_EDITOR = 3000          # con listas más grandes se muestra un resumen en lugar del texto completo


def _lineas(texto):
    return [l.strip() for l in (texto or "").splitlines() if l.strip()]


class NuevaCampana:
    def __init__(self, app):
        self.app = app
        self.paso = 0
        self.zonas = {}
        a = app.ajustes
        # Paso 1
        self.lectura = numeros.Lectura()
        self.archivo_contactos = None       # contactos de un archivo grande (no caben en el editor)
        self.origen = ""
        self.a_enviar, self.excluidos, self.recientes = [], [], []
        self.nombre = campo("Nombre de la campaña", f"Campaña del {ahora():%d/%m/%Y}", max_length=80)
        self.pegados = campo(None, multiline=True, min_lines=9, max_lines=14, text_size=13,
                             pista="Pega aquí los números, uno por línea. Puedes poner el nombre al lado:\n"
                                   "Ana Pérez, 987 654 321\n912345678",
                             on_change=con_evento(lambda e: self._procesar()))
        self.incluir_recientes = ft.Switch(label="Incluirlos igual", value=False,
                                           on_change=con_evento(lambda e: self._procesar()))
        self.resumen = ft.Column(spacing=10)
        # Paso 2
        self.mensaje = campo("Mensaje", multiline=True, min_lines=7, max_lines=14, align_label_with_hint=True,
                             pista="Escribe el mensaje. Usa {nombre} para saludar a cada persona por su nombre.",
                             on_change=con_evento(lambda e: self._vista_previa()))
        self.variar = ft.Switch(label="Variar cada mensaje con un saludo y un cierre al azar",
                                value=bool(a.get("variar", True)), on_change=con_evento(self._cambio_variar))
        self.saludos = campo("Saludos (uno por línea)", "\n".join(a.get("saludos") or config.SALUDOS), multiline=True,
                             min_lines=5, max_lines=8, text_size=12.5, expand=True,
                             on_change=con_evento(lambda e: self._vista_previa()))
        self.cierres = campo("Cierres (uno por línea)", "\n".join(a.get("cierres") or config.CIERRES), multiline=True,
                             min_lines=5, max_lines=8, text_size=12.5, expand=True,
                             on_change=con_evento(lambda e: self._vista_previa()))
        self.baja = ft.Switch(label="Agregar al final un texto para darse de baja", value=bool(a.get("baja_activa")),
                              on_change=con_evento(lambda e: self._vista_previa()))
        self.baja_texto = campo(None, a.get("baja_texto") or config.AJUSTES_DEFECTO["baja_texto"], max_length=160,
                                on_change=con_evento(lambda e: self._vista_previa()))
        self.imagen = None
        self.imagen_texto = secundario("Sin imagen: se envía solo el texto.", 12.5)
        self.previa = ft.Column(spacing=10, scroll=ft.ScrollMode.AUTO, expand=True)
        self.avisos_mensaje = ft.Column(spacing=8)
        self.prueba_numero = campo("Tu número", ancho=160, max_length=20, pista="987654321")
        self.prueba_telefono = estilo.desplegable("Desde", [], ancho=170)
        self.prueba_boton = boton("Enviar prueba", ft.Icons.SEND_OUTLINED, accion(self._enviar_prueba), "tonal")
        # Paso 3
        canales = {config.canal_de(t.get("tipo")) for t in app.db.telefonos()}
        self.canal = "telegram" if canales == {"telegram"} else "whatsapp"
        self.elegidos = set()
        self.lista_telefonos = ft.Column(spacing=8)
        self.nivel = None
        self.modo = a.get("modo") or "humano"
        self.panel_proteccion = ft.Column(spacing=12)
        self.estimacion = ft.Column(spacing=6)
        # Paso 4
        self.revision = ft.Column(spacing=14)
        self.chequeo = ft.Column(spacing=8)
        self._revision_estado = {}

        self.error = ft.Text("", color=estilo.ROJO, size=12.5, visible=False)
        self.indicador = ft.Row(spacing=0)
        self.cuerpo = ft.Container(expand=True)
        self.botones = ft.Row(spacing=10, alignment=ft.MainAxisAlignment.END)
        self.control = ft.Container(ft.Column([
            estilo.encabezado("Nueva campaña", "Prepara el envío en cuatro pasos. Nada se envía hasta que pulses "
                                               "«Iniciar envío».",
                              [boton("Cancelar", ft.Icons.CLOSE, accion(self._cancelar), "fantasma")]),
            estilo.zona(self.zonas, "pasos", ft.Container(self.indicador, padding=ft.Padding.only(bottom=4))),
            estilo.zona(self.zonas, "cuerpo", self.cuerpo),
            self.error,
            estilo.zona(self.zonas, "botones", self.botones),
        ], spacing=14, expand=True), padding=ft.Padding.symmetric(horizontal=28, vertical=24), expand=True)
        self._pintar()

    # ── Ciclo de vida ──

    def al_mostrar(self, base=None, contactos=None, **_):
        if base:
            self._desde_campana(base)
        if contactos:
            self._poner_contactos(contactos, "programa anterior")
        if base or contactos:
            self.paso = 0
            self._pintar()

    def hay_cambios(self):
        return bool(self.lectura.contactos or (self.mensaje.value or "").strip())

    def telefonos_cambiaron(self, _estados=None):
        if self.paso == 2:
            self._pintar_telefonos()
        elif self.paso == 1:
            self._opciones_prueba()

    def _cancelar(self):
        def salir():
            self.app.secciones.pop("nueva", None)
            self.app.ir("campanas")
        if self.hay_cambios():
            self.app.confirmar("¿Descartar esta campaña?", "Se perderán los contactos y el mensaje que preparaste.",
                               "Descartar", salir, icono=ft.Icons.DELETE_OUTLINE)
        else:
            salir()

    def _desde_campana(self, campana_id):
        c = self.app.db.campana(campana_id)
        if not c:
            return
        self.nombre.value = f"{c['nombre']} (copia)"[:80]
        self.mensaje.value = c["mensaje"]
        self.variar.value = c["variar"]
        if c["saludos"]:
            self.saludos.value = "\n".join(c["saludos"])
        if c["cierres"]:
            self.cierres.value = "\n".join(c["cierres"])
        self.baja.value = bool(c["baja"])
        if c["baja"]:
            self.baja_texto.value = c["baja"]
        self.modo = c["modo"]
        self.canal = c.get("canal") or "whatsapp"
        if c["imagen"] and os.path.isfile(c["imagen"]):
            self._poner_imagen(c["imagen"])
        destinatarios = self.app.db.destinatarios(campana_id)
        self._poner_contactos([{"numero": d["numero"], "nombre": d["nombre"]} for d in destinatarios],
                              f"campaña «{c['nombre']}»")

    # ── Pasos ──

    def _pintar(self):
        self.indicador.controls = []
        for i, (nombre, icono) in enumerate(PASOS):
            hecho, actual = i < self.paso, i == self.paso
            color = Marca.primario if (hecho or actual) else ft.Colors.OUTLINE
            self.indicador.controls.append(ft.Container(ft.Row([
                ft.Container(width=30, height=30, border_radius=15, alignment=ft.Alignment.CENTER,
                             bgcolor=Marca.boton if (hecho or actual) else ft.Colors.SURFACE_CONTAINER,
                             content=ft.Icon(ft.Icons.CHECK if hecho else icono, size=16,
                                             color="#FFFFFF" if (hecho or actual) else ft.Colors.ON_SURFACE_VARIANT)),
                ft.Text(nombre, size=13, weight=ft.FontWeight.W_600 if actual else None,
                        color=ft.Colors.ON_SURFACE if actual else ft.Colors.ON_SURFACE_VARIANT)], spacing=8),
                on_click=accion(self._ir_a, i) if i < self.paso else None, border_radius=8,
                tooltip="Volver a este paso" if i < self.paso else None))
            if i < len(PASOS) - 1:
                self.indicador.controls.append(ft.Container(height=2, width=40, bgcolor=color,
                                                            margin=ft.Margin.symmetric(horizontal=10)))
        self.cuerpo.content = [self._paso_contactos, self._paso_mensaje, self._paso_telefonos,
                               self._paso_revisar][self.paso]()
        atras = boton("Atrás", ft.Icons.ARROW_BACK, accion(self._mover, -1), "fantasma") if self.paso else \
            ft.Container()
        if self.paso == len(PASOS) - 1:
            self.boton_iniciar = boton("Iniciar envío", ft.Icons.SEND, accion(self._iniciar), "primario", alto=42)
            self.botones.controls = [atras, ft.Container(expand=True),
                                     boton("Guardar para después", ft.Icons.SAVE_OUTLINED, accion(self._guardar)),
                                     self.boton_iniciar]
            self._actualizar_boton_iniciar()
        else:
            self.botones.controls = [atras, ft.Container(expand=True),
                                     boton("Continuar", ft.Icons.ARROW_FORWARD, accion(self._mover, 1), "primario")]
        self.error.visible = False
        actualizar(self.control)

    def _ir_a(self, paso):
        self.paso = paso
        self._pintar()

    def _mover(self, delta):
        if delta > 0 and (problema := self._validar()):
            self._error(problema)
            return
        self.paso += delta
        self._pintar()

    def _error(self, texto_):
        self.error.value, self.error.visible = texto_, True
        actualizar(self.error)

    def _validar(self):
        if self.paso == 0:
            if not (self.nombre.value or "").strip():
                return "Ponle un nombre a la campaña (por ejemplo, «Certificados diciembre»)."
            if not self.lectura.contactos:
                return "Carga un archivo o pega al menos un número."
            if not self._a_enviar_final():
                return "Todos los números están en «No contactar» o ya recibieron un mensaje hace poco."
        if self.paso == 1:
            if not (self.mensaje.value or "").strip():
                return "Escribe el mensaje."
            if self.imagen and not os.path.isfile(self.imagen):
                return "No se encuentra la imagen elegida. Vuelve a elegirla o quítala."
        return None

    # ── Paso 1: contactos ──

    def _paso_contactos(self):
        self._procesar(pintar=False)
        cargar = ft.Container(ft.Column([
            estilo.icono_caja(ft.Icons.UPLOAD_FILE, Marca.primario, 48),
            ft.Text("Carga tu lista", size=15, weight=ft.FontWeight.W_700),
            secundario("Excel (.xlsx), CSV o TXT. Si una columna se llama «Nombre», cada mensaje puede saludar por "
                       "el nombre.", 12.5, text_align=ft.TextAlign.CENTER),
            boton("Elegir archivo…", ft.Icons.FOLDER_OPEN, tarea(self._cargar_archivo), "primario"),
        ], horizontal_alignment=ft.CrossAxisAlignment.CENTER, spacing=10, tight=True),
            padding=24, border_radius=12, alignment=ft.Alignment.CENTER,
            border=ft.Border.all(1.5, estilo.suave(Marca.primario, 0.45)), bgcolor=estilo.suave(Marca.primario, 0.04))
        return ft.Row([
            ft.Column([
                ft.Container(height=2),
                self.nombre,
                cargar,
                ft.Row([ft.Container(height=1, bgcolor=ft.Colors.OUTLINE_VARIANT, expand=True),
                        secundario("o pega los números", 12),
                        ft.Container(height=1, bgcolor=ft.Colors.OUTLINE_VARIANT, expand=True)], spacing=10),
                self.pegados,
            ], spacing=14, expand=True, scroll=ft.ScrollMode.AUTO, horizontal_alignment=ft.CrossAxisAlignment.STRETCH),
            ft.Container(tarjeta(self.resumen), width=400),
        ], spacing=20, vertical_alignment=ft.CrossAxisAlignment.START, expand=True)

    async def _cargar_archivo(self):
        ruta = await self.app.elegir_archivo("Lista de números", ["xlsx", "xlsm", "csv", "txt"])
        if not ruta:
            return
        try:
            lectura = numeros.leer_archivo(ruta, self.app.ajustes.get("pais", "51"))
        except Exception as e:
            self.app.aviso(f"No se pudo leer el archivo: {e}", "error", duracion=7000)
            return
        if not lectura.contactos:
            self.app.aviso("El archivo no tiene números de celular válidos.", "aviso")
            return
        self._poner_contactos(lectura.contactos, os.path.basename(ruta), lectura)
        if self.nombre.value.startswith("Campaña del"):
            self.nombre.value = os.path.splitext(os.path.basename(ruta))[0][:80]
            actualizar(self.nombre)
        self.app.aviso(f"{plural(len(lectura.contactos), 'número válido', 'números válidos')} en el archivo.", "ok")

    def _poner_contactos(self, contactos, origen, lectura=None):
        self.origen = origen
        if len(contactos) > MAX_LINEAS_EDITOR:
            self.archivo_contactos = contactos
            self.lectura = lectura or numeros.Lectura(contactos=list(contactos))
            self.pegados.value = ""
            self.pegados.disabled = True
            self.pegados.hint_text = (f"La lista tiene {len(contactos):,} números: es muy grande para mostrarla "
                                      "aquí. Quedó cargada; usa «Quitar lista» para cambiarla.")
        else:
            self.archivo_contactos = None
            self.pegados.disabled = False
            self.pegados.value = "\n".join(f"{c['numero']}, {c['nombre']}" if c.get("nombre") else c["numero"]
                                           for c in contactos)
        self._procesar(lectura_archivo=lectura)
        actualizar(self.pegados)

    def _quitar_lista(self):
        self.archivo_contactos = None
        self.origen = ""
        self.pegados.disabled = False
        self.pegados.value = ""
        self.pegados.hint_text = "Pega aquí los números, uno por línea."
        self._procesar()
        actualizar(self.pegados)

    def _procesar(self, pintar=True, lectura_archivo=None):
        pais = self.app.ajustes.get("pais", "51")
        if self.archivo_contactos is not None:
            self.lectura = lectura_archivo or self.lectura
        else:
            nueva = numeros.leer_texto(self.pegados.value or "", pais)
            if lectura_archivo is not None:       # conservar los datos del archivo (inválidos y repetidos)
                nueva.invalidos, nueva.duplicados = lectura_archivo.invalidos, lectura_archivo.duplicados
                nueva.columna_nombre = lectura_archivo.columna_nombre
            self.lectura = nueva
        self.a_enviar, self.excluidos, self.recientes = preparar_contactos(self.app.db, self.lectura.contactos)
        if pintar:
            self._pintar_resumen()
        else:
            self._pintar_resumen(actualizar_=False)

    def _a_enviar_final(self):
        return self.a_enviar + (self.recientes if self.incluir_recientes.value else [])

    def _pintar_resumen(self, actualizar_=True):
        lectura = self.lectura
        final = self._a_enviar_final()
        dias = self.app.ajustes.get("no_repetir_dias", 7)

        def fila(icono, color, texto_, detalle=None, extra=None):
            columna = [ft.Text(texto_, size=13, weight=ft.FontWeight.W_600)]
            if detalle:
                columna.append(secundario(detalle, 11.5, max_lines=2))
            return ft.Row([estilo.icono_caja(icono, color, 30), ft.Column(columna, spacing=0, expand=True),
                           *([extra] if extra else [])], spacing=10)
        filas = [ft.Text("Resumen", size=15, weight=ft.FontWeight.W_700)]
        if not lectura.contactos and not lectura.invalidos:
            filas.append(estilo.estado_vacio(ft.Icons.CONTACT_PHONE_OUTLINED, "Sin contactos todavía",
                                             "Carga un archivo o pega los números a la izquierda.", alto=260))
        else:
            filas.append(ft.Container(ft.Column([
                ft.Text(f"{len(final):,}", size=34, weight=ft.FontWeight.W_700, color=ft.Colors.PRIMARY),
                secundario("personas recibirán el mensaje", 12.5)], spacing=0, tight=True),
                padding=ft.Padding.only(bottom=4)))
            if self.origen:
                filas.append(fila(ft.Icons.DESCRIPTION_OUTLINED, estilo.AZUL, f"Desde {self.origen}",
                                  extra=estilo.boton_icono(ft.Icons.CLOSE, "Quitar lista", accion(self._quitar_lista))
                                  if self.archivo_contactos is not None else None))
            con_nombre = sum(1 for c in lectura.contactos if c.get("nombre"))
            if con_nombre:
                detalle = f"Columna «{lectura.columna_nombre}»" if lectura.columna_nombre else "Para usar {nombre}"
                filas.append(fila(ft.Icons.BADGE_OUTLINED, estilo.VERDE, f"{con_nombre:,} con nombre", detalle))
            if lectura.duplicados:
                filas.append(fila(ft.Icons.CONTENT_COPY, estilo.GRIS,
                                  f"{plural(lectura.duplicados, 'repetido quitado', 'repetidos quitados')}"))
            if lectura.invalidos:
                filas.append(fila(ft.Icons.ERROR_OUTLINE, estilo.AMBAR,
                                  f"{plural(len(lectura.invalidos), 'línea no es', 'líneas no son')} un celular",
                                  "Ej.: " + ", ".join(lectura.invalidos[:3])))
            if self.excluidos:
                filas.append(fila(ft.Icons.PERSON_OFF_OUTLINED, estilo.ROJO,
                                  f"{len(self.excluidos):,} en «No contactar»", "No se les enviará"))
            if self.recientes:
                filas.append(fila(ft.Icons.HISTORY, estilo.VIOLETA,
                                  f"{len(self.recientes):,} ya recibieron un mensaje",
                                  f"En los últimos {dias} días. Repetir seguido molesta y causa reportes."))
                filas.append(ft.Container(self.incluir_recientes, padding=ft.Padding.only(left=40)))
            muestra = final[:5]
            if muestra:
                filas.append(estilo.separador())
                filas.append(estilo.etiqueta("Primeros de la lista"))
                for c in muestra:
                    filas.append(ft.Row([ft.Icon(ft.Icons.PERSON_OUTLINE, size=16, color=ft.Colors.ON_SURFACE_VARIANT),
                                         ft.Text(numero_visible(c["numero"]), size=12.5, width=130),
                                         secundario(c.get("nombre") or "—", 12, expand=True, max_lines=1)], spacing=8))
        self.resumen.controls = filas
        if actualizar_:
            actualizar(self.resumen)

    # ── Paso 2: mensaje ──

    def _paso_mensaje(self):
        insertar = ft.Row([
            secundario("Insertar:", 12),
            estilo.chip("{nombre}", on_click=accion(self._insertar, "{nombre}")),
            estilo.chip("{saludo}", on_click=accion(self._insertar, "{saludo}")),
            estilo.chip("{Hola|Buenas|Qué tal}", on_click=accion(self._insertar, "{Hola|Buenas|Qué tal}")),
            estilo.boton_icono(ft.Icons.HELP_OUTLINE, "{nombre}: el nombre de la persona. {saludo}: buenos días, "
                                                      "tardes o noches según la hora. {a|b|c}: elige una opción al "
                                                      "azar en cada mensaje.", tam=16),
        ], spacing=6, wrap=True)
        self.variaciones = ft.Row([self.saludos, self.cierres], spacing=10, visible=bool(self.variar.value),
                                  vertical_alignment=ft.CrossAxisAlignment.START)
        izquierda = ft.Column([
            ft.Container(height=2),
            self.mensaje, insertar,
            tarjeta(ft.Column([self.variar, self.variaciones,
                               secundario("En los saludos, {saludo} se cambia por «Buenos días / tardes / noches».",
                                          11.5)], spacing=10, horizontal_alignment=ft.CrossAxisAlignment.STRETCH),
                    padding=14),
            tarjeta(ft.Column([self.baja, self.baja_texto,
                               secundario("Dar una salida reduce los reportes por spam, que son la causa principal "
                                          "de los bloqueos.", 11.5)], spacing=8,
                              horizontal_alignment=ft.CrossAxisAlignment.STRETCH), padding=14),
            tarjeta(ft.Row([estilo.icono_caja(ft.Icons.IMAGE_OUTLINED, Marca.primario, 36),
                            ft.Column([ft.Text("Imagen (opcional)", size=13.5, weight=ft.FontWeight.W_600),
                                       self.imagen_texto], spacing=1, expand=True),
                            boton("Elegir…", ft.Icons.UPLOAD_OUTLINED, tarea(self._elegir_imagen)),
                            boton("Quitar", on_click=accion(self._quitar_imagen), tipo="fantasma")], spacing=10),
                    padding=14),
        ], spacing=12, expand=True, scroll=ft.ScrollMode.AUTO, horizontal_alignment=ft.CrossAxisAlignment.STRETCH)
        self._opciones_prueba()
        derecha = ft.Column([
            ft.Row([ft.Text("Vista previa", size=15, weight=ft.FontWeight.W_700), ft.Container(expand=True),
                    boton("Otra variante", ft.Icons.SHUFFLE, accion(self._vista_previa), "fantasma", alto=30)]),
            fondo_chat(self.previa, alto=300),
            self.avisos_mensaje,
            tarjeta(ft.Column([
                ft.Text("Enviar una prueba", size=13.5, weight=ft.FontWeight.W_600),
                secundario("Mírala en tu propio WhatsApp antes de enviar a todos.", 11.5),
                ft.Row([self.prueba_numero, self.prueba_telefono], spacing=8),
                self.prueba_boton], spacing=8), padding=14),
        ], spacing=12, width=400, scroll=ft.ScrollMode.AUTO, horizontal_alignment=ft.CrossAxisAlignment.STRETCH)
        self._vista_previa(actualizar_=False)
        return ft.Row([izquierda, derecha], spacing=20, vertical_alignment=ft.CrossAxisAlignment.START, expand=True)

    def _insertar(self, texto_):
        valor = self.mensaje.value or ""
        separador = "" if not valor or valor.endswith((" ", "\n")) else " "
        self.mensaje.value = valor + separador + texto_
        actualizar(self.mensaje)
        self._vista_previa()

    def _cambio_variar(self, _e):
        self.variaciones.visible = bool(self.variar.value)
        actualizar(self.variaciones)
        self._vista_previa()

    def _listas(self):
        return _lineas(self.saludos.value), _lineas(self.cierres.value)

    def _texto_baja(self):
        return (self.baja_texto.value or "").strip() if self.baja.value else ""

    def _vista_previa(self, actualizar_=True):
        cuerpo = (self.mensaje.value or "").strip()
        saludos, cierres = self._listas()
        if cuerpo:
            ejemplos = mensajes.ejemplos(cuerpo, saludos, cierres, bool(self.variar.value),
                                         self.lectura.contactos[:6], self._texto_baja() or None, n=2)
            self.previa.controls = []
            if self.imagen:
                self.previa.controls.append(ft.Container(
                    ft.Image(src=self.imagen, width=260, height=150, fit=ft.BoxFit.COVER, border_radius=8),
                    alignment=ft.Alignment.CENTER_RIGHT))
            self.previa.controls += [ft.Row([burbuja(t, 290)], alignment=ft.MainAxisAlignment.END) for t in ejemplos]
        else:
            self.previa.controls = [ft.Container(secundario("Escribe el mensaje para ver cómo llegará.", 12.5),
                                                 alignment=ft.Alignment.CENTER, padding=40)]
        avisos = mensajes.revisar(cuerpo, bool(self.variar.value), saludos, cierres, bool(self.imagen))
        self.avisos_mensaje.controls = [aviso_riesgo(n, t) for n, t in avisos][:4] if cuerpo else []
        if actualizar_:
            actualizar(self.previa, self.avisos_mensaje)

    async def _elegir_imagen(self):
        ruta = await self.app.elegir_archivo("Imagen para adjuntar", ["jpg", "jpeg", "png", "webp"])
        if ruta:
            self._poner_imagen(ruta)
            self._vista_previa()

    def _poner_imagen(self, ruta):
        self.imagen = ruta
        self.imagen_texto.value = f"{os.path.basename(ruta)} · el texto irá como descripción de la foto."
        actualizar(self.imagen_texto)

    def _quitar_imagen(self):
        self.imagen = None
        self.imagen_texto.value = "Sin imagen: se envía solo el texto."
        actualizar(self.imagen_texto)
        self._vista_previa()

    def _opciones_prueba(self):
        listos = [e for e in self.app.dispositivos.listos()]
        self.prueba_telefono.options = [
            ft.DropdownOption(key=str(e.telefono["id"]), text=e.telefono["nombre"] if e.tipo == "android" else
                              f"{e.telefono['nombre']} ({config.TIPOS_CUENTA[e.tipo]['corto']})")
            for e in listos]
        if listos and self.prueba_telefono.value not in [o.key for o in self.prueba_telefono.options]:
            self.prueba_telefono.value = str(listos[0].telefono["id"])
        self.prueba_boton.disabled = not listos
        self.prueba_boton.tooltip = None if listos else "Conecta una cuenta para enviar una prueba"
        actualizar(self.prueba_telefono, self.prueba_boton)

    def _enviar_prueba(self):
        numero = numeros.normalizar(self.prueba_numero.value, self.app.ajustes.get("pais", "51"))
        if not numero:
            self.app.aviso("Escribe tu número de celular para la prueba.", "aviso")
            return
        if not (self.mensaje.value or "").strip():
            self.app.aviso("Escribe el mensaje primero.", "aviso")
            return
        if not self.prueba_telefono.value:
            self.app.aviso("Elige la cuenta que enviará la prueba.", "aviso")
            return
        saludos, cierres = self._listas()
        texto, _ = mensajes.componer(self.mensaje.value, saludos, cierres, bool(self.variar.value),
                                     (self.lectura.contactos or [{}])[0], None, self._texto_baja() or None)
        modo = "humano" if self.modo == "humano" else "enlace"
        tid = int(self.prueba_telefono.value)
        self.prueba_boton.disabled = True
        self.prueba_boton.content = "Enviando…"
        actualizar(self.prueba_boton)

        def terminar(ok=True, error=None):
            self.prueba_boton.disabled = False
            self.prueba_boton.content = "Enviar prueba"
            actualizar(self.prueba_boton)
            if error is None:
                self.app.aviso(f"Prueba enviada a {numero_visible(numero)}. Revisa tu teléfono.", "ok")
            else:
                self.app.aviso(f"No se pudo enviar la prueba: {error}", "error", duracion=8000)
        self.app.en_segundo_plano(lambda: self.app.motor.enviar_prueba(tid, numero, texto, modo, self.imagen),
                                  lambda _r: terminar(), lambda e: terminar(False, e))

    # ── Paso 3: cuentas y protección ──

    def _android_elegidos(self):
        """True si entre las cuentas elegidas hay algún teléfono Android (la forma de envío solo importa ahí)."""
        return any((t.get("tipo") or "android") == "android" for t in self.app.db.telefonos()
                   if t["id"] in self.elegidos)

    def _paso_telefonos(self):
        self._pintar_telefonos(actualizar_=False)
        self._pintar_proteccion(actualizar_=False)
        hay_android = self.canal == "whatsapp" and any((t.get("tipo") or "android") == "android"
                                                       for t in self.app.db.telefonos())
        return ft.Row([
            ft.Column([
                ft.Row([ft.Text("¿Por dónde se envía?", size=15, weight=ft.FontWeight.W_700),
                        ft.Container(expand=True),
                        estilo.segmentos([(k, v["nombre"]) for k, v in config.CANALES.items()], self.canal,
                                         self._cambiar_canal,
                                         iconos={"whatsapp": ft.Icons.CHAT, "telegram": ft.Icons.SEND})]),
                ft.Row([ft.Text("¿Qué cuentas enviarán?", size=15, weight=ft.FontWeight.W_700),
                        ft.Container(expand=True),
                        boton("Conectar todos", ft.Icons.WIFI, accion(self._conectar_todos), "fantasma", alto=32,
                              disabled=not self.app.adb.disponible) if hay_android else ft.Container()]),
                secundario("Los números se reparten solos: cada cuenta toma el siguiente en cuanto termina el suyo."
                           + (" Puedes combinar teléfonos Android y cuentas vinculadas con QR."
                              if self.canal == "whatsapp" else ""), 12.5),
                self.lista_telefonos,
            ], spacing=10, expand=True, scroll=ft.ScrollMode.AUTO),
            ft.Container(ft.Column([tarjeta(self.panel_proteccion), tarjeta(self.estimacion)], spacing=14,
                                   scroll=ft.ScrollMode.AUTO, horizontal_alignment=ft.CrossAxisAlignment.STRETCH),
                         width=460),
        ], spacing=20, vertical_alignment=ft.CrossAxisAlignment.START, expand=True)

    def _conectar_todos(self):
        self.app.aviso("Conectando por WiFi…", "info", duracion=2000)
        self.app.en_segundo_plano(self.app.dispositivos.conectar_todos,
                                  lambda r: (self.app.refrescar_telefonos(), self._pintar_telefonos()))

    def _cambiar_canal(self, e):
        self.canal = e.control.selected[0]
        self.elegidos = set()
        self._pintar()

    def _pintar_telefonos(self, actualizar_=True):
        app = self.app
        plataforma = config.CANALES[self.canal]["nombre"]
        estados = app.dispositivos.estados(self.canal)
        reglas = proteccion.Reglas.desde(app.ajustes)
        hoy = app.db.enviados_hoy_por_telefono()
        disponibles = {e.telefono["id"] for e in estados if e.listo and not proteccion.restringido(e.telefono)
                       and e.telefono.get("activo", 1)}
        self.elegidos &= {e.telefono["id"] for e in estados}
        if not self.elegidos:
            self.elegidos = set(disponibles)
        filas = []
        for e in estados:
            t = e.telefono
            restringido = proteccion.restringido(t)
            limite = proteccion.limite_del_telefono(reglas, t)
            usado = hoy.get(t["id"], 0)
            disponible = t["id"] in disponibles
            fin = proteccion.fin_restriccion(t) if restringido else None
            detalle = (f"Restringida por {plataforma} hasta el {fin:%d/%m %H:%M}" if restringido else
                       "No se usa para enviar (actívala en Cuentas)" if not t.get("activo", 1) else
                       f"{e.texto} · hoy {usado} de {limite}" if e.listo else e.texto)
            calentando = proteccion.dia_calentamiento(t)
            if calentando and not restringido:
                detalle += f" · calentando (día {calentando[0]})"
            filas.append(ft.Container(ft.Row([
                ft.Checkbox(value=disponible and t["id"] in self.elegidos, disabled=not disponible,
                            on_change=con_evento(lambda ev, i=t["id"]: self._elegir(i, ev.control.value))),
                estilo.icono_caja(ICONO_TIPO.get(e.tipo, ft.Icons.PHONE_ANDROID), estilo.ROJO if restringido else
                                  COLOR_TIPO.get(e.tipo, estilo.VERDE) if e.listo else estilo.GRIS, 34),
                ft.Column([ft.Text(t["nombre"], size=13.5, weight=ft.FontWeight.W_600),
                           secundario(detalle, 12)], spacing=1, expand=True),
                ft.Text(f"{max(0, limite - usado)} libres hoy", size=12, weight=ft.FontWeight.W_600,
                        color=ft.Colors.PRIMARY) if disponible else ft.Container(),
            ], spacing=10), padding=12, border_radius=10, border=ft.Border.all(1, ft.Colors.OUTLINE_VARIANT),
                bgcolor=ft.Colors.SURFACE, opacity=1 if disponible else 0.65))
        if not filas:
            texto_vacio = ("Vincula tu cuenta de Telegram con un código QR en Cuentas. Puedes guardar la campaña y "
                           "enviarla después." if self.canal == "telegram" else
                           "Conecta un teléfono Android o vincula tu WhatsApp con un código QR en Cuentas. Puedes "
                           "guardar la campaña y enviarla después.")
            filas = [estilo.estado_vacio(ICONO_TIPO["telegram" if self.canal == "telegram" else "android"],
                                         f"No hay cuentas de {plataforma}", texto_vacio,
                                         [boton("Ir a Cuentas", ft.Icons.ARROW_FORWARD, accion(app.ir, "telefonos"))],
                                         alto=260)]
        if estados and not disponibles:
            falta_adb = not app.adb.disponible and all(e.tipo == "android" for e in estados)
            filas.insert(0, estilo.aviso_caja(
                "Falta instalar ADB (Ajustes › Herramientas). Puedes guardar la campaña y enviarla después."
                if falta_adb else
                "Ninguna cuenta está conectada ahora. Puedes «Guardar para después» en el último paso y enviar "
                "cuando estén listas.", estilo.AMBAR, ft.Icons.INFO_OUTLINE))
        self.lista_telefonos.controls = filas
        self._pintar_estimacion(actualizar_)
        if actualizar_:
            actualizar(self.lista_telefonos)

    def _elegir(self, telefono_id, valor):
        if valor:
            self.elegidos.add(telefono_id)
        else:
            self.elegidos.discard(telefono_id)
        self._pintar_estimacion()
        self._pintar_proteccion()

    def _pintar_proteccion(self, actualizar_=True):
        ajustes = self.app.ajustes
        self.nivel = proteccion.nivel_actual(ajustes)
        opciones = [(k, v["nombre"]) for k, v in config.NIVELES.items()]
        if self.nivel == "personalizado":
            opciones.append(("personalizado", "Personalizada"))
        reglas = proteccion.Reglas.desde(ajustes)
        android = self._android_elegidos()
        riesgo_, motivos = proteccion.riesgo({**ajustes, "modo": self.modo if android else "humano",
                                              "variar": bool(self.variar.value),
                                              "baja_activa": bool(self.baja.value)})
        descripcion = (config.NIVELES[self.nivel]["descripcion"] if self.nivel in config.NIVELES else
                       "Valores elegidos en Ajustes › Protección.")
        horario = (f"De {reglas.inicio:%H:%M} a {reglas.fin:%H:%M}" + ("" if reglas.domingos else ", sin domingos")
                   if reglas.horario else "Sin horario (a cualquier hora)")

        def dato(icono, texto_):
            return ft.Row([ft.Icon(icono, size=16, color=ft.Colors.ON_SURFACE_VARIANT), secundario(texto_, 12.5)],
                          spacing=8)
        modos = ft.RadioGroup(value=self.modo, on_change=con_evento(self._cambiar_modo), content=ft.Column([
            ft.Radio(value=k, label=v[0], disabled=bool(self.imagen)) for k, v in config.MODOS.items()], spacing=0))
        self.panel_proteccion.controls = [
            ft.Row([ft.Text("Protección contra bloqueos", size=15, weight=ft.FontWeight.W_700),
                    ft.Container(expand=True), medidor_riesgo(riesgo_)]),
            estilo.segmentos(opciones, self.nivel, self._cambiar_nivel),
            secundario(descripcion, 12.5),
            dato(ft.Icons.TIMER_OUTLINED, f"Pausa de {reglas.espera[0]} a {reglas.espera[1]} s entre mensajes"),
            dato(ft.Icons.COFFEE_OUTLINED, f"Descanso de {reglas.descanso[0]}-{reglas.descanso[1]} min cada "
                                           f"{reglas.descanso_cada[0]}-{reglas.descanso_cada[1]} mensajes"),
            dato(ft.Icons.SPEED, f"Hasta {reglas.limite_hora} por hora y {reglas.limite_dia} por día por cuenta"),
            dato(ft.Icons.SCHEDULE, horario),
            estilo.separador(),
            ft.Text("Forma de envío", size=13.5, weight=ft.FontWeight.W_600),
        ]
        if android:
            self.panel_proteccion.controls += [
                secundario("Con imagen se usa siempre el modo de compartir." if self.imagen else
                           config.MODOS[self.modo][1], 12),
                modos]
        else:
            self.panel_proteccion.controls.append(secundario(
                "Las cuentas vinculadas con QR comprueban que el número tenga la app, esperan la pausa de protección, "
                "muestran «escribiendo…» unos segundos y envían. No usan la pantalla de ningún teléfono.", 12))
        self.panel_proteccion.controls += [aviso_riesgo("medio", m) for m in motivos[:2]]
        if actualizar_:
            actualizar(self.panel_proteccion)

    def _cambiar_nivel(self, e):
        clave = e.control.selected[0]
        if clave in config.NIVELES:
            self.app.db.guardar_ajustes(nivel=clave, **proteccion.parametros_nivel(clave))
            self.app.recargar_ajustes()
            if self.app.shell:
                self.app.shell.actualizar_estado()
        self._pintar_proteccion()
        self._pintar_telefonos()

    def _cambiar_modo(self, e):
        self.modo = e.control.value
        self._pintar_proteccion()
        self._pintar_estimacion()

    def _pintar_estimacion(self, actualizar_=True):
        app = self.app
        telefonos = [e.telefono for e in app.dispositivos.listos(self.canal) if e.telefono["id"] in self.elegidos]
        n = len(self._a_enviar_final())
        largo = len((self.mensaje.value or "")) + 40
        ajustes = {**app.ajustes, "modo": self.modo}
        est = proteccion.estimar(n, telefonos, ajustes, largo, bool(self.imagen), app.db.enviados_hoy_por_telefono())
        if not telefonos:
            filas = [ft.Text("Tiempo estimado", size=15, weight=ft.FontWeight.W_700),
                     secundario("Elige al menos una cuenta conectada para calcularlo.", 12.5)]
        else:
            filas = [ft.Text("Tiempo estimado", size=15, weight=ft.FontWeight.W_700),
                     ft.Text(est["texto"], size=22, weight=ft.FontWeight.W_700, color=ft.Colors.PRIMARY),
                     secundario(f"{plural(n, 'mensaje')} con {plural(len(telefonos), 'cuenta')}: unos "
                                f"{est['por_telefono']} por cuenta.", 12.5)]
            if est["dias"] > 1:
                filas.append(aviso_riesgo("info", f"Hoy se pueden enviar {est['capacidad_hoy']} sin pasar los "
                                                  "límites. El resto sale solo los días siguientes si dejas el "
                                                  "programa abierto (o continúas la campaña otro día)."))
        self.estimacion.controls = filas
        if actualizar_:
            actualizar(self.estimacion)

    # ── Paso 4: revisar ──

    def _paso_revisar(self):
        app = self.app
        saludos, cierres = self._listas()
        final = self._a_enviar_final()
        telefonos = [e.telefono for e in app.dispositivos.listos(self.canal) if e.telefono["id"] in self.elegidos]
        ejemplo = mensajes.ejemplos(self.mensaje.value, saludos, cierres, bool(self.variar.value),
                                    final[:3], self._texto_baja() or None, n=1)[0]
        nivel = proteccion.nivel_actual(app.ajustes)
        est = proteccion.estimar(len(final), telefonos, {**app.ajustes, "modo": self.modo},
                                 len(self.mensaje.value or "") + 40, bool(self.imagen),
                                 app.db.enviados_hoy_por_telefono())

        def dato(icono, titulo_, valor, detalle=None):
            return ft.Row([estilo.icono_caja(icono, Marca.primario, 36),
                           ft.Column([secundario(titulo_, 11.5), ft.Text(valor, size=14, weight=ft.FontWeight.W_600),
                                      *([secundario(detalle, 11.5)] if detalle else [])], spacing=0, expand=True)],
                          spacing=12)
        self.revision.controls = [
            ft.Text((self.nombre.value or "").strip(), size=18, weight=ft.FontWeight.W_700),
            dato(ft.Icons.GROUPS_OUTLINED, "Destinatarios", plural(len(final), "persona"),
                 f"Se omiten {len(self.excluidos)} de «No contactar»" if self.excluidos else None),
            dato(ft.Icons.DEVICES_OUTLINED, f"Cuentas de {config.CANALES[self.canal]['nombre']}",
                 ", ".join(t["nombre"] for t in telefonos) or "Ninguna conectada"),
            dato(ft.Icons.SHIELD_OUTLINED, "Protección",
                 config.NIVELES[nivel]["nombre"] if nivel in config.NIVELES else "Personalizada",
                 "Imagen con texto" if self.imagen else config.MODOS[self.modo][0] if self._android_elegidos() else
                 "Directo, con «escribiendo…»"),
            dato(ft.Icons.PERSON_REMOVE_OUTLINED, "Baja",
                 "Con texto para darse de baja" if self.baja.value else "Sin texto para darse de baja",
                 "Quien responda «NO» pasa solo a «No contactar»" if app.ajustes.get("baja_auto", True) else None),
            dato(ft.Icons.SCHEDULE, "Tiempo estimado", est["texto"] if telefonos else "—"),
        ]
        self._revisar_telefonos(telefonos)
        return ft.Row([
            tarjeta(ft.Column([self.revision, estilo.separador(), ft.Text("Antes de empezar", size=14,
                                                                          weight=ft.FontWeight.W_700), self.chequeo],
                              spacing=14, scroll=ft.ScrollMode.AUTO), expand=True),
            ft.Column([ft.Text("Así llegará (un ejemplo)", size=15, weight=ft.FontWeight.W_700),
                       fondo_chat(ft.Column([ft.Row([burbuja(ejemplo, 300)], alignment=ft.MainAxisAlignment.END)],
                                            scroll=ft.ScrollMode.AUTO), alto=320),
                       estilo.aviso_caja("Puedes pausar o detener el envío cuando quieras. Si el programa se cierra, "
                                         "la campaña continúa donde quedó y nadie recibe el mensaje dos veces.",
                                         Marca.acento_claro, ft.Icons.VERIFIED_USER_OUTLINED)],
                      spacing=12, width=400, horizontal_alignment=ft.CrossAxisAlignment.STRETCH),
        ], spacing=20, vertical_alignment=ft.CrossAxisAlignment.START, expand=True)

    def _revisar_telefonos(self, telefonos):
        """Revisa en segundo plano lo necesario en cada cuenta elegida: en los teléfonos, WhatsApp y el teclado; en
        las cuentas vinculadas, que sigan conectadas."""
        app = self.app
        paquete = config.WA_APPS.get(app.ajustes.get("wa_app"), config.WA_APPS["business"])[1]
        nombre_app = config.WA_APPS.get(app.ajustes.get("wa_app"), config.WA_APPS["business"])[0]
        self._revision_estado = {"ok": False, "revisando": True}
        android = [t for t in telefonos if (t.get("tipo") or "android") == "android"]
        vinculadas = [t for t in telefonos if (t.get("tipo") or "android") != "android"]
        items = [(bool(telefonos), f"{plural(len(telefonos), 'cuenta conectada', 'cuentas conectadas')}",
                  "Conecta al menos una (o guarda la campaña para después)")]
        if android or not telefonos:
            items.insert(0, (bool(app.adb.ruta), "ADB está instalado", "Instálalo en Ajustes › Herramientas"))
        for t in vinculadas:
            items.append((app.sesiones.listo(t["id"]), f"{t['nombre']}: vinculada y conectada",
                          "Revísala en Cuentas (puede haber que volver a escanear el QR)."))
        items.append((True if self.baja.value else None, "El mensaje dice cómo darse de baja" if self.baja.value else
                      "El mensaje no dice cómo darse de baja",
                      "" if self.baja.value else "Actívalo en el paso 2: quien no puede salir de la lista, reporta."))
        if not telefonos or (android and not app.adb.ruta) or not android:
            self._revision_estado = {"ok": bool(telefonos) and all(i[0] is not False for i in items),
                                     "revisando": False}
            self._pintar_chequeo(items)
            self._actualizar_boton_iniciar()
            return
        self._pintar_chequeo(items + [(None, "Revisando los teléfonos…", "")])
        seriales = {t["id"]: app.dispositivos.serial_de(t["id"]) for t in android}

        def trabajo():
            resultado = []
            for t in android:
                serial = seriales.get(t["id"])
                if not serial:
                    continue
                try:
                    info = app.dispositivos.revisar(serial, paquete)
                except Exception as e:
                    resultado.append((False, f"{t['nombre']}: no responde", str(e)))
                    continue
                resultado.append((info["whatsapp"], f"{t['nombre']}: {nombre_app} instalado",
                                  f"No tiene {nombre_app}. Cámbialo en Ajustes › WhatsApp si usas la otra app."))
                if self.modo == "humano" and not self.imagen:
                    resultado.append((info["teclado"] or os.path.exists(config.ADBKB_APK),
                                      f"{t['nombre']}: teclado ADB " + ("listo" if info["teclado"] else
                                                                        "se instalará al empezar"), ""))
                if info["bateria"] is not None and info["bateria"] < 20:
                    resultado.append((None, f"{t['nombre']}: batería al {info['bateria']} %",
                                      "Conéctalo al cargador para un envío largo."))
            return resultado

        def listo(resultado):
            if self.paso != 3:
                return
            ok = all(r[0] is not False for r in items + resultado)
            self._revision_estado = {"ok": ok, "revisando": False}
            self._pintar_chequeo(items + resultado)
            self._actualizar_boton_iniciar()
        app.en_segundo_plano(trabajo, listo, lambda e: listo([(False, "No se pudo revisar los teléfonos", str(e))]))

    def _pintar_chequeo(self, items):
        filas = []
        for ok, texto_, ayuda in items:
            if ok is None:
                icono, color = (ft.Icons.INFO_OUTLINE, estilo.AMBAR) if ayuda else (None, None)
            else:
                icono, color = (ft.Icons.CHECK_CIRCLE, estilo.VERDE) if ok else (ft.Icons.CANCEL, estilo.ROJO)
            marca = ft.Icon(icono, size=18, color=color) if icono else estilo.girando(16)
            columna = [ft.Text(texto_, size=13)]
            if ayuda and not ok:
                columna.append(secundario(ayuda, 11.5))
            filas.append(ft.Row([marca, ft.Column(columna, spacing=0, expand=True)], spacing=10,
                                vertical_alignment=ft.CrossAxisAlignment.START))
        self.chequeo.controls = filas
        actualizar(self.chequeo)

    def _actualizar_boton_iniciar(self):
        boton_ = getattr(self, "boton_iniciar", None)
        if boton_ is None:
            return
        estado = self._revision_estado
        boton_.disabled = not estado.get("ok") or self.app.motor.activo
        boton_.tooltip = ("Ya hay un envío en curso" if self.app.motor.activo else
                          "Revisando las cuentas…" if estado.get("revisando") else
                          "Resuelve lo marcado en rojo" if not estado.get("ok") else None)
        actualizar(boton_)

    # ── Guardar e iniciar ──

    def _crear(self):
        saludos, cierres = self._listas()
        self.app.db.guardar_ajustes(saludos=saludos or config.SALUDOS, cierres=cierres or config.CIERRES,
                                    variar=bool(self.variar.value), baja_activa=bool(self.baja.value),
                                    baja_texto=(self.baja_texto.value or "").strip(), modo=self.modo)
        self.app.recargar_ajustes()
        return self.app.db.crear_campana({
            "nombre": (self.nombre.value or "").strip() or "Campaña", "mensaje": self.mensaje.value.strip(),
            "saludos": saludos, "cierres": cierres, "variar": bool(self.variar.value), "baja": self._texto_baja(),
            "imagen": self.imagen or "", "modo": self.modo, "telefonos": sorted(self.elegidos),
            "canal": self.canal},
            self._a_enviar_final())

    def _terminar(self, campana_id):
        self.app.secciones.pop("nueva", None)
        self.app.ver_campana(campana_id)

    def _guardar(self):
        campana_id = self._crear()
        self.app.aviso("Campaña guardada. Ábrela cuando quieras y pulsa «Iniciar envío».", "ok")
        self._terminar(campana_id)

    def _iniciar(self):
        campana_id = self._crear()
        try:
            self.app.motor.iniciar(campana_id, sorted(self.elegidos))
        except ValueError as e:
            self.app.aviso(f"La campaña quedó guardada, pero no pudo empezar: {e}", "aviso", duracion=8000)
        self._terminar(campana_id)
