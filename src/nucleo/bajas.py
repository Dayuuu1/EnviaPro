"""Respuestas de los destinatarios y pedidos de baja.

Quien recibe un mensaje y no tiene cómo salirse de la lista, lo reporta como spam; y los reportes son lo que más
pesa para que WhatsApp restrinja una cuenta. Por eso cada mensaje puede terminar con «responde NO» y las respuestas
se leen solas (en el teléfono Android desde sus notificaciones y la lista de chats; en las cuentas vinculadas con QR,
al instante). Si alguien pide no recibir más, pasa a «No contactar» y sale de la cola de todas las campañas.

Solo se guardan las respuestas de números a los que se les envió algo: los chats personales de la cuenta no se tocan.
"""

import re

from . import config
from .utils import numero_visible, sin_tildes

# Frases que piden no recibir más mensajes aunque vengan dentro de un texto más largo.
_FRASES = re.compile(
    r"\b("
    r"no (me|nos) (vuelvas?|vuelvan) a (escribir|enviar|mandar|contactar)|"
    r"no (me|nos) (escrib(as|an|a)|envi(es|en|e)|mand(es|en|e)|contact(es|en|e)|molest(es|en|e)|llam(es|en|e))\b|"
    r"(dejen?|deja) de (escribir|enviar|mandar|molestar)|"
    r"(dar|darme|dame|denme|quiero|quisiera) (de )?baja|"
    r"no (deseo|quiero|me interesa) (recibir|mas|seguir)|"
    r"no me interesa|"
    r"(sacame|saquenme|quitame|quitenme|eliminame|eliminenme|borrame|borrenme) de|"
    r"(elimin|borr|quit|sac)(a|en)(me)? (mi numero|de (la|su|tu|esta) lista)|"
    r"unsubscribe|stop (sending|messaging)|do not (text|message|contact)|spam"
    r")\b")
_NO_LETRAS = re.compile(r"[^a-z0-9ñ ]+")


def normalizar(texto):
    """Minúsculas, sin tildes, sin signos ni emojis y con un solo espacio entre palabras."""
    texto = sin_tildes((texto or "").lower()).replace("ñ", "n")
    return " ".join(_NO_LETRAS.sub(" ", texto).split())


def es_baja(texto, palabras=None):
    """True si la respuesta pide no recibir más mensajes: es exactamente una de las `palabras` («NO», «BAJA»,
    «STOP»…, sin importar mayúsculas, tildes ni signos) o contiene una frase clara como «no me escriban más»."""
    limpio = normalizar(texto)
    if not limpio:
        return False
    lista = {normalizar(p) for p in (config.BAJA_PALABRAS if palabras is None else palabras) if normalizar(p)}
    if limpio in lista:
        return True
    # «No, gracias», «NO!!», «no no»: lo mismo repetido o con «gracias» al final.
    partes = limpio.replace(" gracias", "").split()
    if partes and len(set(partes)) == 1 and partes[0] in lista:
        return True
    return bool(_FRASES.search(limpio))


def procesar_respuesta(db, telefono_id, numero, texto, ajustes=None):
    """Guarda la respuesta de `numero` (si se le envió algo) y, si pide la baja y la baja automática está activa,
    lo pasa a «No contactar». Devuelve la respuesta guardada (dict con «baja» y «quitados») o None si no era de un
    destinatario o ya se había leído."""
    numero = re.sub(r"\D", "", numero or "")
    if not numero or not (texto or "").strip() or not db.contactado(numero):
        return None
    ajustes = ajustes if ajustes is not None else db.ajustes()
    pide_baja = es_baja(texto, ajustes.get("baja_palabras"))
    respuesta = db.registrar_respuesta(telefono_id, numero, texto, baja=pide_baja)
    if respuesta is None:
        return None
    respuesta["quitados"] = 0
    respuesta["excluido"] = False
    telefono = db.telefono(telefono_id) if telefono_id else None
    quien = (telefono or {}).get("nombre", "")
    corto = " ".join(texto.split())[:60]
    if pide_baja and ajustes.get("baja_auto", True):
        respuesta["quitados"] = db.dar_de_baja(numero, f"Pidió la baja: «{corto}»")
        respuesta["excluido"] = True
        db.anotar(f"{numero_visible(numero)} pidió no recibir más mensajes («{corto}»): pasó a «No contactar».",
                  respuesta["campana_id"], quien, "aviso")
    else:
        db.anotar(f"{numero_visible(numero)} respondió: «{corto}»" + (" (pide la baja)" if pide_baja else ""),
                  respuesta["campana_id"], quien, "info")
    return respuesta
