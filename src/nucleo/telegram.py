"""Telegram vinculado con QR, con la biblioteca Telethon.

Para usar la API de Telegram cada persona necesita su propio «api_id» y «api_hash» (gratis, en my.telegram.org →
API development tools). El programa no trae credenciales de nadie.

Vincular: en la app de Telegram, Ajustes → Dispositivos → Vincular un dispositivo, y se escanea el QR. Si la cuenta
tiene verificación en dos pasos, después se pide esa contraseña.

Enviar a un número: Telegram busca a la persona por su número sin agregarla a tus contactos (si su privacidad lo
permite). Telegram es estricto con los mensajes a desconocidos: si muchos marcan «spam», la cuenta queda limitada
(PEER_FLOOD) y sale de los envíos; si pide esperar (FLOOD_WAIT), se espera lo que pide.
"""

import asyncio
import logging

from . import config
from .sesiones import Sesion
from .utils import entero
from .whatsapp import CuentaRestringida, EnvioFallido, EsperaForzada, SinWhatsApp

ESPERA_CORTA = 90              # un FLOOD_WAIT hasta este tiempo se espera ahí mismo; uno más largo pausa la cuenta
TIEMPO_OPERACION = 120         # lo más que espera el hilo de la campaña a una operación de Telegram


class SesionTelegram(Sesion):
    tipo = "telegram"
    plataforma = "Telegram"

    def __init__(self, cuenta, gestor):
        super().__init__(cuenta, gestor)
        self.cliente = None
        self.bucle = None
        self._parar_async = None
        self._clave = None             # Future que espera la contraseña de dos pasos
        self._errores = None

    # ── Hilo de la sesión ──

    def _correr(self):
        try:
            from telethon import TelegramClient, errors, events
        except Exception as e:
            self._fijar("sin_modulo", f"no se pudo cargar Telethon ({e})")
            return
        logging.getLogger("telethon").setLevel(logging.ERROR)
        self._errores = errors
        ajustes = self.gestor.db.ajustes()
        api_id = entero(ajustes.get("tg_api_id"), 0)
        api_hash = str(ajustes.get("tg_api_hash") or "").strip()
        if not api_id or not api_hash:
            self._fijar("error", "faltan el api_id y el api_hash de Telegram (Ajustes › Cuentas QR)")
            return
        self.bucle = asyncio.new_event_loop()
        asyncio.set_event_loop(self.bucle)
        try:
            self.bucle.run_until_complete(self._principal(TelegramClient, events, errors, api_id, api_hash))
        finally:
            try:
                self.bucle.run_until_complete(self.bucle.shutdown_asyncgens())
            except Exception:
                pass
            self.bucle.close()
            self.bucle = None

    async def _principal(self, TelegramClient, events, errors, api_id, api_hash):
        self._parar_async = asyncio.Event()
        if self._parar.is_set():
            return
        while not self._parar.is_set():
            cliente = TelegramClient(self.ruta, api_id, api_hash, device_model=config.APP_NOMBRE,
                                     system_version="Windows", app_version=config.APP_VERSION,
                                     lang_code="es", system_lang_code="es")
            self.cliente = cliente
            try:
                await cliente.connect()
                if not await cliente.is_user_authorized():
                    if not await self._vincular(cliente, errors):
                        break
                yo = await cliente.get_me()
                cliente.add_event_handler(self._al_mensaje, events.NewMessage(incoming=True))
                cliente.add_event_handler(self._al_leer, events.MessageRead(inbox=False))
                cuenta = (yo.phone or yo.username or str(yo.id)) if yo else ""
                nombre = " ".join(p for p in ((yo.first_name or ""), (yo.last_name or "")) if p) if yo else ""
                self._conectada(cuenta, nombre)
                espera_parar = asyncio.ensure_future(self._parar_async.wait())
                await asyncio.wait([espera_parar, cliente.disconnected], return_when=asyncio.FIRST_COMPLETED)
                espera_parar.cancel()
                if self._parar.is_set():
                    break
                self._fijar("desconectada")
            except (errors.AuthKeyUnregisteredError, errors.SessionRevokedError, errors.UserDeactivatedError,
                    errors.AuthKeyDuplicatedError) as e:
                self._fijar("cerrada", e.__class__.__name__)
                break
            except errors.ApiIdInvalidError:
                self._fijar("error", "el api_id o el api_hash no son correctos (revísalos en Ajustes › Cuentas QR)")
                break
            except (errors.UserDeactivatedBanError, errors.PhoneNumberBannedError) as e:
                self._fijar("baneada", "Telegram suspendió la cuenta")
                self._restriccion(f"Telegram suspendió la cuenta ({e.__class__.__name__})")
                break
            except (OSError, ConnectionError, asyncio.TimeoutError) as e:
                self._fijar("desconectada", str(e)[:120])
            finally:
                try:
                    await cliente.disconnect()
                except Exception:
                    pass
                self.cliente = None
            try:
                await asyncio.wait_for(self._parar_async.wait(), timeout=20)
            except asyncio.TimeoutError:
                pass

    async def _vincular(self, cliente, errors):
        """El QR (se renueva solo cada ~30 s) y, si hace falta, la contraseña de dos pasos. True si quedó vinculada."""
        qr = await cliente.qr_login()
        while not self._parar.is_set():
            self.qr = qr.url
            self._fijar("esperando_qr", qr=self.qr)
            try:
                await qr.wait(timeout=25)
                return True
            except asyncio.TimeoutError:
                await qr.recreate()
            except errors.SessionPasswordNeededError:
                return await self._pedir_clave(cliente, errors)
        return False

    async def _pedir_clave(self, cliente, errors):
        detalle = ""
        while not self._parar.is_set():
            self.qr = None
            self._clave = self.bucle.create_future()
            self._fijar("necesita_clave", detalle)
            espera_parar = asyncio.ensure_future(self._parar_async.wait())
            await asyncio.wait([self._clave, espera_parar], return_when=asyncio.FIRST_COMPLETED)
            espera_parar.cancel()
            if self._parar.is_set() or not self._clave.done():
                return False
            try:
                await cliente.sign_in(password=self._clave.result())
                return True
            except errors.PasswordHashInvalidError:
                detalle = "la contraseña no es correcta"
        return False

    def enviar_clave(self, clave):
        """La contraseña de verificación en dos pasos que escribió la persona (desde la interfaz)."""
        if self.bucle is None or self._clave is None or self._clave.done():
            raise ValueError("Telegram no está pidiendo la contraseña ahora.")
        self.bucle.call_soon_threadsafe(self._clave.set_result, clave)

    def _detener_cliente(self):
        if self.bucle is not None and self._parar_async is not None:
            try:
                self.bucle.call_soon_threadsafe(self._parar_async.set)
            except RuntimeError:
                pass

    def _cerrar_en_servidor(self):
        if self.cliente is not None:
            self._operar(self.cliente.log_out(), 30)

    # ── Lo que llega ──

    async def _al_mensaje(self, evento):
        if not evento.is_private or evento.out:
            return
        texto = evento.raw_text or ""
        numero = self.gestor.db.numero_de_usuario_tg(evento.sender_id)
        if not numero:
            try:
                remitente = await evento.get_sender()
                numero = getattr(remitente, "phone", None)
            except Exception:
                numero = None
        if numero and texto:
            self._respuesta(numero, texto)

    async def _al_leer(self, evento):
        numero = self.gestor.db.numero_de_usuario_tg(evento.chat_id) if evento.chat_id else None
        if numero:
            self.gestor.db.marcar_leido_numero(self.id, numero)

    # ── Envío (desde el hilo de la campaña) ──

    def _operar(self, corrutina, tiempo=TIEMPO_OPERACION):
        if self.bucle is None or self.cliente is None:
            corrutina.close()
            raise EnvioFallido("la cuenta de Telegram no está conectada")
        futuro = asyncio.run_coroutine_threadsafe(corrutina, self.bucle)
        try:
            return futuro.result(tiempo)
        except TimeoutError as e:
            futuro.cancel()
            raise EnvioFallido("Telegram no respondió a tiempo") from e

    def _traducir(self, error, numero=""):
        errors = self._errores
        if isinstance(error, errors.PeerFloodError):
            raise CuentaRestringida("Telegram limitó la cuenta por escribir a muchos desconocidos (PEER_FLOOD)") \
                from error
        if isinstance(error, errors.FloodWaitError):
            raise EsperaForzada(error.seconds, f"Telegram pide esperar {error.seconds} s (FLOOD_WAIT)") from error
        if isinstance(error, (errors.PhoneNotOccupiedError, errors.PhoneNumberInvalidError,
                              errors.InputUserDeactivatedError)):
            raise SinWhatsApp(f"{numero} no tiene Telegram (o no deja que lo encuentren por su número)") from error
        if isinstance(error, (errors.UserIsBlockedError, errors.YouBlockedUserError)):
            raise EnvioFallido("esa persona bloqueó la cuenta") from error
        if isinstance(error, (errors.UserDeactivatedBanError, errors.PhoneNumberBannedError)):
            raise CuentaRestringida("Telegram suspendió la cuenta") from error
        if isinstance(error, (EnvioFallido, CuentaRestringida)):
            raise error
        raise EnvioFallido(f"{error.__class__.__name__}: {error}"[:200]) from error

    def _con_espera_corta(self, hacer, numero=""):
        """Hace la operación; si Telegram pide esperar poco, espera y reintenta una vez."""
        for intento in range(2):
            try:
                return self._operar(hacer())
            except Exception as e:
                errors = self._errores
                if intento == 0 and isinstance(e, errors.FloodWaitError) and e.seconds <= ESPERA_CORTA:
                    if self._parar.wait(e.seconds + 1):
                        raise EnvioFallido("la cuenta se detuvo") from e
                    continue
                self._traducir(e, numero)

    def _buscar(self, numero):
        from telethon.tl.functions.contacts import ResolvePhoneRequest

        resultado = self._con_espera_corta(lambda: self.cliente(ResolvePhoneRequest(phone=numero)), numero)
        usuario = next((u for u in getattr(resultado, "users", []) or []), None)
        if usuario is None or getattr(usuario, "deleted", False) or getattr(usuario, "bot", False):
            raise SinWhatsApp(f"{numero} no tiene Telegram")
        self.gestor.db.guardar_usuario_tg(usuario.id, numero, self.id)
        return usuario

    def _escribiendo(self, destino, activo):
        from telethon.tl.functions.messages import SetTypingRequest
        from telethon.tl.types import SendMessageCancelAction, SendMessageTypingAction

        accion = SendMessageTypingAction() if activo else SendMessageCancelAction()
        self._operar(self.cliente(SetTypingRequest(peer=destino, action=accion)), 15)

    def _mandar(self, destino, texto, imagen):
        mensaje = self._con_espera_corta(
            lambda: self.cliente.send_message(destino, texto, file=imagen) if imagen else
            self.cliente.send_message(destino, texto, link_preview=False))
        return str(getattr(mensaje, "id", "") or "")

