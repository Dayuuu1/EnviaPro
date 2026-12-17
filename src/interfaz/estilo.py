"""Sistema de diseño (el mismo de InventaPro): el tema sale del color de la marca y todo lo demás es neutro.

- Superficies claras (u oscuras), tarjetas con borde fino y una barra lateral oscura teñida con el color de la
  marca.
- El texto sobre el color de la marca se elige por contraste (WCAG): blanco o casi negro.
- Los manejadores de eventos van envueltos: un error se registra y se avisa sin tumbar la pantalla.
"""

import inspect
import logging
import re
import flet as ft

from nucleo.utils import iniciales

RADIO = 10
RADIO_CHICO = 8
VERDE, AMBAR, ROJO, AZUL, GRIS, CIAN, VIOLETA = ("#16A34A", "#D97706", "#DC2626", "#2563EB", "#64748B", "#0891B2",
                                                  "#7C3AED")


# Se avisa a la app de cada acción (para el bloqueo por inactividad) y de cada error inesperado en un
# manejador (para mostrar un aviso en lugar de la pantalla de error de Flet).
al_actividad = None
al_error = None
_log = logging.getLogger("enviapro.interfaz")


# ── Color ──

def es_hex(valor):
    return bool(re.fullmatch(r"#?[0-9A-Fa-f]{6}", (valor or "").strip()))


def normalizar_hex(valor, defecto="#0F766E"):
    valor = (valor or "").strip()
    if not es_hex(valor):
        return defecto
    return "#" + valor.lstrip("#").upper()


def _rgb(color):
    color = normalizar_hex(color)
    return tuple(int(color[i:i + 2], 16) for i in (1, 3, 5))


def _hex(r, g, b):
    return "#%02X%02X%02X" % tuple(max(0, min(255, round(v))) for v in (r, g, b))


def mezclar(a, b, t):
    """Color entre a (t=0) y b (t=1)."""
    (r1, g1, b1), (r2, g2, b2) = _rgb(a), _rgb(b)
    return _hex(r1 + (r2 - r1) * t, g1 + (g2 - g1) * t, b1 + (b2 - b1) * t)


def luminancia(color):
    def canal(c):
        c /= 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = _rgb(color)
    return 0.2126 * canal(r) + 0.7152 * canal(g) + 0.0722 * canal(b)


def contraste(a, b):
    la, lb = sorted((luminancia(a), luminancia(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def texto_sobre(color):
    return "#FFFFFF" if contraste(color, "#FFFFFF") >= contraste(color, "#0F172A") else "#0F172A"


def suave(color, opacidad=0.12):
    return ft.Colors.with_opacity(opacidad, color)


CONTRASTE_AA = 4.5   # WCAG 2.1 nivel AA para texto normal


def fondo_blanco(color, minimo=CONTRASTE_AA):
    """El mismo tono, oscurecido solo lo necesario para que el texto BLANCO encima cumpla el contraste AA.

    Los botones y etiquetas de color llevan siempre texto blanco: con colores medios (cian, verde, naranja)
    la fórmula de contraste elegiría texto oscuro, que se ve apagado sobre un botón de color."""
    base = normalizar_hex(color)
    tono, paso = base, 0.0
    while contraste(tono, "#FFFFFF") < minimo and paso < 0.9:
        paso += 0.03
        tono = mezclar(base, "#000000", paso)
    return tono


def acento_sobre(color, fondo, minimo=CONTRASTE_AA):
    """El mismo tono, aclarado u oscurecido lo necesario para leerse como texto o ícono sobre `fondo`."""
    base = normalizar_hex(color)
    destino = "#FFFFFF" if luminancia(fondo) < 0.2 else "#000000"
    tono, paso = base, 0.0
    while contraste(tono, fondo) < minimo and paso < 0.9:
        paso += 0.03
        tono = mezclar(base, destino, paso)
    return tono


class Marca:
    """Colores derivados del color de la empresa (se recalculan al cambiarlo).

    - primario: el color tal cual lo eligió la empresa (gráficos, detalles decorativos).
    - boton: fondo para botones y etiquetas con texto blanco (contraste AA garantizado).
    - acento_claro / acento_oscuro: texto e íconos de la marca sobre fondo claro / oscuro.
    """
    primario = boton = acento_claro = "#2563EB"
    acento_oscuro = "#60A5FA"
    texto_boton = "#FFFFFF"
    lateral = "#0F172A"
    lateral_texto = "#CBD5E1"

    @classmethod
    def fijar(cls, color):
        color = normalizar_hex(color)
        cls.primario = color
        cls.boton = fondo_blanco(color)
        cls.texto_boton = "#FFFFFF"
        cls.acento_claro = acento_sobre(color, "#FFFFFF")
        cls.acento_oscuro = acento_sobre(color, "#111827")
        cls.lateral = mezclar(color, "#0B1020", 0.86)
        cls.lateral_texto = "#CBD5E1"


def tema(color, oscuro=False):
    color = normalizar_hex(color)
    if oscuro:
        # En oscuro, «primary» es el acento claro (enlaces, interruptores, bordes con foco). Los botones
        # rellenos no lo usan: llevan Marca.boton con texto blanco (ver boton()).
        primario = acento_sobre(color, "#111827")
        esquema = ft.ColorScheme(
            primary=primario, on_primary=texto_sobre(primario),
            primary_container=mezclar(color, "#0B1220", 0.72), on_primary_container=mezclar(color, "#FFFFFF", 0.78),
            secondary="#94A3B8", on_secondary="#0F172A", secondary_container="#1E293B",
            on_secondary_container="#E2E8F0", tertiary=VIOLETA, error="#F87171", on_error="#0F172A",
            surface="#111827", on_surface="#E5E7EB", on_surface_variant="#94A3B8",
            surface_container_lowest="#0B1220", surface_container_low="#0E1525", surface_container="#162033",
            surface_container_high="#1E293B", surface_container_highest="#293548",
            outline="#334155", outline_variant="#1E293B", inverse_surface="#E5E7EB", on_inverse_surface="#111827",
            shadow="#000000",
        )
    else:
        esquema = ft.ColorScheme(
            primary=fondo_blanco(color), on_primary="#FFFFFF",
            primary_container=mezclar(color, "#FFFFFF", 0.87), on_primary_container=mezclar(color, "#000000", 0.4),
            secondary="#475569", on_secondary="#FFFFFF", secondary_container="#E2E8F0",
            on_secondary_container="#1E293B", tertiary=VIOLETA, error="#DC2626", on_error="#FFFFFF",
            surface="#FFFFFF", on_surface="#0F172A", on_surface_variant="#64748B",
            surface_container_lowest="#FFFFFF", surface_container_low="#F5F7FA", surface_container="#EEF2F6",
            surface_container_high="#E5EAF0", surface_container_highest="#D9E0E8",
            outline="#CBD5E1", outline_variant="#E2E8F0", inverse_surface="#1E293B", on_inverse_surface="#F8FAFC",
            shadow="#0F172A",
        )
    return ft.Theme(color_scheme=esquema, visual_density=ft.VisualDensity.COMPACT,
                    scrollbar_theme=ft.ScrollbarTheme(thickness=8, radius=4))


# ── Eventos ──

def _actividad():
    if al_actividad:
        try:
            al_actividad()
        except Exception:
            pass


def _fallo(error):
    """Un manejador falló: se registra con su traza y se avisa sin tumbar la pantalla."""
    _log.error("Error en la interfaz: %s", error, exc_info=(type(error), error, error.__traceback__))
    if al_error:
        try:
            al_error(error)
        except Exception:
            pass


def _protegido(manejador):
    manejador._protegido = True
    return manejador


def accion(funcion, *args, **kwargs):
    """Manejador asíncrono que llama a `funcion(*args, **kwargs)` en el bucle de Flet."""
    async def manejador(_=None):
        _actividad()
        try:
            funcion(*args, **kwargs)
        except Exception as e:
            _fallo(e)
    return _protegido(manejador)


def tarea(corrutina, *args, **kwargs):
    """Manejador que espera una función asíncrona (selector de archivos…)."""
    async def manejador(_=None):
        _actividad()
        try:
            await corrutina(*args, **kwargs)
        except Exception as e:
            _fallo(e)
    return _protegido(manejador)


def con_evento(funcion):
    """Manejador que pasa el evento a `funcion(e)`."""
    async def manejador(e):
        _actividad()
        try:
            funcion(e)
        except Exception as ex:
            _fallo(ex)
    return _protegido(manejador)


def seguro(manejador):
    """Envuelve cualquier manejador (síncrono o asíncrono) para que un error no tumbe la interfaz."""
    if manejador is None or getattr(manejador, "_protegido", False):
        return manejador

    async def envoltura(e=None):
        _actividad()
        try:
            resultado = manejador(e)
            if inspect.isawaitable(resultado):
                await resultado
        except Exception as ex:
            _fallo(ex)
    return _protegido(envoltura)


def actualizar(*controles):
    for control in controles:
        try:
            control.update()
        except (RuntimeError, AssertionError, AttributeError):
            pass


# ── Texto ──

def texto(valor, tam=13, peso=None, color=None, **opciones):
    return ft.Text(valor, **{"size": tam, "weight": peso, "color": color, **opciones})


def secundario(valor, tam=12, **opciones):
    """Texto gris de apoyo. Acepta otro `color` (u otro parámetro) sin chocar con los de por defecto."""
    return ft.Text(valor, **{"size": tam, "color": ft.Colors.ON_SURFACE_VARIANT, **opciones})


def titulo(valor, tam=22):
    return ft.Text(valor, size=tam, weight=ft.FontWeight.W_700)


def etiqueta(valor, color=ft.Colors.ON_SURFACE_VARIANT):
    return ft.Text(valor.upper(), size=10.5, weight=ft.FontWeight.W_600, color=color,
                   style=ft.TextStyle(letter_spacing=0.8))


# ── Controles ──

def separador(vertical=False, color=ft.Colors.OUTLINE_VARIANT):
    if vertical:
        return ft.VerticalDivider(width=1, thickness=1, color=color)
    return ft.Divider(height=1, thickness=1, color=color)


def _forma(radio=RADIO_CHICO):
    return ft.RoundedRectangleBorder(radius=radio)


def boton(texto_, icono=None, on_click=None, tipo="secundario", tooltip=None, disabled=False, expand=None,
          alto=38):
    """`tipo`: primario, secundario, tonal, fantasma o peligro."""
    on_click = seguro(on_click)
    relleno = ft.Padding.symmetric(horizontal=16, vertical=0)
    if tipo in ("primario", "peligro"):
        fondo = fondo_blanco(ROJO) if tipo == "peligro" else Marca.boton
        control = ft.FilledButton(content=texto_, icon=icono, on_click=on_click, style=ft.ButtonStyle(
            shape=_forma(), padding=relleno,
            bgcolor={ft.ControlState.DISABLED: ft.Colors.with_opacity(0.12, ft.Colors.ON_SURFACE),
                     ft.ControlState.HOVERED: mezclar(fondo, "#000000", 0.10),
                     ft.ControlState.DEFAULT: fondo},
            color={ft.ControlState.DISABLED: ft.Colors.with_opacity(0.38, ft.Colors.ON_SURFACE),
                   ft.ControlState.DEFAULT: "#FFFFFF"},
            icon_color={ft.ControlState.DISABLED: ft.Colors.with_opacity(0.38, ft.Colors.ON_SURFACE),
                        ft.ControlState.DEFAULT: "#FFFFFF"},
            text_style=ft.TextStyle(weight=ft.FontWeight.W_600)))
    elif tipo == "tonal":
        control = ft.FilledTonalButton(content=texto_, icon=icono, on_click=on_click,
                                       style=ft.ButtonStyle(shape=_forma(), padding=relleno))
    elif tipo == "fantasma":
        control = ft.TextButton(content=texto_, icon=icono, on_click=on_click,
                                style=ft.ButtonStyle(shape=_forma(), padding=ft.Padding.symmetric(horizontal=12)))
    else:
        control = ft.OutlinedButton(content=texto_, icon=icono, on_click=on_click, style=ft.ButtonStyle(
            shape=_forma(), padding=relleno,
            side={ft.ControlState.DISABLED: ft.BorderSide(1, ft.Colors.OUTLINE_VARIANT),
                  ft.ControlState.DEFAULT: ft.BorderSide(1, ft.Colors.OUTLINE)},
            color={ft.ControlState.DISABLED: ft.Colors.with_opacity(0.38, ft.Colors.ON_SURFACE),
                   ft.ControlState.DEFAULT: ft.Colors.ON_SURFACE},
            icon_color={ft.ControlState.DISABLED: ft.Colors.with_opacity(0.38, ft.Colors.ON_SURFACE),
                        ft.ControlState.DEFAULT: ft.Colors.ON_SURFACE_VARIANT}))
    control.height = alto
    control.tooltip = tooltip
    control.disabled = disabled
    control.expand = expand
    return control


def boton_icono(icono, tooltip=None, on_click=None, tam=18, color=None, disabled=False):
    return ft.IconButton(icon=icono, icon_size=tam, tooltip=tooltip, on_click=seguro(on_click), icon_color=color,
                         disabled=disabled, style=ft.ButtonStyle(shape=_forma(), padding=8))


def campo(etiqueta_=None, valor="", ancho=None, expand=None, pista=None, icono=None, contrasena=False, **opciones):
    parametros = dict(
        label=etiqueta_, value=valor, width=ancho, expand=expand, hint_text=pista, prefix_icon=icono,
        password=contrasena, can_reveal_password=contrasena, dense=True, text_size=13.5, border_radius=RADIO_CHICO,
        border_color=ft.Colors.OUTLINE, focused_border_color=ft.Colors.PRIMARY, border_width=1,
        content_padding=ft.Padding.symmetric(horizontal=12, vertical=12), counter="")
    parametros.update(opciones)
    return ft.TextField(**parametros)


def campo_hora(valor="", ancho=74, **opciones):
    parametros = dict(ancho=ancho, pista="00:00", max_length=5, counter="",
                      input_filter=ft.InputFilter(regex_string=r"^[0-9:]*$"), text_align=ft.TextAlign.CENTER)
    parametros.update(opciones)
    return campo(None, valor, **parametros)


def desplegable(etiqueta_, opciones, valor=None, on_change=None, ancho=None, expand=None, **extra):
    """`opciones`: [(clave, texto)]."""
    parametros = dict(label=etiqueta_, value=None if valor is None else str(valor), width=ancho, expand=expand,
                      options=[ft.DropdownOption(key=str(k), text=t) for k, t in opciones], on_select=seguro(on_change),
                      dense=True, text_size=13.5, border_radius=RADIO_CHICO, border_color=ft.Colors.OUTLINE,
                      focused_border_color=ft.Colors.PRIMARY, menu_height=360)
    parametros.update(extra)
    return ft.Dropdown(**parametros)


def tarjeta(contenido, padding=18, expand=None, width=None, height=None, bgcolor=ft.Colors.SURFACE, radio=RADIO,
            on_click=None, visible=True):
    return ft.Container(content=contenido, padding=padding, expand=expand, width=width, height=height,
                        bgcolor=bgcolor, border_radius=radio, border=ft.Border.all(1, ft.Colors.OUTLINE_VARIANT),
                        on_click=on_click, visible=visible,
                        shadow=ft.BoxShadow(blur_radius=12, spread_radius=-6, offset=ft.Offset(0, 2),
                                            color=ft.Colors.with_opacity(0.10, "#0F172A")))


def zona(registro, clave, control):
    """Anota `control` en `registro` (el dict `zonas` de una vista) para que la guía de uso pueda resaltarlo.

    Si no es un Container se envuelve en uno transparente que hereda su `expand` y `visible`: el diseño no cambia
    y la guía tiene dónde poner el fondo y el anillo del resaltado. La clave de desplazamiento permite traerlo a la
    vista cuando está más abajo en una columna con scroll.
    """
    if isinstance(control, ft.Container):
        envoltura = control
    else:
        envoltura = ft.Container(control, bgcolor=ft.Colors.TRANSPARENT, border_radius=RADIO,
                                 clip_behavior=ft.ClipBehavior.NONE, expand=control.expand,
                                 visible=control.visible)
    if envoltura.key is None:
        envoltura.key = ft.ScrollKey(f"guia-{clave}-{id(registro)}")
    registro[clave] = envoltura
    return envoltura


def insignia(texto_, color, icono=None, tam=11.5):
    contenido = ft.Text(texto_, size=tam, weight=ft.FontWeight.W_600, color=color)
    if icono:
        contenido = ft.Row([ft.Icon(icono, size=tam + 1, color=color), contenido], spacing=4, tight=True)
    return ft.Container(content=contenido, bgcolor=suave(color, 0.13), border_radius=20,
                        padding=ft.Padding.symmetric(horizontal=9, vertical=3))


def punto(color, tam=8):
    return ft.Container(width=tam, height=tam, border_radius=tam / 2, bgcolor=color)


def icono_caja(icono, color, tam=38, radio=None):
    return ft.Container(width=tam, height=tam, border_radius=radio if radio is not None else tam * 0.3,
                        alignment=ft.Alignment.CENTER, bgcolor=suave(color, 0.14),
                        content=ft.Icon(icono, size=tam * 0.52, color=color))


_COLORES_AVATAR = ["#2563EB", "#0F766E", "#7C3AED", "#DB2777", "#EA580C", "#0891B2", "#4F46E5", "#16A34A"]


def avatar(nombres, apellidos="", foto=None, tam=36, color=None):
    if foto:
        return ft.Container(width=tam, height=tam, border_radius=tam / 2, clip_behavior=ft.ClipBehavior.ANTI_ALIAS,
                            content=ft.Image(src=foto, width=tam, height=tam, fit=ft.BoxFit.COVER))
    clave = sum(ord(c) for c in (nombres or "") + (apellidos or ""))
    fondo = color or _COLORES_AVATAR[clave % len(_COLORES_AVATAR)]
    return ft.Container(width=tam, height=tam, border_radius=tam / 2, alignment=ft.Alignment.CENTER,
                        bgcolor=suave(fondo, 0.16),
                        content=ft.Text(iniciales(nombres, apellidos), size=tam * 0.38, weight=ft.FontWeight.W_700,
                                        color=fondo))


def kpi(titulo_, valor, icono, color, detalle=None, ancho=None):
    texto_valor = ft.Text(str(valor), size=26, weight=ft.FontWeight.W_700)
    texto_detalle = secundario(detalle or "", 11.5)
    control = tarjeta(ft.Column([
        ft.Row([secundario(titulo_, 12.5), ft.Container(expand=True), icono_caja(icono, color, 32)],
               vertical_alignment=ft.CrossAxisAlignment.CENTER),
        texto_valor, texto_detalle], spacing=2), padding=16, expand=ancho is None, width=ancho)
    control.data = (texto_valor, texto_detalle)
    return control


def fijar_kpi(control, valor, detalle=None):
    valor_t, detalle_t = control.data
    valor_t.value = str(valor)
    if detalle is not None:
        detalle_t.value = detalle


def encabezado(titulo_, subtitulo=None, acciones=None):
    textos = [titulo(titulo_)]
    if subtitulo is not None:
        textos.append(subtitulo if isinstance(subtitulo, ft.Control) else secundario(subtitulo, 13))
    return ft.Row([ft.Column(textos, spacing=2, expand=True), *(acciones or [])],
                  vertical_alignment=ft.CrossAxisAlignment.CENTER, spacing=8)


def estado_vacio(icono, titulo_, texto_, acciones=None, alto=None):
    controles = [
        ft.Container(width=64, height=64, border_radius=18, alignment=ft.Alignment.CENTER,
                     bgcolor=ft.Colors.SURFACE_CONTAINER, content=ft.Icon(icono, size=30,
                                                                          color=ft.Colors.ON_SURFACE_VARIANT)),
        ft.Text(titulo_, size=16, weight=ft.FontWeight.W_700, text_align=ft.TextAlign.CENTER),
        ft.Text(texto_, size=13, color=ft.Colors.ON_SURFACE_VARIANT, text_align=ft.TextAlign.CENTER, width=440),
    ]
    if acciones:
        controles.append(ft.Container(ft.Row(acciones, spacing=8, alignment=ft.MainAxisAlignment.CENTER),
                                      padding=ft.Padding.only(top=6)))
    return ft.Container(content=ft.Column(controles, horizontal_alignment=ft.CrossAxisAlignment.CENTER, spacing=8,
                                          tight=True),
                        alignment=ft.Alignment.CENTER, padding=32, expand=alto is None, height=alto)


def girando(tam=16, color=None):
    return ft.ProgressRing(width=tam, height=tam, stroke_width=2, color=color)


def fila_ajuste(icono, titulo_, descripcion=None, control=None):
    textos = ft.Column([ft.Text(titulo_, size=13.5, weight=ft.FontWeight.W_600)], spacing=2, expand=True)
    if descripcion is not None:
        textos.controls.append(descripcion if isinstance(descripcion, ft.Control) else secundario(descripcion, 12))
    fila = ft.Row([ft.Icon(icono, size=20, color=ft.Colors.ON_SURFACE_VARIANT), textos], spacing=16,
                  vertical_alignment=ft.CrossAxisAlignment.CENTER)
    if control is not None:
        fila.controls.append(control)
    return ft.Container(fila, padding=ft.Padding.symmetric(horizontal=18, vertical=12))


def grupo(filas):
    """Tarjeta con filas separadas por líneas finas (Ajustes)."""
    cuerpo = []
    for n, fila in enumerate(filas):
        if n:
            cuerpo.append(separador())
        cuerpo.append(fila)
    return tarjeta(ft.Column(cuerpo, spacing=0), padding=0)


# ── Tabla ──

class Tabla:
    """Tabla liviana con encabezado fijo, filas con hover y clic, y desplazamiento virtualizado.

    `columnas`: [(título, ancho)], ancho None = se estira. Alineación opcional como tercer elemento
    («izq», «der», «centro»)."""

    def __init__(self, columnas, al_tocar=None, alto_fila=50, vacio=None):
        self.columnas = columnas
        self.al_tocar = al_tocar
        self.alto_fila = alto_fila
        self.vacio = vacio or estado_vacio(ft.Icons.INBOX_OUTLINED, "Sin datos", "No hay nada que mostrar aquí.")
        cabecera = ft.Container(
            ft.Row([self._celda(ft.Text(c[0], size=11.5, weight=ft.FontWeight.W_600,
                                        color=ft.Colors.ON_SURFACE_VARIANT), c) for c in columnas], spacing=12),
            padding=ft.Padding.symmetric(horizontal=16, vertical=10), bgcolor=ft.Colors.SURFACE_CONTAINER_LOW,
            border=ft.Border(bottom=ft.BorderSide(1, ft.Colors.OUTLINE_VARIANT)),
        )
        self.lista = ft.ListView(expand=True, spacing=0, item_extent=None)
        self.cuerpo = ft.Container(self.lista, expand=True)
        self.control = ft.Container(
            ft.Column([cabecera, self.cuerpo], spacing=0, expand=True), expand=True, bgcolor=ft.Colors.SURFACE,
            border_radius=RADIO, border=ft.Border.all(1, ft.Colors.OUTLINE_VARIANT),
            clip_behavior=ft.ClipBehavior.ANTI_ALIAS)

    @staticmethod
    def _celda(control, columna):
        alinear = columna[2] if len(columna) > 2 else "izq"
        alineacion = {"izq": ft.Alignment.CENTER_LEFT, "der": ft.Alignment.CENTER_RIGHT,
                      "centro": ft.Alignment.CENTER}[alinear]
        if columna[1] is None:
            return ft.Container(control, expand=True, alignment=alineacion)
        return ft.Container(control, width=columna[1], alignment=alineacion)

    def filas(self, filas):
        """`filas`: [(dato, [controles])]; `dato` se entrega a al_tocar."""
        controles = []
        for dato, celdas in filas:
            fila = ft.Container(
                ft.Row([self._celda(c, col) for c, col in zip(celdas, self.columnas)], spacing=12,
                       vertical_alignment=ft.CrossAxisAlignment.CENTER),
                padding=ft.Padding.symmetric(horizontal=16, vertical=6), height=self.alto_fila,
                border=ft.Border(bottom=ft.BorderSide(1, ft.Colors.OUTLINE_VARIANT)),
                on_click=accion(self.al_tocar, dato) if self.al_tocar else None, ink=bool(self.al_tocar),
            )
            if self.al_tocar:
                _con_hover(fila)
            controles.append(fila)
        self.lista.controls = controles
        self.cuerpo.content = self.lista if controles else self.vacio
        actualizar(self.cuerpo)


def _con_hover(control, color=ft.Colors.SURFACE_CONTAINER_LOW):
    async def hover(e):
        control.bgcolor = color if e.data in (True, "true") else None
        actualizar(control)
    control.on_hover = hover


def celda_texto(valor, tam=13, peso=None, color=None, secundario_=False):
    return ft.Text(valor if valor not in (None, "") else "—", size=tam, weight=peso,
                   color=ft.Colors.ON_SURFACE_VARIANT if secundario_ else color, max_lines=1,
                   overflow=ft.TextOverflow.ELLIPSIS)


def celda_persona(nombre, detalle="", tam=34, color=None):
    return ft.Row([
        avatar(nombre, "", None, tam, color),
        ft.Column([ft.Text(nombre, size=13, weight=ft.FontWeight.W_600, max_lines=1,
                           overflow=ft.TextOverflow.ELLIPSIS),
                   secundario(detalle, 11.5, max_lines=1)], spacing=0, expand=True, tight=True),
    ], spacing=10, expand=True)


def campo_numero(etiqueta_=None, valor=None, decimales=2, ancho=None, negativo=False, **opciones):
    """Campo para montos y cantidades: acepta coma o punto decimal."""
    if isinstance(valor, (int, float)):
        valor = ((f"{valor:.{decimales}f}".rstrip("0").rstrip(".") if decimales else str(int(valor)))
                 if valor or valor == 0 else "")
    signo = "-?" if negativo else ""
    patron = rf"^{signo}[0-9]*[.,]?[0-9]{{0,{decimales}}}$" if decimales else rf"^{signo}[0-9]*$"
    parametros = dict(ancho=ancho, input_filter=ft.InputFilter(regex_string=patron), text_align=ft.TextAlign.RIGHT,
                      keyboard_type=ft.KeyboardType.NUMBER)
    parametros.update(opciones)
    return campo(etiqueta_, valor or "", **parametros)


def segmentos(opciones, valor, al_cambiar=None, tam=12.5, iconos=None):
    """SegmentedButton de una sola opción. `opciones`: [(clave, texto)]."""
    return ft.SegmentedButton(
        segments=[ft.Segment(value=k, label=ft.Text(t, size=tam),
                             icon=ft.Icon(iconos[k], size=16) if iconos and k in iconos else None)
                  for k, t in opciones],
        selected=[valor], show_selected_icon=False, on_change=con_evento(al_cambiar) if al_cambiar else None,
        style=ft.ButtonStyle(shape=ft.RoundedRectangleBorder(radius=8)))


def chip(texto_, activo=False, on_click=None, color=None):
    color = color or Marca.primario
    return ft.Container(
        ft.Text(texto_, size=12.5, weight=ft.FontWeight.W_600 if activo else None,
                color="#FFFFFF" if activo else ft.Colors.ON_SURFACE),
        padding=ft.Padding.symmetric(horizontal=12, vertical=6), border_radius=16, ink=True,
        bgcolor=fondo_blanco(color) if activo else ft.Colors.SURFACE,
        border=ft.Border.all(1, fondo_blanco(color) if activo else ft.Colors.OUTLINE_VARIANT),
        on_click=on_click)


def aviso_caja(texto_, color=AZUL, icono=ft.Icons.INFO_OUTLINE, tam=12.5):
    return ft.Container(ft.Row([ft.Icon(icono, size=18, color=color), secundario(texto_, tam, expand=True)],
                               spacing=10), bgcolor=suave(color, 0.08), border_radius=10, padding=12)
