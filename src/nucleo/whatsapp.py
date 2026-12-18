"""Envío de un mensaje de WhatsApp en un teléfono, leyendo su pantalla para saber qué pasa en cada paso.

Tres formas de enviar:

- «humano»: abre WhatsApp, toca «Nuevo chat», busca el número, abre el chat y escribe el mensaje con el teclado
  ADB (admite tildes y emojis) al ritmo elegido: palabra por palabra, por frases o de una vez.
- «enlace»: abre wa.me/<número>?text=… con el mensaje ya escrito y toca Enviar.
- con imagen: comparte la imagen a WhatsApp directo al número con el texto como descripción y toca Enviar.

Nunca se espera un tiempo fijo «por si acaso»: se lee la pantalla hasta que aparece lo que se necesita (con un
máximo), así cada paso dura lo que tarda el teléfono. Nunca se da un mensaje por enviado sin evidencia: después de
tocar Enviar se vuelve a leer la pantalla y el texto tiene que haber desaparecido del cuadro de escritura (o la
vista previa de la imagen tiene que haberse cerrado). Si WhatsApp muestra que la cuenta está restringida se lanza
`CuentaRestringida` para detener ese teléfono.

Las respuestas de los destinatarios se leen sin tocar la pantalla: de las notificaciones del teléfono
(`dumpsys notification`) y, mientras envía «como una persona», de los chats sin leer de la lista de chats.
"""

import base64
import os
import random
import re
import threading
import time
from urllib.parse import quote

from . import config
from .adb import ATRAS, buscar_nodo, buscar_nodos, textos_visibles
from .mensajes import URL, clave_corta

ADBKB_PKG = "com.android.adbkeyboard"
ADBKB_IME = "com.android.adbkeyboard/.AdbIME"
GBOARD_IME = "com.google.android.inputmethod.latin/com.android.inputmethod.latin.LatinIME"

IMG_DIR = "/sdcard/Pictures/EnviaPro"
IMG_MIME = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}

AVISO_RESTRINGIDA = re.compile(r"restringid|restricted|nuevos chats|new chats", re.I)
PANTALLA_BLOQUEO = re.compile(r"cuenta (est[aá] )?restringida|n[uú]mero .*suspendido|est[aá] suspendid|"
                              r"is banned|account is restricted|banned from using", re.I)
SIN_WHATSAPP = re.compile(r"no est[aá] en whatsapp|isn.t on whatsapp|not on whatsapp|no tiene whatsapp", re.I)
VACIO = ("", "Mensaje", "Message", "Escribe un mensaje", "Type a message")
FIN_DE_FRASE = re.compile(r"[.!?…\n]\s*$")

# Filas del buscador de contactos que no son un contacto (opciones del menú)
_FILAS_MENU = {"", "Nuevo grupo", "Nuevo contacto", "Nueva comunidad", "Compartir enlace de invitación", "Ayuda",
               "Enviar mensaje a este mismo número.", "New group", "New contact", "New community"}
_FILA_CONTACTO = re.compile(r'<node[^>]*resource-id="[^"]*:id/contactpicker_row_name"[^>]*>')

_uris_imagen = {}                        # (serial, ruta, fecha) -> content:// de la imagen ya copiada
_candado_uris = threading.Lock()


class CuentaRestringida(RuntimeError):
    """WhatsApp muestra que la cuenta está restringida o suspendida."""


class Detenido(RuntimeError):
    """Se pidió detener o pausar el envío antes de tocar Enviar."""


class EnvioFallido(RuntimeError):
    """El mensaje no salió (el motivo va en el texto)."""


class SinWhatsApp(EnvioFallido):
    """El número no tiene WhatsApp (o Telegram, en una cuenta de Telegram)."""


class EsperaForzada(EnvioFallido):
    """La plataforma pide esperar antes de seguir (por ejemplo, el «FloodWait» de Telegram)."""

    def __init__(self, segundos, texto=""):
        super().__init__(texto or f"pide esperar {int(segundos)} s antes de seguir")
        self.segundos = max(1, int(segundos))


# ── Respuestas de los destinatarios ──

_TELEFONO = re.compile(r"[+\d\s\-().\u00a0\u202a\u202c]{8,}")
_RESUMEN = re.compile(r"^\d+ (mensajes|messages|chats|nuevos)|mensajes nuevos|new messages", re.I)
_EXTRA = r"^\s*android\.%s=\w+ \((.*)\)\s*$"


def numero_de_titulo(titulo):
    """Los dígitos de un título de chat que es un número sin guardar («+51 987 654 321»), o None si es un nombre."""
    titulo = (titulo or "").strip()
    if not _TELEFONO.fullmatch(titulo):
        return None
    digitos = re.sub(r"\D", "", titulo)
    return digitos if 8 <= len(digitos) <= 15 else None


def respuestas_en_notificaciones(salida, paquete):
    """[(número, texto)] de las notificaciones de WhatsApp de chats con números sin guardar, a partir de la salida de
    `dumpsys notification --noredact`. Se ignoran los resúmenes («3 mensajes nuevos») y los grupos."""
    salida = salida or ""
    encontradas = []
    for bloque in re.split(r"NotificationRecord\(", salida)[1:]:
        if f"pkg={paquete} " not in bloque and f"pkg={paquete}\n" not in bloque:
            continue
        titulo = re.search(_EXTRA % "title", bloque, re.M)
        texto = re.search(_EXTRA % "text", bloque, re.M)
        if not titulo or not texto:
            continue
        numero = numero_de_titulo(titulo.group(1))
        cuerpo = texto.group(1).strip()
        if numero and cuerpo and not _RESUMEN.search(cuerpo):
            encontradas.append((numero, cuerpo))
    return encontradas


def respuestas_en_lista_de_chats(xml):
    """[(número, texto)] de los chats SIN LEER de la lista de chats cuyo título es un número sin guardar: el globo de
    «no leídos» se une con el título y la vista previa de su misma fila."""
    nombres = buscar_nodos(xml, "conversations_row_contact_name")
    vistas = buscar_nodos(xml, "single_msg_tv")
    salida = []
    for globo in buscar_nodos(xml, "conversations_row_message_count"):
        fila = [n for n in nombres if n["y1"] <= globo["cy"] + 40 and n["y2"] >= globo["y1"] - 80]
        if not fila:
            continue
        nombre = min(fila, key=lambda n: abs(n["cy"] - globo["cy"]))
        numero = numero_de_titulo(nombre["texto"])
        if not numero:
            continue
        vista = min(vistas, key=lambda n: abs(n["cy"] - globo["cy"]), default=None)
        if vista and abs(vista["cy"] - globo["cy"]) < 120 and vista["texto"].strip():
            salida.append((numero, vista["texto"].strip()))
    return salida


def leer_notificaciones(adb, serial, paquete):
    """Las respuestas que muestran las notificaciones del teléfono (no toca la pantalla)."""
    try:
        return respuestas_en_notificaciones(adb.shell("dumpsys", "notification", "--noredact", serial=serial,
                                                      timeout=20), paquete)
    except Exception:
        return []


# ── Teclado ADB (escribe tildes y emojis) ──

def teclado_instalado(adb, serial):
    return adb.paquete_instalado(serial, ADBKB_PKG)


def teclado_activo(adb, serial):
    return adb.shell("settings", "get", "secure", "default_input_method", serial=serial).strip().startswith(ADBKB_PKG)


def preparar_teclado(adb, serial):
    """Instala (si falta) y activa el teclado ADB, guardando el teclado que tenía el teléfono."""
    actual = adb.shell("settings", "get", "secure", "default_input_method", serial=serial).strip()
    if actual.startswith(ADBKB_PKG):
        return
    if not teclado_instalado(adb, serial):
        if not os.path.exists(config.ADBKB_APK):
            raise EnvioFallido("Falta el archivo del teclado ADB (ADBKeyboard.apk) en la carpeta del programa.")
        salida = adb.instalar(serial, config.ADBKB_APK)
        if "Success" not in salida and not teclado_instalado(adb, serial):
            raise EnvioFallido("No se pudo instalar el teclado ADB: " + (salida.splitlines() or ["?"])[-1])
        time.sleep(1.5)            # que el sistema registre el teclado recién instalado
    if actual and "null" not in actual:
        adb.ime_original.setdefault(serial, actual)
    for _ in range(8):
        adb.shell("ime", "enable", ADBKB_IME, serial=serial)
        adb.shell("ime", "set", ADBKB_IME, serial=serial)
        time.sleep(1.0)
        if teclado_activo(adb, serial):
            return
    raise EnvioFallido("No se pudo activar el teclado ADB (necesario para escribir tildes y emojis).")


def restaurar_teclado(adb, serial):
    """Devuelve el teclado normal del teléfono."""
    original = adb.ime_original.pop(serial, None) or GBOARD_IME
    try:
        adb.shell("ime", "set", original, serial=serial)
    except Exception:
        pass


def escribir_unicode(adb, serial, texto):
    """Inserta `texto` (con tildes, emojis y saltos de línea) de una vez con el teclado ADB."""
    if texto:
        b64 = base64.b64encode(texto.encode("utf-8")).decode("ascii")
        adb.shell("am", "broadcast", "-a", "ADB_INPUT_B64", "--es", "msg", b64, serial=serial)


def borrar_cuadro(adb, serial):
    adb.shell("am", "broadcast", "-a", "ADB_CLEAR_TEXT", serial=serial)


def trozos(texto, modo, rng=random):
    """Parte el mensaje para escribirlo: «palabra» (cada palabra con su espacio), «frase» (grupos de palabras de
    20 a 40 letras que terminan en un punto o un salto de línea si lo hay) o «todo». Los enlaces van enteros.
    Juntos, los trozos son exactamente el texto."""
    if modo == "todo" or not texto:
        return [texto] if texto else []
    salida = []
    for parte in URL.split(texto):
        if not parte:
            continue
        if URL.fullmatch(parte):
            salida.append(parte)
            continue
        palabras = re.findall(r"\S+\s*|\s+", parte)
        if modo == "palabra":
            salida += palabras
            continue
        actual, meta = "", rng.randint(20, 40)
        for palabra in palabras:
            actual += palabra
            if len(actual) >= meta or FIN_DE_FRASE.search(palabra):
                salida.append(actual)
                actual, meta = "", rng.randint(20, 40)
        if actual:
            salida.append(actual)
    return salida


def filas_contacto(xml):
    """Las filas del buscador de «Nuevo chat» que son contactos guardados (no opciones del menú)."""
    filas = []
    for m in _FILA_CONTACTO.finditer(xml or ""):
        etiqueta = m.group(0)
        t = re.search(r'\stext="([^"]*)"', etiqueta)
        nombre = (t.group(1) if t else "").strip()
        b = re.search(r'bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"', etiqueta)
        if nombre and nombre not in _FILAS_MENU and b:
            x1, y1, x2, y2 = map(int, b.groups())
            filas.append({"texto": nombre, "cx": (x1 + x2) // 2, "cy": (y1 + y2) // 2})
    return filas


class Remitente:
    """Envía mensajes desde un teléfono. `seguir()` dice si se debe continuar; `esperar(s)` duerme de forma
    interrumpible (devuelve False si se pidió detener); `avisar(texto, paso)` informa lo que está haciendo (paso:
    buscando, leyendo, escribiendo o enviando).
    `espera_max`: lo más que se espera a que abra un chat; `escritura`: (trozo, (letras/s mín, máx) o None)."""

    def __init__(self, adb, serial, paquete="com.whatsapp.w4b", pais="51", espera_max=12,
                 escritura=("frase", (15, 25)), boton=None, seguir=None, esperar=None, avisar=None, rng=None):
        self.adb = adb
        self.serial = serial
        self.paquete = paquete
        self.pais = re.sub(r"\D", "", pais or "")
        self.espera_max = espera_max
        self.escritura = escritura
        self.boton = boton                 # (x, y) de respaldo para el botón Enviar
        self.seguir = seguir or (lambda: True)
        self.esperar = esperar or (lambda s: time.sleep(s) or True)
        self.avisar = avisar or (lambda texto, paso=None: None)
        self.rng = rng or random
        self._respuestas = []              # respuestas vistas en la lista de chats mientras envía

    # ── Respuestas ──

    def tomar_respuestas(self):
        """Las respuestas vistas desde la última vez: las de la lista de chats y las de las notificaciones."""
        vistas, self._respuestas = self._respuestas, []
        unicas = list(dict.fromkeys(vistas + leer_notificaciones(self.adb, self.serial, self.paquete)))
        return unicas

    # ── Utilidades ──

    def _comprobar(self):
        if not self.seguir():
            raise Detenido("detenido antes de enviar")

    def _pantalla(self):
        return self.adb.volcar_pantalla(self.serial)

    def _leer_hasta(self, ids, maximo=None, pausa=0.3, otro=None):
        """Lee la pantalla hasta que aparece alguno de los `ids` o pasan `maximo` segundos (por defecto, la espera
        máxima de carga). `otro(xml)` reconoce algo más y devuelve (clave, nodo). Devuelve (clave, nodo, xml), o
        (None, None, xml) si no apareció."""
        fin = time.monotonic() + (self.espera_max if maximo is None else maximo)
        while True:
            xml = self._pantalla()
            if xml:
                for res_id in ids:
                    nodo = buscar_nodo(xml, res_id)
                    if nodo:
                        return res_id, nodo, xml
                hallado = otro(xml) if otro else None
                if hallado:
                    return hallado[0], hallado[1], xml
            if time.monotonic() >= fin:
                return None, None, xml
            time.sleep(pausa)

    def _tocar(self, nodo):
        return self.adb.tocar_nodo(self.serial, nodo)

    def _tocar_hasta(self, nodo, esperado, reubicar=None, intentos=3, maximo=3.5):
        """Toca `nodo` hasta que aparezca `esperado` (reubicando el nodo por su id si cambió de lugar).
        Devuelve (nodo esperado, xml) o (None, xml)."""
        xml = ""
        for _ in range(intentos):
            if nodo:
                self._tocar(nodo)
                time.sleep(0.4)
            _clave, encontrado, xml = self._leer_hasta([esperado], maximo=maximo)
            if encontrado:
                return encontrado, xml
            if reubicar:
                nodo = buscar_nodo(xml, reubicar)
        return None, xml

    def _pausa_previa(self, numero, segundos, accion="escribir"):
        """La pausa de protección, con el chat ya abierto: así parece alguien que lee antes de responder."""
        if segundos and segundos > 0:
            self.avisar(f"Chat abierto con {numero}: espera {segundos:.0f} s antes de {accion}", "leyendo")
            if not self.esperar(segundos):
                raise Detenido("detenido antes de enviar")
            self.adb.despertar(self.serial)

    def _revisar_restriccion(self, xml):
        aviso = buscar_nodo(xml, "read_only_chat_info")
        texto = (aviso or {}).get("texto", "")
        if AVISO_RESTRINGIDA.search(texto):
            raise CuentaRestringida(texto.replace(" Mostrar detalles", "").strip().rstrip("."))

    def _revisar_pantalla_bloqueo(self, xml):
        for texto in textos_visibles(xml):
            if PANTALLA_BLOQUEO.search(texto):
                raise CuentaRestringida(texto.strip()[:160])

    @staticmethod
    def _aviso_sin_whatsapp(xml):
        return ("sin_whatsapp", {}) if any(SIN_WHATSAPP.search(t) for t in textos_visibles(xml)) else None

    def _sin_whatsapp(self, xml):
        if self._aviso_sin_whatsapp(xml):
            ok = buscar_nodo(xml, "button1")
            if ok:
                self._tocar(ok)
            else:
                self.adb.tecla(self.serial, ATRAS)
            return True
        return False

    @staticmethod
    def _cuadro_tiene(xml, mensaje):
        """True si el cuadro de escritura del chat existe y contiene el mensaje."""
        cuadro = buscar_nodo(xml, "entry")
        if cuadro is None:
            return False
        clave = clave_corta(mensaje)
        if len(clave) < 4:
            return cuadro["texto"].strip() not in VACIO
        return clave in clave_corta(cuadro["texto"], 10_000)

    def _tocar_enviar(self, xml):
        boton = buscar_nodo(xml, "send")
        if boton:
            salida = self._tocar(boton)
        elif self.boton:
            salida = self.adb.tocar(self.serial, *self.boton)
        else:
            salida = self.adb.tecla(self.serial, "KEYCODE_ENTER")
        if salida and str(salida).lower().startswith("error"):
            raise EnvioFallido("no se pudo tocar Enviar: " + str(salida).splitlines()[0])

    def _confirmar_envio(self, xml, mensaje, volver=False):
        """Toca Enviar (dos intentos) y comprueba que el texto desapareció del cuadro."""
        self.avisar("Enviando y comprobando…", "enviando")
        for _ in range(2):
            self._tocar_enviar(xml)
            time.sleep(0.4)
            fin = time.monotonic() + 3.0
            while True:
                xml = self._pantalla()
                if not xml:
                    raise EnvioFallido("no se pudo leer la pantalla tras tocar Enviar (¿se perdió la conexión?)")
                if buscar_nodo(xml, "entry") is None:
                    raise EnvioFallido("el chat desapareció al tocar Enviar; no se pudo confirmar el envío")
                if not self._cuadro_tiene(xml, mensaje):
                    if volver:
                        self.adb.tecla(self.serial, ATRAS)
                        time.sleep(0.5)
                    return "enviado"
                if time.monotonic() >= fin:
                    break
                time.sleep(0.3)
            self.adb.despertar(self.serial)
        raise EnvioFallido("el texto sigue en el cuadro: no se envió")

    # ── Entrada ──

    def enviar(self, numero, mensaje, modo="humano", espera=0, imagen=None):
        """Envía y devuelve «enviado», o lanza EnvioFallido / SinWhatsApp / CuentaRestringida / Detenido."""
        self._comprobar()
        self.adb.despertar(self.serial)
        if imagen:
            return self._con_imagen(numero, mensaje, imagen, espera)
        if modo == "humano":
            return self._como_persona(numero, mensaje, espera)
        return self._por_enlace(numero, mensaje, espera)

    # ── Por enlace (wa.me) ──

    def _abrir_enlace(self, numero, mensaje):
        url = f"https://wa.me/{numero}?text={quote(mensaje)}"
        salida = self.adb.abrir_url(self.serial, url, self.paquete)
        if "error" in salida.lower() and "starting:" not in salida.lower():
            raise EnvioFallido("no se pudo abrir WhatsApp: " + (salida.splitlines() or ["sin respuesta"])[-1])

    def _chat_listo(self, numero, mensaje):
        """Abre el chat con el mensaje escrito. Devuelve el XML si el cuadro tiene el mensaje; None si no."""
        self._comprobar()
        self.adb.despertar(self.serial)
        self.avisar(f"Abriendo el chat con {numero}…", "buscando")
        self._abrir_enlace(numero, mensaje)
        clave, _nodo, xml = self._leer_hasta(["entry"], otro=self._aviso_sin_whatsapp)
        self._comprobar()
        if not xml:
            return None
        self._revisar_restriccion(xml)
        if clave == "sin_whatsapp" and self._sin_whatsapp(xml):
            raise SinWhatsApp(f"{numero} no tiene WhatsApp")
        if clave == "entry" and not self._cuadro_tiene(xml, mensaje):
            time.sleep(0.6)                     # el texto del enlace a veces llega un instante después
            xml = self._pantalla()
        return xml if self._cuadro_tiene(xml, mensaje) else None

    def _por_enlace(self, numero, mensaje, espera):
        xml = self._chat_listo(numero, mensaje) or self._chat_listo(numero, mensaje)
        if xml is None:
            self._revisar_pantalla_bloqueo(self._pantalla())
            raise EnvioFallido("no se abrió el chat con el mensaje (¿número sin WhatsApp o un aviso en pantalla?)")
        if espera:
            self._pausa_previa(numero, espera, "enviar")
            xml = self._pantalla()
            if not self._cuadro_tiene(xml, mensaje):
                xml = self._chat_listo(numero, mensaje)
                if xml is None:
                    raise EnvioFallido("el chat se cerró durante la espera y no se pudo reabrir")
        return self._confirmar_envio(xml, mensaje)

    # ── Como una persona ──

    def _ir_a_chats(self, intentos=4):
        """Deja WhatsApp en la lista de chats (botón «Nuevo chat» visible). Devuelve el XML."""
        xml = ""
        for _ in range(intentos):
            xml = self._pantalla()
            if xml and buscar_nodo(xml, "fab"):
                self._respuestas += respuestas_en_lista_de_chats(xml)
                return xml
            self.adb.tecla(self.serial, ATRAS)
            time.sleep(0.6)
        self.adb.shell("monkey", "-p", self.paquete, "-c", "android.intent.category.LAUNCHER", "1", serial=self.serial)
        _clave, _nodo, xml = self._leer_hasta(["fab"])
        if xml and not buscar_nodo(xml, "fab"):
            self.adb.tecla(self.serial, ATRAS)
            time.sleep(0.8)
            xml = self._pantalla()
        return xml

    def _buscar_numero(self, numero, digitos):
        """Escribe el número en el buscador de «Nuevo chat» y espera el resultado: el botón «Chatear» (número no
        guardado) o la fila del contacto. Una fila solo vale si es la única y se repite en dos lecturas seguidas:
        así nunca se toma un contacto de la lista antes de que WhatsApp termine de filtrar."""
        self.adb.shell("input", "text", digitos, serial=self.serial)
        time.sleep(1.0)                          # que WhatsApp filtre la lista con el número escrito
        fin = time.monotonic() + max(5.0, self.espera_max / 2)
        anterior, lecturas, filas = None, 0, []
        while True:
            xml = self._pantalla()
            lecturas += 1
            chatear = buscar_nodo(xml, "chat")
            if chatear:
                return "chat", chatear
            filas = filas_contacto(xml)
            firma = [(f["texto"], f["cx"], f["cy"]) for f in filas]
            if len(filas) == 1 and firma == anterior:
                return "fila", filas[0]
            anterior = firma
            if time.monotonic() >= fin and lecturas >= 2:
                break
            time.sleep(0.35)
        if len(filas) > 1:
            raise EnvioFallido(f"{numero}: aparecen varios contactos al buscarlo; no se sabe a cuál escribir")
        return None

    def _vaciar_cuadro(self, cuadro):
        """Borra un borrador que quedó en el chat de un intento anterior."""
        self._tocar(cuadro)
        time.sleep(0.2)
        borrar_cuadro(self.adb, self.serial)
        time.sleep(0.3)
        cuadro = buscar_nodo(self._pantalla(), "entry")
        if cuadro and cuadro.get("texto", "").strip() not in VACIO:
            self.adb.shell("input", "keyevent", "123", serial=self.serial)            # al final
            self.adb.shell("input", "keyevent", *(["67"] * 200), serial=self.serial)  # retrocesos
            time.sleep(0.3)

    def _teclear(self, texto):
        """Escribe el mensaje de a trozos al ritmo elegido (algo más lento tras un punto o un salto de línea).
        Si se pide detener a mitad, se borra lo escrito."""
        modo, velocidad = self.escritura
        for trozo in trozos(texto, modo, self.rng):
            inicio = time.monotonic()
            escribir_unicode(self.adb, self.serial, trozo)
            if velocidad:
                objetivo = len(trozo) / self.rng.uniform(*velocidad)
                if FIN_DE_FRASE.search(trozo):
                    objetivo += self.rng.uniform(0.2, 0.6)
                resto = objetivo - (time.monotonic() - inicio)      # lo que ya tardó ADB también cuenta
                if resto > 0:
                    time.sleep(resto)
            if not self.seguir():
                borrar_cuadro(self.adb, self.serial)
                raise Detenido("detenido mientras escribía (se borró lo escrito)")
        if not velocidad:
            time.sleep(self.rng.uniform(0.5, 1.2))                  # «escribiendo…» un instante, como al pegar

    def _como_persona(self, numero, mensaje, espera):
        # 0) el teclado ADB escribe tildes y emojis (y borra el buscador si hay que reintentar)
        if not teclado_activo(self.adb, self.serial):
            preparar_teclado(self.adb, self.serial)

        # 1) lista de chats
        xml = self._ir_a_chats()
        nuevo = buscar_nodo(xml, "fab") if xml else None
        if not nuevo:
            if xml:
                self._revisar_pantalla_bloqueo(xml)
            raise EnvioFallido("no se pudo llegar a la lista de chats de WhatsApp")

        # 2) «Nuevo chat» → buscador
        lupa, _xml = self._tocar_hasta(nuevo, "menuitem_search", reubicar="fab")
        if not lupa:
            raise EnvioFallido("no se abrió el buscador de contactos")
        self._tocar(lupa)
        time.sleep(0.6)

        # 3) el número. WhatsApp busca por el número local (sin el código de país); si no aparece nada se prueba
        #    con el número completo.
        local = numero[len(self.pais):] if self.pais and numero.startswith(self.pais) else numero
        self.avisar(f"Buscando {numero}…", "buscando")
        encontrado = self._buscar_numero(numero, local)
        if not encontrado and local != numero:
            borrar_cuadro(self.adb, self.serial)
            time.sleep(0.3)
            encontrado = self._buscar_numero(numero, numero)
        if not encontrado:
            self.adb.tecla(self.serial, ATRAS)
            raise SinWhatsApp(f"{numero}: WhatsApp no muestra «Chatear» ni un contacto (¿no tiene WhatsApp?)")

        # 4) abrir el chat
        tipo, nodo = encontrado
        cuadro, xml = self._tocar_hasta(nodo, "entry", reubicar="chat" if tipo == "chat" else None,
                                        maximo=max(3.5, self.espera_max / 2))
        if cuadro is None:
            raise EnvioFallido("no se abrió el chat al tocar el resultado")
        self._revisar_restriccion(xml)

        # 5) pausa de protección con el chat abierto
        if espera:
            self._pausa_previa(numero, espera, "escribir")
            _clave, cuadro, xml = self._leer_hasta(["entry"], maximo=3.0)
            if cuadro is None:
                raise EnvioFallido("el chat se cerró durante la espera")

        # 6) escribir
        self._comprobar()
        if cuadro.get("texto", "").strip() not in VACIO:
            self._vaciar_cuadro(cuadro)
        self._tocar(cuadro)
        time.sleep(0.3)
        self.avisar(f"Escribiendo a {numero}…", "escribiendo")
        self._teclear(mensaje)

        # 7) enviar y comprobar
        time.sleep(0.2)
        xml = self._pantalla()
        if not self._cuadro_tiene(xml, mensaje):
            time.sleep(0.6)                       # la pantalla a veces tarda un instante en mostrar lo escrito
            xml = self._pantalla()
            if not self._cuadro_tiene(xml, mensaje):
                borrar_cuadro(self.adb, self.serial)
                raise EnvioFallido("el texto no quedó completo en el cuadro; se borró sin enviar")
        return self._confirmar_envio(xml, mensaje, volver=True)

    # ── Con imagen ──

    def _uri_imagen(self, ruta):
        """Copia la imagen al teléfono (una sola vez) y devuelve su content:// de la galería."""
        clave = (self.serial, ruta, os.path.getmtime(ruta))
        with _candado_uris:
            if clave in _uris_imagen:
                return _uris_imagen[clave]
        ext = os.path.splitext(ruta)[1].lower()
        remoto = f"{IMG_DIR}/envio_{int(clave[2])}{ext}"
        self.adb.shell(f"mkdir -p {IMG_DIR}", serial=self.serial)
        salida = self.adb.run("push", ruta, remoto, serial=self.serial, timeout=120)
        if "error" in salida.lower():
            raise EnvioFallido("no se pudo copiar la imagen al teléfono: " + salida.splitlines()[-1])
        self.adb.shell("am", "broadcast", "-a", "android.intent.action.MEDIA_SCANNER_SCAN_FILE", "-d",
                       "file://" + remoto.replace("/sdcard/", "/storage/emulated/0/"), serial=self.serial)
        donde = "_data='" + remoto.replace("/sdcard/", "/storage/emulated/0/") + "'"
        for _ in range(8):           # la galería tarda un momento en registrar el archivo nuevo
            m = re.search(r"_id=(\d+)", self.adb.shell(
                f'content query --uri content://media/external/images/media --projection _id --where "{donde}"',
                serial=self.serial))
            if m:
                uri = f"content://media/external/images/media/{m.group(1)}"
                with _candado_uris:
                    _uris_imagen[clave] = uri
                return uri
            time.sleep(1.0)
        raise EnvioFallido("la imagen se copió pero no aparece en la galería del teléfono")

    def _descartar_vista_previa(self):
        for _ in range(4):
            xml = self._pantalla()
            ok = buscar_nodo(xml, "button1")
            if ok:
                self._tocar(ok)
            elif buscar_nodo(xml, "media_composer_layout"):
                self.adb.tecla(self.serial, ATRAS)
            else:
                return
            time.sleep(1.0)

    def _con_imagen(self, numero, mensaje, ruta, espera):
        self.avisar(f"Preparando la imagen para {numero}…", "buscando")
        uri = self._uri_imagen(ruta)
        mime = IMG_MIME.get(os.path.splitext(ruta)[1].lower(), "image/*")
        b64 = base64.b64encode(mensaje.encode("utf-8")).decode("ascii")   # tildes, emojis y saltos sin problemas
        salida = self.adb.shell(
            f'am start -a android.intent.action.SEND -t {mime} --eu android.intent.extra.STREAM {uri} '
            f'--es android.intent.extra.TEXT "$(echo {b64} | base64 -d)" --es jid {numero}@s.whatsapp.net '
            f'--grant-read-uri-permission -p {self.paquete}', serial=self.serial)
        if "error" in salida.lower() and "starting:" not in salida.lower():
            raise EnvioFallido("no se pudo abrir WhatsApp: " + salida.splitlines()[-1])
        # La vista previa se reconoce por su marco «media_composer_layout» (el chat también tiene «caption»).
        clave, _nodo, xml = self._leer_hasta(["media_composer_layout"], otro=self._aviso_sin_whatsapp)
        enviar = buscar_nodo(xml, "send") if clave == "media_composer_layout" else None
        if not enviar:
            if self._sin_whatsapp(xml):
                raise SinWhatsApp(f"{numero} no tiene WhatsApp")
            self._revisar_pantalla_bloqueo(xml)
            self._descartar_vista_previa()
            raise EnvioFallido("no se abrió la vista previa de la imagen (¿número sin WhatsApp o un aviso?)")
        if espera:
            try:
                self._pausa_previa(numero, espera, "enviar")
            except Detenido:
                self._descartar_vista_previa()
                raise
            _clave, enviar, _xml = self._leer_hasta(["send"], maximo=3.0)
            if not enviar:
                raise EnvioFallido("la vista previa de la imagen se cerró durante la espera")
        self.avisar("Enviando la imagen…", "enviando")
        for _ in range(2):
            self._tocar(enviar)
            xml = ""
            for _ in range(6):        # la vista previa tarda en cerrarse mientras procesa la imagen
                time.sleep(1.0)
                xml = self._pantalla()
                if xml and not buscar_nodo(xml, "media_composer_layout"):
                    break
            if not xml:
                raise EnvioFallido("no se pudo leer la pantalla tras tocar Enviar (¿se perdió la conexión?)")
            if not buscar_nodo(xml, "media_composer_layout"):
                self.adb.tecla(self.serial, ATRAS)
                time.sleep(0.6)
                return "enviado"
            self.adb.despertar(self.serial)
            enviar = buscar_nodo(self._pantalla(), "send")
            if not enviar:
                break
        self._descartar_vista_previa()
        raise EnvioFallido("la vista previa de la imagen sigue abierta: no se envió")
