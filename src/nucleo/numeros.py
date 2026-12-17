"""Números de celular: limpieza, lectura de Excel / CSV / TXT o texto pegado, y detección de la columna de nombres.

Reglas (pensadas para Perú, código 51, pero sirven para otros países):
- Se quitan espacios, guiones, paréntesis y el «+»; «00» al inicio se trata como «+».
- 9 dígitos que empiezan con 9 → se antepone el código de país.
- Si ya trae el código de país y tiene la longitud correcta, se deja igual.
- Sin código de país configurado, se acepta cualquier número de 10 a 15 dígitos.
"""

import csv
import io
import re
from dataclasses import dataclass, field

CABECERA_NUMERO = re.compile(r"cel|tel|fono|n[uú]m|whats|m[oó]vil|phone|contacto", re.I)
CABECERA_NOMBRE = re.compile(r"nombre|name|cliente|alumno|estudiante|participante|persona|apellido", re.I)


def normalizar(crudo, pais="51"):
    """Deja solo dígitos y antepone el código de país si falta. Devuelve None si no parece un celular."""
    if isinstance(crudo, float) and crudo.is_integer():
        crudo = int(crudo)               # Excel guarda los números como 987654321.0
    d = re.sub(r"\D", "", str(crudo or ""))
    if d.startswith("00"):
        d = d[2:]
    if not d:
        return None
    pais = re.sub(r"\D", "", pais or "")
    if pais:
        if d.startswith(pais) and len(d) == len(pais) + 9:
            return d
        if len(d) == 10 and d.startswith("09"):
            d = d[1:]
        if len(d) == 9 and d.startswith("9"):
            return pais + d
        return None
    return d if 10 <= len(d) <= 15 else None


@dataclass
class Lectura:
    contactos: list = field(default_factory=list)   # [{"numero", "nombre"}] sin repetidos, en orden
    invalidos: list = field(default_factory=list)   # textos que no parecen celulares
    duplicados: int = 0
    columna_nombre: str = ""                         # cabecera usada para {nombre}, si la hubo

    @property
    def numeros(self):
        return [c["numero"] for c in self.contactos]


def _limpiar_nombre(texto):
    texto = re.sub(r"\s+", " ", str(texto or "")).strip(" ,;:-–\t")
    if not texto or not re.search(r"[A-Za-zÁÉÍÓÚÑáéíóúñ]", texto):
        return ""
    return texto[:60]


def _agregar(lectura, vistos, crudo, nombre, pais):
    numero = normalizar(crudo, pais)
    if not numero:
        texto = str(crudo or "").strip()
        if texto:
            lectura.invalidos.append(texto[:40])
        return
    if numero in vistos:
        lectura.duplicados += 1
        return
    vistos.add(numero)
    lectura.contactos.append({"numero": numero, "nombre": _limpiar_nombre(nombre)})


def _tabla(filas, pais, lectura, vistos):
    """Una hoja o un CSV: detecta la cabecera, la columna de números y la de nombres."""
    filas = [[("" if c is None else c) for c in fila] for fila in filas if any(str(c or "").strip() for c in fila)]
    if not filas:
        return
    ancho = max(len(f) for f in filas)
    filas = [f + [""] * (ancho - len(f)) for f in filas]
    cabecera = None
    primera = [str(c).strip() for c in filas[0]]
    if not any(normalizar(c, pais) for c in filas[0]) and any(re.search(r"[A-Za-z]", c) for c in primera):
        cabecera, filas = primera, filas[1:]

    def validos(col):
        return sum(1 for f in filas if normalizar(f[col], pais))

    col_num = None
    if cabecera:
        candidatas = [i for i, c in enumerate(cabecera) if CABECERA_NUMERO.search(c) and not CABECERA_NOMBRE.search(c)]
        candidatas = [i for i in candidatas if validos(i)]
        if candidatas:
            col_num = max(candidatas, key=validos)
    if col_num is None:
        col_num = max(range(ancho), key=validos)
    col_nom = None
    if cabecera:
        col_nom = next((i for i, c in enumerate(cabecera) if i != col_num and CABECERA_NOMBRE.search(c)), None)
        if col_nom is not None:
            lectura.columna_nombre = lectura.columna_nombre or cabecera[col_nom]
    elif ancho > 1:
        # Sin cabecera: la primera columna que casi siempre tiene letras se toma como nombre.
        for i in range(ancho):
            if i != col_num and sum(1 for f in filas if _limpiar_nombre(f[i])) >= max(1, len(filas) * 0.6):
                col_nom = i
                break
    for f in filas:
        _agregar(lectura, vistos, f[col_num], f[col_nom] if col_nom is not None else "", pais)


def leer_archivo(ruta, pais="51"):
    """Lee un .xlsx/.xlsm (todas las hojas), .csv o .txt."""
    lectura, vistos = Lectura(), set()
    bajo = ruta.lower()
    if bajo.endswith((".xlsx", ".xlsm")):
        import openpyxl
        libro = openpyxl.load_workbook(ruta, read_only=True, data_only=True)
        try:
            for hoja in libro.worksheets:
                _tabla([list(f) for f in hoja.iter_rows(values_only=True)], pais, lectura, vistos)
        finally:
            libro.close()
        return lectura
    with open(ruta, "rb") as f:
        crudo = f.read()
    for codificacion in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            texto = crudo.decode(codificacion)
            break
        except UnicodeDecodeError:
            continue
    if bajo.endswith(".csv"):
        muestra = texto[:4096]
        try:
            dialecto = csv.Sniffer().sniff(muestra, delimiters=";,\t|")
            separador = dialecto.delimiter
        except csv.Error:
            separador = ";" if muestra.count(";") >= muestra.count(",") else ","
        _tabla(list(csv.reader(io.StringIO(texto), delimiter=separador)), pais, lectura, vistos)
        return lectura
    return leer_texto(texto, pais, lectura, vistos)


def leer_texto(texto, pais="51", lectura=None, vistos=None):
    """Texto pegado: un contacto por línea. «Ana Pérez, 987 654 321» o solo el número."""
    lectura = lectura if lectura is not None else Lectura()
    vistos = vistos if vistos is not None else set()
    for linea in str(texto or "").splitlines():
        linea = linea.strip()
        if not linea:
            continue
        m = re.search(r"\+?\d[\d\s\-().]{7,}\d", linea)
        if not m:
            lectura.invalidos.append(linea[:40])
            continue
        nombre = (linea[:m.start()] + " " + linea[m.end():]).strip()
        _agregar(lectura, vistos, m.group(0), nombre, pais)
    return lectura
