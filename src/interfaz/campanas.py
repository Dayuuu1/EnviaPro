"""Campañas: todos los envíos con su estado y avance. Tocar una abre su detalle."""

import flet as ft

from nucleo import config
from nucleo.utils import fh_relativa, plural, sin_tildes

from . import estilo
from .componentes import COLOR_TIPO, barra_conteo, insignia_campana
from .estilo import Tabla, accion, actualizar, boton, campo, con_evento, secundario

FILTROS = [("todas", "Todas"), ("pendientes", "Con pendientes"), ("terminadas", "Terminadas")]


class Campanas:
    def __init__(self, app):
        self.app = app
        self.filtro = "todas"
        self.zonas = {}
        self.buscar = campo(None, pista="Buscar campaña por nombre", icono=ft.Icons.SEARCH, ancho=300,
                            on_change=con_evento(lambda e: self.refrescar()))
        self.chips = ft.Row(spacing=6)
        self.subtitulo = secundario("", 13)
        self.tabla = Tabla([("Campaña", None), ("Estado", 130), ("Avance", 200), ("Enviados", 80, "der"),
                            ("No enviados", 95, "der"), ("Pendientes", 90, "der"), ("Respondieron", 100, "der"),
                            ("Canal", 140)],
                           al_tocar=self._abrir, alto_fila=58,
                           vacio=estilo.estado_vacio(ft.Icons.CAMPAIGN_OUTLINED, "Aún no hay campañas",
                                                     "Una campaña es una lista de números y un mensaje. Prepara la "
                                                     "primera en cuatro pasos.",
                                                     [boton("Nueva campaña", ft.Icons.ADD_COMMENT_OUTLINED,
                                                            accion(app.nueva_campana), "primario")]))
        self.control = ft.Container(ft.Column([
            estilo.encabezado("Campañas", self.subtitulo, [estilo.zona(self.zonas, "acciones", ft.Row([
                boton("Nueva campaña", ft.Icons.ADD_COMMENT_OUTLINED, accion(app.nueva_campana), "primario")]))]),
            ft.Row([self.buscar, self.chips], spacing=12),
            estilo.zona(self.zonas, "tabla", self.tabla.control),
        ], spacing=16, expand=True), padding=ft.Padding.symmetric(horizontal=28, vertical=24), expand=True)
        app.escuchar_motor(self._evento)

    def al_mostrar(self, **_):
        self.refrescar()

    def _evento(self, tipo, _datos):
        if self.app.seccion_viva("campanas") is self and tipo in ("progreso", "fin", "estado"):
            self.refrescar()

    def _pintar_chips(self):
        self.chips.controls = [estilo.chip(t, k == self.filtro, accion(self._filtrar, k)) for k, t in FILTROS]
        actualizar(self.chips)

    def _filtrar(self, clave):
        self.filtro = clave
        self.refrescar()

    def refrescar(self):
        self._pintar_chips()
        campanas = self.app.db.campanas()
        self.subtitulo.value = (f"{plural(len(campanas), 'campaña')} · "
                                f"{sum(c['conteo']['enviado'] for c in campanas):,} mensajes enviados en total"
                                if campanas else "Tus envíos aparecerán aquí")
        texto = sin_tildes((self.buscar.value or "").strip().lower())
        if texto:
            campanas = [c for c in campanas if texto in sin_tildes(c["nombre"].lower())]
        if self.filtro == "pendientes":
            campanas = [c for c in campanas if c["conteo"]["pendiente"] and c["estado"] != "terminada"]
        elif self.filtro == "terminadas":
            campanas = [c for c in campanas if c["estado"] == "terminada"]
        motor = self.app.motor
        filas = []
        for c in campanas:
            conteo = c["conteo"]
            en_curso = motor.activo and motor.campana_id == c["id"]
            filas.append((c["id"], [
                ft.Column([ft.Text(c["nombre"], size=13.5, weight=ft.FontWeight.W_600, max_lines=1,
                                   overflow=ft.TextOverflow.ELLIPSIS),
                           secundario(f"{fh_relativa(c['creada'])} · {plural(conteo['total'], 'número')}" +
                                      (" · con imagen" if c["imagen"] else ""), 11.5)], spacing=1, tight=True),
                insignia_campana(c["estado"], motor.estado if en_curso else None),
                ft.Column([barra_conteo(conteo, 6),
                           secundario(f"{conteo['procesados']} de {conteo['total']}", 11)], spacing=4, tight=True),
                estilo.celda_texto(f"{conteo['enviado']:,}", peso=ft.FontWeight.W_600),
                estilo.celda_texto(f"{conteo['fallido'] + conteo['sin_whatsapp']:,}", secundario_=True),
                estilo.celda_texto(f"{conteo['pendiente']:,}", secundario_=not conteo["pendiente"]),
                estilo.celda_texto(f"{conteo.get('respuestas', 0):,}", secundario_=not conteo.get("respuestas")),
                self._canal(c),
            ]))
        self.tabla.filas(filas)
        actualizar(self.subtitulo)

    @staticmethod
    def _canal(c):
        """WhatsApp o Telegram, y debajo la forma de envío (la de los teléfonos Android)."""
        canal = c.get("canal") or "whatsapp"
        forma = ("Con imagen" if c["imagen"] else
                 config.MODOS.get(c["modo"], ("",))[0].split(" (")[0] if canal == "whatsapp" else "")
        color = COLOR_TIPO["telegram" if canal == "telegram" else "wa_qr"]
        return ft.Column([
            ft.Row([ft.Icon(ft.Icons.SEND if canal == "telegram" else ft.Icons.CHAT, size=14, color=color),
                    ft.Text(config.CANALES[canal]["nombre"], size=12.5, weight=ft.FontWeight.W_600)], spacing=5,
                   tight=True),
            *([secundario(forma, 11)] if forma else [])], spacing=1, tight=True)

    def _abrir(self, campana_id):
        self.app.ver_campana(campana_id)
