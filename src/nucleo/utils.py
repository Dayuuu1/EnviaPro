"""Funciones auxiliares: fechas en español, duraciones, texto y archivos."""

import os
import re
import subprocess
import sys
import unicodedata
from datetime import date, datetime, time as dtime

DIAS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
DIAS_CORTOS = ["Lun", "Mar", "Mié", "Jue", "Vie", "Sáb", "Dom"]
MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre",
         "noviembre", "diciembre"]
FORMATO_FH = "%Y-%m-%d %H:%M:%S"
NO_WINDOW = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0


# ── Fechas y horas ──

def ahora():
    return datetime.now().replace(microsecond=0)


def hoy():
    return date.today()


def fh_texto(valor: datetime) -> str:
    return valor.strftime(FORMATO_FH)


def fh_desde(texto):
    if not texto:
        return None
    if isinstance(texto, datetime):
        return texto
    return datetime.strptime(str(texto)[:19], FORMATO_FH)


def fecha_larga(dia: date) -> str:
    return f"{DIAS[dia.weekday()]}, {dia.day} de {MESES[dia.month - 1]} de {dia.year}"


def fh_corta(valor) -> str:
    """«2026-11-30 14:05:10» → «30/11/2026 14:05»."""
    valor = fh_desde(valor)
    return valor.strftime("%d/%m/%Y %H:%M") if valor else ""


def fh_relativa(valor, referencia=None) -> str:
    """«hoy 14:05», «ayer 09:30» o «30/11 14:05»."""
    valor = fh_desde(valor)
    if not valor:
        return ""
    referencia = (referencia or ahora()).date()
    dias = (referencia - valor.date()).days
    if dias == 0:
        return f"hoy {valor:%H:%M}"
    if dias == 1:
        return f"ayer {valor:%H:%M}"
    return f"{valor:%d/%m/%Y %H:%M}" if valor.year != referencia.year else f"{valor:%d/%m %H:%M}"


def hora_desde(texto, defecto=dtime(8, 0)) -> dtime:
    """«8:00», «08:30» → time. Si no vale, la hora por defecto."""
    m = re.fullmatch(r"\s*(\d{1,2}):(\d{2})\s*", str(texto or ""))
    if m and int(m.group(1)) < 24 and int(m.group(2)) < 60:
        return dtime(int(m.group(1)), int(m.group(2)))
    return defecto


def hora_valida(texto) -> bool:
    return hora_desde(texto, None) is not None


def saludo(momento: datetime = None) -> str:
    h = (momento or datetime.now()).hour
    return "Buenos días" if h < 12 else "Buenas tardes" if h < 19 else "Buenas noches"


def duracion(segundos) -> str:
    """3725 → «1 h 2 min»; 95 → «2 min»; 40 → «40 s»."""
    segundos = max(0, int(round(segundos or 0)))
    if segundos < 60:
        return f"{segundos} s"
    minutos = round(segundos / 60)
    if minutos < 60:
        return f"{minutos} min"
    horas, minutos = divmod(minutos, 60)
    if horas < 24:
        return f"{horas} h {minutos} min" if minutos else f"{horas} h"
    dias, horas = divmod(horas, 24)
    return f"{dias} d {horas} h" if horas else f"{dias} d"


def plural(n, singular, plural_=None) -> str:
    plural_ = plural_ or (singular + ("es" if singular[-1] in "rlnd" else "s"))
    return f"{n:,} {singular if n == 1 else plural_}".replace(",", " ")


def entero(texto, defecto=0, minimo=None, maximo=None) -> int:
    try:
        valor = int(float(str(texto).strip().replace(",", ".")))
    except (TypeError, ValueError):
        valor = defecto
    if minimo is not None:
        valor = max(minimo, valor)
    if maximo is not None:
        valor = min(maximo, valor)
    return valor


def decimal(texto, defecto=0.0, minimo=None) -> float:
    try:
        valor = float(str(texto).strip().replace(",", "."))
    except (TypeError, ValueError):
        valor = defecto
    if minimo is not None:
        valor = max(minimo, valor)
    return valor


# ── Texto ──

def sin_tildes(texto) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", str(texto or "")) if unicodedata.category(c) != "Mn")


def iniciales(nombre) -> str:
    partes = [p for p in re.split(r"\s+", str(nombre or "").strip()) if p and p[0].isalnum()]
    return "".join(p[0] for p in partes[:2]).upper() or "?"


def nombre_archivo(texto, defecto="archivo") -> str:
    limpio = re.sub(r"[^\w\- ]+", "", sin_tildes(texto)).strip().replace(" ", "_")
    return limpio[:60] or defecto


def numero_visible(numero) -> str:
    """«51987654321» → «+51 987 654 321»."""
    n = re.sub(r"\D", "", str(numero or ""))
    if len(n) == 11 and n.startswith("51"):
        return f"+51 {n[2:5]} {n[5:8]} {n[8:]}"
    return f"+{n}" if n else ""


# ── Archivos ──

def escribir_atomico(ruta, datos):
    """Escribe en un temporal y lo reemplaza: un corte de luz no deja el archivo a medias."""
    os.makedirs(os.path.dirname(ruta) or ".", exist_ok=True)
    temporal = ruta + ".tmp"
    with open(temporal, "wb") as f:
        f.write(datos if isinstance(datos, bytes) else str(datos).encode("utf-8"))
    os.replace(temporal, ruta)


def abrir_con_sistema(ruta) -> bool:
    """Abre un archivo o carpeta con el programa predeterminado de Windows."""
    try:
        if sys.platform == "win32":
            os.startfile(ruta)  # noqa: S606
        else:
            subprocess.Popen(["xdg-open", ruta])
        return True
    except OSError:
        return False


# ── Sistema ──

def mantener_despierto(activo):
    """Mientras dura un envío, Windows no suspende la PC (ni apaga la red) por inactividad. Vale para el hilo que lo
    llama: se pide al empezar y se suelta al terminar en el mismo hilo."""
    if sys.platform != "win32":
        return
    try:
        import ctypes
        continuo, sistema = 0x80000000, 0x00000001          # ES_CONTINUOUS, ES_SYSTEM_REQUIRED
        ctypes.windll.kernel32.SetThreadExecutionState(continuo | (sistema if activo else 0))
    except Exception:
        pass
