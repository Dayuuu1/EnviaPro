"""Motor de envío: ejecuta una campaña con varios teléfonos a la vez.

- Cola compartida: cada teléfono toma el siguiente número en cuanto termina el suyo (reparto dinámico).
- Antes de cada mensaje se revisan los frenos de protección: horario, límite diario (con calentamiento), límite
  por hora y descansos largos. Si toca esperar, el teléfono espera (la campaña sigue sola cuando se puede).
- Cada destinatario guarda su estado en la base al instante: si el programa se cierra, la campaña continúa donde
  quedó. Lo que estaba «enviando» vuelve a la cola (nunca se da por enviado sin confirmarlo en pantalla).
- Si WhatsApp restringe una cuenta, ese teléfono sale y queda marcado 24 h; por defecto se detiene toda la
  campaña para no exponer las demás cuentas.
- Pausar o detener corta las esperas al momento; el mensaje en curso, si aún no se envió, vuelve a la cola.

La interfaz recibe los cambios por `al_evento(tipo, datos)` desde los hilos de envío: «estado», «telefono»,
«progreso», «registro», «restringido» y «fin».
"""

import os
import random
import subprocess
import threading
import time
from datetime import timedelta

from . import config, mensajes, proteccion
from .adb import AdbError
from .proteccion import Reglas
from .utils import ahora, decimal, entero, fh_desde, fh_texto, mantener_despierto, numero_visible, plural
from .whatsapp import (CuentaRestringida, Detenido, EnvioFallido, Remitente, SinWhatsApp, preparar_teclado,
                       restaurar_teclado)

ESTADOS_CAMPANA = {
    "lista": "Lista para enviar",
    "enviando": "Enviando",
    "pausada": "Pausada",
    "detenida": "Detenida",
    "terminada": "Terminada",
}


def cuando(momento, referencia=None):
    """«a las 08:00», «mañana a las 08:00» o «el 14/12 a las 08:00»."""
    referencia = (referencia or ahora()).date()
    dias = (momento.date() - referencia).days
    if dias <= 0:
        return f"a las {momento:%H:%M}"
    if dias == 1:
        return f"mañana a las {momento:%H:%M}"
    return f"el {momento:%d/%m} a las {momento:%H:%M}"


class Motor:
    def __init__(self, db, dispositivos, al_evento=None, fabrica=None, rng=None):
        self.db = db
        self.dispositivos = dispositivos
        self.al_evento = al_evento or (lambda tipo, datos=None: None)
        self.fabrica = fabrica or self._remitente_real
        self.rng = rng or random.Random()
        self.campana_id = None
        self.campana = None
        self.estado = "inactivo"            # inactivo | enviando | pausado | deteniendo
        self.motivo_fin = ""
        self.telefonos = {}                 # telefono_id -> estado del teléfono en el envío (para la interfaz)
        self._detener = threading.Event()
        self._continuar = threading.Event()
        self._continuar.set()
        self._candado = threading.Lock()
        self._hilos = []
        self.ajustes = {}
        self.reglas = None
        self.respiro = 1.0                  # segundos entre un mensaje y el siguiente, además de la pausa

    # ── Estado ──

    @property
    def activo(self):
        return self.estado != "inactivo"

    def _emitir(self, tipo, datos=None):
        try:
            self.al_evento(tipo, datos)
        except Exception:
            pass

    def _anotar(self, texto, nivel="info", telefono=""):
        try:
            self.db.anotar(texto, self.campana_id, telefono, nivel)
        except Exception:
            pass
        self._emitir("registro", {"fecha": fh_texto(ahora()), "telefono": telefono, "nivel": nivel, "texto": texto})

    def _fijar(self, telefono_id, clave=None, texto=None, hasta=None, **extra):
        with self._candado:
            t = self.telefonos.get(telefono_id)
            if t is None:
                return
            if clave is not None:
                t["clave"] = clave
            if texto is not None:
                t["texto"] = texto
            t["hasta"] = hasta
            t.update(extra)
        self._emitir("telefono", telefono_id)

    def _seguir(self):
        return not self._detener.is_set() and self._continuar.is_set()

    def _esperar(self, segundos):
        """Espera de forma interrumpible. Devuelve False si se pidió pausar o detener."""
        fin = time.monotonic() + max(0.0, segundos)
        while True:
            if not self._seguir():
                return False
            resto = fin - time.monotonic()
            if resto <= 0:
                return True
            self._detener.wait(min(1.0, resto))

    def _esperar_hasta(self, momento):
        return self._esperar((momento - ahora()).total_seconds())

    # ── Control ──

    def iniciar(self, campana_id, telefono_ids=None):
        """Empieza (o continúa) una campaña. Devuelve la lista de nombres de los teléfonos que la envían."""
        if self.activo:
            raise ValueError("Ya hay un envío en curso. Espera a que termine o deténlo.")
        campana = self.db.campana(campana_id)
        if not campana:
            raise ValueError("La campaña ya no existe.")
        self.db.devolver_en_curso(campana_id)
        quitados = self.db.quitar_pendientes_excluidos(campana_id)
        if self.db.conteo(campana_id)["pendiente"] == 0:
            raise ValueError("No quedan números pendientes en esta campaña.")
        if campana["imagen"] and not os.path.isfile(campana["imagen"]):
            raise ValueError("No se encuentra la imagen de la campaña. Edita la campaña o vuelve a elegirla.")
        ajustes = self.db.ajustes()
        ids = list(telefono_ids or campana["telefonos"] or [])
        listos = {e.telefono["id"]: e for e in self.dispositivos.listos()}
        elegidos = [listos[i] for i in ids if i in listos] if ids else list(listos.values())
        restringidos = [e.telefono["nombre"] for e in elegidos if proteccion.restringido(e.telefono)]
        elegidos = [e for e in elegidos if not proteccion.restringido(e.telefono) and e.telefono.get("activo", 1)]
        if not elegidos:
            extra = f" ({', '.join(restringidos)} con restricción de WhatsApp)" if restringidos else ""
            raise ValueError("Ninguno de los teléfonos elegidos está conectado y disponible" + extra + ".")

        self.campana_id, self.campana, self.ajustes = campana_id, campana, ajustes
        self.reglas = Reglas.desde(ajustes)
        self.motivo_fin = ""
        self._detener.clear()
        self._continuar.set()
        self.estado = "enviando"
        self.db.actualizar_campana(campana_id, estado="enviando", iniciada=campana["iniciada"] or fh_texto(ahora()),
                                   telefonos=[e.telefono["id"] for e in elegidos] if not ids else ids)
        hoy = self.db.enviados_hoy_por_telefono()
        self.telefonos = {
            e.telefono["id"]: {"nombre": e.telefono["nombre"], "clave": "iniciando", "texto": "Preparando…",
                               "hasta": None, "enviados": 0, "fallidos": 0, "via": e.via,
                               "hoy": hoy.get(e.telefono["id"], 0),
                               "limite": proteccion.limite_del_telefono(self.reglas, e.telefono)}
            for e in elegidos}
        conteo = self.db.conteo(campana_id)
        self._anotar(f"Envío iniciado: {plural(conteo['pendiente'], 'número pendiente', 'números pendientes')} con "
                     f"{plural(len(elegidos), 'teléfono')} ({', '.join(e.telefono['nombre'] for e in elegidos)}).")
        if quitados:
            self._anotar(f"Se quitaron {plural(quitados, 'número')} que están en «No contactar».", "aviso")
        if restringidos:
            self._anotar(f"No participan por restricción de WhatsApp: {', '.join(restringidos)}.", "aviso")
        self._hilos = [threading.Thread(target=self._trabajar, args=(e,), daemon=True) for e in elegidos]
        for h in self._hilos:
            h.start()
        threading.Thread(target=self._supervisar, daemon=True).start()
        self._emitir("estado", self.estado)
        return [e.telefono["nombre"] for e in elegidos]

    def pausar(self):
        if self.estado == "enviando":
            self.estado = "pausado"
            self._continuar.clear()
            self._anotar("Envío en pausa. El mensaje que estaba en curso vuelve a la cola.", "aviso")
            self._emitir("estado", self.estado)

    def reanudar(self):
        if self.estado == "pausado":
            self.estado = "enviando"
            self._continuar.set()
            self._anotar("Envío reanudado.")
            self._emitir("estado", self.estado)

    def detener(self, motivo=""):
        if self.activo and self.estado != "deteniendo":
            self.estado = "deteniendo"
            self.motivo_fin = motivo or self.motivo_fin
            self._detener.set()
            self._continuar.set()
            self._emitir("estado", self.estado)

    def esperar_fin(self, segundos=None):
        fin = None if segundos is None else time.monotonic() + segundos
        while self.activo and (fin is None or time.monotonic() < fin):
            time.sleep(0.05)
        return not self.activo

    # ── Trabajo de cada teléfono ──

    def _remitente_real(self, telefono, serial):
        tid = telefono["id"]

        def esperar(segundos):
            momento = ahora()
            self._fijar(tid, "pausa", None, hasta=momento + timedelta(seconds=segundos), desde=momento,
                        paso="leyendo")
            return self._esperar(segundos)

        def avisar(texto, paso=None):
            self._fijar(tid, "enviando", texto, paso=paso)
        return crear_remitente(self.dispositivos.adb, serial, self.ajustes, telefono, seguir=self._seguir,
                               esperar=esperar, avisar=avisar)

    def _trabajar(self, estado):
        telefono, serial = estado.telefono, estado.serial
        tid, nombre = telefono["id"], telefono["nombre"]
        campana = self.campana
        imagen = campana["imagen"] or None
        humano = campana["modo"] == "humano" and not imagen
        adb = self.dispositivos.adb
        fallos_max = entero(self.ajustes.get("fallos_seguidos"), 5, 1)
        try:
            remitente = self.fabrica(telefono, serial)
            if humano and adb is not None:
                try:
                    preparar_teclado(adb, serial)
                except Exception as e:
                    self._anotar(f"No se pudo activar el teclado ADB: {e}. Este teléfono no participa.", "error",
                                 nombre)
                    self._fijar(tid, "fuera", "No se pudo activar el teclado ADB")
                    return
            self._bucle(tid, nombre, serial, remitente, imagen, fallos_max)
        except Exception as e:      # un fallo inesperado no debe pasar desapercibido
            self._anotar(f"Error inesperado; este teléfono dejó de enviar: {e!r}", "error", nombre)
            self._fijar(tid, "fuera", "Error inesperado")
        finally:
            if humano and adb is not None:
                try:
                    restaurar_teclado(adb, serial)
                except Exception:
                    pass
            with self._candado:
                t = self.telefonos.get(tid)
                if t and t["clave"] not in ("fuera", "restringido"):
                    t["clave"], t["texto"], t["hasta"] = "terminado", "Terminó su parte", None
            self._emitir("telefono", tid)

    def _bucle(self, tid, nombre, serial, remitente, imagen, fallos_max):
        reglas, campana = self.reglas, self.campana
        fallos = seguidos = 0
        tope_descanso = reglas.siguiente_descanso(self.rng)
        anterior = None
        aviso_limite = None
        while not self._detener.is_set():
            if not self._continuar.is_set():
                self._fijar(tid, "pausado", "En pausa")
                while not self._continuar.is_set() and not self._detener.is_set():
                    self._detener.wait(0.5)
                continue
            momento = ahora()
            telefono = self.db.telefono(tid) or {}

            if not reglas.en_horario(momento):
                proximo = reglas.proximo_inicio(momento)
                self._fijar(tid, "esperando", f"Fuera del horario de envío: sigue {cuando(proximo)}", hasta=proximo,
                            desde=momento)
                self._esperar_hasta(proximo)
                continue

            limite = proteccion.limite_del_telefono(reglas, telefono, momento)
            hoy = self.db.enviados_hoy(tid, momento)
            self._fijar(tid, hoy=hoy, limite=limite)
            if hoy >= limite:
                proximo = reglas.inicio_de_manana(momento)
                if aviso_limite != momento.date():
                    aviso_limite = momento.date()
                    self._anotar(f"Llegó a su límite de hoy ({limite} mensajes). Sigue {cuando(proximo)}.", "aviso",
                                 nombre)
                self._fijar(tid, "esperando", f"Límite de hoy alcanzado ({limite}): sigue {cuando(proximo)}",
                            hasta=proximo, desde=momento)
                self._esperar_hasta(proximo)
                continue

            if self.db.enviados_ultima_hora(tid, momento) >= reglas.limite_hora:
                primero = fh_desde(self.db.primero_de_la_ultima_hora(tid, momento))
                libre = (primero + timedelta(hours=1, seconds=20)) if primero else momento + timedelta(minutes=5)
                self._fijar(tid, "esperando", f"Límite por hora ({reglas.limite_hora}): sigue {cuando(libre)}",
                            hasta=libre, desde=momento)
                self._esperar_hasta(libre)
                continue

            if seguidos >= tope_descanso:
                minutos = reglas.minutos_descanso(self.rng)
                fin = momento + timedelta(minutes=minutos)
                self._anotar(f"Descanso de {minutos:.0f} min tras {seguidos} mensajes (protección).", "info", nombre)
                self._fijar(tid, "descanso", f"Descanso de {minutos:.0f} min (protección)", hasta=fin, desde=momento)
                if self._esperar_hasta(fin):
                    seguidos = 0
                    tope_descanso = reglas.siguiente_descanso(self.rng)
                continue

            destino = self.db.tomar_siguiente(self.campana_id, tid)
            if not destino:
                break
            numero = destino["numero"]
            texto, anterior = mensajes.componer(
                campana["mensaje"], campana["saludos"], campana["cierres"], campana["variar"],
                {"nombre": destino["nombre"]}, anterior, campana["baja"] or None, rng=self.rng)
            destinatario = destino["nombre"] or numero_visible(numero)
            self._fijar(tid, "enviando", f"Abriendo el chat con {destinatario}", paso="buscando",
                        destino=destinatario)
            try:
                remitente.enviar(numero, texto, modo=campana["modo"], espera=reglas.pausa(self.rng), imagen=imagen)
            except Detenido:
                self.db.devolver(destino["id"])
                continue
            except CuentaRestringida as e:
                self.db.devolver(destino["id"])
                self.db.guardar_telefono({"id": tid, "restringido_en": fh_texto(ahora()),
                                          "restringido_detalle": str(e)[:300]})
                self._anotar(f"WhatsApp RESTRINGIÓ esta cuenta: {e}", "error", nombre)
                self._fijar(tid, "restringido", "Cuenta restringida por WhatsApp")
                self._emitir("restringido", {"telefono": nombre, "detalle": str(e)})
                if self.ajustes.get("detener_todo_si_restringe", True):
                    self.motivo_fin = "restriccion"
                    self._anotar("Se detiene la campaña para proteger las demás cuentas.", "aviso")
                    self.detener("restriccion")
                break
            except SinWhatsApp as e:
                self.db.marcar(destino["id"], "sin_whatsapp", tid, str(e))
                self._sumar(tid, "fallidos")
                self._fijar(tid, ultimo={"a": destinatario, "estado": "sin_whatsapp", "hora": ahora()})
                self._anotar(f"{numero_visible(numero)} no tiene WhatsApp.", "aviso", nombre)
            except Exception as e:
                fallos += 1
                caido = isinstance(e, (subprocess.TimeoutExpired, AdbError)) or not self._en_linea(serial)
                if caido or fallos >= fallos_max:
                    self.db.devolver(destino["id"])
                    motivo = "el teléfono no responde" if caido else f"{fallos} fallos seguidos"
                    self._anotar(f"Sale del envío ({motivo}): {e}. Su número vuelve a la cola; los demás teléfonos "
                                 "continúan.", "error", nombre)
                    self._fijar(tid, "fuera", f"Salió del envío: {motivo}")
                    break
                self.db.marcar(destino["id"], "fallido", tid, str(e), texto)
                self._sumar(tid, "fallidos")
                self._fijar(tid, ultimo={"a": destinatario, "estado": "fallido", "hora": ahora()})
                self._anotar(f"No se envió a {numero_visible(numero)}: {e}", "error", nombre)
            else:
                self.db.marcar(destino["id"], "enviado", tid, "", texto)
                fallos = 0
                seguidos += 1
                self._sumar(tid, "enviados")
                self._sumar(tid, "hoy")
                self._fijar(tid, "enviando", "¡Enviado!", paso="enviado",
                            ultimo={"a": destinatario, "estado": "enviado", "hora": ahora()})
                self._anotar(f"Enviado a {numero_visible(numero)}", "ok", nombre)
            self._emitir("progreso", self.campana_id)
            self._esperar(self.respiro)

    def _sumar(self, tid, campo):
        with self._candado:
            if tid in self.telefonos:
                self.telefonos[tid][campo] = self.telefonos[tid].get(campo, 0) + 1

    def _en_linea(self, serial):
        adb = self.dispositivos.adb
        return adb.en_linea(serial) if adb is not None else True

    def _supervisar(self):
        mantener_despierto(True)
        try:
            for h in self._hilos:
                h.join()
        finally:
            mantener_despierto(False)
        cid = self.campana_id
        self.db.devolver_en_curso(cid)
        conteo = self.db.conteo(cid)
        if conteo["pendiente"] == 0:
            final = "terminada"
        elif self._detener.is_set():
            final = "detenida"
        else:
            final = "pausada"           # todos los teléfonos salieron (desconectados o con fallos)
        self.db.actualizar_campana(cid, estado=final, terminada=fh_texto(ahora()) if final == "terminada" else None)
        resumen = (f"{plural(conteo['enviado'], 'enviado')}, {plural(conteo['fallido'], 'fallido')}, "
                   f"{conteo['sin_whatsapp']} sin WhatsApp y {plural(conteo['pendiente'], 'pendiente')}")
        textos = {"terminada": "Campaña terminada", "detenida": "Envío detenido",
                  "pausada": "Ningún teléfono pudo continuar"}
        self._anotar(f"{textos[final]}: {resumen}.", "ok" if final == "terminada" else "aviso")
        self.estado = "inactivo"
        self._emitir("fin", {"campana_id": cid, "estado": final, "conteo": conteo, "motivo": self.motivo_fin})
        self._emitir("estado", self.estado)

    # ── Mensaje de prueba ──

    def enviar_prueba(self, telefono_id, numero, texto, modo="humano", imagen=None):
        """Envía un mensaje suelto (para probar cómo se ve). No usa la cola ni las pausas de protección."""
        if self.activo and telefono_id in self.telefonos:
            raise ValueError("Ese teléfono está enviando una campaña. Usa otro o espera a que termine.")
        telefono = self.db.telefono(telefono_id)
        serial = self.dispositivos.serial_de(telefono_id)
        if not telefono or not serial:
            raise ValueError("El teléfono elegido no está conectado.")
        remitente = crear_remitente(self.dispositivos.adb, serial, self.db.ajustes(), telefono)
        humano = modo == "humano" and not imagen
        try:
            if humano:
                preparar_teclado(self.dispositivos.adb, serial)
            remitente.enviar(numero, texto, modo=modo, espera=0, imagen=imagen)
        finally:
            if humano:
                restaurar_teclado(self.dispositivos.adb, serial)
        self.db.registrar_suelto(telefono_id, numero, texto)
        self.db.anotar(f"Mensaje de prueba enviado a {numero_visible(numero)}", None, telefono["nombre"], "ok")
        return True


def crear_remitente(adb, serial, ajustes, telefono=None, **callbacks):
    """Un Remitente configurado con los ajustes de WhatsApp (app, país, espera máxima de carga y ritmo de
    escritura)."""
    telefono = telefono or {}
    return Remitente(
        adb, serial, paquete=config.WA_APPS.get(ajustes.get("wa_app"), config.WA_APPS["business"])[1],
        pais=ajustes.get("pais", "51"), espera_max=decimal(ajustes.get("carga_max"), 12, 3),
        escritura=proteccion.ritmo_escritura(ajustes),
        boton=(telefono["boton_x"], telefono["boton_y"]) if telefono.get("boton_x") else None, **callbacks)


# ── Utilidades para la interfaz ──

def preparar_contactos(db, contactos, dias_recientes=None):
    """Separa una lista de contactos en (a_enviar, excluidos, recientes) según «No contactar» y los envíos
    recientes."""
    excluidos = db.excluidos()
    dias = db.ajuste("no_repetir_dias", 7) if dias_recientes is None else dias_recientes
    recientes = db.recientes([c["numero"] for c in contactos], entero(dias, 0, 0))
    a_enviar, fuera, repetidos = [], [], []
    for c in contactos:
        if c["numero"] in excluidos:
            fuera.append(c)
        elif c["numero"] in recientes:
            repetidos.append(c)
        else:
            a_enviar.append(c)
    return a_enviar, fuera, repetidos
