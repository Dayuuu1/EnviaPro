"""Saca y vuelve a meter el cliente de escritorio de Flet (flet-windows.zip) del paquete, para firmarlo por dentro.

    python cliente_flet.py extraer   <flet-windows.zip> <carpeta>
    python cliente_flet.py comprimir <flet-windows.zip> <carpeta>

El cliente viaja comprimido y Flet lo descomprime en %USERPROFILE%\\.flet\\client al abrir EnvíaPro; sus .exe y .dll
no traen firma digital y Windows puede bloquearlos (Control inteligente de aplicaciones). build_windows.ps1 lo saca,
firma sus archivos y lo vuelve a comprimir con este script.

Al comprimir respeta el orden y los datos de cada entrada del zip original, y reescribe <zip>.sha256: Flet usa esa
huella para elegir la carpeta donde lo descomprime, así el cliente firmado no se confunde con uno anterior sin firma.
"""

import hashlib
import os
import shutil
import sys
import zipfile


def extraer(archivo_zip, carpeta):
    shutil.rmtree(carpeta, ignore_errors=True)
    with zipfile.ZipFile(archivo_zip) as zip_:
        zip_.extractall(carpeta)


def comprimir(archivo_zip, carpeta):
    nuevo = archivo_zip + ".nuevo"
    with zipfile.ZipFile(archivo_zip) as viejo, zipfile.ZipFile(nuevo, "w") as zip_:
        for entrada in viejo.infolist():
            if entrada.is_dir():
                zip_.writestr(entrada, b"")
                continue
            with open(os.path.join(carpeta, *entrada.filename.split("/")), "rb") as origen:
                datos = origen.read()
            entrada.compress_type = zipfile.ZIP_DEFLATED
            zip_.writestr(entrada, datos)
    os.replace(nuevo, archivo_zip)
    huella = hashlib.sha256()
    with open(archivo_zip, "rb") as origen:
        for bloque in iter(lambda: origen.read(1 << 20), b""):
            huella.update(bloque)
    with open(archivo_zip + ".sha256", "w", encoding="ascii") as destino:
        destino.write(f"{huella.hexdigest()} {os.path.getsize(archivo_zip)}")


if __name__ == "__main__":
    if len(sys.argv) != 4 or sys.argv[1] not in ("extraer", "comprimir"):
        sys.exit(__doc__)
    {"extraer": extraer, "comprimir": comprimir}[sys.argv[1]](sys.argv[2], sys.argv[3])
