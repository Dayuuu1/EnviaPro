"""Dibuja las imágenes del asistente de instalación (Inno Setup) a partir del ícono.

    python instalador\\imagenes.py <carpeta de salida>
"""

import os
import sys

from PIL import Image, ImageDraw, ImageFont

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def main():
    salida = sys.argv[1]
    os.makedirs(salida, exist_ok=True)
    icono = Image.open(os.path.join(RAIZ, "src", "assets", "icon.png")).convert("RGBA")

    # Imagen grande (lado izquierdo de la primera y la última página): 164 × 314 a 200 %.
    ancho, alto = 328, 628
    grande = Image.new("RGB", (ancho, alto))
    pintor = ImageDraw.Draw(grande)
    for y in range(alto):
        t = y / (alto - 1)
        color = tuple(round(a + (b - a) * t) for a, b in zip((17, 24, 39), (55, 48, 163)))
        pintor.line([(0, y), (ancho, y)], fill=color)
    logo = icono.resize((176, 176), Image.LANCZOS)
    grande.paste(logo, ((ancho - 176) // 2, 150), logo)
    try:
        fuente = ImageFont.truetype("segoeuib.ttf", 34)
        chica = ImageFont.truetype("segoeui.ttf", 22)
    except OSError:
        fuente = chica = ImageFont.load_default()
    for texto, letra, y, color in (("EnvíaPro", fuente, 360, (248, 250, 252)),
                                   ("Envíos masivos", chica, 410, (224, 231, 255)),
                                   ("de WhatsApp", chica, 440, (224, 231, 255))):
        caja = pintor.textbbox((0, 0), texto, font=letra)
        pintor.text(((ancho - (caja[2] - caja[0])) // 2, y), texto, font=letra, fill=color)
    grande.save(os.path.join(salida, "asistente.png"))

    # Imagen chica (esquina superior derecha de las páginas interiores): 55 × 55 a 200 %.
    icono.resize((110, 110), Image.LANCZOS).save(os.path.join(salida, "asistente-chica.png"))
    print("Imágenes del instalador en", salida)


if __name__ == "__main__":
    main()
