"""Base de datos local (SQLite) de EnvíaPro.

Una sola conexión compartida, protegida con un candado (escriben la interfaz y los hilos de envío), en modo WAL.
Cada destinatario de una campaña guarda su estado en cuanto cambia: si se corta la luz o se cierra el programa,
la campaña continúa donde quedó.
"""

import json
import os
import sqlite3
import threading
from datetime import datetime, timedelta

from . import config
from .utils import ahora, fh_texto

ESQUEMA = """
CREATE TABLE IF NOT EXISTS ajustes (
    clave TEXT PRIMARY KEY,
    valor TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS telefonos (
    id                  INTEGER PRIMARY KEY,
    nombre              TEXT NOT NULL,
    modelo              TEXT DEFAULT '',
    hw                  TEXT DEFAULT '',     -- número de serie del equipo: une su conexión USB y la WiFi
    usb                 TEXT DEFAULT '',
    ip                  TEXT DEFAULT '',
    boton_x             INTEGER,
    boton_y             INTEGER,
    calentamiento_desde TEXT,                -- número nuevo: el límite diario sube poco a poco desde esta fecha
    restringido_en      TEXT,
    restringido_detalle TEXT DEFAULT '',
    activo              INTEGER NOT NULL DEFAULT 1,
    creado              TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS campanas (
    id        INTEGER PRIMARY KEY,
    nombre    TEXT NOT NULL,
    creada    TEXT NOT NULL,
    mensaje   TEXT NOT NULL,
    saludos   TEXT NOT NULL DEFAULT '[]',
    cierres   TEXT NOT NULL DEFAULT '[]',
    variar    INTEGER NOT NULL DEFAULT 1,
    baja      TEXT DEFAULT '',
    imagen    TEXT DEFAULT '',
    modo      TEXT NOT NULL DEFAULT 'humano',
    telefonos TEXT NOT NULL DEFAULT '[]',
    estado    TEXT NOT NULL DEFAULT 'lista',   -- lista | enviando | pausada | detenida | terminada
    iniciada  TEXT,
    terminada TEXT,
    nota      TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS destinatarios (
    id          INTEGER PRIMARY KEY,
    campana_id  INTEGER NOT NULL REFERENCES campanas(id) ON DELETE CASCADE,
    orden       INTEGER NOT NULL,
    numero      TEXT NOT NULL,
    nombre      TEXT DEFAULT '',
    estado      TEXT NOT NULL DEFAULT 'pendiente',  -- pendiente | enviando | enviado | fallido | sin_whatsapp
    telefono_id INTEGER,
    hora        TEXT,
    detalle     TEXT DEFAULT '',
    texto       TEXT DEFAULT '',
    intentos    INTEGER NOT NULL DEFAULT 0,
    UNIQUE (campana_id, numero)
);
CREATE INDEX IF NOT EXISTS ix_destinatarios_estado ON destinatarios (campana_id, estado, orden);
CREATE INDEX IF NOT EXISTS ix_destinatarios_hora ON destinatarios (estado, hora);
CREATE TABLE IF NOT EXISTS sueltos (
    id          INTEGER PRIMARY KEY,
    telefono_id INTEGER,
    numero      TEXT NOT NULL,
    hora        TEXT NOT NULL,
    texto       TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS exclusiones (
    numero TEXT PRIMARY KEY,
    motivo TEXT DEFAULT '',
    fecha  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS registro (
    id         INTEGER PRIMARY KEY,
    fecha      TEXT NOT NULL,
    campana_id INTEGER,
    telefono   TEXT DEFAULT '',
    nivel      TEXT NOT NULL DEFAULT 'info',     -- info | ok | aviso | error
    texto      TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_registro ON registro (campana_id, id);
"""

ESTADOS_FINALES = ("enviado", "fallido", "sin_whatsapp")


class BaseDatos:
    def __init__(self, ruta=None):
        self.ruta = ruta or config.BASE_DATOS
        os.makedirs(os.path.dirname(self.ruta) or ".", exist_ok=True)
        self._candado = threading.RLock()
        self._con = sqlite3.connect(self.ruta, check_same_thread=False, timeout=15)
        self._con.row_factory = sqlite3.Row
        with self._candado:
            self._con.execute("PRAGMA journal_mode=WAL")
            self._con.execute("PRAGMA foreign_keys=ON")
            self._con.executescript(ESQUEMA)
            self._con.commit()

    def cerrar(self):
        with self._candado:
            try:
                self._con.close()
            except sqlite3.Error:
                pass

    # ── Bajo nivel ──

    def _q(self, sql, args=()):
        with self._candado:
            return [dict(f) for f in self._con.execute(sql, args).fetchall()]

    def _uno(self, sql, args=()):
        filas = self._q(sql, args)
        return filas[0] if filas else None

    def _valor(self, sql, args=(), defecto=0):
        with self._candado:
            fila = self._con.execute(sql, args).fetchone()
        return fila[0] if fila and fila[0] is not None else defecto

    def _x(self, sql, args=()):
        with self._candado:
            cursor = self._con.execute(sql, args)
            self._con.commit()
            return cursor

    # ── Ajustes ──

    def ajustes(self):
        datos = dict(config.AJUSTES_DEFECTO)
        for fila in self._q("SELECT clave, valor FROM ajustes"):
            try:
                datos[fila["clave"]] = json.loads(fila["valor"])
            except ValueError:
                datos[fila["clave"]] = fila["valor"]
        return datos

    def ajuste(self, clave, defecto=None):
        fila = self._uno("SELECT valor FROM ajustes WHERE clave=?", (clave,))
        if not fila:
            return config.AJUSTES_DEFECTO.get(clave, defecto)
        try:
            return json.loads(fila["valor"])
        except ValueError:
            return fila["valor"]

    def guardar_ajustes(self, **valores):
        with self._candado:
            for clave, valor in valores.items():
                self._con.execute("INSERT INTO ajustes (clave, valor) VALUES (?, ?) "
                                  "ON CONFLICT(clave) DO UPDATE SET valor=excluded.valor",
                                  (clave, json.dumps(valor, ensure_ascii=False)))
            self._con.commit()

    # ── Teléfonos ──

    def telefonos(self):
        return self._q("SELECT * FROM telefonos ORDER BY id")

    def telefono(self, telefono_id):
        return self._uno("SELECT * FROM telefonos WHERE id=?", (telefono_id,))

    def telefono_por_hw(self, hw):
        return self._uno("SELECT * FROM telefonos WHERE hw<>'' AND hw=?", (hw,)) if hw else None

    def telefono_por_serial(self, serial):
        if not serial:
            return None
        if ":" in serial:
            return self._uno("SELECT * FROM telefonos WHERE ip<>'' AND ip=?", (serial.split(":")[0],))
        return self._uno("SELECT * FROM telefonos WHERE usb<>'' AND usb=?", (serial,))

    def guardar_telefono(self, datos):
        """Crea o actualiza (si trae id). Devuelve el id."""
        campos = ("nombre", "modelo", "hw", "usb", "ip", "boton_x", "boton_y", "calentamiento_desde",
                  "restringido_en", "restringido_detalle", "activo")
        valores = {k: datos[k] for k in campos if k in datos}
        if datos.get("id"):
            if valores:
                self._x(f"UPDATE telefonos SET {', '.join(f'{k}=?' for k in valores)} WHERE id=?",
                        (*valores.values(), datos["id"]))
            return datos["id"]
        valores.setdefault("nombre", datos.get("modelo") or "Teléfono")
        valores["creado"] = fh_texto(ahora())
        cursor = self._x(f"INSERT INTO telefonos ({', '.join(valores)}) VALUES ({', '.join('?' * len(valores))})",
                         tuple(valores.values()))
        return cursor.lastrowid

    def borrar_telefono(self, telefono_id):
        self._x("DELETE FROM telefonos WHERE id=?", (telefono_id,))

    def nombre_libre(self, modelo):
        """«moto g77», «moto g77 #2»… sin repetir nombres."""
        usados = {t["nombre"] for t in self.telefonos()}
        if modelo not in usados:
            return modelo
        n = 2
        while f"{modelo} #{n}" in usados:
            n += 1
        return f"{modelo} #{n}"

    # ── Conteos para los límites ──

    def _desde(self, momento):
        return fh_texto(momento)

    def enviados_desde(self, telefono_id, momento):
        args = (telefono_id, self._desde(momento))
        return (self._valor("SELECT COUNT(*) FROM destinatarios WHERE estado='enviado' AND telefono_id=? AND hora>=?",
                            args) +
                self._valor("SELECT COUNT(*) FROM sueltos WHERE telefono_id=? AND hora>=?", args))

    def enviados_hoy(self, telefono_id, momento=None):
        momento = momento or ahora()
        return self.enviados_desde(telefono_id, datetime.combine(momento.date(), datetime.min.time()))

    def enviados_ultima_hora(self, telefono_id, momento=None):
        return self.enviados_desde(telefono_id, (momento or ahora()) - timedelta(hours=1))

    def primero_de_la_ultima_hora(self, telefono_id, momento=None):
        """La hora del mensaje más antiguo de la última hora (para saber cuándo se libera un cupo)."""
        desde = self._desde((momento or ahora()) - timedelta(hours=1))
        horas = [self._valor("SELECT MIN(hora) FROM destinatarios WHERE estado='enviado' AND telefono_id=? AND "
                             "hora>=?", (telefono_id, desde), None),
                 self._valor("SELECT MIN(hora) FROM sueltos WHERE telefono_id=? AND hora>=?", (telefono_id, desde),
                             None)]
        horas = [h for h in horas if h]
        return min(horas) if horas else None

    def enviados_hoy_por_telefono(self, momento=None):
        return {t["id"]: self.enviados_hoy(t["id"], momento) for t in self.telefonos()}

    def enviados_por_dia(self, dias=14, momento=None):
        """{«2026-12-01»: (enviados, fallidos)} de los últimos `dias` días."""
        momento = momento or ahora()
        desde = fh_texto(datetime.combine(momento.date() - timedelta(days=dias - 1), datetime.min.time()))
        salida = {}
        for f in self._q("SELECT substr(hora, 1, 10) AS dia, SUM(estado='enviado') AS ok, "
                         "SUM(estado IN ('fallido', 'sin_whatsapp')) AS mal FROM destinatarios "
                         "WHERE hora>=? GROUP BY dia", (desde,)):
            salida[f["dia"]] = (f["ok"] or 0, f["mal"] or 0)
        for f in self._q("SELECT substr(hora, 1, 10) AS dia, COUNT(*) AS n FROM sueltos WHERE hora>=? GROUP BY dia",
                         (desde,)):
            ok, mal = salida.get(f["dia"], (0, 0))
            salida[f["dia"]] = (ok + f["n"], mal)
        return salida

    def registrar_suelto(self, telefono_id, numero, texto):
        self._x("INSERT INTO sueltos (telefono_id, numero, hora, texto) VALUES (?, ?, ?, ?)",
                (telefono_id, numero, fh_texto(ahora()), texto))

    def recientes(self, numeros, dias):
        """Los números de `numeros` que ya recibieron un mensaje en los últimos `dias` días."""
        if not dias or not numeros:
            return set()
        desde = fh_texto(ahora() - timedelta(days=dias))
        todos = {f["numero"] for f in self._q("SELECT DISTINCT numero FROM destinatarios WHERE estado='enviado' AND "
                                              "hora>=?", (desde,))}
        todos |= {f["numero"] for f in self._q("SELECT DISTINCT numero FROM sueltos WHERE hora>=?", (desde,))}
        return set(numeros) & todos

    # ── Campañas ──

    def crear_campana(self, datos, contactos):
        """Crea la campaña con sus destinatarios (sin repetidos). Devuelve el id."""
        with self._candado:
            cursor = self._con.execute(
                "INSERT INTO campanas (nombre, creada, mensaje, saludos, cierres, variar, baja, imagen, modo, "
                "telefonos) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (datos["nombre"], fh_texto(ahora()), datos["mensaje"],
                 json.dumps(datos.get("saludos") or [], ensure_ascii=False),
                 json.dumps(datos.get("cierres") or [], ensure_ascii=False), int(bool(datos.get("variar", True))),
                 datos.get("baja") or "", datos.get("imagen") or "", datos.get("modo") or "humano",
                 json.dumps(datos.get("telefonos") or [])))
            campana_id = cursor.lastrowid
            self._con.executemany(
                "INSERT OR IGNORE INTO destinatarios (campana_id, orden, numero, nombre) VALUES (?, ?, ?, ?)",
                [(campana_id, i, c["numero"], c.get("nombre") or "") for i, c in enumerate(contactos)])
            self._con.commit()
        return campana_id

    @staticmethod
    def _campana(fila):
        if not fila:
            return None
        for clave in ("saludos", "cierres", "telefonos"):
            try:
                fila[clave] = json.loads(fila[clave] or "[]")
            except ValueError:
                fila[clave] = []
        fila["variar"] = bool(fila["variar"])
        return fila

    def campana(self, campana_id):
        return self._campana(self._uno("SELECT * FROM campanas WHERE id=?", (campana_id,)))

    def campanas(self, limite=200):
        filas = self._q("SELECT * FROM campanas ORDER BY id DESC LIMIT ?", (limite,))
        conteos = {}
        for f in self._q("SELECT campana_id, estado, COUNT(*) AS n FROM destinatarios GROUP BY campana_id, estado"):
            conteos.setdefault(f["campana_id"], {})[f["estado"]] = f["n"]
        salida = []
        for fila in filas:
            campana = self._campana(fila)
            campana["conteo"] = self._completar_conteo(conteos.get(campana["id"], {}))
            salida.append(campana)
        return salida

    def actualizar_campana(self, campana_id, **valores):
        for clave in ("saludos", "cierres", "telefonos"):
            if clave in valores:
                valores[clave] = json.dumps(valores[clave], ensure_ascii=False)
        if valores:
            self._x(f"UPDATE campanas SET {', '.join(f'{k}=?' for k in valores)} WHERE id=?",
                    (*valores.values(), campana_id))

    def borrar_campana(self, campana_id):
        """Borra la campaña. Lo ya enviado pasa al historial de envíos sueltos: sigue contando para los límites
        diarios de cada teléfono y para no repetir a las mismas personas."""
        with self._candado:
            self._con.execute("INSERT INTO sueltos (telefono_id, numero, hora, texto) SELECT telefono_id, numero, "
                              "hora, texto FROM destinatarios WHERE campana_id=? AND estado='enviado' AND hora IS NOT "
                              "NULL", (campana_id,))
            self._con.execute("DELETE FROM destinatarios WHERE campana_id=?", (campana_id,))
            self._con.execute("DELETE FROM registro WHERE campana_id=?", (campana_id,))
            self._con.execute("DELETE FROM campanas WHERE id=?", (campana_id,))
            self._con.commit()

    def campana_activa(self):
        """La campaña que quedó «enviando» (si el programa se cerró a mitad de un envío)."""
        return self._campana(self._uno("SELECT * FROM campanas WHERE estado='enviando' ORDER BY id DESC LIMIT 1"))

    @staticmethod
    def _completar_conteo(conteo):
        conteo = {k: conteo.get(k, 0) for k in ("pendiente", "enviando", "enviado", "fallido", "sin_whatsapp")}
        conteo["total"] = sum(conteo.values())
        conteo["procesados"] = conteo["enviado"] + conteo["fallido"] + conteo["sin_whatsapp"]
        return conteo

    def conteo(self, campana_id):
        filas = self._q("SELECT estado, COUNT(*) AS n FROM destinatarios WHERE campana_id=? GROUP BY estado",
                        (campana_id,))
        return self._completar_conteo({f["estado"]: f["n"] for f in filas})

    def destinatarios(self, campana_id, estados=None, limite=None, buscar=None):
        sql, args = "SELECT * FROM destinatarios WHERE campana_id=?", [campana_id]
        if estados:
            sql += f" AND estado IN ({', '.join('?' * len(estados))})"
            args += list(estados)
        if buscar:
            sql += " AND (numero LIKE ? OR nombre LIKE ?)"
            args += [f"%{buscar}%", f"%{buscar}%"]
        sql += " ORDER BY orden"
        if limite:
            sql += f" LIMIT {int(limite)}"
        return self._q(sql, args)

    def tomar_siguiente(self, campana_id, telefono_id):
        """Reserva el siguiente pendiente para un teléfono (atómico entre hilos). None si no quedan."""
        with self._candado:
            fila = self._con.execute("SELECT * FROM destinatarios WHERE campana_id=? AND estado='pendiente' "
                                     "ORDER BY orden LIMIT 1", (campana_id,)).fetchone()
            if not fila:
                return None
            self._con.execute("UPDATE destinatarios SET estado='enviando', telefono_id=?, intentos=intentos+1 "
                              "WHERE id=?", (telefono_id, fila["id"]))
            self._con.commit()
            return dict(fila)

    def marcar(self, destinatario_id, estado, telefono_id=None, detalle="", texto=""):
        self._x("UPDATE destinatarios SET estado=?, telefono_id=COALESCE(?, telefono_id), hora=?, detalle=?, "
                "texto=? WHERE id=?", (estado, telefono_id, fh_texto(ahora()), detalle[:300], texto,
                                        destinatario_id))

    def devolver(self, destinatario_id):
        """El destinatario vuelve a la cola (se detuvo antes de enviar o el teléfono se desconectó)."""
        self._x("UPDATE destinatarios SET estado='pendiente', telefono_id=NULL WHERE id=?", (destinatario_id,))

    def devolver_en_curso(self, campana_id=None):
        """Tras un cierre inesperado: lo que quedó «enviando» vuelve a pendiente."""
        if campana_id is None:
            self._x("UPDATE destinatarios SET estado='pendiente', telefono_id=NULL WHERE estado='enviando'")
        else:
            self._x("UPDATE destinatarios SET estado='pendiente', telefono_id=NULL WHERE estado='enviando' AND "
                    "campana_id=?", (campana_id,))

    def reintentar(self, campana_id, estados=("fallido",)):
        """Devuelve a la cola los que fallaron. Devuelve cuántos."""
        cursor = self._x(f"UPDATE destinatarios SET estado='pendiente', detalle='' WHERE campana_id=? AND estado IN "
                         f"({', '.join('?' * len(estados))})", (campana_id, *estados))
        return cursor.rowcount

    def quitar_pendientes_excluidos(self, campana_id):
        """Saca de la cola a los que se agregaron a «No contactar» después de crear la campaña."""
        cursor = self._x("DELETE FROM destinatarios WHERE campana_id=? AND estado='pendiente' AND numero IN "
                         "(SELECT numero FROM exclusiones)", (campana_id,))
        return cursor.rowcount

    # ── No contactar ──

    def exclusiones(self, buscar=None):
        if buscar:
            return self._q("SELECT * FROM exclusiones WHERE numero LIKE ? OR motivo LIKE ? ORDER BY fecha DESC",
                           (f"%{buscar}%", f"%{buscar}%"))
        return self._q("SELECT * FROM exclusiones ORDER BY fecha DESC")

    def excluidos(self):
        return {f["numero"] for f in self._q("SELECT numero FROM exclusiones")}

    def excluir(self, numeros, motivo=""):
        """Agrega números a «No contactar». Devuelve cuántos eran nuevos."""
        antes = self._valor("SELECT COUNT(*) FROM exclusiones")
        fecha = fh_texto(ahora())
        with self._candado:
            self._con.executemany("INSERT OR IGNORE INTO exclusiones (numero, motivo, fecha) VALUES (?, ?, ?)",
                                  [(n, motivo, fecha) for n in numeros])
            self._con.commit()
        return self._valor("SELECT COUNT(*) FROM exclusiones") - antes

    def quitar_exclusion(self, numero):
        self._x("DELETE FROM exclusiones WHERE numero=?", (numero,))

    # ── Registro de actividad ──

    def anotar(self, texto, campana_id=None, telefono="", nivel="info"):
        self._x("INSERT INTO registro (fecha, campana_id, telefono, nivel, texto) VALUES (?, ?, ?, ?, ?)",
                (fh_texto(ahora()), campana_id, telefono or "", nivel, texto))

    def registro(self, campana_id=None, limite=300):
        if campana_id is None:
            filas = self._q("SELECT * FROM registro ORDER BY id DESC LIMIT ?", (limite,))
        else:
            filas = self._q("SELECT * FROM registro WHERE campana_id=? ORDER BY id DESC LIMIT ?", (campana_id, limite))
        return list(reversed(filas))

    def limpiar_registro(self, dias=60):
        self._x("DELETE FROM registro WHERE fecha<?", (fh_texto(ahora() - timedelta(days=dias)),))
