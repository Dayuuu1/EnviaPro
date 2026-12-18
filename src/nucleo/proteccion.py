"""Protección contra bloqueos de WhatsApp y Telegram.

WhatsApp (y Telegram) restringen o suspenden las cuentas que envían como un robot: muchos mensajes iguales, a un
ritmo constante, a gente que no las tiene guardadas, y sobre todo cuando muchos destinatarios las bloquean o las
reportan. Aquí se calculan los frenos que imitan a una persona:

- Pausa al azar entre mensajes, con el chat abierto (como quien lee antes de escribir).
- Descansos largos cada cierta cantidad de mensajes.
- Límite por hora y por día para cada cuenta (o uno propio para una cuenta en particular).
- Calentamiento: una cuenta nueva empieza con pocos mensajes al día y sube poco a poco.
- Horario: no se envía de noche (ni los domingos, si así se elige).
- Tras una restricción, la cuenta queda fuera de los envíos (más tiempo si se repite) y luego calienta de nuevo.
"""

import random
from dataclasses import dataclass
from datetime import datetime, timedelta

from . import config
from .utils import ahora, decimal, duracion, entero, fh_desde, fh_texto, hora_desde


def parametros_nivel(nivel):
    """Los valores de un nivel predefinido, listos para guardar en los ajustes."""
    datos = config.NIVELES.get(nivel) or config.NIVELES["equilibrado"]
    return {k: datos[k] for k in config.CLAVES_NIVEL}


def nivel_actual(ajustes):
    """La clave del nivel cuyos valores coinciden con los ajustes, o «personalizado»."""
    for clave, datos in config.NIVELES.items():
        if all(entero(ajustes.get(k), -1) == datos[k] for k in config.CLAVES_NIVEL):
            return clave
    return "personalizado"


@dataclass
class Reglas:
    espera: tuple            # (min, max) segundos entre mensajes
    limite_dia: int
    limite_hora: int
    descanso_cada: tuple     # (min, max) mensajes
    descanso: tuple          # (min, max) minutos
    horario: bool
    inicio: object
    fin: object
    domingos: bool

    @classmethod
    def desde(cls, ajustes):
        e_min = entero(ajustes.get("espera_min"), 20, 0)
        d_min = entero(ajustes.get("descanso_cada_min"), 20, 1)
        r_min = entero(ajustes.get("descanso_min"), 5, 0)
        return cls(
            espera=(e_min, max(e_min, entero(ajustes.get("espera_max"), e_min))),
            limite_dia=entero(ajustes.get("limite_dia"), 150, 1),
            limite_hora=entero(ajustes.get("limite_hora"), 35, 1),
            descanso_cada=(d_min, max(d_min, entero(ajustes.get("descanso_cada_max"), d_min))),
            descanso=(r_min, max(r_min, entero(ajustes.get("descanso_max"), r_min))),
            horario=bool(ajustes.get("horario_activo", True)),
            inicio=hora_desde(ajustes.get("hora_inicio"), hora_desde("08:00")),
            fin=hora_desde(ajustes.get("hora_fin"), hora_desde("20:00")),
            domingos=bool(ajustes.get("domingos", False)),
        )

    def pausa(self, rng=random):
        return rng.uniform(*self.espera)

    def siguiente_descanso(self, rng=random):
        return rng.randint(*self.descanso_cada)

    def minutos_descanso(self, rng=random):
        return rng.uniform(*self.descanso)

    # ── Horario ──

    def en_horario(self, momento=None):
        if not self.horario:
            return True
        momento = momento or ahora()
        if momento.weekday() == 6 and not self.domingos:
            return False
        hora = momento.time()
        if self.inicio <= self.fin:
            return self.inicio <= hora < self.fin
        return hora >= self.inicio or hora < self.fin       # horario que cruza la medianoche

    def proximo_inicio(self, momento=None):
        """El próximo momento en que se puede enviar (el mismo `momento` si ya se puede)."""
        momento = momento or ahora()
        if self.en_horario(momento):
            return momento
        candidato = datetime.combine(momento.date(), self.inicio)
        if candidato <= momento:
            candidato += timedelta(days=1)
        for _ in range(8):
            if self.en_horario(candidato):
                return candidato
            candidato += timedelta(days=1)
        return candidato

    def inicio_de_manana(self, momento=None):
        """Cuándo se reanuda un teléfono que llegó a su límite de hoy."""
        momento = momento or ahora()
        manana = datetime.combine(momento.date() + timedelta(days=1), self.inicio if self.horario else
                                  hora_desde("00:01"))
        return self.proximo_inicio(manana)


def limite_del_telefono(reglas, telefono, momento=None):
    """El límite diario de la cuenta: el del nivel (o su límite propio), o menos si está en calentamiento."""
    momento = momento or ahora()
    limite = (entero(telefono.get("limite_propio"), 0, 0) if telefono else 0) or reglas.limite_dia
    desde = fh_desde(telefono.get("calentamiento_desde")) if telefono else None
    if desde:
        dias = (momento.date() - desde.date()).days
        if dias < config.CALENTAMIENTO_DIAS:
            limite = min(limite, config.CALENTAMIENTO_BASE + config.CALENTAMIENTO_PASO * max(0, dias))
    return limite


def dia_calentamiento(telefono, momento=None):
    """(día actual, total) del calentamiento, o None si no está calentando."""
    desde = fh_desde(telefono.get("calentamiento_desde")) if telefono else None
    if not desde:
        return None
    dia = ((momento or ahora()).date() - desde.date()).days + 1
    return (max(1, dia), config.CALENTAMIENTO_DIAS) if dia <= config.CALENTAMIENTO_DIAS else None


def horas_restriccion(veces):
    """Cuánto queda fuera una cuenta según cuántas restricciones seguidas lleva (48 h, 4 días, 7 días…)."""
    tabla = config.RESTRICCION_HORAS
    return tabla[min(entero(veces, 1, 1), len(tabla)) - 1]


def fin_restriccion(telefono):
    """Cuándo vuelve a enviar una cuenta restringida (None si nunca se restringió)."""
    marca = fh_desde(telefono.get("restringido_en")) if telefono else None
    if not marca:
        return None
    return marca + timedelta(hours=horas_restriccion(telefono.get("restricciones") or 1))


def restringido(telefono, momento=None):
    """True si la cuenta sigue fuera de los envíos por una restricción."""
    fin = fin_restriccion(telefono)
    return bool(fin) and (momento or ahora()) < fin


def nueva_restriccion(telefono, detalle="", momento=None):
    """Lo que se guarda cuando WhatsApp (o Telegram) restringe una cuenta: cuántas restricciones seguidas lleva
    (vuelve a 1 si la anterior fue hace más de RESTRICCION_MEMORIA_DIAS) y el calentamiento desde cero, que empieza
    cuando termine la espera."""
    momento = momento or ahora()
    anterior = fh_desde((telefono or {}).get("restringido_en"))
    seguidas = anterior and momento - anterior < timedelta(days=config.RESTRICCION_MEMORIA_DIAS)
    veces = (entero((telefono or {}).get("restricciones"), 0, 0) if seguidas else 0) + 1
    fin = momento + timedelta(hours=horas_restriccion(veces))
    return {"restringido_en": fh_texto(momento), "restringido_detalle": (detalle or "")[:300], "restricciones": veces,
            "calentamiento_desde": fh_texto(fin)}


def ritmo_escritura(ajustes):
    """(trozo, velocidad) del ritmo elegido: trozo «palabra», «frase» o «todo»; velocidad (letras/s mín, máx) o
    None si se pega de una vez."""
    clave = ajustes.get("escritura") or "agil"
    datos = config.ESCRITURAS.get(clave) or config.ESCRITURAS["agil"]
    if clave == "personalizado":
        minimo = decimal(ajustes.get("letras_seg_min"), 8, 1)
        maximo = max(minimo, decimal(ajustes.get("letras_seg_max"), 14, 1))
        return ("palabra" if maximo <= 12 else "frase"), (minimo, maximo)
    return datos["trozo"], datos["velocidad"]


def segundos_escribiendo(largo_mensaje, rng=None):
    """Cuánto se muestra «escribiendo…» en las cuentas vinculadas con QR: como alguien que escribe unas 12 letras
    por segundo, entre 2 y 14 s."""
    base = min(14.0, max(2.0, largo_mensaje / 12))
    return base * rng.uniform(0.75, 1.25) if rng else base


def segundos_de_trabajo(ajustes, largo_mensaje=200, imagen=False, tipo="android"):
    """Lo que tarda la cuenta en abrir el chat, escribir y enviar un mensaje, sin la pausa de protección."""
    if tipo in ("wa_qr", "telegram"):
        escribir = segundos_escribiendo(largo_mensaje) if ajustes.get("qr_escribiendo", True) else 0
        return 2 + escribir + (3 if imagen else 0)
    if imagen:
        return 15
    if ajustes.get("modo") != "humano":
        return 8                                   # el enlace abre el chat con el texto ya escrito
    _trozo, velocidad = ritmo_escritura(ajustes)
    escribir = largo_mensaje / (sum(velocidad) / 2) if velocidad else 1.5
    return 14 + escribir                           # 14 s: buscar el número, abrir el chat, enviar y comprobar


def segundos_por_mensaje(ajustes, largo_mensaje=200, imagen=False, tipo="android"):
    """Cuánto tarda en promedio cada mensaje en una cuenta (trabajo + pausa + descansos repartidos)."""
    reglas = Reglas.desde(ajustes)
    pausa = sum(reglas.espera) / 2
    descanso = (sum(reglas.descanso) / 2 * 60) / max(1, sum(reglas.descanso_cada) / 2)
    return pausa + segundos_de_trabajo(ajustes, largo_mensaje, imagen, tipo) + descanso


def estimar(n, telefonos, ajustes, largo_mensaje=200, imagen=False, enviados_hoy=None, momento=None):
    """Estima cuánto tomará enviar `n` mensajes con `telefonos` (lista de dicts). Devuelve un dict con
    segundos, texto, capacidad de hoy y si hará falta seguir otro día."""
    reglas = Reglas.desde(ajustes)
    enviados_hoy = enviados_hoy or {}
    momento = momento or ahora()
    if not telefonos or n <= 0:
        return {"segundos": 0, "texto": "—", "capacidad_hoy": 0, "dias": 0, "por_telefono": 0}
    capacidad = sum(max(0, limite_del_telefono(reglas, t, momento) - enviados_hoy.get(t["id"], 0))
                    for t in telefonos)
    por_hora = sum(min(reglas.limite_hora, 3600 / max(1, segundos_por_mensaje(ajustes, largo_mensaje, imagen,
                                                                              t.get("tipo") or "android")))
                   for t in telefonos)
    por_telefono = n / len(telefonos)
    segundos = n * 3600 / max(0.1, por_hora)
    capacidad_dia = sum(limite_del_telefono(reglas, t, momento) for t in telefonos)
    dias = 1 if n <= capacidad else 1 + -(-(n - capacidad) // max(1, capacidad_dia))
    texto = duracion(segundos) if dias <= 1 else f"{duracion(segundos)} de envío, repartido en {dias} días"
    return {"segundos": segundos, "texto": texto, "capacidad_hoy": capacidad, "dias": dias,
            "por_telefono": round(por_telefono)}


def riesgo(ajustes):
    """(«bajo»|«medio»|«alto», [motivos]) según los frenos configurados."""
    reglas = Reglas.desde(ajustes)
    puntos, motivos = 0, []
    if reglas.espera[0] < 10:
        puntos += 2
        motivos.append("La pausa mínima entre mensajes es menor a 10 s.")
    elif reglas.espera[0] < 20:
        puntos += 1
    if reglas.limite_dia > 250:
        puntos += 2
        motivos.append(f"Más de 250 mensajes al día por teléfono ({reglas.limite_dia}).")
    elif reglas.limite_dia > 150:
        puntos += 1
    if reglas.limite_hora > 50:
        puntos += 1
        motivos.append(f"Más de 50 mensajes por hora ({reglas.limite_hora}).")
    if reglas.descanso[1] < 3:
        puntos += 1
        motivos.append("Los descansos largos están casi desactivados.")
    if ajustes.get("modo") != "humano":
        puntos += 1
        motivos.append("El modo rápido por enlace es menos natural que escribir como una persona.")
    if not ajustes.get("variar", True):
        puntos += 2
        motivos.append("Los mensajes no varían: todos saldrán idénticos.")
    if not reglas.horario:
        puntos += 1
        motivos.append("No hay horario: podría enviar de madrugada.")
    if not ajustes.get("baja_activa", True):
        puntos += 1
        motivos.append("Los mensajes no dicen cómo dejar de recibirlos: quien no puede salir de la lista, reporta.")
    nivel = "bajo" if puntos <= 1 else "medio" if puntos <= 3 else "alto"
    return nivel, motivos
