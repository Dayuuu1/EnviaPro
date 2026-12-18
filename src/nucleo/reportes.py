"""Exportar el resultado de una campaña (Excel o CSV) e importar los datos del programa anterior."""

import csv
import json
import os

from . import config
from .numeros import normalizar
from .utils import fh_corta

ESTADOS_DESTINATARIO = {
    "pendiente": "Pendiente",
    "enviando": "Enviando",
    "enviado": "Enviado",
    "fallido": "No enviado",
    "sin_whatsapp": "Sin WhatsApp",
}
COLUMNAS = ["Número", "Nombre", "Estado", "Cuenta", "Fecha y hora", "Leído", "Respuesta", "Detalle",
            "Mensaje enviado"]


def estado_visible(estado, canal="whatsapp"):
    """El nombre del estado para mostrar: «Sin WhatsApp» o «Sin Telegram» según el canal de la campaña."""
    if estado == "sin_whatsapp":
        return config.CANALES.get(canal or "whatsapp", config.CANALES["whatsapp"])["sin_cuenta"]
    return ESTADOS_DESTINATARIO.get(estado, estado)


def filas_campana(db, campana_id, estados=None):
    nombres = {t["id"]: t["nombre"] for t in db.telefonos()}
    canal = (db.campana(campana_id) or {}).get("canal") or "whatsapp"
    return [[d["numero"], d["nombre"], estado_visible(d["estado"], canal), nombres.get(d["telefono_id"], ""),
             fh_corta(d["hora"]) if d["hora"] else "", fh_corta(d["leido"]) if d.get("leido") else "",
             (d.get("respuesta") or "").replace("\n", " / "), d["detalle"] or "",
             (d["texto"] or "").replace("\n", " / ")]
            for d in db.destinatarios(campana_id, estados)]


def exportar_excel(db, campana_id, ruta, estados=None):
    import openpyxl
    from openpyxl.styles import Alignment, Font, PatternFill
    campana = db.campana(campana_id)
    conteo = db.conteo(campana_id)
    libro = openpyxl.Workbook()
    hoja = libro.active
    hoja.title = "Destinatarios"
    hoja.append([campana["nombre"]])
    hoja["A1"].font = Font(bold=True, size=14)
    sin_cuenta = estado_visible("sin_whatsapp", campana.get("canal"))
    hoja.append([f"Creada: {fh_corta(campana['creada'])} · Enviados: {conteo['enviado']} · No enviados: "
                 f"{conteo['fallido']} · {sin_cuenta}: {conteo['sin_whatsapp']} · Pendientes: {conteo['pendiente']}"
                 f" · Respondieron: {conteo['respuestas']}"])
    hoja.append([])
    hoja.append(COLUMNAS)
    for celda in hoja[4]:
        celda.font = Font(bold=True, color="FFFFFF")
        celda.fill = PatternFill("solid", fgColor="4F46E5")
        celda.alignment = Alignment(vertical="center")
    for fila in filas_campana(db, campana_id, estados):
        hoja.append(fila)
    for columna, ancho in zip("ABCDEFGHI", (16, 26, 14, 18, 18, 16, 40, 40, 80)):
        hoja.column_dimensions[columna].width = ancho
    hoja.freeze_panes = "A5"
    libro.save(ruta)
    return ruta


def exportar_csv(db, campana_id, ruta, estados=None):
    with open(ruta, "w", newline="", encoding="utf-8-sig") as f:
        escritor = csv.writer(f, delimiter=";")
        escritor.writerow(COLUMNAS)
        escritor.writerows(filas_campana(db, campana_id, estados))
    return ruta


def exportar_numeros_excel(numeros, ruta, titulo="Números"):
    import openpyxl
    libro = openpyxl.Workbook()
    hoja = libro.active
    hoja.title = titulo[:30]
    hoja.append(["numero"])
    for n in numeros:
        hoja.append([n])
    hoja.column_dimensions["A"].width = 18
    libro.save(ruta)
    return ruta


def exportar_respuestas_excel(db, ruta):
    """Todas las respuestas recibidas: número, texto, si pidió la baja, cuenta, campaña y fecha."""
    import openpyxl
    from openpyxl.styles import Font
    cuentas = {t["id"]: t["nombre"] for t in db.telefonos()}
    campanas = {c["id"]: c["nombre"] for c in db.campanas()}
    libro = openpyxl.Workbook()
    hoja = libro.active
    hoja.title = "Respuestas"
    hoja.append(["Número", "Respuesta", "Pidió la baja", "Cuenta", "Campaña", "Fecha y hora"])
    for celda in hoja[1]:
        celda.font = Font(bold=True)
    for r in db.respuestas(limite=1_000_000):
        hoja.append([r["numero"], r["texto"], "Sí" if r["baja"] else "", cuentas.get(r["telefono_id"], ""),
                     campanas.get(r["campana_id"], ""), fh_corta(r["fecha"])])
    for columna, ancho in zip("ABCDEF", (16, 60, 14, 22, 28, 18)):
        hoja.column_dimensions[columna].width = ancho
    libro.save(ruta)
    return ruta


def importar_configuracion_anterior(db, ruta):
    """Lee el config_telefono.json del programa anterior (control_telefono.py): teléfonos, saludos, cierres,
    país y forma de envío. También los números pendientes, si el archivo está al lado. Devuelve un resumen."""
    with open(ruta, encoding="utf-8") as f:
        viejo = json.load(f)
    resumen = {"telefonos": 0, "saludos": 0, "cierres": 0, "pendientes": []}
    for ph in viejo.get("phones") or []:
        hw = ph.get("hw") or ""
        existente = db.telefono_por_hw(hw) if hw else None
        if existente is None and ph.get("ip"):
            existente = db.telefono_por_serial(f"{ph['ip']}:5555")
        datos = {"nombre": ph.get("name") or ph.get("model") or "Teléfono", "modelo": ph.get("model") or "",
                 "hw": hw, "usb": ph.get("usb") or "", "ip": ph.get("ip") or ""}
        if ph.get("wa_x") and ph.get("wa_y"):
            datos["boton_x"], datos["boton_y"] = int(ph["wa_x"]), int(ph["wa_y"])
        if existente:
            datos["id"] = existente["id"]
        else:
            resumen["telefonos"] += 1
        db.guardar_telefono(datos)
    cambios = {}
    if viejo.get("wa_saludos"):
        cambios["saludos"] = [l.strip() for l in viejo["wa_saludos"].splitlines() if l.strip()]
        resumen["saludos"] = len(cambios["saludos"])
    if viejo.get("wa_cierres"):
        cambios["cierres"] = [l.strip() for l in viejo["wa_cierres"].splitlines() if l.strip()]
        resumen["cierres"] = len(cambios["cierres"])
    if viejo.get("wa_country"):
        cambios["pais"] = str(viejo["wa_country"])
    if viejo.get("wa_app") == "WhatsApp":
        cambios["wa_app"] = "normal"
    elif viejo.get("wa_app") == "WhatsApp Business":
        cambios["wa_app"] = "business"
    if "wa_vary" in viejo:
        cambios["variar"] = bool(viejo["wa_vary"])
    if "wa_human" in viejo:                        # escribía como una persona o por enlace
        cambios["modo"] = "humano" if viejo["wa_human"] else "enlace"
    if cambios:
        db.guardar_ajustes(**cambios)
    pendientes = os.path.join(os.path.dirname(ruta), "pendientes_ultimo.txt")
    if os.path.isfile(pendientes):
        pais = cambios.get("pais") or db.ajuste("pais", "51")
        with open(pendientes, encoding="utf-8") as f:
            resumen["pendientes"] = [n for n in (normalizar(l, pais) for l in f) if n]
    return resumen
