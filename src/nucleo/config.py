"""Constantes del producto, rutas de datos, niveles de protección y ajustes por defecto."""

import os
import sys

APP_NOMBRE = "EnvíaPro"
APP_ID = "EnviaPro"                 # nombre sin tildes para carpetas, archivos y el mutex
APP_DESCRIPCION = "Envíos masivos de WhatsApp desde tus teléfonos Android"
APP_VERSION = "1.1.0"
EDITOR = "Dev_Dayuuu"

# ── Rutas ──
# Los datos van en %LOCALAPPDATA%\EnviaPro. ENVIAPRO_DATOS permite usar otra carpeta (pruebas o demostraciones).
_BASE_LOCAL = os.environ.get("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), ".local", "share")
DATOS_DIR = os.environ.get("ENVIAPRO_DATOS") or os.path.join(_BASE_LOCAL, APP_ID)
BASE_DATOS = os.path.join(DATOS_DIR, "enviapro.db")
REGISTRO_PATH = os.path.join(DATOS_DIR, "eventos.log")
HERRAMIENTAS_DIR = os.path.join(DATOS_DIR, "herramientas")
DOCUMENTOS_DIR = os.path.join(os.path.expanduser("~"), "Documents", APP_ID)

# Archivos que viajan con el programa (ícono, teclado ADB). En el .exe quedan en sys._MEIPASS.
if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
    ASSETS_DIR = os.path.join(sys._MEIPASS, "assets")
else:
    ASSETS_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets")
ADBKB_APK = os.path.join(ASSETS_DIR, "ADBKeyboard.apk")

URL_PLATFORM_TOOLS = "https://dl.google.com/android/repository/platform-tools-latest-windows.zip"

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

RESTRICCION_HORAS = 24           # tras una restricción, el teléfono queda fuera de los envíos este tiempo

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
    # Protección
    "nivel": "equilibrado",
    **{k: NIVELES["equilibrado"][k] for k in CLAVES_NIVEL},
    "horario_activo": True, "hora_inicio": "08:00", "hora_fin": "20:00", "domingos": False,
    "detener_todo_si_restringe": True,
    "fallos_seguidos": 5,
    "no_repetir_dias": 7,                      # no volver a escribir a quien recibió un mensaje hace poco
    # Mensaje
    "variar": True,
    "saludos": SALUDOS,
    "cierres": CIERRES,
    "baja_activa": False,
    "baja_texto": "Si no deseas recibir más mensajes, responde NO.",
    # Herramientas
    "adb": "", "scrcpy": "",
    # Guías de uso
    "guias_vistas": [], "guias_automaticas": True,
}
