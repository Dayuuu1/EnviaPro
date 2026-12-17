"""Las herramientas externas: ADB (obligatorio) y scrcpy (opcional, para ver el teléfono en grande).

ADB se descarga del sitio oficial de Android (platform-tools) a la carpeta de datos del programa: no hace falta
ser administrador ni tocar el PATH. scrcpy se instala con winget si el usuario lo pide.
"""

import os
import shutil
import subprocess
import urllib.request
import zipfile

from . import config
from .utils import NO_WINDOW


def _candidatos(nombre):
    local = os.environ.get("LOCALAPPDATA", "")
    rutas = [
        os.path.join(config.HERRAMIENTAS_DIR, "platform-tools", f"{nombre}.exe"),
        os.path.join(config.HERRAMIENTAS_DIR, "scrcpy", f"{nombre}.exe"),
        os.path.join(local, "Android", "Sdk", "platform-tools", f"{nombre}.exe"),
        os.path.join(os.environ.get("ProgramFiles", ""), "scrcpy", f"{nombre}.exe"),
    ]
    paquetes = os.path.join(local, "Microsoft", "WinGet", "Packages")
    if os.path.isdir(paquetes):
        for raiz, _carpetas, archivos in os.walk(paquetes):
            if f"{nombre}.exe" in archivos:
                rutas.append(os.path.join(raiz, f"{nombre}.exe"))
    return rutas


def buscar(nombre, guardada=None):
    """Ruta de adb.exe / scrcpy.exe: la guardada, la carpeta del programa, el PATH o las carpetas típicas."""
    if guardada and os.path.isfile(guardada):
        return guardada
    propia = os.path.join(config.HERRAMIENTAS_DIR, "platform-tools", f"{nombre}.exe")
    if os.path.isfile(propia):
        return propia
    encontrada = shutil.which(nombre)
    if encontrada:
        return encontrada
    return next((r for r in _candidatos(nombre) if os.path.isfile(r)), None)


def descargar_adb(al_progreso=None, url=config.URL_PLATFORM_TOOLS):
    """Descarga platform-tools y lo deja en la carpeta del programa. Devuelve la ruta de adb.exe.

    `al_progreso(fraccion)` recibe valores de 0 a 1 mientras descarga."""
    os.makedirs(config.HERRAMIENTAS_DIR, exist_ok=True)
    zip_ruta = os.path.join(config.HERRAMIENTAS_DIR, "platform-tools.zip")
    peticion = urllib.request.Request(url, headers={"User-Agent": f"{config.APP_ID}/{config.APP_VERSION}"})
    with urllib.request.urlopen(peticion, timeout=60) as respuesta, open(zip_ruta + ".part", "wb") as destino:
        total = int(respuesta.headers.get("Content-Length") or 0)
        leido = 0
        while True:
            bloque = respuesta.read(256 * 1024)
            if not bloque:
                break
            destino.write(bloque)
            leido += len(bloque)
            if al_progreso and total:
                al_progreso(min(1.0, leido / total))
    os.replace(zip_ruta + ".part", zip_ruta)
    destino_dir = os.path.join(config.HERRAMIENTAS_DIR, "platform-tools")
    if os.path.isdir(destino_dir):
        detener_servidor(os.path.join(destino_dir, "adb.exe"))
        shutil.rmtree(destino_dir, ignore_errors=True)
    with zipfile.ZipFile(zip_ruta) as archivo:
        for miembro in archivo.namelist():          # solo lo que va dentro de platform-tools/
            if not miembro.startswith("platform-tools/") or ".." in miembro:
                continue
            archivo.extract(miembro, config.HERRAMIENTAS_DIR)
    os.remove(zip_ruta)
    adb = os.path.join(destino_dir, "adb.exe")
    if not os.path.isfile(adb):
        raise RuntimeError("La descarga no trae adb.exe.")
    return adb


def detener_servidor(adb):
    if adb and os.path.isfile(adb):
        try:
            subprocess.run([adb, "kill-server"], capture_output=True, timeout=10, creationflags=NO_WINDOW)
        except Exception:
            pass


def hay_winget():
    return shutil.which("winget") is not None


def instalar_scrcpy():
    """Instala scrcpy con winget (sin ventanas). Devuelve (ok, texto)."""
    if not hay_winget():
        return False, "Windows no tiene winget. Instala «App Installer» desde la Microsoft Store."
    r = subprocess.run(["winget", "install", "--id", "Genymobile.scrcpy", "-e", "--accept-source-agreements",
                        "--accept-package-agreements", "--silent"], capture_output=True, timeout=600,
                       creationflags=NO_WINDOW)
    texto = ((r.stdout or b"") + (r.stderr or b"")).decode("utf-8", "replace")
    ok = r.returncode == 0 or bool(buscar("scrcpy"))
    return ok, texto.strip().splitlines()[-1] if texto.strip() else ""


def abrir_scrcpy(scrcpy, serial, titulo):
    """Abre la ventana de scrcpy para controlar el teléfono con el mouse y el teclado de la PC."""
    return subprocess.Popen([scrcpy, "-s", serial, "--window-title", titulo, "--no-audio", "--max-size", "1024",
                             "--max-fps", "30", "--stay-awake"], creationflags=NO_WINDOW)
