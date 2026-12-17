"""No contactar: números que nunca recibirán mensajes (pidieron no ser contactados, no tienen WhatsApp…).

Respetar a quien pide salir es lo que más protege a las cuentas: cada reporte por spam acerca un bloqueo."""

import flet as ft

from nucleo import numeros, reportes
from nucleo.utils import fh_relativa, numero_visible, plural

from . import estilo
from .estilo import Tabla, accion, actualizar, boton, campo, con_evento, secundario, tarea

LIMITE_FILAS = 500


class NoContactar:
    def __init__(self, app):
        self.app = app
        self.zonas = {}
        self.subtitulo = secundario("", 13)
        self.buscar = campo(None, pista="Buscar número o motivo", icono=ft.Icons.SEARCH, ancho=300,
                            on_change=con_evento(lambda e: self.refrescar()))
        self.nota = secundario("", 12)
        self.tabla = Tabla([("Número", 180), ("Motivo", None), ("Agregado", 140), ("", 48, "centro")], alto_fila=46,
                           vacio=estilo.estado_vacio(ft.Icons.PERSON_OFF_OUTLINED, "La lista está vacía",
                                                     "Agrega aquí a quien te pida no recibir más mensajes. Esos "
                                                     "números se quitan solos de todas las campañas.",
                                                     [boton("Agregar números", ft.Icons.ADD,
                                                            accion(self._agregar), "primario")]))
        self.control = ft.Container(ft.Column([
            estilo.encabezado("No contactar", self.subtitulo, [estilo.zona(self.zonas, "acciones", ft.Row([
                boton("Exportar", ft.Icons.DOWNLOAD_OUTLINED, tarea(self._exportar), "fantasma"),
                boton("Importar archivo", ft.Icons.UPLOAD_FILE, tarea(self._importar)),
                boton("Agregar números", ft.Icons.ADD, accion(self._agregar), "primario"),
            ], spacing=8))]),
            estilo.aviso_caja("Si alguien responde «no me escribas», «baja» o similar, agrégalo aquí. Cada reporte por "
                              "spam acerca un bloqueo; respetar a quien pide salir es la mejor protección.",
                              estilo.AZUL, ft.Icons.SHIELD_OUTLINED),
            ft.Row([self.buscar, ft.Container(expand=True), self.nota]),
            estilo.zona(self.zonas, "tabla", self.tabla.control),
        ], spacing=16, expand=True), padding=ft.Padding.symmetric(horizontal=28, vertical=24), expand=True)

    def al_mostrar(self, **_):
        self.refrescar()

    def refrescar(self):
        db = self.app.db
        total = len(db.excluidos())
        self.subtitulo.value = (f"{plural(total, 'número')} que nunca recibirán mensajes" if total else
                                "Números que nunca recibirán mensajes")
        filas = db.exclusiones((self.buscar.value or "").strip() or None)
        self.nota.value = f"Se muestran {LIMITE_FILAS} de {len(filas):,}" if len(filas) > LIMITE_FILAS else ""
        self.tabla.filas([(f["numero"], [
            ft.Text(numero_visible(f["numero"]), size=13, weight=ft.FontWeight.W_600, selectable=True),
            estilo.celda_texto(f["motivo"], secundario_=True),
            estilo.celda_texto(fh_relativa(f["fecha"]), 12.5, secundario_=True),
            estilo.boton_icono(ft.Icons.DELETE_OUTLINE, "Quitar de la lista", accion(self._quitar, f["numero"]), 17),
        ]) for f in filas[:LIMITE_FILAS]])
        actualizar(self.subtitulo, self.nota)

    def _agregar(self):
        app = self.app
        texto_ = campo("Números", multiline=True, min_lines=6, max_lines=10, autofocus=True,
                       pista="Uno por línea. Ej.:\n987 654 321\n+51 912 345 678")
        motivo = campo("Motivo (opcional)", "Pidió no ser contactado", max_length=80)

        def guardar():
            lectura = numeros.leer_texto(texto_.value or "", app.ajustes.get("pais", "51"))
            if not lectura.contactos:
                app.aviso("No se encontró ningún número de celular válido.", "aviso")
                return
            n = app.db.excluir(lectura.numeros, (motivo.value or "").strip())
            app.cerrar_dialogo()
            extra = f" ({len(lectura.invalidos)} líneas no eran números)" if lectura.invalidos else ""
            app.aviso(f"{plural(n, 'número agregado', 'números agregados')}{extra}.", "ok")
            self.refrescar()
        app.dialogo("Agregar a «No contactar»", ft.Column([texto_, motivo], spacing=12, tight=True),
                    [boton("Cancelar", on_click=accion(app.cerrar_dialogo), tipo="fantasma"),
                     boton("Agregar", ft.Icons.ADD, accion(guardar), "primario")], ancho=460,
                    icono=ft.Icons.PERSON_OFF_OUTLINED)

    async def _importar(self):
        app = self.app
        ruta = await app.elegir_archivo("Números para «No contactar»", ["xlsx", "xlsm", "csv", "txt"])
        if not ruta:
            return
        try:
            lectura = numeros.leer_archivo(ruta, app.ajustes.get("pais", "51"))
        except Exception as e:
            app.aviso(f"No se pudo leer el archivo: {e}", "error", duracion=7000)
            return
        n = app.db.excluir(lectura.numeros, "Importado de archivo")
        app.aviso(f"{plural(n, 'número agregado', 'números agregados')} a «No contactar».", "ok")
        self.refrescar()

    async def _exportar(self):
        filas = self.app.db.exclusiones()
        if not filas:
            self.app.aviso("La lista está vacía.", "info")
            return
        ruta = await self.app.guardar_como("Guardar «No contactar»", "no_contactar.xlsx", ["xlsx"])
        if ruta:
            reportes.exportar_numeros_excel([f["numero"] for f in filas], ruta, "No contactar")
            self.app.aviso("Lista guardada.", "ok", "Abrir", lambda: self.app.abrir(ruta))

    def _quitar(self, numero):
        def si():
            self.app.db.quitar_exclusion(numero)
            self.refrescar()
        self.app.confirmar("¿Quitar de «No contactar»?", f"{numero_visible(numero)} podrá volver a recibir mensajes "
                                                         "en las próximas campañas.", "Quitar", si,
                           icono=ft.Icons.PERSON_ADD_ALT)
