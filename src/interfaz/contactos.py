"""Respuestas y bajas: lo que responden a las campañas y la lista «No contactar» (números que nunca recibirán
mensajes: pidieron no ser contactados, no tienen la app…).

Respetar a quien pide salir es lo que más protege a las cuentas: cada reporte por spam acerca un bloqueo. Por eso
quien responde «NO» pasa solo a «No contactar» (si está activado en Ajustes) y desde aquí se puede pasar a mano a
quien lo pidió con otras palabras."""

import flet as ft

from nucleo import numeros, reportes
from nucleo.utils import fh_relativa, numero_visible, plural

from . import estilo
from .estilo import Tabla, accion, actualizar, boton, campo, con_evento, secundario, tarea

LIMITE_FILAS = 500
PESTANAS = [("respuestas", "Respuestas", ft.Icons.REPLY_ALL), ("bajas", "No contactar", ft.Icons.PERSON_OFF_OUTLINED)]


class NoContactar:
    def __init__(self, app):
        self.app = app
        self.zonas = {}
        self.pestana = "respuestas"
        self.solo_bajas = False
        self.subtitulo = secundario("", 13)
        self.selector = ft.Container()
        self.filtro = ft.Container()
        self.buscar = campo(None, pista="Buscar número o motivo", icono=ft.Icons.SEARCH, ancho=300,
                            on_change=con_evento(lambda e: self._pintar_tabla()))
        self.nota = secundario("", 12)
        self.consejo = ft.Container()
        self.tabla = Tabla([("Número", 180), ("Motivo", None), ("Agregado", 140), ("", 48, "centro")], alto_fila=46,
                           vacio=estilo.estado_vacio(ft.Icons.PERSON_OFF_OUTLINED, "La lista está vacía",
                                                     "Agrega aquí a quien te pida no recibir más mensajes. Esos "
                                                     "números se quitan solos de todas las campañas.",
                                                     [boton("Agregar números", ft.Icons.ADD,
                                                            accion(self._agregar), "primario")]))
        self.tabla_respuestas = Tabla(
            [("Número", 150), ("Respuesta", None), ("Cuenta", 130), ("Campaña", 170), ("Cuándo", 110),
             ("", 150, "centro")], alto_fila=50,
            vacio=estilo.estado_vacio(ft.Icons.REPLY_ALL, "Todavía no hay respuestas",
                                      "Aquí aparece lo que te responden después de una campaña. En las cuentas QR y "
                                      "Telegram llega al momento; en los teléfonos, cuando EnvíaPro lee las "
                                      "notificaciones."))
        self.cuerpo = ft.Container(expand=True)
        self.control = ft.Container(ft.Column([
            estilo.encabezado("Respuestas y bajas", self.subtitulo, [estilo.zona(self.zonas, "acciones", ft.Row([
                boton("Exportar", ft.Icons.DOWNLOAD_OUTLINED, tarea(self._exportar), "fantasma"),
                boton("Importar archivo", ft.Icons.UPLOAD_FILE, tarea(self._importar)),
                boton("Agregar números", ft.Icons.ADD, accion(self._agregar), "primario"),
            ], spacing=8))]),
            self.consejo,
            ft.Row([estilo.zona(self.zonas, "pestanas", self.selector), self.filtro, ft.Container(expand=True),
                    self.nota, self.buscar], spacing=12),
            estilo.zona(self.zonas, "tabla", self.cuerpo),
        ], spacing=16, expand=True), padding=ft.Padding.symmetric(horizontal=28, vertical=24), expand=True)

    def al_mostrar(self, pestana=None, **_):
        if pestana in dict((k, t) for k, t, _i in PESTANAS):
            self.pestana = pestana
        self.refrescar()

    def refrescar(self):
        db = self.app.db
        total = len(db.excluidos())
        respuestas = db.total_respuestas()
        self.subtitulo.value = (f"{plural(respuestas, 'respuesta')} · {plural(total, 'número')} en «No contactar»"
                                if respuestas or total else "Lo que te responden y quién no quiere recibir más")
        conteo = {"respuestas": respuestas, "bajas": total}
        self.selector.content = estilo.segmentos(
            [(k, f"{t} ({conteo[k]:,})") for k, t, _i in PESTANAS], self.pestana, self._cambiar_pestana,
            iconos={k: i for k, _t, i in PESTANAS})
        if self.pestana == "respuestas":
            self.buscar.hint_text = "Buscar número o texto"
            self.filtro.content = estilo.chip("Solo bajas", self.solo_bajas, accion(self._alternar_solo_bajas),
                                              estilo.ROJO)
            auto = self.app.ajustes.get("baja_auto", True)
            self.consejo.content = estilo.aviso_caja(
                "Quien responde «NO», «BAJA» o similar pasa solo a «No contactar». Si alguien lo pide con otras "
                "palabras, usa «Dar de baja» en su respuesta." if auto else
                "La baja automática está apagada (Ajustes › Respuestas y bajas): pasa a mano a quien pida no recibir "
                "más mensajes.", estilo.AZUL if auto else estilo.AMBAR, ft.Icons.SHIELD_OUTLINED)
            self.cuerpo.content = self.tabla_respuestas.control
        else:
            self.buscar.hint_text = "Buscar número o motivo"
            self.filtro.content = None
            self.consejo.content = estilo.aviso_caja(
                "Si alguien responde «no me escribas», «baja» o similar, debe estar aquí. Cada reporte por spam acerca "
                "un bloqueo; respetar a quien pide salir es la mejor protección.", estilo.AZUL,
                ft.Icons.SHIELD_OUTLINED)
            self.cuerpo.content = self.tabla.control
        self._pintar_tabla(actualizar_=False)
        actualizar(self.subtitulo, self.selector, self.filtro, self.consejo, self.buscar, self.nota, self.cuerpo)

    def _cambiar_pestana(self, e):
        self.pestana = e.control.selected[0]
        self.buscar.value = ""
        self.refrescar()

    def _alternar_solo_bajas(self):
        self.solo_bajas = not self.solo_bajas
        self.refrescar()

    def _pintar_tabla(self, actualizar_=True):
        if self.pestana == "respuestas":
            self._pintar_respuestas()
        else:
            self._pintar_bajas()
        if actualizar_:
            actualizar(self.nota)

    def _pintar_bajas(self):
        filas = self.app.db.exclusiones((self.buscar.value or "").strip() or None)
        self.nota.value = f"Se muestran {LIMITE_FILAS} de {len(filas):,}" if len(filas) > LIMITE_FILAS else ""
        self.tabla.filas([(f["numero"], [
            ft.Text(numero_visible(f["numero"]), size=13, weight=ft.FontWeight.W_600, selectable=True),
            estilo.celda_texto(f["motivo"], secundario_=True),
            estilo.celda_texto(fh_relativa(f["fecha"]), 12.5, secundario_=True),
            estilo.boton_icono(ft.Icons.DELETE_OUTLINE, "Quitar de la lista", accion(self._quitar, f["numero"]), 17),
        ]) for f in filas[:LIMITE_FILAS]])

    def _pintar_respuestas(self):
        db = self.app.db
        filas = db.respuestas(limite=LIMITE_FILAS + 1, buscar=(self.buscar.value or "").strip() or None)
        if self.solo_bajas:
            filas = [f for f in filas if f["baja"]]
        self.nota.value = f"Se muestran las últimas {LIMITE_FILAS}" if len(filas) > LIMITE_FILAS else ""
        cuentas = {t["id"]: t["nombre"] for t in db.telefonos()}
        campanas = {}
        excluidos = db.excluidos()

        def nombre_campana(cid):
            if cid is None:
                return ""
            if cid not in campanas:
                campanas[cid] = (db.campana(cid) or {}).get("nombre", "")
            return campanas[cid]

        def accion_fila(f):
            if f["numero"] in excluidos:
                return estilo.insignia("Dio de baja" if f["baja"] else "En No contactar", estilo.ROJO,
                                       ft.Icons.PERSON_OFF_OUTLINED, 11)
            return boton("Dar de baja", ft.Icons.PERSON_REMOVE_OUTLINED, accion(self._dar_de_baja, f), "fantasma",
                         alto=30)
        self.tabla_respuestas.filas([(f["id"], [
            ft.Text(numero_visible(f["numero"]), size=13, weight=ft.FontWeight.W_600, selectable=True),
            ft.Text(f["texto"], size=12.5, max_lines=2, overflow=ft.TextOverflow.ELLIPSIS, selectable=True,
                    tooltip=f["texto"] if len(f["texto"]) > 60 else None),
            estilo.celda_texto(cuentas.get(f["telefono_id"], ""), 12.5, secundario_=True),
            estilo.celda_texto(nombre_campana(f["campana_id"]), 12.5, secundario_=True),
            estilo.celda_texto(fh_relativa(f["fecha"]), 12.5, secundario_=True),
            accion_fila(f),
        ]) for f in filas[:LIMITE_FILAS]])

    # ── Acciones ──

    def _dar_de_baja(self, fila):
        def si():
            corto = " ".join(fila["texto"].split())[:50]
            quitados = self.app.db.dar_de_baja(fila["numero"], f"Respondió: «{corto}»")
            extra = f" y se quitó de {plural(quitados, 'campaña pendiente', 'campañas pendientes')}" if quitados else ""
            self.app.aviso(f"{numero_visible(fila['numero'])} pasó a «No contactar»{extra}.", "ok")
            self.refrescar()
        self.app.confirmar("¿Pasar a «No contactar»?",
                           f"{numero_visible(fila['numero'])} no recibirá más mensajes de ninguna campaña.",
                           "Dar de baja", si, peligro=False, icono=ft.Icons.PERSON_REMOVE_OUTLINED)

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
            self.pestana = "bajas"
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
        self.pestana = "bajas"
        self.refrescar()

    async def _exportar(self):
        app = self.app
        if self.pestana == "respuestas":
            if not app.db.respuestas(limite=1):
                app.aviso("Todavía no hay respuestas.", "info")
                return
            ruta = await app.guardar_como("Guardar las respuestas", "respuestas.xlsx", ["xlsx"])
            if ruta:
                reportes.exportar_respuestas_excel(app.db, ruta)
                app.aviso("Respuestas guardadas.", "ok", "Abrir", lambda: app.abrir(ruta))
            return
        filas = app.db.exclusiones()
        if not filas:
            app.aviso("La lista está vacía.", "info")
            return
        ruta = await app.guardar_como("Guardar «No contactar»", "no_contactar.xlsx", ["xlsx"])
        if ruta:
            reportes.exportar_numeros_excel([f["numero"] for f in filas], ruta, "No contactar")
            app.aviso("Lista guardada.", "ok", "Abrir", lambda: app.abrir(ruta))

    def _quitar(self, numero):
        def si():
            self.app.db.quitar_exclusion(numero)
            self.refrescar()
        self.app.confirmar("¿Quitar de «No contactar»?", f"{numero_visible(numero)} podrá volver a recibir mensajes "
                                                         "en las próximas campañas.", "Quitar", si,
                           icono=ft.Icons.PERSON_ADD_ALT)
