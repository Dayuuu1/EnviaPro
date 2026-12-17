"""Llena una carpeta de datos con ejemplos (teléfonos, campañas, «No contactar») para ver el programa con datos:
demostraciones y capturas. No toca la carpeta real si se le da otra.

    .venv\\Scripts\\python.exe scripts\\demo.py C:\\ruta\\demo
    $env:ENVIAPRO_DATOS = "C:\\ruta\\demo"; .venv\\Scripts\\python.exe src\\main.py
"""

import os
import random
import sys
from datetime import timedelta


def main():
    carpeta = os.path.abspath(sys.argv[1])
    os.makedirs(carpeta, exist_ok=True)
    os.environ["ENVIAPRO_DATOS"] = carpeta
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
    from nucleo import config
    from nucleo.basedatos import BaseDatos
    from nucleo.utils import ahora, fh_texto

    db = BaseDatos(os.path.join(carpeta, "enviapro.db"))
    rng = random.Random(7)
    db.guardar_ajustes(configurado=True, guias_automaticas=False, nivel="equilibrado",
                       **{k: config.NIVELES["equilibrado"][k] for k in config.CLAVES_NIVEL})
    moto = db.guardar_telefono({"nombre": "Ventas 1", "modelo": "moto g77", "hw": "ZY22MNXCC6", "usb": "ZY22MNXCC6",
                                "ip": "192.168.250.26"})
    huawei = db.guardar_telefono({"nombre": "Ventas 2", "modelo": "JDY-LX3", "hw": "AABHCP5423400624",
                                  "ip": "192.168.250.29", "calentamiento_desde": fh_texto(ahora() - timedelta(days=3))})
    nombres = ["Ana Pérez", "Luis Quispe", "María Huamán", "Carlos Rojas", "Rosa Mamani", "Jorge Flores", "", "",
               "Lucía Torres", "Pedro Chávez", "Elena Ramos", "Diego Vargas"]

    def contactos(n, base):
        return [{"numero": f"519{base + i:08d}", "nombre": rng.choice(nombres)} for i in range(n)]

    mensaje = ("{saludo} {nombre}, te escribimos de CEINFO: tu certificado del curso de Excel ya está listo. "
               "{Puedes recogerlo|Pásalo a recoger} de lunes a viernes de 9 a 6.")
    # Una campaña terminada hace unos días, una detenida a medias y una lista para enviar.
    for nombre, n, base, dias, hasta, estado in (("Certificados noviembre", 140, 87000000, 6, 1.0, "terminada"),
                                                 ("Promoción cursos verano", 220, 88000000, 1, 0.55, "detenida"),
                                                 ("Recordatorio de matrícula", 85, 89000000, 0, 0.0, "lista")):
        cid = db.crear_campana({"nombre": nombre, "mensaje": mensaje, "saludos": config.SALUDOS,
                                "cierres": config.CIERRES, "variar": True, "modo": "humano",
                                "telefonos": [moto, huawei]}, contactos(n, base))
        destinatarios = db.destinatarios(cid)
        inicio = ahora() - timedelta(days=dias, hours=3)
        for i, d in enumerate(destinatarios[:int(n * hasta)]):
            momento = inicio + timedelta(minutes=i * 1.3)
            estado_d = rng.choices(["enviado", "fallido", "sin_whatsapp"], [92, 3, 5])[0]
            db.marcar(d["id"], estado_d, rng.choice([moto, huawei]),
                      {"fallido": "No se encontró el botón Enviar", "sin_whatsapp": "El número no tiene WhatsApp"}
                      .get(estado_d, ""), "Hola, te escribimos de CEINFO…" if estado_d == "enviado" else "")
            db._x("UPDATE destinatarios SET hora=? WHERE id=?", (fh_texto(momento), d["id"]))
        if estado != "lista":
            db.actualizar_campana(cid, estado=estado, iniciada=fh_texto(inicio),
                                  terminada=fh_texto(inicio + timedelta(hours=3)) if estado == "terminada" else None)
            db.anotar(f"Envío iniciado: {n} números pendientes con 2 teléfonos (Ventas 1, Ventas 2).", cid)
            db.anotar("Mensaje enviado a +51 987 000 001", cid, "Ventas 1", "ok")
            db.anotar("Descanso de protección: retoma en 8 min", cid, "Ventas 2")
            if estado == "detenida":
                db.anotar("Envío detenido: 110 enviados, 3 fallidos, 6 sin WhatsApp y 101 pendientes.", cid,
                          nivel="aviso")
    db.excluir(["51987000005", "51987000017", "51912345678"], "Pidió no ser contactado")
    db.cerrar()
    print("Datos de demostración en", carpeta)


if __name__ == "__main__":
    main()
