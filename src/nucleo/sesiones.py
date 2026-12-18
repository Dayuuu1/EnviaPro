"""Cuentas vinculadas con QR: WhatsApp (como WhatsApp Web) y Telegram.

Cada cuenta vinculada es una `Sesion` que vive en su propio hilo, se reconecta sola y avisa sus cambios (esperando el
QR, conectada, sesión cerrada, cuenta suspendida…) con `al_evento(tipo, datos)`:

- «sesion»: cambió el estado de una cuenta (también cuando llega un QR o un código de vinculación nuevo).
- «respuesta»: un destinatario respondió (ya guardado; si pidió la baja, ya está en «No contactar»).
- «restringido»: WhatsApp o Telegram limitaron la cuenta (ya guardado con su espera y su nuevo calentamiento).

`Sesiones` las crea, las arranca al abrir el programa y las detiene al cerrarlo. `RemitenteSesion` envía por una
sesión con los mismos frenos que un teléfono: comprueba que el número tenga la app, espera la pausa de protección,
muestra «escribiendo…» un tiempo proporcional al mensaje y recién entonces envía.

Los archivos de cada sesión quedan en %LOCALAPPDATA%\\EnviaPro\\sesiones: quien tenga esos archivos puede usar la
cuenta, por eso «Quitar» cierra la sesión en el servidor y los borra. WhatsApp deja su archivo abierto hasta que se
cierra el programa: el que no se pudo borrar se borra al abrirlo de nuevo (cada sesión tiene un nombre único, así una
cuenta nueva nunca hereda el archivo de otra).
"""

import atexit
import glob
import logging
import os
import random
import secrets
import threading
import time

from . import bajas, config, proteccion
from .sistema import error_es_bloqueo, estado_control_inteligente, mensaje_modulo_bloqueado
from .utils import ahora, fh_texto, numero_visible
from .whatsapp import CuentaRestringida, Detenido, EnvioFallido

log = logging.getLogger("enviapro.sesiones")

ESTADOS_SESION = {
    "apagada": "Sin iniciar",
    "iniciando": "Conectando…",
    "esperando_qr": "Esperando que escanees el QR",
    "necesita_clave": "Falta la contraseña de verificación en dos pasos",
    "conectada": "Conectada",
    "desconectada": "Sin conexión: reconectando…",
    "cerrada": "Sesión cerrada: vuelve a vincularla",
    "baneada": "Cuenta suspendida",
    "sin_modulo": "Falta un componente del programa",
    "error": "Error",
}
ESPERA_RECONEXION = 90           # segundos que un envío espera a que la cuenta vuelva a conectarse


def ruta_sesion(cuenta):
    """La ruta (sin extensión en Telegram) de los archivos de la sesión de una cuenta."""
    nombre = cuenta.get("sesion") or f"{cuenta.get('tipo') or 'cuenta'}_{cuenta['id']}"
    return os.path.join(config.SESIONES_DIR, nombre)


class Sesion:
    """Lo común de una cuenta vinculada. Las subclases implementan `_correr` (el hilo), `_buscar`, `_escribiendo`,
    `_mandar`, `_cerrar_en_servidor` y `_detener_cliente`."""

    tipo = ""
    plataforma = ""

    def __init__(self, cuenta, gestor):
        self.id = cuenta["id"]
        self.nombre = cuenta.get("nombre") or self.plataforma
        self.ruta = ruta_sesion(cuenta)
        self.gestor = gestor
        self.estado = "apagada"
        self.detalle = ""
        self.qr = None                     # el texto del QR vigente (se dibuja en la interfaz)
        self.codigo = None                 # código de vinculación por número (WhatsApp)
        self.cuenta = cuenta.get("cuenta") or ""
        self.restringida_hasta = None      # la plataforma avisó una restricción hasta esta fecha
        self._parar = threading.Event()
        self._hilo = None
        self._candado = threading.Lock()

    # ── Estado ──

    @property
    def listo(self):
        return self.estado == "conectada"

    @property
    def activa(self):
        return self._hilo is not None and self._hilo.is_alive()

    @property
    def texto(self):
        base = ESTADOS_SESION.get(self.estado, self.estado)
        return f"{base}: {self.detalle}" if self.detalle and self.estado in ("error", "baneada", "sin_modulo") else base

    def _fijar(self, estado, detalle="", **extra):
        self.estado, self.detalle = estado, detalle
        self.gestor._emitir("sesion", {"id": self.id, "estado": estado, "detalle": detalle, **extra})

    # ── Ciclo de vida ──

    def iniciar(self):
        if self.activa:
            return
        self._parar.clear()
        self._fijar("iniciando")
        self._hilo = threading.Thread(target=self._proteger, name=f"sesion-{self.id}", daemon=True)
        self._hilo.start()

    def _proteger(self):
        try:
            self._correr()
        except Exception as e:          # un error no debe dejar la cuenta «conectando» para siempre
            self._fijar("error", str(e)[:200])

    def detener(self, esperar=5.0):
        self._parar.set()
        try:
            self._detener_cliente()
        except Exception:
            pass
        if self._hilo and self._hilo is not threading.current_thread():
            self._hilo.join(esperar)
        if self.estado not in ("cerrada", "baneada", "sin_modulo", "error"):
            self.estado = "apagada"

    def cerrar_sesion(self):
        """Cierra la sesión en el servidor (la cuenta deja de aparecer en «Dispositivos vinculados»), detiene el
        hilo y borra los archivos de la sesión."""
        if self.listo:
            try:
                self._cerrar_en_servidor()
            except Exception:
                pass
        self.detener()
        self.borrar_archivos()

    def borrar_archivos(self):
        for ruta in glob.glob(glob.escape(self.ruta) + "*"):
            try:
                os.remove(ruta)
            except OSError:
                pass

    # ── Envío (desde el hilo de la campaña) ──

    def buscar(self, numero):
        """El destino para enviar a `numero`, o lanza SinWhatsApp si no tiene la app."""
        self._revisar_restriccion()
        return self._buscar(numero)

    def escribiendo(self, destino, activo=True):
        try:
            self._escribiendo(destino, activo)
        except Exception:
            pass                     # «escribiendo…» es un detalle: si falla, el mensaje igual se envía

    def mandar(self, destino, texto, imagen=None):
        """Envía y devuelve el id del mensaje."""
        self._revisar_restriccion()
        return self._mandar(destino, texto, imagen)

    def _revisar_restriccion(self):
        if self.estado == "baneada":
            raise CuentaRestringida(self.detalle or f"{self.plataforma} suspendió la cuenta")
        if self.restringida_hasta and ahora() < self.restringida_hasta:
            raise CuentaRestringida(f"{self.plataforma} no deja escribir a chats nuevos hasta el "
                                    f"{self.restringida_hasta:%d/%m %H:%M}")

    # ── Lo que llega del servidor ──

    def _respuesta(self, numero, texto):
        self.gestor._al_responder(self, numero, texto)

    def _restriccion(self, detalle, hasta=None):
        self.restringida_hasta = hasta
        self.gestor._al_restringir(self, detalle, hasta)

    def _conectada(self, cuenta, nombre_publico=""):
        self.cuenta = cuenta or self.cuenta
        self.qr = self.codigo = None
        self.gestor._al_conectar(self, self.cuenta, nombre_publico)
        self._fijar("conectada")

    # ── Para las subclases ──

    def _correr(self):
        raise NotImplementedError

    def _buscar(self, numero):
        raise NotImplementedError

    def _escribiendo(self, destino, activo):
        pass

    def _mandar(self, destino, texto, imagen):
        raise NotImplementedError

    def _cerrar_en_servidor(self):
        pass

    def _detener_cliente(self):
        pass


def modulo_disponible(tipo):
    """(True, "") si está instalado lo necesario para ese tipo de cuenta; si no, (False, qué falta)."""
    try:
        if tipo == "wa_qr":
            import neonize  # noqa: F401
        elif tipo == "telegram":
            import telethon  # noqa: F401
        else:
            return True, ""
    except Exception as e:           # ImportError o la biblioteca nativa que no carga
        nombre = "neonize" if tipo == "wa_qr" else "telethon"
        if error_es_bloqueo(e):      # Windows no deja cargar una biblioteca sin firma digital
            log.warning("Windows bloqueó %s: %s", nombre, e)
            return False, mensaje_modulo_bloqueado(nombre, estado_control_inteligente())
        return False, f"No se pudo cargar «{nombre}» ({e.__class__.__name__}: {e}). Reinstala EnvíaPro."
    return True, ""


def nueva_sesion(cuenta, gestor):
    """La sesión que corresponde al tipo de la cuenta."""
    if cuenta.get("tipo") == "wa_qr":
        from .wa_web import SesionWhatsApp
        return SesionWhatsApp(cuenta, gestor)
    if cuenta.get("tipo") == "telegram":
        from .telegram import SesionTelegram
        return SesionTelegram(cuenta, gestor)
    raise ValueError("Ese tipo de cuenta no se vincula con QR.")


class Sesiones:
    """Las cuentas vinculadas con QR del programa."""

    def __init__(self, db, al_evento=None, fabrica=None):
        self.db = db
        self.al_evento = al_evento or (lambda tipo, datos=None: None)
        self.fabrica = fabrica or nueva_sesion
        self.sesiones = {}                 # telefono_id -> Sesion
        self._candado = threading.Lock()
        atexit.register(self.detener_todas)

    def _emitir(self, tipo, datos=None):
        try:
            self.al_evento(tipo, datos)
        except Exception:
            pass

    # ── Consulta ──

    def sesion(self, telefono_id):
        return self.sesiones.get(telefono_id)

    def listo(self, telefono_id):
        sesion = self.sesiones.get(telefono_id)
        return bool(sesion and sesion.listo)

    # ── Alta, arranque y baja ──

    def crear(self, tipo, nombre=None):
        """Registra una cuenta nueva de `tipo` («wa_qr» o «telegram») y arranca su sesión, que enseguida muestra el
        QR. Devuelve la Sesion."""
        if tipo not in ("wa_qr", "telegram"):
            raise ValueError("Ese tipo de cuenta no se vincula con QR.")
        ok, detalle = modulo_disponible(tipo) if self.fabrica is nueva_sesion else (True, "")
        if not ok:
            raise ValueError(detalle)
        if tipo == "telegram":
            ajustes = self.db.ajustes()
            if not str(ajustes.get("tg_api_id") or "").strip() or not str(ajustes.get("tg_api_hash") or "").strip():
                raise ValueError("Para Telegram primero escribe tu «api_id» y tu «api_hash» (se obtienen gratis en "
                                 "my.telegram.org › API development tools).")
        os.makedirs(config.SESIONES_DIR, exist_ok=True)
        datos = {"nombre": self.db.nombre_libre(nombre or config.TIPOS_CUENTA[tipo]["nombre"]), "tipo": tipo,
                 "modelo": config.TIPOS_CUENTA[tipo]["nombre"]}
        if self.db.ajuste("calentar_nuevos", True):
            datos["calentamiento_desde"] = fh_texto(ahora())
        telefono_id = self.db.guardar_telefono(datos)
        prefijo = "wa" if tipo == "wa_qr" else "tg"
        self.db.guardar_telefono({"id": telefono_id, "sesion": f"{prefijo}_{telefono_id}_{secrets.token_hex(4)}"})
        sesion = self._arrancar(self.db.telefono(telefono_id))
        return sesion

    def _arrancar(self, cuenta):
        with self._candado:
            sesion = self.sesiones.get(cuenta["id"])
            if sesion is None:
                sesion = self.fabrica(cuenta, self)
                self.sesiones[cuenta["id"]] = sesion
        sesion.iniciar()
        return sesion

    def iniciar(self, telefono_id):
        """Arranca (o vuelve a vincular) la sesión de una cuenta ya registrada."""
        cuenta = self.db.telefono(telefono_id)
        if not cuenta or (cuenta.get("tipo") or "android") == "android":
            raise ValueError("Esa cuenta no se vincula con QR.")
        sesion = self.sesiones.get(telefono_id)
        if sesion and sesion.activa:
            return sesion
        if sesion:
            with self._candado:
                self.sesiones.pop(telefono_id, None)
        return self._arrancar(cuenta)

    def limpiar_huerfanas(self):
        """Borra los archivos de sesiones que ya no son de ninguna cuenta (quitadas mientras estaban abiertas)."""
        usadas = {os.path.normcase(ruta_sesion(c)) for c in self.db.telefonos()
                  if (c.get("tipo") or "android") != "android"}
        for ruta in glob.glob(os.path.join(glob.escape(config.SESIONES_DIR), "*")):
            base = os.path.normcase(ruta)
            if not any(base.startswith(u) for u in usadas):
                try:
                    os.remove(ruta)
                except OSError:
                    pass

    def iniciar_todas(self):
        """Al abrir el programa: reconecta las cuentas vinculadas activas que tienen su sesión guardada."""
        self.limpiar_huerfanas()
        for cuenta in self.db.telefonos():
            if (cuenta.get("tipo") or "android") == "android" or not cuenta.get("activo", 1):
                continue
            if not glob.glob(glob.escape(ruta_sesion(cuenta)) + "*"):
                continue                     # nunca terminó de vincularse
            if self.fabrica is not nueva_sesion or modulo_disponible(cuenta["tipo"])[0]:
                try:
                    self._arrancar(cuenta)
                except Exception:
                    pass

    def detener(self, telefono_id):
        sesion = self.sesiones.get(telefono_id)
        if sesion:
            sesion.detener()
            self._emitir("sesion", {"id": telefono_id, "estado": sesion.estado, "detalle": ""})

    def quitar(self, telefono_id):
        """Cierra la sesión en el servidor, borra sus archivos y la cuenta."""
        with self._candado:
            sesion = self.sesiones.pop(telefono_id, None)
        cuenta = self.db.telefono(telefono_id)
        if sesion:
            sesion.cerrar_sesion()
        elif cuenta:
            for ruta in glob.glob(glob.escape(ruta_sesion(cuenta)) + "*"):
                try:
                    os.remove(ruta)
                except OSError:
                    pass
        self.db.borrar_telefono(telefono_id)

    def detener_todas(self):
        for sesion in list(self.sesiones.values()):
            try:
                sesion.detener(esperar=3.0)
            except Exception:
                pass

    # ── Lo que avisan las sesiones ──

    def _al_conectar(self, sesion, cuenta, nombre_publico):
        datos = {"id": sesion.id, "cuenta": cuenta or ""}
        actual = self.db.telefono(sesion.id) or {}
        tipo_nombre = config.TIPOS_CUENTA.get(sesion.tipo, {}).get("nombre", "")
        if cuenta and actual.get("nombre", "").startswith(tipo_nombre):
            # Recién vinculada: el nombre pasa a ser el de la cuenta (lo que ve quien recibe los mensajes).
            visible = f"+{cuenta}" if cuenta.isdigit() else cuenta
            datos["nombre"] = self.db.nombre_libre(f"{nombre_publico} ({visible})" if nombre_publico else visible)
            sesion.nombre = datos["nombre"]
        if nombre_publico:
            datos["modelo"] = nombre_publico
        self.db.guardar_telefono(datos)

    def _al_responder(self, sesion, numero, texto):
        try:
            respuesta = bajas.procesar_respuesta(self.db, sesion.id, numero, texto)
        except Exception:
            return
        if respuesta:
            self._emitir("respuesta", {**respuesta, "cuenta": sesion.nombre})

    def _al_restringir(self, sesion, detalle, hasta=None):
        cuenta = self.db.telefono(sesion.id)
        if not cuenta:
            return
        if not proteccion.restringido(cuenta):
            datos = proteccion.nueva_restriccion(cuenta, detalle)
            self.db.guardar_telefono({"id": sesion.id, **datos})
            self.db.anotar(f"{sesion.plataforma} restringió la cuenta: {detalle}", None, sesion.nombre, "error")
        cuenta = self.db.telefono(sesion.id)
        self._emitir("restringido", {"telefono": sesion.nombre, "detalle": detalle, "id": sesion.id,
                                     "hasta": proteccion.fin_restriccion(cuenta),
                                     "veces": cuenta.get("restricciones") or 1, "plataforma": sesion.plataforma})


class RemitenteSesion:
    """Envía por una cuenta vinculada con los mismos frenos que un teléfono. `seguir()` dice si se debe continuar;
    `esperar(s)` es la pausa de protección (la interfaz la muestra como «leyendo»); `dormir(s)` espera sin cambiar lo
    que se muestra; `avisar(texto, paso)` informa lo que hace. Ambas esperas devuelven False si se pidió detener."""

    def __init__(self, sesion, escribiendo=True, seguir=None, esperar=None, dormir=None, avisar=None, rng=None):
        self.sesion = sesion
        self.con_escribiendo = escribiendo
        self.seguir = seguir or (lambda: True)
        self.esperar = esperar or (lambda s: time.sleep(s) or True)
        self.dormir = dormir or self.esperar
        self.avisar = avisar or (lambda texto, paso=None: None)
        self.rng = rng or random.Random()
        self.ultimo_id = ""

    def _comprobar(self):
        if not self.seguir():
            raise Detenido("detenido antes de enviar")

    def _conectada(self):
        """Espera un rato a que la cuenta se reconecte (una caída corta de internet no saca a la cuenta del envío)."""
        if self.sesion.listo:
            return
        self.avisar(f"Esperando que {self.sesion.nombre} vuelva a conectarse…", "buscando")
        fin = time.monotonic() + ESPERA_RECONEXION
        while not self.sesion.listo and time.monotonic() < fin:
            if self.sesion.estado in ("cerrada", "baneada", "sin_modulo", "error"):
                break
            if not self.dormir(2):
                raise Detenido("detenido mientras esperaba la conexión")
        if not self.sesion.listo:
            raise EnvioFallido(f"la cuenta no está conectada ({self.sesion.texto.lower()})")

    def enviar(self, numero, mensaje, modo=None, espera=0, imagen=None):
        """Envía y devuelve «enviado», o lanza EnvioFallido / SinWhatsApp / CuentaRestringida / Detenido."""
        self.ultimo_id = ""
        self._comprobar()
        self._conectada()
        visible = numero_visible(numero)
        self.avisar(f"Comprobando que {visible} tenga {self.sesion.plataforma}…", "buscando")
        destino = self.sesion.buscar(numero)
        if espera and espera > 0:
            self.avisar(f"Chat abierto con {visible}: espera {espera:.0f} s antes de escribir", "leyendo")
            if not self.esperar(espera):
                raise Detenido("detenido antes de enviar")
        self._comprobar()
        if self.con_escribiendo:
            segundos = proteccion.segundos_escribiendo(len(mensaje), self.rng)
            self.avisar(f"Escribiendo a {visible}…", "escribiendo")
            fin = time.monotonic() + segundos
            while True:
                resto = fin - time.monotonic()
                if resto <= 0:
                    break
                self.sesion.escribiendo(destino, True)
                if not self.dormir(min(4.0, resto)):
                    self.sesion.escribiendo(destino, False)
                    raise Detenido("detenido mientras escribía")
        self._comprobar()
        self.avisar("Enviando…", "enviando")
        self.ultimo_id = self.sesion.mandar(destino, mensaje, imagen) or ""
        return "enviado"
