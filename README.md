# EnvíaPro — envíos masivos de WhatsApp y Telegram desde tus propias cuentas

Programa de escritorio para Windows hecho con [Flet](https://flet.dev) 1.0.5 (Python + Flutter), con la misma
estructura que InventaPro: un motor sin interfaz (`src/nucleo`) y la interfaz de escritorio (`src/interfaz`).
Envía desde tres tipos de cuenta, que se pueden combinar en una misma campaña:

- **Teléfonos Android** controlados por ADB (cable USB o WiFi), que escriben en su propio WhatsApp como una persona.
- **WhatsApp vinculado con QR**, como un dispositivo más (igual que WhatsApp Web), sin teléfono conectado a la PC.
- **Telegram vinculado con QR**, con las credenciales propias de quien lo usa.

Cada cuenta envía a un ritmo humano y con límites que la cuidan de una restricción; las respuestas se leen y quien
responde «NO» deja de recibir mensajes. Reemplaza a `control_telefono.py` (carpeta «mensajes masivos») y puede
importar su configuración. Todo se guarda en el equipo (SQLite).

## Funciones

**Primer arranque guiado**
- Descarga ADB del sitio oficial de Android (sin permisos de administrador ni tocar el PATH), o usa uno existente.
- Explica cómo activar la depuración USB y **detecta el teléfono en cuanto se conecta**; opcional: pasarlo a WiFi.
- Elige WhatsApp o WhatsApp Business, el país (para completar el código de los números) y el nivel de protección.
- Quien solo usará cuentas vinculadas con QR o Telegram puede saltarse ADB y el paso del teléfono.
- Puede traer los teléfonos, saludos, cierres y números pendientes del programa anterior.

**Campañas en 4 pasos**
1. **Contactos**: Excel, CSV o TXT, o pegar los números. Se limpian, se completan con el código del país y se
   quitan repetidos, inválidos, los de la lista «No contactar» y quienes ya recibieron un mensaje hace poco.
2. **Mensaje**: con `{nombre}`, saludo y cierre al azar, variantes `{hola|buenas}`, texto para darse de baja e
   imagen opcional. Vista previa de cómo llega, revisión de riesgos (enlaces, mayúsculas, saludo doble…) y envío de
   prueba a tu propio número.
3. **Cuentas y protección**: el canal (WhatsApp o Telegram), qué cuentas envían, el nivel de protección y el
   tiempo estimado.
4. **Revisar e iniciar**: chequeo de cada cuenta (teléfono en línea, WhatsApp instalado y teclado ADB; o sesión
   vinculada y conectada) y del texto para darse de baja.
- **Envío en vivo**, un hilo por cuenta: cada tarjeta muestra el paso en que va (Buscar → Pausa → Escribir →
  Enviar), a quién le escribe, la cuenta regresiva de la pausa y cómo salió el último mensaje. Pausar, reanudar y
  detener; la barra lateral muestra el avance desde cualquier pantalla.
- Mientras envía, la PC no se suspende. Al terminar: resumen (enviados, no enviados, sin la app, respondieron,
  duración), sonido y la ventana al frente.
- Lista de destinatarios con filtros (también «Respondieron»), quién leyó el mensaje (cuentas QR y Telegram), la
  respuesta de cada uno, registro de actividad, reintento de fallidos y exportación a Excel.

**Protección contra bloqueos**
- Tres niveles (Muy seguro, por defecto; Equilibrado; Rápido) o valores propios: pausas al azar entre mensajes,
  descansos largos cada cierto número de envíos y **límites por hora y por día para cada cuenta** (cada una puede
  tener además su propio límite diario).
- **Calentamiento** automático de toda cuenta nueva: 15 mensajes el primer día y 10 más cada día durante 14 días.
- Escribe como una persona: busca el número, abre el chat, espera y escribe al ritmo elegido (Natural, Ágil,
  Instantáneo o letras por segundo a medida); cada mensaje sale distinto. En Ajustes › WhatsApp se ve cómo se reparte
  el tiempo de cada mensaje y cuántos salen por hora.
- **Horario de envío** (y domingos sí o no): fuera de horario la campaña espera sola.
- Los números sin WhatsApp (o sin Telegram) cuentan para los límites y llevan su pausa. Si tras 20 intentos más
  del 30 % no tiene la app, el envío se pausa y avisa: la lista probablemente es vieja o comprada.
- Si restringen una cuenta, la saca del envío 48 horas (4 días si se repite en un mes, 7 desde la tercera), detiene
  todo el envío (por defecto) y al volver la calienta de nuevo.
- En las cuentas QR: comprueba el número, espera la pausa, muestra «escribiendo…» unos segundos y envía; respeta
  las esperas que pida la plataforma (FloodWait de Telegram) y detecta los bloqueos temporales.
- **No contactar**: quien pide no recibir más mensajes nunca vuelve a recibirlos, en ninguna campaña.

**Respuestas y bajas**
- El texto para darse de baja viene activado. Las respuestas se leen solas: al momento en las cuentas QR y
  Telegram, y en los teléfonos desde las notificaciones y la lista de chats (sin tocar la pantalla).
- Quien responde «NO», «BAJA», «STOP», «no me escriban más»… pasa solo a «No contactar» y sale de las campañas
  pendientes. Las palabras se ajustan en Ajustes › Respuestas y bajas; «no me llegó el precio» no cuenta.
- Solo se guardan las respuestas de números a los que se les escribió desde EnvíaPro (no los chats personales).
- Vista «Respuestas y bajas» con todas las respuestas, «Dar de baja» a mano y exportación a Excel.

**Cuentas**
- «Agregar cuenta»: un teléfono por cable, WhatsApp con QR (o con un código de 8 letras, sin escanear) o Telegram
  con QR (y la contraseña de dos pasos si la tiene). La cuenta toma sola el nombre y el número de su perfil.
- Resumen arriba (conectadas, enviando, lo que aún se puede enviar hoy, respuestas y bajas) y una tarjeta por cuenta
  con su tipo, conexión, enviados hoy frente al límite, calentamiento, restricción y lo que está haciendo si envía.
  Filtros por tipo, mensaje de prueba, límite propio, volver a vincular y «Cerrar sesión y quitar» (cierra la
  sesión también en el teléfono y borra sus archivos).
- **Ver pantalla** del teléfono dentro del programa (tocar, atrás, inicio) y scrcpy opcional para verlo en grande.
- «Preparar» revisa WhatsApp, instala el teclado ADB y deja el teléfono listo.
- Por cable, por IP o sin cable con la «Depuración inalámbrica» (código de vinculación, Android 11+). Los teléfonos
  con IP conocida se vuelven a conectar solos; los del programa anterior se traen con su IP.

**Más**
- Inicio con lo enviado hoy, cuentas conectadas, capacidad disponible, respuestas, campañas en curso y avisos
  (sesiones cerradas o suspendidas, restricciones, baja desactivada…).
- Tema claro u oscuro y color principal a elección. Guías de uso en cada pantalla (menú **Ayuda**).
- Atajos: Ctrl+N nueva campaña · F11 pantalla completa.

> **Uso responsable.** Envía solo a personas que te conocen o aceptaron recibir tus mensajes, e incluye siempre la
> forma de darse de baja. Ninguna protección garantiza que WhatsApp no restrinja un número: los reportes por spam
> son la causa principal de los bloqueos.

## Estructura

```
src/main.py                Punto de entrada (ventana, instancia única, modo web para pruebas)
src/nucleo/                Motor sin interfaz
  config.py                Rutas, niveles de protección, ajustes por defecto
  basedatos.py             SQLite: cuentas, campañas, destinatarios, respuestas, registro, «No contactar», ajustes
                           (migra sola las bases de versiones anteriores)
  adb.py                   Comandos ADB: dispositivos, pantalla, toques, teclado, capturas
  whatsapp.py              Abrir el chat, escribir, adjuntar y enviar; detectar «sin WhatsApp» y restricciones
  dispositivos.py          Estado de cada cuenta (teléfonos y sesiones), preparar, WiFi, leer respuestas
  sesiones.py              Cuentas vinculadas con QR: gestor de sesiones y el remitente que las usa en el motor
  wa_web.py                Sesión de WhatsApp vinculada (neonize / whatsmeow)
  telegram.py              Sesión de Telegram vinculada (Telethon)
  bajas.py                 Detectar «NO», «BAJA»… en las respuestas y dar de baja
  campanas.py              Motor de envío (un hilo por cuenta) y eventos para la interfaz
  proteccion.py            Pausas, límites, calentamiento, horario, riesgo y estimación de tiempo
  mensajes.py              Plantillas, variantes, saludo y cierre al azar, revisión de riesgos
  numeros.py               Limpieza de números y lectura de listas (Excel, CSV, TXT)
  reportes.py              Exportación a Excel/CSV e importación del programa anterior
  herramientas.py          Descarga de ADB, scrcpy
  sistema.py               Registro de eventos; detectar bloqueos de Windows (Control inteligente de
                           aplicaciones) y explicarlos
src/interfaz/              Interfaz Flet: app, shell, bienvenida, inicio, campanas, nueva (asistente de 4 pasos),
                           detalle (envío en vivo), telefonos (Cuentas: teléfonos y vinculación con QR),
                           contactos (Respuestas y «No contactar»), ajustes, estilo, componentes
  guia.py                  Guías de uso: textos de cada paso y el resaltado (las vistas marcan sus partes con
                           estilo.zona)
src/assets/                Ícono (lo dibuja arte/generar_icono.py) y ADBKeyboard.apk
tests/                     Pruebas del motor y de la interfaz (pytest, con un ADB simulado)
scripts/demo.py            Carpeta de datos de demostración (2 teléfonos, 3 campañas)
scripts/capturas.py        Recorre la app en el navegador (Edge) y guarda capturas
instalador/                Inno Setup (EnviaPro.iss), imágenes del asistente y firma digital (firmar.ps1,
                           cliente_flet.py)
```

## Desarrollo

```powershell
uv venv .venv --python 3.12
uv pip install --python .venv\Scripts\python.exe -e ".[dev]"
.venv\Scripts\python.exe -m pytest                 # 120 pruebas
.venv\Scripts\python.exe src\main.py               # abre la app (datos reales en %LOCALAPPDATA%\EnviaPro)
```

O doble clic en `Abrir EnviaPro.bat` (como el «Abrir control.bat» del programa anterior).

Para probar sin tocar los datos reales, usa otra carpeta con `ENVIAPRO_DATOS`:

```powershell
.venv\Scripts\python.exe scripts\demo.py C:\temp\demo
$env:ENVIAPRO_DATOS = "C:\temp\demo"; .venv\Scripts\python.exe src\main.py
```

Sin un Android a mano, `$env:ENVIAPRO_SIMULAR = "1"` usa dos teléfonos simulados (`src/nucleo/simulador.py`) que
hacen el envío completo en pantalla, y las cuentas QR nuevas se vinculan con una sesión simulada (el QR se «escanea»
solo a los pocos segundos; los números que terminan en 7 responden «NO»): sirve para desarrollar y para mostrar el
programa.

Probar en el navegador: `$env:ENVIAPRO_WEB = "8570"; .venv\Scripts\python.exe src\main.py` y abrir
http://127.0.0.1:8570 (o `scripts\capturas.py` para capturas automáticas).

## Compilar para Windows

```powershell
winget install JRSoftware.InnoSetup                               # una sola vez
powershell -ExecutionPolicy Bypass -File build_windows.ps1         # instalador y portable en dist\
```

El script corre las pruebas, dibuja las imágenes del instalador y empaqueta con `flet pack`. El instalador se
instala sin permisos de administrador y, al desinstalar, conserva los datos salvo doble confirmación.

### Firma digital

Sin firma de código, Windows SmartScreen avisa al instalar («Más información › Ejecutar de todas formas») y, peor,
los equipos con Windows 11 que tienen activado el **Control inteligente de aplicaciones** (Smart App Control)
bloquean el programa: sale «Imagen incorrecta … `geolocator_windows_plugin.dll` … Estado del error 0xc0e90002» y la
ventana no abre. El cliente de escritorio de Flet y varias bibliotecas no traen firma propia.

- El instalador sin firma detecta ese control activado y lo avisa antes de instalar.
- Si la ventana no llega a abrirse, EnvíaPro explica por qué y cómo desactivarlo (Seguridad de Windows › Control de
  aplicaciones y navegador › Configuración del Control inteligente de aplicaciones), y lo anota en `eventos.log`.
- La solución de fondo es firmar. Con un certificado de firma de código de una autoridad reconocida (OV, EV o
  Trusted Signing de Azure), `build_windows.ps1` firma los `.exe`, `.dll` y `.pyd` del paquete, el cliente de Flet
  por dentro, el instalador y el desinstalador:

```powershell
$env:ENVIAPRO_FIRMA_HUELLA = "<huella SHA1>"               # certificado instalado en Windows (o token USB)
# o: $env:ENVIAPRO_FIRMA_PFX = "C:\ruta\cert.pfx"; $env:ENVIAPRO_FIRMA_CLAVE = "<contraseña>"
# o: $env:ENVIAPRO_FIRMA_ARGS = '/dlib "...\Azure.CodeSigning.Dlib.dll" /dmdf "...\metadata.json"'
powershell -ExecutionPolicy Bypass -File build_windows.ps1 -Formato instalador
```

Los detalles están en `instalador\firmar.ps1`. El portable solo se firma por fuera (se descomprime en una carpeta
temporal al abrirse): para equipos con el Control inteligente de aplicaciones, el instalador.

## Cuentas vinculadas con QR y Telegram

- **WhatsApp**: «Agregar cuenta › WhatsApp con QR» y escanear desde WhatsApp › Dispositivos vinculados (o «Vincular
  con el número de teléfono» y escribir el código). Cuenta como uno de los 4 dispositivos vinculados; el teléfono
  tiene que conectarse a internet al menos una vez cada 14 días para que la sesión no caduque.
- **Telegram**: necesita un `api_id` y un `api_hash` propios (gratis, en my.telegram.org › API development tools);
  se piden la primera vez o en Ajustes › Cuentas QR y Telegram. Luego se escanea el QR desde Telegram › Ajustes ›
  Dispositivos › Vincular escritorio. Telegram limita mucho escribir a desconocidos: si la cuenta queda limitada
  (PeerFlood), se marca como restringida.
- Las sesiones se guardan en `%LOCALAPPDATA%\EnviaPro\sesiones`: quien tenga esos archivos puede usar las cuentas.
  «Cerrar sesión y quitar» las cierra también en el servidor. neonize deja su archivo abierto hasta que el
  programa se cierra; los que quedan sueltos se borran al siguiente arranque.
- Bibliotecas: [neonize](https://github.com/krypton-byte/neonize) (whatsmeow, trae una DLL nativa) y
  [Telethon](https://github.com/LonamiWebs/Telethon). `build_windows.ps1` las empaqueta con `--collect-all`.
- Vincular una cuenta con un programa externo no está permitido por los términos de WhatsApp: el riesgo de
  restricción existe igual que con los teléfonos. Para volumen alto con contactos que aceptaron, la vía oficial es
  la WhatsApp Business Platform (Cloud API).

## Teléfonos

- Android con **depuración USB** activada (Ajustes › Acerca del teléfono › tocar 7 veces «Número de compilación»;
  luego Opciones de desarrollador › Depuración USB). En Xiaomi activa también «Depuración USB (ajustes de
  seguridad)».
- Cable de **datos** (no solo de carga) y aceptar «Permitir siempre desde esta computadora».
- Para WiFi: teléfono y PC en la misma red; «Activar WiFi» en la tarjeta del teléfono y luego se puede desconectar
  el cable.
- Deja el teléfono desbloqueado, con la pantalla encendida y cargando durante el envío.
