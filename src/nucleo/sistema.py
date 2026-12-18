"""Comprobaciones de Windows: el registro de eventos y por qué EnvíaPro, o una de sus partes, no se abre.

La causa más común de un bloqueo es el «Control inteligente de aplicaciones» de Windows 11 (Smart App Control):
cuando está activado no deja abrir programas ni bibliotecas sin firma digital que su servicio no conozca. Windows lo
avisa con «Imagen incorrecta … Estado del error 0xc0e90002». Con el programa firmado (instalador\\firmar.ps1) no pasa.
"""

import logging
import os
from logging.handlers import RotatingFileHandler

from . import config

# HKLM\SYSTEM\CurrentControlSet\Control\CI\Policy → VerifiedAndReputablePolicyState
SAC_APAGADO, SAC_ACTIVADO, SAC_EVALUACION = 0, 1, 2

# Errores de Windows (OSError.winerror) del Control de aplicaciones: bloqueado, reputación maliciosa, aplicación
# potencialmente no deseada, extensión peligrosa y «no se pudo consultar el servicio de reputación».
_ERRORES_BLOQUEO = (4551, 4556, 4557, 4558, 4559)
_ESTADO_FIRMA_INVALIDA = 0xC0000428             # STATUS_INVALID_IMAGE_HASH: Windows no pudo comprobar la firma

PASOS_DESACTIVAR = (
    "1. Abre «Seguridad de Windows» › «Control de aplicaciones y navegador».\n"
    "2. Entra en «Configuración del Control inteligente de aplicaciones» y elige «Desactivado».\n"
    "3. Vuelve a abrir EnvíaPro.")


def preparar_registro():
    """El archivo eventos.log de la carpeta de datos (se rota al llegar a 1 MB)."""
    os.makedirs(config.DATOS_DIR, exist_ok=True)
    raiz = logging.getLogger("enviapro")
    if not raiz.handlers:
        manejador = RotatingFileHandler(config.REGISTRO_PATH, maxBytes=1_000_000, backupCount=3, encoding="utf-8")
        manejador.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
        raiz.addHandler(manejador)
        raiz.setLevel(logging.INFO)
    return raiz


def estado_control_inteligente():
    """SAC_APAGADO, SAC_ACTIVADO o SAC_EVALUACION; None si no se sabe (no es Windows 11 o no se pudo leer)."""
    if os.name != "nt":
        return None
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\CI\Policy") as clave:
            valor, _ = winreg.QueryValueEx(clave, "VerifiedAndReputablePolicyState")
        return int(valor)
    except (OSError, ValueError, TypeError):
        return None


def es_bloqueo_de_windows(codigo):
    """True si el código es un bloqueo de Windows por falta de firma digital.

    Sirve el código de salida de un proceso (NTSTATUS, con o sin signo) o el winerror de un OSError."""
    if codigo is None:
        return False
    try:
        codigo = int(codigo) & 0xFFFFFFFF
    except (TypeError, ValueError):
        return False
    return codigo in _ERRORES_BLOQUEO or (codigo & 0xFFFF0000) == 0xC0E90000 or codigo == _ESTADO_FIRMA_INVALIDA


def _textos_de_bloqueo():
    """Cómo escribe Windows, en el idioma del equipo, los errores de bloqueo (salen así dentro de un ImportError)."""
    if os.name != "nt":
        return ()
    import ctypes
    textos = []
    for codigo in _ERRORES_BLOQUEO:
        try:
            texto = ctypes.FormatError(codigo).strip().rstrip(".")
        except (OSError, ValueError):
            continue
        if texto:
            textos.append(texto)
    return tuple(textos)


def error_es_bloqueo(error):
    """True si la excepción (al cargar una biblioteca) se debe a que Windows bloqueó un archivo sin firma."""
    if es_bloqueo_de_windows(getattr(error, "winerror", None)):
        return True
    texto = str(error)
    return any(t in texto for t in _textos_de_bloqueo())


def codigo_visible(codigo):
    """El código como lo escribe Windows: 0xC0E90002 los de estado, en decimal los pequeños."""
    if codigo is None:
        return "-"
    codigo = int(codigo) & 0xFFFFFFFF
    return f"0x{codigo:08X}" if codigo > 0xFFFF else str(codigo)


def mensaje_ventana_bloqueada(codigo=None, estado=None):
    """Qué decirle a la persona cuando la ventana de EnvíaPro no llegó a abrirse.

    codigo: el de salida de la ventana (o el winerror del fallo al lanzarla); estado: estado_control_inteligente()."""
    if estado == SAC_ACTIVADO:
        return ("Windows bloqueó una parte de EnvíaPro y la ventana no pudo abrirse.\n\n"
                "Este equipo tiene activado el «Control inteligente de aplicaciones» de Windows, que no deja abrir "
                "programas sin firma digital, y esta versión de EnvíaPro todavía no la tiene.\n\n"
                "Para usarlo en este equipo:\n" + PASOS_DESACTIVAR + "\n\n"
                "Si el equipo es de una empresa o institución, pide al área de sistemas que autorice EnvíaPro.")
    if es_bloqueo_de_windows(codigo):
        return ("Una directiva de seguridad de este equipo bloqueó una parte de EnvíaPro porque no tiene firma "
                "digital, y la ventana no pudo abrirse.\n\n"
                "Si el equipo es de una empresa o institución, pide al área de sistemas que autorice EnvíaPro. "
                "Si tienes un antivirus, agrega la carpeta de EnvíaPro a sus excepciones.")
    detalle = f" (código {codigo_visible(codigo)})" if codigo else ""
    return (f"La ventana de EnvíaPro no pudo abrirse{detalle}.\n\n"
            "Puede que un antivirus haya bloqueado o borrado alguno de sus archivos. Reinstala EnvíaPro y, si vuelve "
            f"a pasar, envía a soporte el archivo:\n{config.REGISTRO_PATH}")


def mensaje_modulo_bloqueado(nombre, estado=None):
    """Para una biblioteca de las cuentas QR que Windows no dejó cargar."""
    if estado == SAC_ACTIVADO:
        return (f"Windows bloqueó «{nombre}» porque no tiene firma digital: el «Control inteligente de "
                "aplicaciones» está activado. Desactívalo en Seguridad de Windows › Control de aplicaciones y "
                "navegador, o instala una versión firmada de EnvíaPro.")
    return (f"Una directiva de seguridad de este equipo bloqueó «{nombre}» porque no tiene firma digital. "
            "Pide al área de sistemas que autorice EnvíaPro o agrega su carpeta a las excepciones del antivirus.")
