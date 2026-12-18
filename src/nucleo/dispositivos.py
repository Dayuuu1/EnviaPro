"""Los teléfonos: detección, registro automático, conexión por WiFi y preparación para enviar.

Un teléfono se agrega de tres formas: por cable USB (se registra solo y con «Activar WiFi» queda listo para usarse
sin cable), por su IP si ya escuchaba en el puerto 5555 (como lo dejaba el programa anterior) o, sin cable, con la
«Depuración inalámbrica» de Android 11 o más (código de vinculación). El número de serie del equipo (ro.serialno)
une sus conexiones USB y WiFi para que no aparezca dos veces.

Las conexiones WiFi de ADB se pierden al reiniciar la PC o ADB: los teléfonos con IP conocida se vuelven a conectar
solos (como el «Conectar todos por WiFi» del programa anterior, pero sin pulsarlo).

Las cuentas vinculadas con QR (WhatsApp y Telegram) no usan ADB: su estado lo da su sesión (`sesiones.Sesiones`).
Aquí se ven todas juntas, porque para una campaña todas son «cuentas que envían».
"""

import os
import re
import threading
import time
from dataclasses import dataclass

from . import config
from .utils import ahora, fh_texto
from .whatsapp import ADBKB_IME, ADBKB_PKG, leer_notificaciones

PUERTO_WIFI = 5555
REINTENTO_WIFI = 40            # segundos entre intentos de reconectar solo a un mismo teléfono
_IP_PUERTO = re.compile(r"(\d{1,3}(?:\.\d{1,3}){3})(?::(\d{2,5}))?")

ESTADOS = {
    "listo": "Conectado",
    "sin_autorizar": "Falta autorizar en el teléfono",
    "offline": "Sin respuesta",
    "sin_conexion": "Desconectado",
    # Cuentas vinculadas con QR
    "conectando": "Conectando…",
    "sin_vincular": "Falta vincular: escanea el QR",
    "necesita_clave": "Falta la contraseña de dos pasos",
    "sesion_cerrada": "Sesión cerrada: vuelve a vincularla",
    "suspendida": "Cuenta suspendida",
    "falla": "No se pudo iniciar",
}
# Estado de la sesión → estado de la cuenta
_DE_SESION = {"conectada": "listo", "iniciando": "conectando", "desconectada": "conectando",
              "esperando_qr": "sin_vincular", "necesita_clave": "necesita_clave", "cerrada": "sesion_cerrada",
              "baneada": "suspendida", "sin_modulo": "falla", "error": "falla", "apagada": "sin_conexion"}


@dataclass
class Estado:
    telefono: dict
    serial: str | None       # el serial con el que se le habla (prefiere WiFi)
    via: str                 # «WiFi», «USB» o ""
    clave: str               # listo | sin_autorizar | offline | sin_conexion

    @property
    def listo(self):
        return self.clave == "listo"

    @property
    def texto(self):
        if not self.listo:
            return ESTADOS[self.clave]
        return f"Conectada por {self.via}" if self.tipo != "android" else f"{ESTADOS[self.clave]} por {self.via}"

    @property
    def tipo(self):
        return self.telefono.get("tipo") or "android"


def serial_wifi(telefono):
    return f"{telefono['ip']}:{PUERTO_WIFI}" if telefono.get("ip") else None


def es_tls(serial):
    """Nombre que ADB da a un teléfono vinculado por depuración inalámbrica que se conectó solo."""
    return "_adb-tls-connect" in (serial or "")


def _sin_respuesta(quien, destino):
    return (f"{quien} no responde en {destino}. ¿Está encendido y en la misma red WiFi que esta PC? Si el teléfono "
            "se reinició, su conexión por WiFi se apagó: vuelve a activarla en «Agregar teléfono» (por cable o con "
            "la «Depuración inalámbrica»).")


class Dispositivos:
    def __init__(self, db, adb, sesiones=None):
        self.db = db
        self.adb = adb
        self.sesiones = sesiones           # cuentas vinculadas con QR (puede no haber)
        self.conectados = {}               # serial -> estado según `adb devices`
        self._candado = threading.Lock()
        self._ultimo_intento = {}          # telefono_id -> momento del último intento de reconexión

    # ── Estado ──

    def refrescar(self, registrar=True, avisar=None, reconectar=False):
        """Consulta `adb devices`, registra los teléfonos nuevos y devuelve el estado de todos. Con `reconectar`,
        además vuelve a conectar por WiFi a los registrados que se hayan desconectado."""
        if self.adb is None or not self.adb.disponible:
            self.conectados = {}
            return self.estados()
        with self._candado:
            try:
                self.conectados = self.adb.dispositivos()
                if reconectar and self._reconectar():
                    self.conectados = self.adb.dispositivos()
            except Exception:
                self.conectados = {}
            if registrar:
                self._registrar_nuevos(avisar)
        return self.estados()

    def _reconectar(self):
        """`adb connect` a los teléfonos con IP que no están conectados, cada uno como mucho cada REINTENTO_WIFI
        segundos y solo si responden en la red (así un teléfono apagado no demora nada). True si se conectó alguno."""
        momento = time.monotonic()
        pendientes = []
        for telefono in self.db.telefonos(tipo="android"):
            if not telefono.get("ip") or not telefono.get("activo", 1) or self.estado(telefono).listo:
                continue
            ultimo = self._ultimo_intento.get(telefono["id"])
            if ultimo is not None and momento - ultimo < REINTENTO_WIFI:
                continue
            self._ultimo_intento[telefono["id"]] = momento
            pendientes.append(telefono)
        logrados = []

        def uno(telefono):
            destino = serial_wifi(telefono)
            try:
                if self.conectados.get(destino) == "offline":
                    self.adb.desconectar(destino)          # una conexión colgada no se recupera sola
                if self.adb.alcanzable(telefono["ip"]) and self.adb.conectar(destino)[0]:
                    logrados.append(telefono["id"])
            except Exception:
                pass
        hilos = [threading.Thread(target=uno, args=(t,), daemon=True) for t in pendientes]
        for h in hilos:
            h.start()
        for h in hilos:
            h.join(25)
        return bool(logrados)

    def _registrar_nuevos(self, avisar=None):
        for serial, estado in list(self.conectados.items()):
            if estado != "device":
                continue
            telefono = self.db.telefono_por_serial(serial)
            if telefono:
                if not telefono.get("hw"):
                    hw = self.adb.prop(serial, "ro.serialno")
                    if hw:
                        self.db.guardar_telefono({"id": telefono["id"], "hw": hw})
                continue
            modelo = self.adb.prop(serial, "ro.product.model") or serial
            hw = self.adb.prop(serial, "ro.serialno")
            telefono = self.db.telefono_por_hw(hw)
            if ":" in serial:
                datos = {"ip": serial.split(":")[0]}
            elif es_tls(serial):
                ip = self.adb.ip_wifi(serial)
                datos = {"ip": ip} if ip else {}
            else:
                datos = {"usb": serial}
            if telefono:
                self.db.guardar_telefono({"id": telefono["id"], **datos})
            else:
                if self.db.ajuste("calentar_nuevos", True):
                    datos["calentamiento_desde"] = fh_texto(ahora())     # empieza con pocos mensajes al día
                self.db.guardar_telefono({"nombre": self.db.nombre_libre(modelo), "modelo": modelo, "hw": hw,
                                          "tipo": "android", **datos})
                if avisar:
                    avisar(f"Nuevo teléfono detectado: {modelo}")

    def _wifi(self, telefono):
        """El serial de su conexión WiFi en `adb devices`: ip:5555 o, recién vinculado, ip:otro puerto."""
        ip = telefono.get("ip")
        if not ip:
            return None
        candidatos = [s for s in self.conectados if s == f"{ip}:{PUERTO_WIFI}" or s.startswith(f"{ip}:")]
        return next((s for s in candidatos if self.conectados[s] == "device"), candidatos[0] if candidatos else None)

    def estado(self, telefono):
        tipo = telefono.get("tipo") or "android"
        if tipo != "android":
            via = "Telegram" if tipo == "telegram" else "QR"
            sesion = self.sesiones.sesion(telefono["id"]) if self.sesiones else None
            clave = _DE_SESION.get(sesion.estado, "sin_conexion") if sesion else "sin_conexion"
            return Estado(telefono, f"sesion:{telefono['id']}" if clave == "listo" else None, via, clave)
        wifi = self._wifi(telefono)
        if wifi and self.conectados.get(wifi) == "device":
            return Estado(telefono, wifi, "WiFi", "listo")
        if telefono.get("usb") and self.conectados.get(telefono["usb"]) == "device":
            return Estado(telefono, telefono["usb"], "USB", "listo")
        for serial in (telefono.get("usb"), wifi):
            if serial and serial in self.conectados:
                clave = "sin_autorizar" if self.conectados[serial] == "unauthorized" else "offline"
                return Estado(telefono, None, "USB" if serial == telefono.get("usb") else "WiFi", clave)
        return Estado(telefono, None, "", "sin_conexion")

    def estados(self, canal=None):
        return [self.estado(t) for t in self.db.telefonos(canal=canal)]

    def listos(self, canal=None):
        """Las cuentas listas para enviar; con `canal`, solo las de WhatsApp o las de Telegram."""
        return [e for e in self.estados(canal) if e.listo]

    def en_linea(self, telefono, serial):
        """True si la cuenta sigue respondiendo (el teléfono por ADB o la sesión vinculada)."""
        if (telefono.get("tipo") or "android") != "android":
            return bool(self.sesiones and self.sesiones.listo(telefono["id"]))
        return self.adb.en_linea(serial) if self.adb is not None else True

    def leer_respuestas(self, ocupados=()):
        """Las respuestas que muestran las notificaciones de los teléfonos Android conectados (sin tocar su
        pantalla): [(telefono_id, número, texto)]. `ocupados`: teléfonos que ya las leen mientras envían."""
        if self.adb is None or not self.adb.disponible:
            return []
        paquete = config.WA_APPS.get(self.db.ajuste("wa_app"), config.WA_APPS["business"])[1]
        salida = []
        for e in self.listos("whatsapp"):
            if e.tipo != "android" or e.telefono["id"] in ocupados:
                continue
            salida += [(e.telefono["id"], numero, texto)
                       for numero, texto in leer_notificaciones(self.adb, e.serial, paquete)]
        return salida

    def serial_de(self, telefono_id):
        telefono = self.db.telefono(telefono_id)
        return self.estado(telefono).serial if telefono else None

    def sin_autorizar(self):
        """Seriales que esperan que alguien toque «Permitir» en el teléfono."""
        return [s for s, e in self.conectados.items() if e == "unauthorized"]

    # ── Conexión ──

    def activar_wifi(self, serial):
        """Activa ADB por WiFi en un teléfono conectado por USB y lo conecta. Devuelve (ok, texto)."""
        modelo = self.adb.prop(serial, "ro.product.model") or serial
        ip = self.adb.ip_wifi(serial)
        if not ip:
            return False, f"{modelo} no está conectado a una red WiFi. Conéctalo a la misma red que esta PC."
        self.adb.activar_tcpip(serial)
        time.sleep(2.0)
        ok, texto = False, ""
        for _ in range(3):
            ok, texto = self.adb.conectar(f"{ip}:5555")
            if ok:
                break
            time.sleep(1.5)
        telefono = self.db.telefono_por_serial(serial) or self.db.telefono_por_hw(self.adb.prop(serial, "ro.serialno"))
        if telefono:
            self.db.guardar_telefono({"id": telefono["id"], "ip": ip})
        self.refrescar(registrar=True)
        if ok:
            return True, f"{modelo} quedó conectado por WiFi ({ip}). Ya puedes desconectar el cable."
        return False, f"No se pudo conectar a {ip}: {texto}. Revisa que la PC y el teléfono estén en la misma red."

    def conectar(self, telefono):
        wifi = serial_wifi(telefono)
        if not wifi:
            if telefono.get("usb") and self.conectados.get(telefono["usb"]) == "device":
                return self.activar_wifi(telefono["usb"])
            return False, (f"{telefono['nombre']} aún no tiene IP. Agrégalo por WiFi («Agregar teléfono») o "
                           "conéctalo una vez por cable.")
        if not self.adb.alcanzable(telefono["ip"]):
            return False, _sin_respuesta(telefono["nombre"], wifi)
        ok, texto = self.adb.conectar(wifi)
        self.refrescar(registrar=False)
        if ok:
            return True, f"{telefono['nombre']} conectado por WiFi."
        return False, f"{telefono['nombre']}: {self._explicar(texto)}"

    def conectar_todos(self):
        """Conecta por WiFi a todos los registrados que no estén conectados. Devuelve [(nombre, ok, texto)]."""
        pendientes = [e.telefono for e in self.estados()
                      if e.tipo == "android" and not e.listo and e.telefono.get("ip")]
        resultados = []

        def uno(telefono):
            try:
                if not self.adb.alcanzable(telefono["ip"]):
                    ok, texto = False, _sin_respuesta(telefono["nombre"], serial_wifi(telefono))
                else:
                    ok, texto = self.adb.conectar(serial_wifi(telefono))
            except Exception as e:
                ok, texto = False, str(e)
            resultados.append((telefono["nombre"], ok, texto))
        hilos = [threading.Thread(target=uno, args=(t,), daemon=True) for t in pendientes]
        for h in hilos:
            h.start()
        for h in hilos:
            h.join(25)
        self.refrescar(registrar=True)
        return resultados

    @staticmethod
    def _explicar(texto):
        if "authenticate" in texto or "unauthorized" in texto:
            return "toca «Permitir» en el teléfono (marca «Permitir siempre») y vuelve a pulsar «Conectar»."
        return f"no se pudo conectar ({texto})."

    def conectar_ip(self, valor):
        """Conecta a «ip» (puerto 5555, como lo dejaba el programa anterior) o a «ip:puerto» (el que muestra la
        Depuración inalámbrica; luego se pasa al 5555 para que la próxima vez baste la IP). Devuelve (ok, texto)."""
        m = _IP_PUERTO.fullmatch((valor or "").strip())
        if not m:
            return False, "Escribe una IP válida, por ejemplo 192.168.1.25 (o con puerto: 192.168.1.25:41234)."
        ip, puerto = m.group(1), int(m.group(2) or PUERTO_WIFI)
        if not self.adb.alcanzable(ip, puerto):
            return False, _sin_respuesta("El teléfono", f"{ip}:{puerto}")
        ok, texto = self.adb.conectar(f"{ip}:{puerto}")
        if not ok:
            return False, f"No se conectó: {self._explicar(texto)}"
        if puerto != PUERTO_WIFI:
            self._fijar_puerto(f"{ip}:{puerto}", ip)
        self.refrescar(registrar=True)
        telefono = self.db.telefono_por_serial(f"{ip}:{PUERTO_WIFI}")
        return True, f"{telefono['nombre'] if telefono else ip} conectado por WiFi ({ip})."

    def _fijar_puerto(self, serial, ip):
        """Pasa al puerto 5555 un teléfono conectado por otro (el de la depuración inalámbrica cambia cada vez): así
        la reconexión automática lo encuentra solo con su IP. Si no se puede, sigue conectado como estaba."""
        try:
            self.adb.activar_tcpip(serial, PUERTO_WIFI)
            time.sleep(2.0)
            for _ in range(3):
                if self.adb.conectar(f"{ip}:{PUERTO_WIFI}")[0]:
                    if serial != f"{ip}:{PUERTO_WIFI}":
                        self.adb.desconectar(serial)
                    return True
                time.sleep(1.5)
        except Exception:
            pass
        return False

    def vincular(self, direccion, codigo):
        """Depuración inalámbrica (Android 11 o más), sin cable ni controladores: vincula con el código de 6 números
        que muestra el teléfono y lo conecta. Devuelve (ok, texto)."""
        m = _IP_PUERTO.fullmatch((direccion or "").strip())
        codigo = re.sub(r"\D", "", codigo or "")
        if not m or not m.group(2):
            return False, "Escribe la IP y el puerto tal como los muestra el teléfono, por ejemplo 192.168.1.25:37105."
        if len(codigo) != 6:
            return False, "El código de vinculación tiene 6 números."
        ip = m.group(1)
        ok, texto = self.adb.vincular(f"{ip}:{m.group(2)}", codigo)
        if not ok:
            return False, ("No se pudo vincular. Revisa el código y que el teléfono siga mostrando la ventana del "
                           f"código (cada vez que se abre cambia). Detalle: {texto}")
        # Ya vinculado, el teléfono anuncia en la red el puerto para conectarse (distinto al de vincular). A veces
        # ADB se conecta solo y aparece como «adb-…._adb-tls-connect._tcp».
        serial = None
        for _ in range(8):
            destino = next((d for _n, tipo, d in self.adb.servicios_mdns()
                            if "tls-connect" in tipo and d.split(":")[0] == ip), None)
            if destino and self.adb.conectar(destino)[0]:
                serial = destino
                break
            solo = next((s for s, e in self.adb.dispositivos().items()
                         if es_tls(s) and e == "device" and self.adb.ip_wifi(s) == ip), None)
            if solo:
                serial = solo
                break
            time.sleep(1.0)
        if not serial:
            return False, ("Quedó vinculado. Para terminar, escribe en «Conectar por IP» la «Dirección IP y puerto» que "
                           "aparece arriba en la pantalla Depuración inalámbrica y pulsa «Conectar».")
        self._fijar_puerto(serial, ip)
        self.refrescar(registrar=True)
        telefono = self.db.telefono_por_serial(f"{ip}:{PUERTO_WIFI}")
        return True, f"{telefono['nombre'] if telefono else ip} conectado por WiFi ({ip}), sin cable."

    def desconectar(self, telefono):
        wifi = self._wifi(telefono) or serial_wifi(telefono)
        if wifi:
            self.adb.desconectar(wifi)
            # Desconectado a propósito: que la reconexión automática no lo vuelva a conectar enseguida.
            self._ultimo_intento[telefono["id"]] = time.monotonic() + 3600
        self.refrescar(registrar=False)

    # ── Revisión y preparación ──

    def revisar(self, serial, paquete):
        """Lo que importa para enviar: WhatsApp, teclado ADB, batería, versión de Android, pantalla encendida."""
        adb = self.adb
        info = {
            "modelo": adb.prop(serial, "ro.product.model"),
            "marca": adb.prop(serial, "ro.product.manufacturer").capitalize(),
            "android": adb.prop(serial, "ro.build.version.release"),
            "bateria": adb.bateria(serial),
            "wa_business": adb.paquete_instalado(serial, config.WA_APPS["business"][1]),
            "wa_normal": adb.paquete_instalado(serial, config.WA_APPS["normal"][1]),
            "teclado": adb.paquete_instalado(serial, ADBKB_PKG),
            "encendido_cargando": adb.shell("settings", "get", "global", "stay_on_while_plugged_in",
                                            serial=serial).strip() not in ("", "0", "null"),
            "ip": adb.ip_wifi(serial),
        }
        info["whatsapp"] = adb.paquete_instalado(serial, paquete) if paquete else (info["wa_business"] or
                                                                                    info["wa_normal"])
        return info

    def preparar(self, serial, mantener_encendido=True):
        """Instala y habilita el teclado ADB (sin dejarlo como teclado del teléfono) y, si se pide, mantiene la
        pantalla encendida mientras carga. Devuelve [(paso, ok, detalle)]."""
        adb, pasos = self.adb, []
        if adb.paquete_instalado(serial, ADBKB_PKG):
            pasos.append(("Teclado ADB", True, "Ya estaba instalado"))
        elif not os.path.exists(config.ADBKB_APK):
            pasos.append(("Teclado ADB", False, "Falta ADBKeyboard.apk en la carpeta del programa"))
        else:
            salida = adb.instalar(serial, config.ADBKB_APK)
            ok = "Success" in salida or adb.paquete_instalado(serial, ADBKB_PKG)
            pasos.append(("Teclado ADB", ok, "Instalado" if ok else (salida.splitlines() or ["Error"])[-1]))
        if adb.paquete_instalado(serial, ADBKB_PKG):
            adb.shell("ime", "enable", ADBKB_IME, serial=serial)
        if mantener_encendido:
            adb.shell("settings", "put", "global", "stay_on_while_plugged_in", "7", serial=serial)
            pasos.append(("Pantalla encendida mientras carga", True, "Activado"))
        return pasos
