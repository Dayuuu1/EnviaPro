"""Teléfonos simulados, solo para desarrollar y mostrar el programa sin un Android a mano.

Con la variable de entorno ENVIAPRO_SIMULAR=1 la app usa `AdbSimulado` en lugar de ADB: dos teléfonos con un
WhatsApp de mentira (lista de chats, «Nuevo chat», buscador y chat) que responden con tiempos parecidos a los de un
teléfono real. Así se ve el envío completo (buscar, escribir, pausas, enviar) en pantalla. Nunca se usa si la
variable no está.
"""

import base64
import html
import io
import random
import threading
import time

from .adb import ATRAS

WA = "com.whatsapp.w4b:id/"
SIN_WHATSAPP_TERMINA_EN = "0"       # los números que terminan en 0 «no tienen WhatsApp»


def _nodo(res_id, x, y, texto="", clase="android.widget.TextView"):
    return (f'<node text="{html.escape(texto, quote=True)}" resource-id="{WA}{res_id}" class="{clase}" '
            f'bounds="[{x - 40},{y - 20}][{x + 40},{y + 20}]" />')


class _WhatsApp:
    """El estado de la pantalla de un teléfono simulado."""

    def __init__(self, contactos):
        self.contactos = dict(contactos)
        self.pantalla, self.busqueda, self.cuadro, self.con = "chats", "", "", None
        self.lecturas_busqueda, self.visibles = 0, {}

    def xml(self):
        nodos, self.visibles = [], {}
        if self.pantalla == "chats":
            nodos.append(_nodo("fab", 900, 2000))
        elif self.pantalla == "nuevo":
            nodos.append(_nodo("menuitem_search", 900, 150))
        elif self.pantalla == "buscador":
            self.lecturas_busqueda += 1
            local = self.busqueda[-9:]
            if self.lecturas_busqueda > 1 and local in self.contactos:
                nombre = self.contactos[local]
                nodos.append(_nodo("contactpicker_row_name", 540, 400, nombre))
                self.visibles[(540, 400)] = nombre
            elif (self.lecturas_busqueda > 1 and len(self.busqueda) >= 9
                  and not self.busqueda.endswith(SIN_WHATSAPP_TERMINA_EN)):
                nodos.append(_nodo("chat", 540, 250, "Chatear"))
                self.visibles[(540, 250)] = self.busqueda
        elif self.pantalla == "chat":
            nodos += [_nodo("entry", 500, 2100, self.cuadro, "android.widget.EditText"), _nodo("send", 1000, 2100)]
        return '<?xml version="1.0"?><hierarchy>' + "".join(nodos) + "</hierarchy>"


class AdbSimulado:
    ruta = "simulado"
    disponible = True

    def __init__(self, rapidez=1.0):
        self.rapidez = rapidez
        self.ime_original = {}
        self._candado = threading.Lock()
        self.equipos = {
            "192.168.250.26:5555": {"modelo": "moto g77", "serie": "SIMMOTO1", "ip": "192.168.250.26", "bateria": 82},
            "192.168.250.29:5555": {"modelo": "JDY-LX3", "serie": "SIMHONOR1", "ip": "192.168.250.29",
                                    "bateria": 64},
        }
        contactos = {"988000002": "Rosa Mamani", "988000005": "Ana Pérez"}
        self.whatsapp = {s: _WhatsApp(contactos) for s in self.equipos}
        self.enviados = []              # (serial, a quién, texto): lo que «salió» de cada teléfono

    def _demora(self, segundos):
        if self.rapidez:
            time.sleep(segundos * self.rapidez * random.uniform(0.8, 1.2))

    # ── Lo que usa la app ──

    def version(self):
        return "Android Debug Bridge (simulado)"

    def dispositivos(self):
        return {s: "device" for s in self.equipos}

    def prop(self, serial, nombre):
        e = self.equipos.get(serial, {})
        return {"ro.product.model": e.get("modelo", ""), "ro.serialno": e.get("serie", ""),
                "ro.product.manufacturer": "Simulado", "ro.build.version.release": "13"}.get(nombre, "")

    def en_linea(self, serial):
        return serial in self.equipos

    def conectar(self, destino):
        return True, f"already connected to {destino}"

    def desconectar(self, destino):
        return ""

    def alcanzable(self, ip, puerto=5555, espera=1.5):
        return any(e["ip"] == ip for e in self.equipos.values())

    def vincular(self, destino, codigo):
        return False, "Simulado"

    def servicios_mdns(self):
        return []

    def ip_wifi(self, serial):
        return self.equipos.get(serial, {}).get("ip")

    def activar_tcpip(self, serial, puerto=5555):
        return ""

    def bateria(self, serial):
        return self.equipos.get(serial, {}).get("bateria")

    def paquete_instalado(self, serial, paquete):
        return True

    def instalar(self, serial, apk):
        return "Success"

    def tamano_pantalla(self, serial):
        return 1080, 2340

    def captura(self, serial):
        """Un dibujo sencillo de la pantalla del WhatsApp simulado."""
        from PIL import Image, ImageDraw
        wa = self.whatsapp.get(serial)
        imagen = Image.new("RGB", (540, 1170), "#EFEAE2")
        pintor = ImageDraw.Draw(imagen)
        pintor.rectangle([0, 0, 540, 110], fill="#075E54")
        titulo = {"chats": "WhatsApp Business", "nuevo": "Nuevo chat", "buscador": f"Buscar: {wa.busqueda}",
                  "chat": f"Chat con {wa.con or ''}"}.get(wa.pantalla, "")
        pintor.text((24, 50), titulo, fill="#FFFFFF")
        if wa.pantalla == "chat":
            pintor.rounded_rectangle([16, 1060, 524, 1140], 30, fill="#FFFFFF")
            pintor.text((36, 1090), wa.cuadro[-60:] or "Mensaje", fill="#111B21" if wa.cuadro else "#8696A0")
        salida = io.BytesIO()
        imagen.save(salida, "PNG")
        return salida.getvalue()

    def volcar_pantalla(self, serial):
        self._demora(0.7)
        with self._candado:
            return self.whatsapp[serial].xml()

    def tocar(self, serial, x, y):
        return self.tocar_nodo(serial, {"cx": x, "cy": y})

    def tocar_nodo(self, serial, nodo):
        self._demora(0.15)
        with self._candado:
            wa, punto = self.whatsapp[serial], (nodo["cx"], nodo["cy"])
            if wa.pantalla == "chats" and punto == (900, 2000):
                wa.pantalla = "nuevo"
            elif wa.pantalla == "nuevo" and punto == (900, 150):
                wa.pantalla, wa.busqueda = "buscador", ""
            elif wa.pantalla == "buscador" and punto in wa.visibles:
                wa.pantalla, wa.con, wa.cuadro = "chat", wa.visibles[punto], ""
            elif wa.pantalla == "chat" and punto == (1000, 2100):
                self.enviados.append((serial, wa.con, wa.cuadro))
                wa.cuadro = ""
        return ""

    def deslizar(self, serial, *args, **kwargs):
        return ""

    def tecla(self, serial, codigo):
        self._demora(0.1)
        with self._candado:
            if codigo == ATRAS:
                wa = self.whatsapp[serial]
                wa.pantalla, wa.busqueda = "chats", ""
        return ""

    def despertar(self, serial):
        self._demora(0.1)

    def abrir_app(self, serial, paquete):
        return ""

    def abrir_url(self, serial, url, paquete=None):
        return "Starting: simulado"

    def run(self, *args, serial=None, timeout=30, binario=False):
        return b"" if binario else ""

    def shell(self, *args, serial=None, timeout=30):
        self._demora(0.12)
        with self._candado:
            wa = self.whatsapp.get(serial)
            if args[:3] == ("settings", "get", "secure"):
                return "com.android.adbkeyboard/.AdbIME"
            if wa is None:
                return ""
            if args[:2] == ("input", "text"):
                wa.busqueda += args[2]
                wa.lecturas_busqueda = 0
            elif "ADB_INPUT_B64" in args:
                texto = base64.b64decode(args[-1]).decode("utf-8")
                if wa.pantalla == "chat":
                    wa.cuadro += texto
            elif "ADB_CLEAR_TEXT" in args:
                if wa.pantalla == "chat":
                    wa.cuadro = ""
                else:
                    wa.busqueda = ""
        return ""
