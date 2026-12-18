"""Guías de uso: un recorrido por el programa y una guía para cada vista.

Cada paso oscurece la pantalla y deja a la vista solo el componente que explica, con una tarjeta que dice para qué
sirve («Anterior / Siguiente», ← → y Esc). Se muestran solas la primera vez (primero el
recorrido general y luego la guía de cada vista al abrirla) y se repiten desde «Ayuda», en la barra de estado.

Cómo se resalta sin conocer coordenadas: Flet no informa dónde quedó dibujado un control, así que en lugar de
recortar un agujero en una capa oscura se atenúa todo lo demás. Se busca el camino desde la raíz hasta el componente
y se baja la opacidad de los hermanos de cada eslabón; los fondos de los ancestros se vuelven transparentes y el fondo
de la página se oscurece. El componente conserva un fondo propio y recibe un anillo de color: queda iluminado
exactamente donde está, con cualquier tamaño de ventana. Al terminar se restaura cada propiedad tocada.

Las vistas anotan sus componentes con `estilo.zona(self.zonas, clave, control)`; aquí solo se escriben los textos.
Un paso cuya zona no existe o no se ve (permisos del rol, opciones apagadas) se omite.
"""

import asyncio
from dataclasses import dataclass

import flet as ft

from . import estilo
from .estilo import Marca, accion, boton, secundario

ATENUADO = 0.10                       # opacidad de lo que no se está explicando
FONDO = {False: "#0B1220", True: "#000000"}   # fondo de la página durante la guía (tema claro / oscuro)
ANCHO_TARJETA = 384
ALTO_TARJETA = 270                    # aproximado, para no salirse de la ventana al ubicarla junto al menú


@dataclass(frozen=True)
class Paso:
    titulo: str
    texto: str
    zona: str | None = None           # clave en las zonas de la vista; None = tarjeta centrada, todo atenuado
    lado: str = "abajo-der"           # dónde va la tarjeta (ver Guia._ubicacion)
    atajo: str = ""                   # teclas, separadas por espacios: «F9 F12»
    icono: str | None = None


# ── Textos ──

GENERAL = [
    Paso("Bienvenido a EnvíaPro",
         "Te mostramos en un minuto para qué sirve cada parte del programa. Avanza con «Siguiente» o con las flechas "
         "del teclado; Esc cierra la guía. Puedes volver a verla cuando quieras desde «Ayuda».",
         lado="pantalla", icono=ft.Icons.WAVING_HAND_OUTLINED),
    Paso("Inicio", "Cómo va el día: mensajes enviados, cuentas conectadas, respuestas, cuántos mensajes puedes "
         "enviar todavía hoy sin pasar los límites y avisos que requieren tu atención.", "menu:inicio", "menu"),
    Paso("Campañas", "Cada envío masivo es una campaña: una lista de números y un mensaje. Aquí ves su avance, las "
         "continúas si quedaron pendientes, reintentas los fallidos o descargas el reporte en Excel.",
         "menu:campanas", "menu"),
    Paso("Cuentas", "Las cuentas que envían: teléfonos Android conectados a la PC, cuentas de WhatsApp vinculadas "
         "con un código QR (como WhatsApp Web) y cuentas de Telegram. Puedes tener varias y combinarlas.",
         "menu:telefonos", "menu"),
    Paso("Respuestas y bajas", "Lo que te responden y la lista «No contactar». Quien responde «NO» pasa solo a esa "
         "lista: respetarlo es la mejor protección contra los reportes y los bloqueos.", "menu:contactos", "menu"),
    Paso("Ajustes", "La protección contra bloqueos, el horario de envío, la app de WhatsApp, las cuentas QR y "
         "Telegram, los textos por defecto, las bajas, las herramientas y el aspecto del programa.", "menu:ajustes",
         "menu"),
    Paso("Nueva campaña", "Prepara un envío en 4 pasos: los contactos, el mensaje, las cuentas y la revisión final.",
         "nueva", "menu-abajo", atajo="Ctrl+N", icono=ft.Icons.ADD_COMMENT_OUTLINED),
    Paso("Protección", "El nivel de protección activo y su riesgo. Tócalo para cambiarlo: «Muy seguro» para números "
         "nuevos, «Equilibrado» para el día a día.", "proteccion", "menu-abajo", icono=ft.Icons.SHIELD_OUTLINED),
    Paso("Barra de estado", "Te dice siempre si ADB está listo y cuántas cuentas están conectadas.", "estado",
         "abajo-izq", icono=ft.Icons.INFO_OUTLINE),
    Paso("Ayuda", "Aquí vuelves a ver este recorrido, la guía de la vista en la que estás y los consejos para "
         "evitar bloqueos de WhatsApp.", "ayuda", "abajo-izq", icono=ft.Icons.HELP_OUTLINE),
]

GUIAS = {
    "general": ("Recorrido por EnvíaPro", ft.Icons.EXPLORE_OUTLINED, GENERAL),
    "inicio": ("Inicio", ft.Icons.SPACE_DASHBOARD_OUTLINED, [
        Paso("¿Para qué sirve el inicio?", "De un vistazo sabes cuánto enviaste, qué cuentas están listas y "
             "qué necesita tu atención.", lado="centro"),
        Paso("Indicadores del día", "Mensajes enviados hoy, cuentas conectadas, lo que aún puedes enviar hoy "
             "sin pasar los límites de protección y las respuestas recibidas.", "kpis", "abajo-der"),
        Paso("Actividad de 14 días", "Cada barra es un día: los enviados y los que no se pudieron enviar.",
             "grafico", "abajo-der"),
        Paso("Tus cuentas", "Cada cuenta con su conexión y su avance contra el límite de hoy.", "telefonos",
             "abajo-izq"),
        Paso("Requiere atención", "Avisos para resolver: falta ADB, cuentas desconectadas, sesiones cerradas o "
             "restringidas, campañas con pendientes. Tócalos para ir directo a resolverlos.", "alertas",
             "arriba-izq"),
    ]),
    "campanas": ("Campañas", ft.Icons.CAMPAIGN_OUTLINED, [
        Paso("¿Para qué sirve esta vista?", "Aquí están todos tus envíos, del más reciente al más antiguo.",
             lado="centro"),
        Paso("Nueva campaña", "Prepara un envío nuevo: contactos, mensaje, cuentas y revisión.", "acciones",
             "abajo-der"),
        Paso("Lista de campañas", "Toca una campaña para ver su avance, continuarla, reintentar los fallidos o "
             "descargar el reporte.", "tabla", "abajo-der"),
    ]),
    "nueva": ("Nueva campaña", ft.Icons.ADD_COMMENT_OUTLINED, [
        Paso("Cuatro pasos", "Primero los contactos, luego el mensaje, después el canal (WhatsApp o Telegram), las "
             "cuentas y la protección, y al final revisas todo antes de empezar. Puedes ir y volver entre pasos.",
             "pasos", "abajo-der"),
        Paso("El paso actual", "Completa lo que se pide. Los avisos en ámbar o rojo te dicen qué conviene cambiar "
             "para no arriesgar tus cuentas.", "cuerpo", "izq"),
        Paso("Avanzar", "«Continuar» revisa el paso antes de avanzar. En el último, «Iniciar envío» empieza la "
             "campaña.", "botones", "arriba-der"),
    ]),
    "detalle": ("Envío de una campaña", ft.Icons.SEND_OUTLINED, [
        Paso("¿Para qué sirve esta vista?", "Sigues el envío en vivo: cuántos van, qué hace cada cuenta, quién "
             "respondió y lo que va pasando.", lado="centro"),
        Paso("Avance", "Enviados, no enviados, sin la app, pendientes y cuántos respondieron.", "resumen",
             "abajo-der"),
        Paso("Controles", "Pausa (el mensaje en curso vuelve a la cola), reanuda o detén el envío. Cuando no está "
             "enviando, continúa con los pendientes o reintenta los fallidos.", "controles", "abajo-der"),
        Paso("Cuentas", "Qué hace cada cuenta ahora: escribiendo, en pausa de protección, descansando o "
             "esperando el horario.", "telefonos", "abajo-der"),
        Paso("Destinatarios y actividad", "Cambia entre la lista de números y la «Actividad»: todo lo que pasó, "
             "con la hora y la cuenta.", "registro", "arriba-izq"),
        Paso("La lista", "Cada número con su estado y su respuesta; filtra por enviados, no enviados, sin la app o "
             "«Respondieron». «Exportar» la guarda en Excel.", "destinatarios", "arriba-der"),
    ]),
    "telefonos": ("Cuentas", ft.Icons.DEVICES_OUTLINED, [
        Paso("¿Para qué sirve esta vista?", "Las cuentas que envían los mensajes: teléfonos Android, WhatsApp "
             "vinculado con QR y Telegram. Ves su conexión, cuántos mensajes llevan hoy, sus respuestas y si alguna "
             "está restringida o calentando.", lado="centro"),
        Paso("Agregar y conectar", "«Agregar cuenta» te deja elegir: un teléfono por cable, tu WhatsApp con un "
             "código QR (como WhatsApp Web) o tu Telegram. «Conectar todos» vuelve a conectar los teléfonos sin "
             "cable.", "acciones", "abajo-der"),
        Paso("Tus cuentas", "Filtra por tipo, envía un mensaje de prueba y usa los tres puntos para renombrar, "
             "ponerle un límite propio, marcarla como número nuevo, volver a vincularla o quitarla.", "lista",
             "abajo-der"),
    ]),
    "contactos": ("Respuestas y bajas", ft.Icons.REPLY_ALL, [
        Paso("¿Para qué sirve?", "Aquí ves lo que te responden y la lista «No contactar»: quien pidió no recibir más "
             "mensajes. Las campañas omiten esos números siempre, aunque estén en tu Excel.", lado="centro"),
        Paso("Respuestas o No contactar", "Cambia entre lo que te respondieron y la lista de bajas. Quien responde "
             "«NO» o «BAJA» pasa solo a «No contactar».", "pestanas", "abajo-der"),
        Paso("Agregar", "Pega números o carga un archivo. También puedes agregar los de una campaña.", "acciones",
             "abajo-der"),
        Paso("La lista", "En «Respuestas», «Dar de baja» pasa a quien lo pidió con otras palabras. En «No "
             "contactar», busca un número o quítalo si la persona vuelve a aceptar mensajes.", "tabla",
             "abajo-der"),
    ]),
    "ajustes": ("Ajustes", ft.Icons.SETTINGS_OUTLINED, [
        Paso("¿Para qué sirven los ajustes?", "Aquí adaptas EnvíaPro a tu forma de trabajar.", lado="centro"),
        Paso("Apartados", "Protección, horario, WhatsApp, cuentas QR y Telegram, mensajes por defecto, respuestas "
             "y bajas, herramientas, aspecto y datos.",
             "menu", "der"),
        Paso("Opciones", "Casi todo se guarda al momento; los textos largos tienen su botón «Guardar».", "cuerpo",
             "abajo-izq"),
    ]),
}

ATAJOS = [
    ("En cualquier vista", [("Ctrl+N", "Nueva campaña"), ("F11", "Pantalla completa")]),
    ("En las guías", [("Flecha_derecha", "Siguiente paso"), ("Flecha_izquierda", "Paso anterior"),
                      ("Esc", "Cerrar la guía")]),
]

CONSEJOS = [
    (ft.Icons.PERSON_SEARCH_OUTLINED, "Escribe a quien te conoce",
     "Lo que más bloquea una cuenta son los reportes. Envía solo a personas que te dieron su número (alumnos, "
     "clientes) y diles quién eres en la primera línea."),
    (ft.Icons.TIMER_OUTLINED, "Ritmo humano",
     "Usa «Muy seguro» (viene por defecto), sobre todo si escribes a quien no te tiene guardado. Las pausas al azar "
     "y los descansos hacen que el envío parezca hecho a mano."),
    (ft.Icons.TRENDING_UP, "Calienta los números nuevos",
     "Toda cuenta nueva empieza con pocos mensajes al día y sube sola. Si agregas una cuenta que ya existía y "
     "nunca envió en masa, márcala igual como «número nuevo» en Cuentas."),
    (ft.Icons.FACT_CHECK_OUTLINED, "Usa listas limpias",
     "Si muchos números no tienen WhatsApp, la lista es vieja o comprada: es la que más reportes trae. EnvíaPro "
     "pausa el envío para avisarte."),
    (ft.Icons.SHUFFLE, "Que ningún mensaje sea igual",
     "Activa «Variar cada mensaje», usa {nombre} y variantes como {Hola|Buenas}."),
    (ft.Icons.LINK_OFF, "Cuidado con los enlaces",
     "Nunca uses acortadores (bit.ly…). Si puedes, deja el enlace para cuando te respondan."),
    (ft.Icons.FRONT_HAND_OUTLINED, "Respeta a quien no quiere",
     "Deja activo el texto para darse de baja: quien responde «NO» pasa solo a «No contactar». Si alguien lo pide "
     "con otras palabras, dalo de baja desde «Respuestas y bajas»."),
    (ft.Icons.DEVICES_OUTLINED, "Reparte entre varias cuentas",
     "Mejor varias cuentas con pocos mensajes cada una que una sola al límite. Puedes combinar teléfonos y cuentas "
     "vinculadas con QR en la misma campaña."),
    (ft.Icons.PHONELINK_SETUP, "Usa la cuenta también como persona",
     "Responde los mensajes, guarda contactos y conversa. Una cuenta que solo envía masivos es sospechosa."),
    (ft.Icons.GPP_MAYBE_OUTLINED, "Si llega una restricción, para",
     "EnvíaPro detiene el envío solo, deja descansar la cuenta (48 horas, más si se repite) y después la vuelve a "
     "calentar. Revisa la lista y el mensaje antes de seguir."),
]


def tiene_guia(clave):
    return clave in GUIAS


def tecla(texto_):
    """Una tecla dibujada como tal. Las flechas van como ícono: la fuente de la versión web no trae «←»."""
    flechas = {"Flecha_derecha": ft.Icons.ARROW_FORWARD, "Flecha_izquierda": ft.Icons.ARROW_BACK}
    if texto_ in flechas:
        contenido = ft.Icon(flechas[texto_], size=13)
    else:
        contenido = ft.Text(texto_, size=11.5, weight=ft.FontWeight.W_600, font_family="Consolas")
    return ft.Container(contenido,
                        padding=ft.Padding.symmetric(horizontal=7, vertical=2), border_radius=5,
                        bgcolor=ft.Colors.SURFACE_CONTAINER, border=ft.Border.all(1, ft.Colors.OUTLINE_VARIANT))


def _opaco(color):
    """Un color que tapa lo de atrás (los de `with_opacity` llevan «,opacidad»)."""
    return bool(color) and color != ft.Colors.TRANSPARENT and "," not in str(color)


def _hijos(control):
    hijos = []
    contenido = getattr(control, "content", None)
    if isinstance(contenido, ft.Control):
        hijos.append(contenido)
    controles = getattr(control, "controls", None)
    if isinstance(controles, list):
        hijos += [c for c in controles if isinstance(c, ft.Control)]
    return hijos


def ruta_hasta(raiz, objetivo):
    """Los controles desde `raiz` hasta `objetivo` (ambos incluidos), o None si no está en el árbol o algún
    eslabón está oculto."""
    pila = [(raiz, [raiz])]
    vistos = set()
    while pila:
        nodo, ruta = pila.pop()
        if getattr(nodo, "visible", True) is False:
            continue
        if nodo is objetivo:
            return ruta
        if id(nodo) in vistos:
            continue
        vistos.add(id(nodo))
        pila.extend((hijo, ruta + [hijo]) for hijo in reversed(_hijos(nodo)))
    return None


class Guia:
    def __init__(self, app):
        self.app = app
        self.clave = None
        self.pasos = []                 # [(Paso, control o None)]
        self.i = 0
        self.capa = None
        self.automatica = False
        self._cambios = []              # (control, atributo, valor original)
        self._tocados = set()
        self._boton = None

    @property
    def activa(self):
        return self.capa is not None

    # ── Lo que ya se vio (se guarda en los ajustes) ──

    def estado(self):
        ajustes = self.app.db.ajustes()
        return {"vistas": list(ajustes.get("guias_vistas") or []),
                "automaticas": bool(ajustes.get("guias_automaticas", True))}

    def automaticas(self):
        return self.estado()["automaticas"]

    def fijar_automaticas(self, valor):
        self.app.db.guardar_ajustes(guias_automaticas=bool(valor))

    def reiniciar(self):
        """Vuelve a mostrar todas las guías (recorrido incluido) como la primera vez."""
        self.app.db.guardar_ajustes(guias_vistas=[], guias_automaticas=True)

    def _marcar_vista(self, clave):
        if clave:
            vistas = sorted(set(self.estado()["vistas"]) | {clave})
            self.app.db.guardar_ajustes(guias_vistas=vistas)

    def _pendiente(self, clave):
        if self.activa or self.app.vista != "principal" or clave not in GUIAS:
            return False
        estado = self.estado()
        if not estado["automaticas"] or clave in estado["vistas"]:
            return False
        return clave == "general" or "general" in estado["vistas"]   # primero el recorrido general

    # ── Arranque automático ──

    def al_iniciar(self):
        if self._pendiente("general"):
            self.app.page.run_task(self._mostrar_luego, "general")

    def al_entrar(self, seccion):
        if self._pendiente(seccion):
            self.app.page.run_task(self._mostrar_luego, seccion)

    async def _mostrar_luego(self, clave):
        await asyncio.sleep(0.6)        # que la vista termine de dibujarse y de cargar sus datos
        sigue_ahi = clave == "general" or self.app.seccion == clave
        if sigue_ahi and self._pendiente(clave) and not self.app.hay_dialogo():
            self.iniciar(clave, automatica=True)

    # ── Recorrido ──

    def iniciar(self, clave, automatica=False):
        """Muestra la guía `clave` («general» o una sección). Devuelve False si no hay nada que mostrar."""
        app = self.app
        if clave not in GUIAS or app.vista != "principal" or not app.shell:
            return False
        self.cerrar(marcar=False)
        if clave == "general":
            zonas = app.shell.zonas
        else:
            if app.seccion != clave:
                if clave in ("nueva", "detalle"):
                    return False
                app.ir(clave)
            zonas = getattr(app.secciones.get(clave), "zonas", {})
        pasos = []
        for paso in GUIAS[clave][2]:
            if paso.zona is None:
                pasos.append((paso, None))
                continue
            control = zonas.get(paso.zona)
            if control is not None and ruta_hasta(app.raiz, control):
                pasos.append((paso, control))
        if not any(control for _, control in pasos):
            return False
        self.clave, self.pasos, self.i, self.automatica = clave, pasos, 0, automatica
        self.tarjeta = ft.Container(width=ANCHO_TARJETA, bgcolor=ft.Colors.SURFACE, border_radius=16,
                                    padding=ft.Padding.only(left=20, right=12, top=16, bottom=14),
                                    border=ft.Border.all(1, ft.Colors.OUTLINE_VARIANT),
                                    shadow=ft.BoxShadow(blur_radius=40, spread_radius=2, offset=ft.Offset(0, 14),
                                                        color=ft.Colors.with_opacity(0.45, "#000000")))
        self.soporte = ft.Container(self.tarjeta, animate=ft.Animation(260, ft.AnimationCurve.EASE_OUT_CUBIC))
        self.capa = ft.Stack([
            ft.Container(bgcolor=ft.Colors.TRANSPARENT, on_click=accion(lambda: None)),   # bloquea la app debajo
            self.soporte,
        ], fit=ft.StackFit.EXPAND)
        app.page.overlay.append(self.capa)
        self._pintar()
        return True

    def siguiente(self):
        if not self.activa:
            return
        if self.i >= len(self.pasos) - 1:
            self.cerrar()
            return
        self.i += 1
        self._pintar()

    def anterior(self):
        if self.activa and self.i > 0:
            self.i -= 1
            self._pintar()

    def cerrar(self, marcar=True):
        """Termina la guía y deja todo como estaba. `marcar`: ya no se mostrará sola."""
        if not self.activa:
            return
        clave = self.clave
        self._restaurar()
        try:
            self.app.page.overlay.remove(self.capa)
        except ValueError:
            pass
        self.capa, self.clave, self.pasos, self._boton = None, None, [], None
        self.app.page.update()
        if not marcar:
            return
        self._marcar_vista(clave)
        vista = self.app.secciones.get(self.app.seccion)
        if hasattr(vista, "enfocar"):
            self.app.page.run_task(vista.enfocar)
        if clave == "general":
            self.al_entrar(self.app.seccion)    # sigue la guía de la vista en la que está

    def no_mostrar_mas(self):
        self.fijar_automaticas(False)
        self.cerrar()
        self.app.aviso("Listo, no se mostrarán solas. Las encuentras en «Ayuda», abajo a la izquierda.", tipo="info")

    async def tecla(self, e):
        if e.key == "Escape":
            self.cerrar()
        elif e.key in ("Arrow Right", "Page Down"):
            self.siguiente()
        elif e.key in ("Arrow Left", "Page Up"):
            self.anterior()

    # ── Resaltado ──

    def _fijar(self, control, atributo, valor):
        if (id(control), atributo) not in self._tocados:
            self._tocados.add((id(control), atributo))
            self._cambios.append((control, atributo, getattr(control, atributo)))
        setattr(control, atributo, valor)

    def _restaurar(self):
        for control, atributo, valor in reversed(self._cambios):
            setattr(control, atributo, valor)
        self._cambios, self._tocados = [], set()

    def _resaltar(self, objetivo):
        app = self.app
        self._fijar(app.page, "bgcolor", FONDO[app.page.theme_mode == ft.ThemeMode.DARK])
        if objetivo is None:
            if app.raiz.content is not None:
                self._fijar(app.raiz.content, "opacity", ATENUADO)
            return None
        ruta = ruta_hasta(app.raiz, objetivo)
        if not ruta:
            return None
        fondo = ft.Colors.SURFACE_CONTAINER_LOW
        for nodo in ruta[:-1]:
            if isinstance(nodo, ft.Container) and _opaco(nodo.bgcolor):
                fondo = nodo.bgcolor          # el fondo sobre el que se ve normalmente
        for padre, hijo in zip(ruta, ruta[1:]):
            hermanos = getattr(padre, "controls", None)
            if isinstance(hermanos, list):
                for otro in hermanos:
                    if otro is not hijo and isinstance(otro, ft.Control) and hasattr(otro, "opacity"):
                        self._fijar(otro, "opacity", ATENUADO)
            if isinstance(padre, ft.Container) and padre.bgcolor is not None:
                self._fijar(padre, "bgcolor", ft.Colors.TRANSPARENT)
                if padre.shadow:
                    self._fijar(padre, "shadow", None)
        self._fijar(objetivo, "bgcolor", objetivo.bgcolor if _opaco(objetivo.bgcolor) else fondo)
        self._fijar(objetivo, "shadow", [
            ft.BoxShadow(spread_radius=3, blur_radius=0, color=Marca.acento_oscuro),
            ft.BoxShadow(spread_radius=8, blur_radius=30, color=ft.Colors.with_opacity(0.55, Marca.acento_oscuro)),
        ])
        return ruta

    async def _traer(self, ruta, objetivo):
        """Desplaza la columna que contiene al componente para que quede a la vista."""
        for nodo in reversed(ruta[:-1]):
            if getattr(nodo, "scroll", None) is not None and hasattr(nodo, "scroll_to"):
                try:
                    await nodo.scroll_to(scroll_key=objetivo.key, duration=350)
                except Exception:
                    pass
                return

    async def _enfocar_boton(self):
        try:
            if self._boton is not None:
                await self._boton.focus()
        except Exception:
            pass

    def _pintar(self):
        app = self.app
        self._restaurar()
        paso, control = self.pasos[self.i]
        ruta = self._resaltar(control)
        self.tarjeta.content = self._contenido(paso)
        alineacion, relleno = self._ubicacion(paso)
        self.soporte.alignment, self.soporte.padding = alineacion, relleno
        app.page.update()
        if ruta and control is not None and control.key is not None:
            app.page.run_task(self._traer, ruta, control)
        app.page.run_task(self._enfocar_boton)

    def _ubicacion(self, paso):
        izquierda = 236 + 24             # ANCHO_LATERAL de la app + margen
        lado = paso.lado
        if lado == "menu":
            y = self.app.shell.y_menu.get(paso.zona, 200) - 34
            alto = self.app.page.height or 0
            if alto and y + ALTO_TARJETA > alto - 36:
                return ft.Alignment.BOTTOM_LEFT, ft.Padding.only(left=izquierda - 6, bottom=36)
            return ft.Alignment.TOP_LEFT, ft.Padding.only(left=izquierda - 6, top=max(16, y))
        return {
            "pantalla": (ft.Alignment.CENTER, ft.Padding.all(24)),
            "centro": (ft.Alignment.CENTER, ft.Padding.only(left=izquierda, right=24)),
            "menu-abajo": (ft.Alignment.BOTTOM_LEFT, ft.Padding.only(left=izquierda - 6, bottom=36)),
            "abajo-der": (ft.Alignment.BOTTOM_RIGHT, ft.Padding.only(right=32, bottom=48)),
            "abajo-izq": (ft.Alignment.BOTTOM_LEFT, ft.Padding.only(left=izquierda, bottom=48)),
            "arriba-der": (ft.Alignment.TOP_RIGHT, ft.Padding.only(right=32, top=24)),
            "arriba-izq": (ft.Alignment.TOP_LEFT, ft.Padding.only(left=izquierda, top=24)),
            "der": (ft.Alignment.CENTER_RIGHT, ft.Padding.only(right=32)),
            "izq": (ft.Alignment.CENTER_LEFT, ft.Padding.only(left=izquierda)),
        }.get(lado, (ft.Alignment.BOTTOM_RIGHT, ft.Padding.only(right=32, bottom=48)))

    def _contenido(self, paso):
        titulo_guia, icono_guia, _ = GUIAS[self.clave]
        n, i = len(self.pasos), self.i
        nombre = ""
        ultimo = i == n - 1
        cabecera = ft.Row([
            estilo.icono_caja(paso.icono or self._icono_de(paso) or icono_guia, Marca.primario, 40),
            ft.Column([
                ft.Text(titulo_guia.upper(), size=10.5, weight=ft.FontWeight.W_700, color=Marca.acento_claro,
                        style=ft.TextStyle(letter_spacing=0.8)),
                ft.Text(paso.titulo.format(nombre=nombre), size=17, weight=ft.FontWeight.W_700),
            ], spacing=2, expand=True, tight=True),
            estilo.boton_icono(ft.Icons.CLOSE, "Cerrar la guía (Esc)", accion(self.cerrar), 18,
                               ft.Colors.ON_SURFACE_VARIANT),
        ], spacing=12, vertical_alignment=ft.CrossAxisAlignment.START)
        cuerpo = [cabecera,
                  ft.Container(ft.Text(paso.texto.format(nombre=nombre), size=13.5), padding=ft.Padding.only(right=8))]
        if paso.atajo:
            cuerpo.append(ft.Row([ft.Icon(ft.Icons.KEYBOARD_OUTLINED, size=16, color=ft.Colors.ON_SURFACE_VARIANT),
                                  secundario("Atajo:", 12), *[tecla(t) for t in paso.atajo.split()]], spacing=6))
        progreso = ft.Row([
            ft.ProgressBar(value=(i + 1) / n, expand=True, bar_height=4, border_radius=2, color=Marca.primario,
                           bgcolor=ft.Colors.SURFACE_CONTAINER_HIGHEST),
            secundario(f"{i + 1} de {n}", 11.5),
        ], spacing=10, vertical_alignment=ft.CrossAxisAlignment.CENTER)
        self._boton = boton("Entendido" if ultimo else "Siguiente", ft.Icons.CHECK if ultimo else ft.Icons.ARROW_FORWARD,
                            accion(self.siguiente), "primario", alto=36)
        botones = ft.Row([
            boton("Saltar guía", on_click=accion(self.cerrar), tipo="fantasma", alto=36) if not ultimo
            else ft.Container(),
            ft.Container(expand=True),
            boton("Anterior", on_click=accion(self.anterior), alto=36) if i else ft.Container(),
            self._boton,
        ], spacing=8)
        cuerpo += [ft.Container(progreso, padding=ft.Padding.only(top=4, right=8)), botones]
        if self.automatica and i == 0:
            cuerpo.append(ft.Container(
                ft.Text("No mostrar las guías automáticamente", size=11.5, color=ft.Colors.ON_SURFACE_VARIANT,
                        style=ft.TextStyle(decoration=ft.TextDecoration.UNDERLINE)),
                on_click=accion(self.no_mostrar_mas), padding=ft.Padding.only(top=2), ink=True, border_radius=4,
                tooltip="Podrás verlas cuando quieras desde «Ayuda», en la barra de estado"))
        return ft.Column(cuerpo, spacing=12, tight=True)

    def _icono_de(self, paso):
        if paso.zona and paso.zona.startswith("menu:"):
            from .app import SECCIONES
            for clave, _, icono, _, _ in SECCIONES:
                if clave == paso.zona[5:]:
                    return icono
        return None


def dialogo_atajos(app):
    filas = []
    for grupo, atajos in ATAJOS:
        filas.append(estilo.etiqueta(grupo))
        for teclas, que in atajos:
            filas.append(ft.Row([ft.Container(ft.Row([tecla(t) for t in teclas.split()], spacing=4), width=110),
                                 ft.Text(que, size=13)], spacing=12))
        filas.append(ft.Container(height=4))
    app.dialogo("Atajos de teclado", ft.Column(filas, spacing=8, tight=True), [
        boton("Cerrar", on_click=accion(app.cerrar_dialogo), tipo="primario")], ancho=440,
        icono=ft.Icons.KEYBOARD_OUTLINED)


def dialogo_consejos(app):
    """Las buenas prácticas para no perder las cuentas de WhatsApp."""
    filas = [secundario("WhatsApp no publica sus reglas, pero estas prácticas reducen mucho el riesgo de que una "
                        "cuenta sea restringida o suspendida:", 13)]
    for icono, titulo_, texto_ in CONSEJOS:
        filas.append(ft.Row([estilo.icono_caja(icono, Marca.primario, 34),
                             ft.Column([ft.Text(titulo_, size=13.5, weight=ft.FontWeight.W_600),
                                        secundario(texto_, 12.5)], spacing=2, expand=True)],
                            spacing=12, vertical_alignment=ft.CrossAxisAlignment.START))
    app.dialogo("Cómo evitar bloqueos de WhatsApp", ft.Column(filas, spacing=14, tight=True,
                                                               scroll=ft.ScrollMode.AUTO), [
        boton("Entendido", on_click=accion(app.cerrar_dialogo), tipo="primario")], ancho=560,
        icono=ft.Icons.SHIELD_OUTLINED, alto_maximo=520)
