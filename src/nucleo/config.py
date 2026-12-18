"""Constantes del producto, rutas de datos, niveles de protección y ajustes por defecto."""

import os
import sys

APP_NOMBRE = "EnvíaPro"
APP_ID = "EnviaPro"                 # nombre sin tildes para carpetas, archivos y el mutex
APP_DESCRIPCION = "Envíos masivos por WhatsApp y Telegram desde tus cuentas"
APP_VERSION = "1.2.0"
EDITOR = "Dev_Dayuuu"

# ── Rutas ──
# Los datos van en %LOCALAPPDATA%\EnviaPro. ENVIAPRO_DATOS permite usar otra carpeta (pruebas o demostraciones).
_BASE_LOCAL = os.environ.get("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), ".local", "share")
DATOS_DIR = os.environ.get("ENVIAPRO_DATOS") or os.path.join(_BASE_LOCAL, APP_ID)
BASE_DATOS = os.path.join(DATOS_DIR, "enviapro.db")
REGISTRO_PATH = os.path.join(DATOS_DIR, "eventos.log")
HERRAMIENTAS_DIR = os.path.join(DATOS_DIR, "herramientas")
SESIONES_DIR = os.path.join(DATOS_DIR, "sesiones")    # cuentas vinculadas por QR (WhatsApp y Telegram)
DOCUMENTOS_DIR = os.path.join(os.path.expanduser("~"), "Documents", APP_ID)

# Archivos que viajan con el programa (ícono, teclado ADB). En el .exe quedan en sys._MEIPASS.
if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
    ASSETS_DIR = os.path.join(sys._MEIPASS, "assets")
else:
    ASSETS_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets")
ADBKB_APK = os.path.join(ASSETS_DIR, "ADBKeyboard.apk")

URL_PLATFORM_TOOLS = "https://dl.google.com/android/repository/platform-tools-latest-windows.zip"

# ── Cuentas y canales ──
# Una «cuenta» es por donde salen los mensajes: un teléfono Android (ADB), un WhatsApp vinculado con QR (como
# WhatsApp Web) o una cuenta de Telegram vinculada con QR. Todas se guardan en la tabla `telefonos`.
TIPOS_CUENTA = {
    "android": {"nombre": "Teléfono Android", "corto": "Android", "canal": "whatsapp", "icono": "PHONE_ANDROID",
                "descripcion": "WhatsApp en un teléfono conectado a esta PC por cable o por WiFi. Escribe como una "
                               "persona en la pantalla del teléfono."},
    "wa_qr": {"nombre": "WhatsApp con QR", "corto": "WhatsApp QR", "canal": "whatsapp", "icono": "QR_CODE_2",
              "descripcion": "Vincula tu WhatsApp escaneando un código QR, como WhatsApp Web. Sin cables ni teléfono "
                             "conectado a la PC: los mensajes salen de tu cuenta."},
    "telegram": {"nombre": "Telegram", "corto": "Telegram", "canal": "telegram", "icono": "SEND",
                 "descripcion": "Vincula tu cuenta de Telegram escaneando un código QR desde la app (Ajustes › "
                                "Dispositivos). Envía a números que tengan Telegram."},
}
CANALES = {
    "whatsapp": {"nombre": "WhatsApp", "sin_cuenta": "Sin WhatsApp", "icono": "CHAT"},
    "telegram": {"nombre": "Telegram", "sin_cuenta": "Sin Telegram", "icono": "SEND"},
}


def canal_de(tipo):
    """El canal («whatsapp» o «telegram») por el que envía un tipo de cuenta."""
    return (TIPOS_CUENTA.get(tipo or "android") or TIPOS_CUENTA["android"])["canal"]


# ── WhatsApp ──
WA_APPS = {
    "business": ("WhatsApp Business", "com.whatsapp.w4b"),
    "normal": ("WhatsApp", "com.whatsapp"),
}

MODOS = {
    "humano": ("Como una persona (recomendado)",
               "Busca el número dentro de WhatsApp y escribe el mensaje al ritmo que elijas (abajo), con "
               "pausas al azar. Es lo que menos llama la atención."),
    "enlace": ("Rápido por enlace",
               "Abre el chat con el mensaje ya escrito y toca Enviar. Es más rápido, pero todos los mensajes "
               "llegan de la misma forma: úsalo solo con pocos números."),
}

# ── Ritmo de escritura («Como una persona») ──
# WhatsApp solo ve cuánto tiempo aparece «escribiendo…», no cada tecla: el texto se escribe de a trozos a la
# velocidad elegida (mandar letra por letra por ADB cuesta ~0,2 s por letra y no lo hace más natural).
# velocidad: letras por segundo (mín, máx); trozo: palabra, frase o todo.
ESCRITURAS = {
    "natural": {"nombre": "Natural", "velocidad": (6, 10), "trozo": "palabra",
                "descripcion": "Palabra por palabra, como alguien que escribe rápido en el celular."},
    "agil": {"nombre": "Ágil", "velocidad": (15, 25), "trozo": "frase",
             "descripcion": "Por frases: se ve «escribiendo…» unos segundos y se envía. Recomendado."},
    "instantaneo": {"nombre": "Instantáneo", "velocidad": None, "trozo": "todo",
                    "descripcion": "Pega el mensaje completo de una vez. Lo más rápido, algo menos natural."},
    "personalizado": {"nombre": "Personalizado", "velocidad": None, "trozo": "palabra",
                      "descripcion": "Tú eliges cuántas letras por segundo."},
}

# ── Protección contra bloqueos ──
# Tiempos en segundos salvo los descansos (minutos). La «pausa» se espera con el chat abierto antes de escribir:
# así el ritmo se parece al de una persona que lee, piensa y responde.
NIVELES = {
    "seguro": {
        "nombre": "Muy seguro", "icono": "SHIELD", "riesgo": "mínimo",
        "descripcion": "Para números nuevos o que ya tuvieron una restricción. Pocos mensajes al día, con "
                       "pausas largas y descansos frecuentes.",
        "espera_min": 45, "espera_max": 120, "limite_dia": 80, "limite_hora": 20,
        "descanso_cada_min": 12, "descanso_cada_max": 20, "descanso_min": 10, "descanso_max": 20,
    },
    "equilibrado": {
        "nombre": "Equilibrado", "icono": "BALANCE", "riesgo": "bajo",
        "descripcion": "Lo recomendado para números con uso normal: un ritmo humano que avanza a buen paso.",
        "espera_min": 20, "espera_max": 60, "limite_dia": 150, "limite_hora": 35,
        "descanso_cada_min": 20, "descanso_cada_max": 30, "descanso_min": 5, "descanso_max": 12,
    },
    "rapido": {
        "nombre": "Rápido", "icono": "BOLT", "riesgo": "alto",
        "descripcion": "Solo para números antiguos, con buena reputación y contactos que te conocen. "
                       "Más mensajes por hora significa más riesgo de restricción.",
        "espera_min": 8, "espera_max": 25, "limite_dia": 300, "limite_hora": 70,
        "descanso_cada_min": 35, "descanso_cada_max": 50, "descanso_min": 3, "descanso_max": 6,
    },
}
CLAVES_NIVEL = ("espera_min", "espera_max", "limite_dia", "limite_hora", "descanso_cada_min", "descanso_cada_max",
                "descanso_min", "descanso_max")

# Calentamiento de números nuevos: el límite diario crece cada día hasta llegar al del nivel.
CALENTAMIENTO_DIAS = 14
CALENTAMIENTO_BASE = 15          # mensajes el primer día
CALENTAMIENTO_PASO = 10          # mensajes más por cada día que pasa

# Tras una restricción la cuenta queda fuera de los envíos y, al volver, calienta de nuevo desde cero. Cada restricción
# en menos de RESTRICCION_MEMORIA_DIAS alarga la espera: 48 h la primera, 4 días la segunda y 7 días desde la tercera.
RESTRICCION_HORAS = (48, 96, 168)
RESTRICCION_MEMORIA_DIAS = 30

# Lista dudosa: si muchos números de la lista no tienen la app, la lista es vieja o comprada, y esas listas traen
# reportes. Tras LISTA_DUDOSA_MINIMO intentos, si la proporción sin cuenta supera LISTA_DUDOSA_PROPORCION, el envío
# se pausa y avisa.
LISTA_DUDOSA_MINIMO = 20
LISTA_DUDOSA_PROPORCION = 0.30

# Respuestas que piden no recibir más mensajes (comparadas sin tildes ni signos, con todo el mensaje).
BAJA_PALABRAS = ["no", "baja", "stop", "parar", "para", "basta", "cancelar", "salir", "no gracias", "no más",
                 "unsubscribe", "eliminar", "borrar", "darme de baja", "dar de baja", "no me interesa"]

SALUDOS = [
    "Hola 👋", "Hola, ¿cómo estás?", "Hola, ¿qué tal?", "{saludo} 👋", "{saludo}, ¿cómo estás?",
    "{saludo}, espero que estés bien", "Hola, un gusto saludarte", "Hola, ¿cómo va todo?", "¡Hola! 😊",
    "Hola, espero que estés muy bien", "{saludo}, ¿todo bien?", "Qué tal, ¿cómo estás?", "Hola, saludos 🙌",
]
CIERRES = [
    "😊", "🙌", "👍", "✨", "🙏", "Saludos 👋", "¡Gracias! 🙏", "Quedo atento 👍", "Un abrazo 🤗",
    "Que tengas un buen día ☀️", "Cualquier consulta, escríbeme 📲", "¡Éxitos! ✨", "Saludos cordiales 🤝",
    "Estamos en contacto 📱", "Gracias por tu tiempo 🙏", "😊👍", "🙌✨",
]

COLORES_MARCA = ["#4F46E5", "#2563EB", "#0F766E", "#059669", "#7C3AED", "#DB2777", "#EA580C", "#0891B2"]

AJUSTES_DEFECTO = {
    "configurado": False,
    "tema": "light",
    "color": "#4F46E5",
    # WhatsApp
    "wa_app": "business",
    "pais": "51",
    "modo": "humano",
    "escritura": "agil",                      # ritmo de escritura (ESCRITURAS)
    "letras_seg_min": 8, "letras_seg_max": 14,  # solo con el ritmo «Personalizado»
    "carga_max": 12,                          # espera máxima a que abra el chat (s): sigue apenas está listo
    # Protección («Muy seguro» por defecto: lo prudente para escribir a quien no tiene guardado tu número)
    "nivel": "seguro",
    **{k: NIVELES["seguro"][k] for k in CLAVES_NIVEL},
    "horario_activo": True, "hora_inicio": "08:00", "hora_fin": "20:00", "domingos": False,
    "detener_todo_si_restringe": True,
    "fallos_seguidos": 5,
    "no_repetir_dias": 7,                      # no volver a escribir a quien recibió un mensaje hace poco
    "calentar_nuevos": True,                   # toda cuenta nueva empieza con el calentamiento
    "pausar_lista_dudosa": True,               # pausar si muchos números de la lista no tienen la app
    # Mensaje
    "variar": True,
    "saludos": SALUDOS,
    "cierres": CIERRES,
    "baja_activa": True,
    "baja_texto": "Si no deseas recibir más mensajes, responde NO.",
    "baja_auto": True,                         # leer las respuestas y pasar a «No contactar» a quien responde NO
    "baja_palabras": BAJA_PALABRAS,
    # Cuentas vinculadas con QR
    "qr_escribiendo": True,                    # mostrar «escribiendo…» al destinatario antes de cada mensaje
    "tg_api_id": "", "tg_api_hash": "",        # credenciales propias de Telegram (my.telegram.org)
    # Herramientas
    "adb": "", "scrcpy": "",
    # Guías de uso
    "guias_vistas": [], "guias_automaticas": True,
}
