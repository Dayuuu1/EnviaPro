"""Recorre la app en modo web con Edge (Playwright) y guarda capturas: para revisar el diseño.

    $env:ENVIAPRO_DATOS = "C:\\ruta\\demo"; $env:ENVIAPRO_WEB = "8570"
    .venv\\Scripts\\python.exe src\\main.py                       # en otra terminal
    .venv\\Scripts\\python.exe scripts\\capturas.py salida wait:2 shot:inicio click:120,160 shot:campanas

Acciones: shot:<nombre> · click:x,y · wait:<s> · type:<texto> · key:<tecla> · scroll:x,y,dy
La primera vez aparece la guía de uso encima de todo: key:Escape la cierra.
"""

import os
import sys

from playwright.sync_api import sync_playwright

URL = os.environ.get("ENVIAPRO_URL", "http://127.0.0.1:8570/")


def main():
    salida, acciones = sys.argv[1], sys.argv[2:]
    os.makedirs(salida, exist_ok=True)
    with sync_playwright() as p:
        navegador = p.chromium.launch(channel="msedge", headless=True)
        pagina = navegador.new_page(viewport={"width": 1440, "height": 900}, device_scale_factor=1)
        errores = []
        pagina.on("console", lambda m: errores.append(m.text) if m.type == "error" else None)
        pagina.goto(URL)
        pagina.wait_for_timeout(9000)
        for accion in acciones:
            tipo, _, valor = accion.partition(":")
            if tipo == "shot":
                ruta = os.path.join(salida, f"{valor}.png")
                pagina.screenshot(path=ruta)
                print("captura", ruta)
            elif tipo == "click":
                x, y = (float(v) for v in valor.split(","))
                pagina.mouse.click(x, y)
                pagina.wait_for_timeout(700)
            elif tipo == "wait":
                pagina.wait_for_timeout(float(valor) * 1000)
            elif tipo == "type":
                pagina.keyboard.type(valor, delay=30)
            elif tipo == "key":
                pagina.keyboard.press(valor)
                pagina.wait_for_timeout(300)
            elif tipo == "scroll":
                x, y, dy = (float(v) for v in valor.split(","))
                pagina.mouse.move(x, y)
                pagina.mouse.wheel(0, dy)
                pagina.wait_for_timeout(600)
        for e in errores[:10]:
            print("consola:", e)
        navegador.close()


if __name__ == "__main__":
    main()
