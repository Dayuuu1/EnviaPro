"""Armado de cada mensaje y revisión del texto.

Para que ningún mensaje salga idéntico al anterior (los envíos idénticos en masa son una señal clara para
WhatsApp), cada mensaje se arma así:

    saludo al azar  +  cuerpo (con variables y variantes)  +  cierre al azar  [+ texto para darse de baja]

- Variables: {nombre} (de la lista de contactos), {saludo} o {hora} (Buenos días / tardes / noches).
- Variantes: {Hola|Buenas|Qué tal} elige una de las opciones en cada mensaje.
"""

import html
import random
import re

from .utils import saludo as saludo_hora, sin_tildes

VARIABLE = re.compile(r"\{\s*(nombre|saludo|hora)\s*\}", re.I)
VARIANTE = re.compile(r"\{([^{}]*\|[^{}]*)\}")
URL = re.compile(r"(https?://\S+)")
ACORTADORES = re.compile(r"\b(bit\.ly|tinyurl\.com|cutt\.ly|is\.gd|t\.co|shorturl\.at|rb\.gy|ow\.ly|acortar\.link)\b",
                         re.I)
PALABRAS_SPAM = ("gratis", "gana dinero", "ganaste", "premio", "urgente", "100% garantizado", "sin costo",
                 "haz clic", "click aquí", "clic aquí", "oferta exclusiva", "última oportunidad", "promoción limitada")


def aplicar_variables(texto, contacto=None, momento=None):
    nombre = ((contacto or {}).get("nombre") or "").strip()
    primer_nombre = nombre.split()[0].capitalize() if nombre else ""

    def reemplazo(m):
        clave = m.group(1).lower()
        return primer_nombre if clave == "nombre" else saludo_hora(momento)
    return VARIABLE.sub(reemplazo, texto or "")


def aplicar_variantes(texto, rng=random):
    """{a|b|c} → una de las opciones. Se repite por si hay variantes anidadas."""
    for _ in range(5):
        nuevo = VARIANTE.sub(lambda m: rng.choice(m.group(1).split("|")).strip(), texto)
        if nuevo == texto:
            break
        texto = nuevo
    return texto


def limpiar(texto):
    """Quita los huecos que deja una variable vacía («Hola ,» → «Hola,») sin tocar los saltos de línea."""
    lineas = []
    for linea in (texto or "").split("\n"):
        linea = re.sub(r"[ \t]{2,}", " ", linea)
        linea = re.sub(r"\s+([,.;:!?…])", r"\1", linea)
        linea = re.sub(r"([¡¿])\s+", r"\1", linea)
        lineas.append(linea.strip())
    texto = "\n".join(lineas)
    return re.sub(r"\n{3,}", "\n\n", texto).strip()


def componer(cuerpo, saludos=None, cierres=None, variar=True, contacto=None, anterior=None, baja=None,
             momento=None, rng=random):
    """Devuelve (texto, clave). `clave` identifica el saludo y el cierre usados para no repetirlos seguidos."""
    saludos = [s for s in (saludos or []) if str(s).strip()] if variar else []
    cierres = [c for c in (cierres or []) if str(c).strip()] if variar else []
    sal = cie = ""
    for _ in range(6):
        sal = rng.choice(saludos) if saludos else ""
        cie = rng.choice(cierres) if cierres else ""
        if (sal, cie) != anterior or len(saludos) * len(cierres) <= 1:
            break
    partes = [sal, cuerpo or "", cie, baja or ""]
    texto = "\n".join(p.strip() for p in partes if p and p.strip())
    texto = aplicar_variantes(aplicar_variables(texto, contacto, momento), rng)
    return limpiar(texto), (sal, cie)


def ejemplos(cuerpo, saludos, cierres, variar, contactos=None, baja=None, n=3, rng=random):
    """Algunos mensajes de muestra, como saldrían, para la vista previa."""
    contactos = [c for c in (contactos or []) if c.get("nombre")] or [{"nombre": "María"}, {"nombre": ""}]
    salida, anterior = [], None
    for i in range(n):
        texto, anterior = componer(cuerpo, saludos, cierres, variar, contactos[i % len(contactos)], anterior, baja,
                                   rng=rng)
        salida.append(texto)
    return salida


def clave_corta(texto, n=12):
    """Clave sin acentos ni espacios de un texto, para reconocerlo en el cuadro de mensaje de WhatsApp."""
    return re.sub(r"[^0-9A-Za-z]", "", html.unescape(texto or ""))[:n]


def revisar(cuerpo, variar=True, saludos=None, cierres=None, imagen=False):
    """Revisa el cuerpo del mensaje. Devuelve [(nivel, texto)] con nivel «alto», «medio» o «info»."""
    avisos = []
    texto = cuerpo or ""
    if not texto.strip():
        return [("alto", "Escribe el mensaje.")]
    if ACORTADORES.search(texto):
        avisos.append(("alto", "Tiene un enlace acortado (bit.ly, tinyurl…). WhatsApp desconfía de ellos: usa el "
                               "enlace completo de tu página."))
    enlaces = URL.findall(texto)
    if len(enlaces) > 1:
        avisos.append(("medio", f"Tiene {len(enlaces)} enlaces. Con uno basta; varios enlaces parecen publicidad."))
    elif enlaces:
        avisos.append(("info", "Tiene un enlace. Es mejor si la persona ya te conoce: así lo abre con confianza."))
    letras = [c for c in texto if c.isalpha()]
    if len(letras) > 30 and sum(1 for c in letras if c.isupper()) / len(letras) > 0.4:
        avisos.append(("medio", "Hay mucho texto en MAYÚSCULAS: se lee como un grito y parece spam."))
    bajo = texto.lower()
    spam = [p for p in PALABRAS_SPAM if p in bajo]
    if spam:
        avisos.append(("medio", "Evita frases típicas de spam: " + ", ".join(f"«{p}»" for p in spam[:3]) + "."))
    if len(texto) > 900:
        avisos.append(("medio", "El mensaje es muy largo. Los mensajes cortos se leen más y se reportan menos."))
    hay_variantes = bool(VARIANTE.search(texto)) or bool(VARIABLE.search(texto))
    combinaciones = (len([s for s in saludos or [] if s.strip()]) * len([c for c in cierres or [] if c.strip()])
                     if variar else 0)
    if not hay_variantes and combinaciones < 4:
        avisos.append(("alto", "Todos los mensajes saldrían iguales. Activa «Variar cada mensaje» o usa variantes "
                               "como {Hola|Buenas}."))
    primera = sin_tildes(bajo.lstrip().split("\n")[0])
    if variar and saludos and re.match(r"(\{saludo\}|hola\b|buen[oa]s\b|que tal\b|saludos\b)", primera):
        avisos.append(("medio", "Tu mensaje ya empieza con un saludo y además se agrega uno al azar: saldría un "
                                "saludo doble. Quita el del mensaje o desactiva «Variar cada mensaje»."))
    if "{nombre}" not in bajo:
        avisos.append(("info", "Consejo: si tu lista tiene nombres, escribe {nombre} para saludar a cada persona por "
                               "su nombre."))
    if imagen:
        avisos.append(("info", "Con imagen, el texto va como descripción de la foto y se envía por el modo de "
                               "compartir (no se teclea letra por letra)."))
    return avisos
