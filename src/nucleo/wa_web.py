"""WhatsApp vinculado con QR (como WhatsApp Web), con la biblioteca neonize.

La cuenta aparece en el teléfono en «Dispositivos vinculados» con el nombre del programa. No hace falta un teléfono
conectado a la PC: el teléfono solo tiene que tener internet de vez en cuando (WhatsApp cierra las sesiones de los
dispositivos vinculados si el teléfono pasa unos 14 días sin conectarse).

Además del QR, se puede vincular con el número de teléfono: WhatsApp muestra en el teléfono una notificación y se
escribe allí el código de 8 letras que da el programa.

Lo que avisa WhatsApp y se aprovecha: los mensajes que responden los destinatarios (para la baja automática), las
confirmaciones de lectura (para saber cuántos leyeron), la suspensión temporal de la cuenta y el límite a chats
nuevos («reachout timelock»): en cualquiera de los dos la cuenta sale de los envíos.
"""

import logging
import threading
from datetime import datetime, timedelta

from . import config
from .sesiones import Sesion
from .whatsapp import CuentaRestringida, EnvioFallido, SinWhatsApp

# Errores de envío que significan que WhatsApp limitó la cuenta (463: límite a chats nuevos).
_SENALES_RESTRICCION = ("463", "reachout", "timelock", "banned", "restricted")
_RECIBO_LEIDO = (4, 6)         # Receipt.Type: READ, PLAYED


def _callar_registros():
    for nombre in ("neonize", "whatsmeow", "neonize.utils.ffmpeg"):
        logging.getLogger(nombre).setLevel(logging.ERROR)


def _vence(valor, momento=None):
    """El fin de una suspensión: WhatsApp lo informa como duración (segundos o nanosegundos) o como fecha."""
    valor = int(valor or 0)
    momento = momento or datetime.now()
    if valor <= 0:
        return None
    if valor > 10 ** 12:                     # nanosegundos (time.Duration de Go)
        return momento + timedelta(seconds=valor / 1e9)
    if valor > 10 ** 9:                      # fecha Unix
        return datetime.fromtimestamp(valor)
    return momento + timedelta(seconds=valor)


def _numero_de(fuente):
    """El número (solo dígitos) de quien escribió: el JID de teléfono entre Sender, SenderAlt y Chat."""
    for jid in (fuente.Sender, fuente.SenderAlt, fuente.Chat):
        if jid.User and jid.Server == "s.whatsapp.net":
            return jid.User
    return None


class SesionWhatsApp(Sesion):
    tipo = "wa_qr"
    plataforma = "WhatsApp"

    def __init__(self, cuenta, gestor):
        super().__init__(cuenta, gestor)
        self.cliente = None
        self._presencia = None         # (ChatPresence, ChatPresenceMedia) al cargar neonize

    # ── Hilo de la sesión ──

    def _correr(self):
        try:
            from neonize.client import NewClient
            from neonize.events import (ClientOutdatedEv, ConnectedEv, ConnectFailureEv, DisconnectedEv, LoggedOutEv,
                                        MessageEv, NotifyAccountReachoutTimelockEv, PairStatusEv, ReceiptEv,
                                        StreamReplacedEv, TemporaryBanEv)
            from neonize.proto.waCompanionReg.WAWebProtobufsCompanionReg_pb2 import DeviceProps
            from neonize.utils.enum import ChatPresence, ChatPresenceMedia
            from neonize.utils.message import extract_text
        except Exception as e:
            self._fijar("sin_modulo", f"no se pudo cargar neonize ({e})")
            return
        _callar_registros()
        self._presencia = (ChatPresence, ChatPresenceMedia)
        sesion = self

        while not self._parar.is_set():
            cliente = NewClient(self.ruta.replace("\\", "/") + ".db", uuid=f"enviapro-{self.id}",
                                props=DeviceProps(os=config.APP_NOMBRE, platformType=DeviceProps.SAFARI))

            def al_qr(_cliente, datos):
                sesion.qr = datos.decode("utf-8", "replace") if isinstance(datos, bytes) else str(datos)
                if sesion.estado != "esperando_qr" or sesion.codigo is None:
                    sesion._fijar("esperando_qr", qr=sesion.qr)
                else:
                    sesion.gestor._emitir("sesion", {"id": sesion.id, "estado": "esperando_qr", "qr": sesion.qr})

            def al_conectar(_cliente, _ev):
                threading.Thread(target=sesion._al_conectar, daemon=True).start()

            def al_vincular(_cliente, ev):
                if getattr(ev, "Error", ""):
                    sesion._fijar("esperando_qr", f"no se pudo vincular: {ev.Error}")

            def al_cerrar(_cliente, ev):
                sesion._fijar("cerrada", "la sesión se cerró desde el teléfono o expiró")
                sesion._parar.set()
                threading.Thread(target=sesion._detener_cliente, daemon=True).start()

            def al_suspender(_cliente, ev):
                hasta = _vence(getattr(ev, "Expire", 0))
                texto = "WhatsApp suspendió temporalmente la cuenta"
                if hasta:
                    texto += f" hasta el {hasta:%d/%m %H:%M}"
                sesion._fijar("baneada", texto)
                sesion._restriccion(texto, hasta)
                sesion._parar.set()
                threading.Thread(target=sesion._detener_cliente, daemon=True).start()

            def al_fallar(_cliente, ev):
                razon = int(getattr(ev, "Reason", 0) or 0)
                if razon in (2, 4, 5):          # LOGGED_OUT, MAIN_DEVICE_GONE, UNKNOWN_LOGOUT
                    al_cerrar(_cliente, ev)
                elif razon == 3:                # TEMP_BANNED
                    al_suspender(_cliente, ev)
                elif razon == 6:                # CLIENT_OUTDATED
                    sesion._fijar("error", "WhatsApp pide una versión más nueva del programa")
                else:
                    sesion._fijar("desconectada", getattr(ev, "Message", "") or "")

            def al_desconectar(_cliente, _ev):
                if sesion.estado == "conectada":
                    sesion._fijar("desconectada")

            def al_reemplazar(_cliente, _ev):
                sesion._fijar("error", "la misma sesión se abrió en otro programa")
                sesion._parar.set()
                threading.Thread(target=sesion._detener_cliente, daemon=True).start()

            def al_limitar(_cliente, ev):
                if getattr(ev, "IsActive", False):
                    fin = getattr(ev, "TimeEnforcementEnds", 0) or 0
                    hasta = datetime.fromtimestamp(fin) if fin > 1_000_000_000 else None
                    texto = "WhatsApp limitó los mensajes a chats nuevos" + (
                        f" hasta el {hasta:%d/%m %H:%M}" if hasta else "")
                    sesion._restriccion(texto, hasta)
                else:
                    sesion.restringida_hasta = None

            def al_mensaje(_cliente, ev):
                fuente = ev.Info.MessageSource
                if fuente.IsFromMe or fuente.IsGroup or fuente.Chat.Server in ("broadcast", "newsletter"):
                    return
                numero = _numero_de(fuente)
                texto = extract_text(ev.Message)
                if numero and texto:
                    sesion._respuesta(numero, texto)

            def al_recibo(_cliente, ev):
                if int(getattr(ev, "Type", 0) or 0) in _RECIBO_LEIDO and ev.MessageIDs:
                    try:
                        sesion.gestor.db.marcar_leidos(sesion.id, list(ev.MessageIDs))
                    except Exception:
                        pass

            cliente.event.qr(al_qr)
            for tipo_evento, funcion in ((ConnectedEv, al_conectar), (PairStatusEv, al_vincular),
                                         (LoggedOutEv, al_cerrar), (TemporaryBanEv, al_suspender),
                                         (ConnectFailureEv, al_fallar), (DisconnectedEv, al_desconectar),
                                         (StreamReplacedEv, al_reemplazar), (ClientOutdatedEv, al_fallar),
                                         (NotifyAccountReachoutTimelockEv, al_limitar), (MessageEv, al_mensaje),
                                         (ReceiptEv, al_recibo)):
                cliente.event(tipo_evento)(funcion)
            self.cliente = cliente
            try:
                cliente.connect()              # bloquea hasta detener la sesión
            except Exception as e:
                if not self._parar.is_set():
                    self._fijar("desconectada", str(e)[:160])
            self.cliente = None
            if self._parar.is_set() or self.estado in ("cerrada", "baneada", "error"):
                break
            self._parar.wait(20)               # se cortó sin pedirlo: reintenta en un momento

    def _al_conectar(self):
        cliente = self.cliente
        if cliente is None:
            return
        numero, nombre = "", ""
        try:
            yo = cliente.get_me()
            numero = (yo.JID.User or "").split(":")[0]
            nombre = yo.PushName or ""
        except Exception:
            pass
        try:
            from neonize.utils.enum import Presence
            cliente.send_presence(Presence.AVAILABLE)      # necesario para que se vea «escribiendo…»
        except Exception:
            pass
        self._conectada(numero, nombre)

    def _detener_cliente(self):
        cliente = self.cliente
        if cliente is not None:
            try:
                cliente.stop()
            except Exception:
                pass

    def _cerrar_en_servidor(self):
        if self.cliente is not None:
            self.cliente.logout()

    # ── Vincular con el número (sin escanear) ──

    def pedir_codigo(self, numero):
        """Pide a WhatsApp un código de vinculación para `numero` (solo dígitos, con código de país). El teléfono
        muestra una notificación; allí se escribe el código. Devuelve el código («ABCD-EFGH»)."""
        if self.cliente is None or self.estado != "esperando_qr":
            raise ValueError("Espera a que aparezca el QR y vuelve a intentarlo.")
        from neonize.utils.enum import ClientName
        codigo = self.cliente.PairPhone(numero, True, ClientName.WINDOWS)
        self.codigo = codigo
        self.gestor._emitir("sesion", {"id": self.id, "estado": self.estado, "codigo": codigo})
        return codigo

    # ── Envío ──

    def _buscar(self, numero):
        try:
            respuesta = self.cliente.is_on_whatsapp(numero)
        except Exception as e:
            self._traducir(e)
        if not respuesta or not respuesta[0].IsIn:
            raise SinWhatsApp(f"{numero} no tiene WhatsApp")
        return respuesta[0].JID

    def _escribiendo(self, destino, activo):
        if self.cliente is None or self._presencia is None:
            return
        presencia, medio = self._presencia
        estado = presencia.CHAT_PRESENCE_COMPOSING if activo else presencia.CHAT_PRESENCE_PAUSED
        self.cliente.send_chat_presence(destino, estado, medio.CHAT_PRESENCE_MEDIA_TEXT)

    def _mandar(self, destino, texto, imagen):
        try:
            if imagen:
                respuesta = self.cliente.send_image(destino, imagen, caption=texto)
            else:
                respuesta = self.cliente.send_message(destino, texto)
        except Exception as e:
            self._traducir(e)
        return getattr(respuesta, "ID", "") or ""

    def _traducir(self, error):
        texto = str(error) or error.__class__.__name__
        if any(s in texto.lower() for s in _SENALES_RESTRICCION):
            raise CuentaRestringida(f"WhatsApp rechazó el envío: {texto[:160]}") from error
        if self.cliente is None or not self.listo:
            raise EnvioFallido(f"la cuenta se desconectó ({texto[:120]})") from error
        raise EnvioFallido(texto[:200]) from error

