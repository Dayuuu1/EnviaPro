import os
import sys
import tempfile

# Los datos de las pruebas nunca tocan la carpeta real del programa.
os.environ["ENVIAPRO_DATOS"] = tempfile.mkdtemp(prefix="ep-pruebas-")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

import pytest  # noqa: E402

from nucleo.basedatos import BaseDatos  # noqa: E402
from nucleo.dispositivos import Estado  # noqa: E402


@pytest.fixture
def db(tmp_path):
    base = BaseDatos(str(tmp_path / "enviapro.db"))
    # Sin esperas ni horario: las pruebas corren al instante a cualquier hora.
    base.guardar_ajustes(espera_min=0, espera_max=0, horario_activo=False, descanso_cada_min=1000,
                         descanso_cada_max=1000, limite_dia=1000, limite_hora=1000, configurado=True)
    yield base
    base.cerrar()


class DispositivosFalsos:
    """Teléfonos «conectados» sin ADB: el motor usa un remitente falso."""

    def __init__(self, db, ids):
        self.db = db
        self.ids = ids
        self.adb = None

    def listos(self, canal=None):
        return [Estado(self.db.telefono(i), f"SERIE{i}", "USB", "listo") for i in self.ids]

    def serial_de(self, telefono_id):
        return f"SERIE{telefono_id}" if telefono_id in self.ids else None


class RemitenteFalso:
    """Envía al instante. `guion` decide qué pasa con cada número: una excepción o «enviado»."""

    def __init__(self, guion=None, registro=None, demora=0.0):
        self.guion = guion or {}
        self.registro = registro if registro is not None else []
        self.demora = demora

    def enviar(self, numero, texto, modo="humano", espera=0, imagen=None):
        import time
        if self.demora:
            time.sleep(self.demora)
        resultado = self.guion.get(numero)
        if isinstance(resultado, Exception):
            raise resultado
        self.registro.append((numero, texto))
        return "enviado"


@pytest.fixture
def telefonos(db):
    return [db.guardar_telefono({"nombre": "Moto #1", "modelo": "moto g77", "hw": "AAA", "usb": "SERIE1"}),
            db.guardar_telefono({"nombre": "Huawei #1", "modelo": "JDY-LX3", "hw": "BBB", "ip": "192.168.1.20"})]
