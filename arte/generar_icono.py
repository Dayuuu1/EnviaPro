"""Dibuja el ícono de EnvíaPro (una burbuja de chat con un avión de papel sobre un cuadrado redondeado índigo)
en src/assets.

    .venv\\Scripts\\python.exe arte\\generar_icono.py
"""

import os

from PIL import Image, ImageDraw

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ASSETS = os.path.join(RAIZ, "src", "assets")
ESCALA = 4  # se dibuja grande y se reduce: bordes suaves


def degradado(tam, arriba, abajo):
    base = Image.new("RGB", (tam, tam), arriba)
    pintor = ImageDraw.Draw(base)
    for y in range(tam):
        t = y / (tam - 1)
        pintor.line([(0, y), (tam, y)], fill=tuple(round(a + (b - a) * t) for a, b in zip(arriba, abajo)))
    return base


def icono(tam=1024):
    g = tam * ESCALA
    fondo = degradado(g, (99, 102, 241), (55, 48, 163))          # índigo 500 → 800
    mascara = Image.new("L", (g, g), 0)
    ImageDraw.Draw(mascara).rounded_rectangle([0, 0, g - 1, g - 1], radius=int(g * 0.23), fill=255)
    lienzo = Image.new("RGBA", (g, g), (0, 0, 0, 0))
    lienzo.paste(fondo, (0, 0), mascara)
    p = ImageDraw.Draw(lienzo)
    blanco = (255, 255, 255, 255)
    sombra = (30, 27, 75, 80)

    # Burbuja de chat (con su colita abajo a la izquierda)
    x0, y0, x1, y1 = g * 0.16, g * 0.18, g * 0.84, g * 0.72
    d = g * 0.018
    p.rounded_rectangle([x0 + d, y0 + d * 1.5, x1 + d, y1 + d * 1.5], radius=int(g * 0.13), fill=sombra)
    p.polygon([(x0 + g * 0.10 + d, y1 - g * 0.04 + d * 1.5), (x0 + g * 0.04 + d, y1 + g * 0.13 + d * 1.5),
               (x0 + g * 0.27 + d, y1 - g * 0.02 + d * 1.5)], fill=sombra)
    p.rounded_rectangle([x0, y0, x1, y1], radius=int(g * 0.13), fill=blanco)
    p.polygon([(x0 + g * 0.10, y1 - g * 0.04), (x0 + g * 0.04, y1 + g * 0.13), (x0 + g * 0.27, y1 - g * 0.02)],
              fill=blanco)

    # Avión de papel dentro de la burbuja
    indigo = (79, 70, 229, 255)
    oscuro = (55, 48, 163, 255)
    punta = (g * 0.70, g * 0.30)
    cola_arriba = (g * 0.29, g * 0.43)
    cola_abajo = (g * 0.45, g * 0.60)
    pliegue = (g * 0.44, g * 0.48)
    p.polygon([punta, cola_arriba, pliegue], fill=indigo)                  # ala grande
    p.polygon([punta, pliegue, cola_abajo], fill=oscuro)                   # ala de abajo (sombra)
    p.polygon([pliegue, (g * 0.47, g * 0.505), (g * 0.42, g * 0.575), (g * 0.41, g * 0.50)], fill=(67, 56, 202, 255))
    return lienzo.resize((tam, tam), Image.LANCZOS)


def main():
    os.makedirs(ASSETS, exist_ok=True)
    imagen = icono(1024)
    imagen.save(os.path.join(ASSETS, "icon.png"))
    imagen.resize((256, 256), Image.LANCZOS).save(os.path.join(ASSETS, "icono-256.png"))
    imagen.save(os.path.join(ASSETS, "icon.ico"), sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64),
                                                         (128, 128), (256, 256)])
    print("Ícono generado en", ASSETS)


if __name__ == "__main__":
    main()
