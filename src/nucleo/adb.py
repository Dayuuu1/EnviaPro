"""Comunicación con los teléfonos Android por ADB (Android Debug Bridge).

Todo pasa por `Adb.run`, que llama a adb.exe sin abrir ventanas de consola. Se puede inyectar otro `ejecutor`
(las pruebas usan uno falso). Las lecturas de pantalla (uiautomator) se hacen de a una: varias a la vez en
teléfonos distintos chocan y devuelven pantallas vacías.
"""

import os
import re
import socket
import subprocess
import threading
import time

from .utils import NO_WINDOW

ADB_GLOBAL = ("devices", "connect", "disconnect", "kill-server", "start-server", "version", "pair", "mdns")

# Teclas del sistema
INICIO, ATRAS, RECIENTES, ENCENDER = "KEYCODE_HOME", "KEYCODE_BACK", "KEYCODE_APP_SWITCH", "KEYCODE_POWER"


class AdbError(RuntimeError):
    pass


# ── Lectura de la pantalla (XML de uiautomator) ──

_NODO = r'<node[^>]*resource-id="[^"]*:id/%s"[^>]*>'
_LIMITES = re.compile(r'bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"')
_TEXTO = re.compile(r'\stext="([^"]*)"')


def _nodo_desde(etiqueta):
    b = _LIMITES.search(etiqueta)
    if not b:
        return None
    x1, y1, x2, y2 = map(int, b.groups())
    t = _TEXTO.search(etiqueta)
    return {"texto": t.group(1) if t else "", "cx": (x1 + x2) // 2, "cy": (y1 + y2) // 2,
            "x1": x1, "y1": y1, "x2": x2, "y2": y2}


def buscar_nodo(xml, res_id):
    """El primer nodo con ese resource-id: dict(texto, cx, cy, …) o None."""
    m = re.search(_NODO % re.escape(res_id), xml or "")
    return _nodo_desde(m.group(0)) if m else None


def buscar_nodos(xml, res_id):
    return [n for n in (_nodo_desde(m.group(0)) for m in re.finditer(_NODO % re.escape(res_id), xml or "")) if n]


def textos_visibles(xml):
    """Los textos de la pantalla que no son cuadros de escritura (para reconocer avisos de WhatsApp)."""
    salida = []
    for m in re.finditer(r"<node[^>]*>", xml or ""):
        etiqueta = m.group(0)
        if 'class="android.widget.EditText"' in etiqueta:
            continue
        t = _TEXTO.search(etiqueta)
        if t and t.group(1).strip():
            salida.append(t.group(1))
    return salida


class Adb:
    def __init__(self, ruta=None, ejecutor=None):
        self.ruta = ruta
        self._ejecutar = ejecutor or subprocess.run
        self._candado_pantalla = threading.Lock()
        self._tamanos = {}
        self.ime_original = {}          # serial -> teclado que tenía antes del teclado ADB

    @property
    def disponible(self):
        return bool(self.ruta) and os.path.isfile(self.ruta)

    # ── Base ──

    def run(self, *args, serial=None, timeout=30, binario=False):
        if not self.ruta:
            raise AdbError("ADB no está instalado. Ve a Ajustes › Herramientas y pulsa «Instalar ADB».")
        cmd = [self.ruta]
        if serial and args and args[0] not in ADB_GLOBAL:
            cmd += ["-s", serial]
        r = self._ejecutar(cmd + [str(a) for a in args], capture_output=True, timeout=timeout,
                           creationflags=NO_WINDOW)
        if binario:
            return r.stdout or b""
        return ((r.stdout or b"").decode("utf-8", "replace") + (r.stderr or b"").decode("utf-8", "replace")).strip()

    def shell(self, *args, serial=None, timeout=30):
        return self.run("shell", *args, serial=serial, timeout=timeout)

    def version(self):
        try:
            primera = self.run("version", timeout=10).splitlines()
            return primera[0] if primera else ""
        except Exception:
            return ""

    # ── Dispositivos ──

    def dispositivos(self):
        """{serial: estado} con estado «device», «unauthorized», «offline»…"""
        salida = self.run("devices", timeout=15)
        filas = [l.split() for l in salida.splitlines()[1:] if l.strip() and not l.startswith("*")]
        return {f[0]: f[1] for f in filas if len(f) >= 2}

    def prop(self, serial, nombre):
        return self.shell("getprop", nombre, serial=serial, timeout=10).strip()

    def en_linea(self, serial):
        try:
            return self.run("get-state", serial=serial, timeout=10).strip() == "device"
        except Exception:
            return False

    def conectar(self, destino):
        """`adb connect ip:5555`. Devuelve (ok, texto)."""
        texto = self.run("connect", destino, timeout=20)
        ok = "connected" in texto and "unable" not in texto and "failed" not in texto
        return ok, texto

    def desconectar(self, destino):
        return self.run("disconnect", destino, timeout=15)

    @staticmethod
    def alcanzable(ip, puerto=5555, espera=1.5):
        """True si algo responde en ip:puerto. Es rápido: evita esperar a `adb connect` con un teléfono apagado."""
        try:
            with socket.create_connection((ip, int(puerto)), timeout=espera):
                return True
        except (OSError, ValueError):
            return False

    def vincular(self, destino, codigo):
        """Depuración inalámbrica (Android 11 o más): `adb pair ip:puerto código`. Devuelve (ok, texto)."""
        texto = self.run("pair", destino, codigo, timeout=30)
        return "Successfully paired" in texto, texto

    def servicios_mdns(self):
        """[(nombre, tipo, ip:puerto)] que anuncian en la red los teléfonos con la depuración inalámbrica activa."""
        try:
            salida = self.run("mdns", "services", timeout=10)
        except Exception:
            return []
        servicios = []
        for linea in salida.splitlines():
            partes = linea.split()
            if len(partes) >= 3 and partes[1].startswith("_adb"):
                servicios.append((partes[0], partes[1], partes[2]))
        return servicios

    def ip_wifi(self, serial):
        texto = self.shell("ip", "-f", "inet", "addr", "show", "wlan0", serial=serial, timeout=10)
        m = re.search(r"inet (\d+\.\d+\.\d+\.\d+)", texto)
        return m.group(1) if m else None

    def activar_tcpip(self, serial, puerto=5555):
        return self.run("tcpip", str(puerto), serial=serial, timeout=20)

    def bateria(self, serial):
        m = re.search(r"level: (\d+)", self.shell("dumpsys", "battery", serial=serial, timeout=10))
        return int(m.group(1)) if m else None

    def paquete_instalado(self, serial, paquete):
        salida = self.shell("pm", "list", "packages", paquete, serial=serial, timeout=15)
        return any(l.strip() == f"package:{paquete}" for l in salida.splitlines())

    def instalar(self, serial, apk):
        return self.run("install", "-r", apk, serial=serial, timeout=180)

    def tamano_pantalla(self, serial):
        if serial not in self._tamanos:
            m = re.search(r"(\d+)x(\d+)", self.shell("wm", "size", serial=serial, timeout=10))
            self._tamanos[serial] = (int(m.group(1)), int(m.group(2))) if m else (1080, 2340)
        return self._tamanos[serial]

    # ── Pantalla ──

    def captura(self, serial):
        """PNG de la pantalla, o b"" si no se pudo."""
        png = self.run("exec-out", "screencap", "-p", serial=serial, timeout=15, binario=True)
        return png if png.startswith(b"\x89PNG") else b""

    def volcar_pantalla(self, serial, intentos=2):
        """XML del árbol de vistas de la pantalla actual, o "" si no se pudo leer."""
        for i in range(intentos):
            with self._candado_pantalla:
                try:
                    crudo = self.run("exec-out", "uiautomator", "dump", "/dev/tty", serial=serial, timeout=20,
                                     binario=True)
                except subprocess.TimeoutExpired:
                    raise
                except Exception:
                    crudo = b""
            texto = crudo.decode("utf-8", "replace")
            a, b = texto.find("<?xml"), texto.rfind("</hierarchy>")
            if a >= 0 and b >= 0:
                return texto[a:b + 12]
            if i + 1 < intentos:
                time.sleep(0.8)
        return ""

    def tocar(self, serial, x, y):
        return self.shell("input", "tap", str(int(x)), str(int(y)), serial=serial)

    def tocar_nodo(self, serial, nodo):
        return self.tocar(serial, nodo["cx"], nodo["cy"])

    def deslizar(self, serial, x1, y1, x2, y2, ms=250):
        return self.shell("input", "swipe", *(str(int(v)) for v in (x1, y1, x2, y2)), str(ms), serial=serial)

    def tecla(self, serial, codigo):
        return self.shell("input", "keyevent", codigo, serial=serial)

    def despertar(self, serial):
        """Enciende la pantalla y quita el bloqueo (solo si no tiene PIN ni patrón). Con la pantalla ya encendida
        (lo normal durante un envío) es un solo comando y no espera nada."""
        def bloqueada():
            ventana = self.shell("input keyevent KEYCODE_WAKEUP; wm dismiss-keyguard; "
                                 "dumpsys window | grep -E 'mCurrentFocus|mDreamingLockscreen'", serial=serial,
                                 timeout=15)
            m = re.search(r"mCurrentFocus=Window\{[^}]*\s(\S+)\}", ventana)
            foco = m.group(1) if m else ""
            return "NotificationShade" in foco or "Keyguard" in foco or "mDreamingLockscreen=true" in ventana
        if bloqueada():
            time.sleep(0.6)                 # quitar el bloqueo tarda un instante
            if bloqueada():
                ancho, alto = self.tamano_pantalla(serial)
                self.deslizar(serial, ancho // 2, int(alto * 0.8), ancho // 2, int(alto * 0.3), 200)
                time.sleep(0.6)

    def abrir_app(self, serial, paquete):
        salida = self.shell("cmd", "package", "resolve-activity", "--brief", "-c", "android.intent.category.LAUNCHER",
                            paquete, serial=serial)
        actividad = next((l.strip() for l in salida.splitlines() if "/" in l), None)
        if actividad:
            return self.shell("am", "start", "-n", actividad, serial=serial)
        return self.shell("monkey", "-p", paquete, "-c", "android.intent.category.LAUNCHER", "1", serial=serial)

    def abrir_url(self, serial, url, paquete=None):
        args = ["am", "start", "-a", "android.intent.action.VIEW", "-d", url]
        if paquete:
            args += ["-p", paquete]
        return self.shell(*args, serial=serial)
