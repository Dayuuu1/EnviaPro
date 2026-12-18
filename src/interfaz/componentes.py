"""Piezas de interfaz que usan varias vistas: insignias de estado, barra de avance y vista previa del mensaje."""

import flet as ft

from nucleo import config
from nucleo.campanas import ESTADOS_CAMPANA
from nucleo.reportes import estado_visible

from . import estilo
from .estilo import Marca, secundario

COLOR_CAMPANA = {"lista": estilo.AZUL, "enviando": estilo.VERDE, "pausada": estilo.AMBAR,
                 "detenida": estilo.GRIS, "terminada": estilo.VIOLETA}
ICONO_CAMPANA = {"lista": ft.Icons.SCHEDULE_SEND_OUTLINED, "enviando": ft.Icons.SEND,
                 "pausada": ft.Icons.PAUSE_CIRCLE_OUTLINE, "detenida": ft.Icons.STOP_CIRCLE_OUTLINED,
                 "terminada": ft.Icons.TASK_ALT}
COLOR_DESTINATARIO = {"pendiente": estilo.GRIS, "enviando": estilo.AZUL, "enviado": estilo.VERDE,
                      "fallido": estilo.ROJO, "sin_whatsapp": estilo.AMBAR}
COLOR_TELEFONO = {"listo": estilo.VERDE, "sin_autorizar": estilo.AMBAR, "offline": estilo.ROJO,
                  "sin_conexion": estilo.GRIS, "conectando": estilo.AZUL, "sin_vincular": estilo.AMBAR,
                  "necesita_clave": estilo.AMBAR, "sesion_cerrada": estilo.ROJO, "suspendida": estilo.ROJO,
                  "falla": estilo.ROJO}
# Tipo de cuenta: color e ícono propios para reconocerlas de un vistazo
COLOR_TIPO = {"android": "#16A34A", "wa_qr": "#0F766E", "telegram": "#0088CC"}
ICONO_TIPO = {"android": ft.Icons.SMARTPHONE, "wa_qr": ft.Icons.QR_CODE_2, "telegram": ft.Icons.SEND}
# Estado de un teléfono dentro de un envío (Motor.telefonos)
COLOR_TRABAJO = {"iniciando": estilo.AZUL, "enviando": estilo.VERDE, "pausa": estilo.CIAN,
                 "descanso": estilo.VIOLETA, "esperando": estilo.AMBAR, "pausado": estilo.AMBAR,
                 "fuera": estilo.ROJO, "restringido": estilo.ROJO, "terminado": estilo.GRIS}
ICONO_TRABAJO = {"iniciando": ft.Icons.HOURGLASS_TOP, "enviando": ft.Icons.EDIT_NOTE, "pausa": ft.Icons.TIMER_OUTLINED,
                 "descanso": ft.Icons.COFFEE_OUTLINED, "esperando": ft.Icons.SCHEDULE, "pausado": ft.Icons.PAUSE,
                 "fuera": ft.Icons.LINK_OFF, "restringido": ft.Icons.GPP_BAD_OUTLINED, "terminado": ft.Icons.DONE_ALL}


def insignia_campana(estado, motor_estado=None):
    texto = ESTADOS_CAMPANA.get(estado, estado)
    if estado == "enviando" and motor_estado == "pausado":
        texto, estado = "En pausa", "pausada"
    return estilo.insignia(texto, COLOR_CAMPANA.get(estado, estilo.GRIS), ICONO_CAMPANA.get(estado))


def insignia_destinatario(estado, canal="whatsapp"):
    return estilo.insignia(estado_visible(estado, canal), COLOR_DESTINATARIO.get(estado, estilo.GRIS))


def insignia_tipo(tipo, tam=11):
    """«Android», «WhatsApp QR» o «Telegram», con su color."""
    tipo = tipo or "android"
    return estilo.insignia(config.TIPOS_CUENTA.get(tipo, config.TIPOS_CUENTA["android"])["corto"],
                           COLOR_TIPO.get(tipo, estilo.GRIS), ICONO_TIPO.get(tipo), tam)


def barra_conteo(conteo, alto=8):
    """Barra apilada: enviados, no enviados, sin WhatsApp y pendientes."""
    total = max(1, conteo.get("total", 0))
    partes = []
    for clave, color in (("enviado", estilo.VERDE), ("fallido", estilo.ROJO), ("sin_whatsapp", estilo.AMBAR)):
        n = conteo.get(clave, 0)
        if n:
            partes.append(ft.Container(bgcolor=color, expand=max(1, round(1000 * n / total)), height=alto))
    resto = total - sum(conteo.get(k, 0) for k in ("enviado", "fallido", "sin_whatsapp"))
    if resto > 0 or not partes:
        partes.append(ft.Container(bgcolor=ft.Colors.SURFACE_CONTAINER_HIGHEST,
                                   expand=max(1, round(1000 * max(resto, 1) / total)), height=alto))
    return ft.Container(ft.Row(partes, spacing=0), border_radius=alto / 2, clip_behavior=ft.ClipBehavior.ANTI_ALIAS,
                        height=alto)


def leyenda_conteo(conteo, tam=12, canal="whatsapp"):
    piezas = []
    sin_cuenta = estado_visible("sin_whatsapp", canal).lower()
    for clave, texto, color in (("enviado", "enviados", estilo.VERDE), ("fallido", "no enviados", estilo.ROJO),
                                ("sin_whatsapp", sin_cuenta, estilo.AMBAR),
                                ("pendiente", "pendientes", estilo.GRIS)):
        n = conteo.get(clave, 0) + (conteo.get("enviando", 0) if clave == "pendiente" else 0)
        if n or clave in ("enviado", "pendiente"):
            piezas += [estilo.punto(color), secundario(f"{n} {texto}", tam)]
    return ft.Row(piezas, spacing=6, wrap=True)


def burbuja(texto, ancho=300):
    """Un mensaje dibujado como en el chat, para la vista previa."""
    return ft.Container(
        ft.Column([ft.Text(texto, size=13, color="#111B21", selectable=True),
                   ft.Row([ft.Text("10:24", size=10, color="#667781"),
                           ft.Icon(ft.Icons.DONE_ALL, size=14, color="#53BDEB")], spacing=3,
                          alignment=ft.MainAxisAlignment.END)], spacing=2, tight=True),
        bgcolor="#D9FDD3", padding=ft.Padding.only(left=10, right=8, top=7, bottom=5), width=ancho,
        border_radius=ft.BorderRadius.only(top_left=10, top_right=2, bottom_left=10, bottom_right=10),
        shadow=ft.BoxShadow(blur_radius=2, color=ft.Colors.with_opacity(0.15, "#000000"), offset=ft.Offset(0, 1)))


def fondo_chat(contenido, alto=None, expand=None):
    return ft.Container(contenido, bgcolor="#EFEAE2", border_radius=12, padding=14, height=alto, expand=expand,
                        border=ft.Border.all(1, ft.Colors.OUTLINE_VARIANT))


def aviso_riesgo(nivel, texto):
    colores = {"alto": (estilo.ROJO, ft.Icons.ERROR_OUTLINE), "medio": (estilo.AMBAR, ft.Icons.WARNING_AMBER_ROUNDED),
               "info": (Marca.acento_claro, ft.Icons.LIGHTBULB_OUTLINE)}
    color, icono = colores.get(nivel, colores["info"])
    return estilo.aviso_caja(texto, color, icono, 12.5)


def medidor_riesgo(nivel):
    color = {"bajo": estilo.VERDE, "medio": estilo.AMBAR, "alto": estilo.ROJO}[nivel]
    activo = {"bajo": 1, "medio": 2, "alto": 3}[nivel]
    return ft.Row([
        ft.Row([ft.Container(width=18, height=6, border_radius=3,
                             bgcolor=color if i < activo else ft.Colors.SURFACE_CONTAINER_HIGHEST)
                for i in range(3)], spacing=3),
        ft.Text(f"Riesgo {nivel}", size=12.5, weight=ft.FontWeight.W_600, color=color)], spacing=8)


class SelectorColor:
    """Paleta de colores de marca más un campo hexadecimal."""

    def __init__(self, valor, al_cambiar):
        from nucleo import config
        self.colores = config.COLORES_MARCA
        self.valor = estilo.normalizar_hex(valor)
        self.al_cambiar = al_cambiar
        self.muestras = ft.Row(wrap=True, spacing=8, run_spacing=8)
        self.hex = estilo.campo("Hexadecimal", self.valor, ancho=130, max_length=7, on_change=self._escrito)
        self.control = ft.Column([self.muestras, self.hex], spacing=10)
        self._pintar()

    def _pintar(self):
        self.muestras.controls = [
            ft.Container(width=34, height=34, border_radius=17, bgcolor=c, on_click=estilo.accion(self.fijar, c),
                         border=ft.Border.all(3, ft.Colors.ON_SURFACE) if c == self.valor else None,
                         content=ft.Icon(ft.Icons.CHECK, size=18, color=estilo.texto_sobre(c))
                         if c == self.valor else None, alignment=ft.Alignment.CENTER, tooltip=c)
            for c in self.colores]

    async def _escrito(self, e):
        if estilo.es_hex(e.control.value):
            self.fijar(estilo.normalizar_hex(e.control.value), escribir=False)

    def fijar(self, color, escribir=True):
        self.valor = color
        if escribir:
            self.hex.value = color
        self._pintar()
        estilo.actualizar(self.muestras, self.hex)
        self.al_cambiar(color)


# ── Animaciones del envío ──
# Las mueve un solo reloj de la app (App.animar, unas 3 veces por segundo y solo mientras hay un envío): cada pieza
# cambia sus propiedades y Flutter anima la transición; `paso(tic)` devuelve los controles que cambiaron.

_SUAVE = ft.AnimationCurve.EASE_IN_OUT


class Pulso:
    """Un círculo con un ícono que late y un anillo que respira a su alrededor: «estoy trabajando»."""

    def __init__(self, icono, color, tam=48):
        caja = round(tam * 1.6)
        self.anillo = ft.Container(width=tam, height=tam, border_radius=tam / 2, border=ft.Border.all(2, color),
                                   opacity=0.5, scale=1, animate_scale=ft.Animation(1000, ft.AnimationCurve.EASE_OUT),
                                   animate_opacity=ft.Animation(1000, ft.AnimationCurve.EASE_OUT))
        self.icono = ft.Icon(icono, size=round(tam * 0.44), color="#FFFFFF")
        self.centro = ft.Container(self.icono, width=tam, height=tam, border_radius=tam / 2, bgcolor=color,
                                   alignment=ft.Alignment.CENTER, scale=1, animate_scale=ft.Animation(500, _SUAVE),
                                   shadow=ft.BoxShadow(blur_radius=16, color=ft.Colors.with_opacity(0.35, color)))
        self.control = ft.Container(ft.Stack([
            ft.Container(self.anillo, alignment=ft.Alignment.CENTER, width=caja, height=caja),
            ft.Container(self.centro, alignment=ft.Alignment.CENTER, width=caja, height=caja),
        ]), width=caja, height=caja)
        self.activo = True
        self._afuera = False

    def fijar(self, activo, color=None, icono=None):
        self.activo = activo
        if color:
            self.anillo.border = ft.Border.all(2, color)
            self.centro.bgcolor = color
            self.centro.shadow = ft.BoxShadow(blur_radius=16, color=ft.Colors.with_opacity(0.35, color))
        if icono:
            self.icono.name = icono
        if not activo:
            self.anillo.scale, self.anillo.opacity, self.centro.scale, self._afuera = 1, 0, 1, False

    def paso(self, tic):
        if not self.activo or tic % 3:
            return []
        self._afuera = not self._afuera
        self.anillo.scale = 1.55 if self._afuera else 1
        self.anillo.opacity = 0 if self._afuera else 0.5
        self.centro.scale = 1.07 if self._afuera else 1
        return [self.anillo, self.centro]


class Escribiendo:
    """Tres puntos que saltan uno tras otro, como el «escribiendo…» de WhatsApp."""

    def __init__(self, color, tam=8):
        self.puntos = [ft.Container(width=tam, height=tam, border_radius=tam / 2, bgcolor=color, opacity=0.45,
                                    offset=ft.Offset(0, 0), animate_offset=ft.Animation(220, ft.AnimationCurve.EASE_OUT),
                                    animate_opacity=ft.Animation(220)) for _ in range(3)]
        self.control = ft.Row(self.puntos, spacing=tam / 2, tight=True)
        self._i = -1

    def paso(self, _tic):
        self._i = (self._i + 1) % 4
        for n, punto_ in enumerate(self.puntos):
            arriba = n == self._i
            punto_.offset = ft.Offset(0, -0.7 if arriba else 0)
            punto_.opacity = 1 if arriba else 0.45
        return self.puntos


class Cuenta:
    """Un anillo que se vacía con el tiempo que falta, y el tiempo en el centro."""

    def __init__(self, color, tam=46):
        self.anillo = ft.ProgressRing(value=1, stroke_width=4, color=color, width=tam, height=tam,
                                      bgcolor=ft.Colors.SURFACE_CONTAINER_HIGHEST)
        self.texto = ft.Text("", size=11, weight=ft.FontWeight.W_700, color=color)
        self.control = ft.Container(ft.Stack([
            self.anillo, ft.Container(self.texto, width=tam, height=tam, alignment=ft.Alignment.CENTER)]),
            width=tam, height=tam)

    def fijar(self, desde, hasta, momento, color=None):
        if color:
            self.anillo.color = self.texto.color = color
        total = (hasta - desde).total_seconds() if desde else 0
        faltan = max(0.0, (hasta - momento).total_seconds())
        self.anillo.value = min(1.0, faltan / total) if total > 0 else 0
        if faltan < 60:
            self.texto.value = f"{int(faltan) + 1} s"
        elif faltan < 3600:
            self.texto.value = f"{int(faltan // 60) + 1} min"
        else:
            self.texto.value = f"{faltan / 3600:.0f} h"
        return [self.anillo, self.texto]


# Los pasos de cada mensaje, en el orden en que ocurren (la pausa de protección es con el chat ya abierto).
PASOS_ENVIO = [("buscando", "Buscar", ft.Icons.PERSON_SEARCH_OUTLINED), ("leyendo", "Pausa", ft.Icons.HOURGLASS_TOP),
               ("escribiendo", "Escribir", ft.Icons.KEYBOARD_OUTLINED), ("enviando", "Enviar", ft.Icons.SEND)]


def pasos_envio(actual, color):
    """Los cuatro pasos de un mensaje con el actual resaltado y los anteriores tildados («enviado»: todos)."""
    claves = [c for c, _t, _i in PASOS_ENVIO]
    indice = len(claves) if actual == "enviado" else (claves.index(actual) if actual in claves else -1)
    piezas = []
    for n, (_clave, texto_, icono) in enumerate(PASOS_ENVIO):
        hecho, ahora_ = n < indice, n == indice
        relleno = color if hecho or ahora_ else ft.Colors.SURFACE_CONTAINER_HIGHEST
        piezas.append(ft.Column([
            ft.Container(ft.Icon(ft.Icons.CHECK if hecho else icono, size=14,
                                 color="#FFFFFF" if hecho or ahora_ else ft.Colors.ON_SURFACE_VARIANT),
                         width=26, height=26, border_radius=13, bgcolor=relleno, alignment=ft.Alignment.CENTER,
                         border=ft.Border.all(3, estilo.suave(color, 0.25)) if ahora_ else None),
            ft.Text(texto_, size=10.5, weight=ft.FontWeight.W_600 if ahora_ else None,
                    color=color if ahora_ else ft.Colors.ON_SURFACE_VARIANT),
        ], spacing=3, horizontal_alignment=ft.CrossAxisAlignment.CENTER, tight=True))
        if n + 1 < len(PASOS_ENVIO):
            piezas.append(ft.Container(height=2, expand=True, margin=ft.Margin.only(top=12),
                                       bgcolor=color if n < indice else ft.Colors.OUTLINE_VARIANT))
    return ft.Row(piezas, spacing=4, vertical_alignment=ft.CrossAxisAlignment.START)
