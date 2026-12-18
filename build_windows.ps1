# Compila EnviaPro para Windows: instalador y/o .exe portable.
#
#   powershell -ExecutionPolicy Bypass -File build_windows.ps1                       # los dos
#   powershell -ExecutionPolicy Bypass -File build_windows.ps1 -Formato instalador   # solo el instalador
#   powershell -ExecutionPolicy Bypass -File build_windows.ps1 -Formato portable     # solo el .exe portable
#
# Usa `flet pack` (PyInstaller + el cliente de escritorio de Flet): no hace falta Visual Studio.
# Requisitos (una sola vez):
#   uv pip install --python .venv\Scripts\python.exe -e ".[dev]"
#   winget install JRSoftware.InnoSetup        (para el instalador)
# Sale en dist\:
#   EnviaPro-<version>-instalador.exe   se instala en %LOCALAPPDATA%\Programs\EnviaPro con accesos directos
#                                        y desinstalador.
#   EnviaPro-<version>.exe              portable: un solo archivo que se descomprime cada vez que se abre.
#
# ADB no va dentro del programa: el asistente del primer arranque lo descarga del sitio oficial de Android.
#
# Firma digital: con un certificado configurado (ver instalador\firmar.ps1) se firman todos los .exe, .dll y .pyd,
# el cliente de Flet, el instalador y el desinstalador. Sin firma, Windows 11 con el "Control inteligente de
# aplicaciones" activado bloquea el programa ("Imagen incorrecta ... 0xc0e90002"); el instalador lo avisa.
# El portable solo puede firmarse por fuera (se descomprime en una carpeta temporal): para esos equipos, el instalador.

param([ValidateSet("ambos", "instalador", "portable")][string]$Formato = "ambos")

$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
$raiz = $PSScriptRoot
$env:PYTHONUTF8 = "1"
$python = "$raiz\.venv\Scripts\python.exe"

$version = (Select-String -Path "$raiz\src\nucleo\config.py" -Pattern '^APP_VERSION = "(.+)"').Matches[0].Groups[1].Value
$editor = (Select-String -Path "$raiz\src\nucleo\config.py" -Pattern '^EDITOR = "(.+)"').Matches[0].Groups[1].Value
$firmador = "$raiz\instalador\firmar.ps1"
$firmar = [bool]("$env:ENVIAPRO_FIRMA_HUELLA$env:ENVIAPRO_FIRMA_PFX$env:ENVIAPRO_FIRMA_ARGS".Trim())
Write-Host "== EnviaPro $version para Windows ($Formato) ==" -ForegroundColor Cyan
if (-not $firmar) {
    Write-Host "   Sin firma digital: en equipos con el Control inteligente de aplicaciones activado no abrira." -ForegroundColor Yellow
    Write-Host "   Para firmar, configura un certificado (ver instalador\firmar.ps1)." -ForegroundColor Yellow
}

# 0. Las pruebas tienen que pasar antes de compilar.
& $python -m pytest -q "$raiz\tests" | Out-Host
if ($LASTEXITCODE -ne 0) { throw "Hay pruebas que fallan: no se compila." }

$iscc = $null
if ($Formato -ne "portable") {
    $iscc = @("$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe", "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
              "$env:ProgramFiles\Inno Setup 6\ISCC.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1
    if (-not $iscc) { throw "Falta Inno Setup 6 para el instalador: winget install JRSoftware.InnoSetup" }
}

# flet pack borra build y dist de donde se ejecuta: se trabaja en una carpeta aparte.
$trabajo = "$raiz\build\windows"
Remove-Item -Recurse -Force $trabajo -ErrorAction SilentlyContinue
New-Item -ItemType Directory -Force $trabajo | Out-Null
New-Item -ItemType Directory -Force "$raiz\dist" | Out-Null
Set-Location $trabajo

# 1. Icono e imagenes del asistente de instalacion.
if (-not (Test-Path "$raiz\src\assets\icon.ico")) { & $python "$raiz\arte\generar_icono.py" | Out-Host }
& $python "$raiz\instalador\imagenes.py" "$trabajo\imagenes" | Out-Host
if ($LASTEXITCODE -ne 0) { throw "No se pudieron dibujar las imagenes del instalador." }

function Empaquetar([string]$destino, [bool]$carpeta) {
    $arranque = "import os, sys; os.environ.pop('PYTHONHOME', None); sys.argv[0] = 'flet'; " +
                "from flet.cli import main; sys.exit(main())"
    $argumentos = @("pack", "$raiz\src\main.py", "--yes", "--name", "EnviaPro", "--icon", "$raiz\src\assets\icon.ico",
                    "--add-data", "$raiz\src\assets;assets", "--distpath", $destino,
                    "--product-name", "EnviaPro", "--file-description", "EnviaPro - Envios masivos de WhatsApp y Telegram",
                    "--product-version", $version, "--file-version", "$version.0",
                    "--company-name", $editor, "--copyright", "(c) 2026 $editor")
    if ($carpeta) { $argumentos += "--onedir" }
    $argumentos += "--"
    $argumentos += @("--paths", "$raiz\src")
    # Cuentas vinculadas con QR: neonize trae su biblioteca nativa (neonize-windows-amd64.dll) y python-magic-bin
    # la suya (libmagic); Telethon carga partes de su API al usarlas. Sin esto el .exe no las encuentra.
    foreach ($paquete in "neonize", "magic", "telethon") {
        $argumentos += @("--collect-all", $paquete)
    }
    # Lo que solo sirve para desarrollar y probar (servidor web de Flet, pruebas): menos peso.
    foreach ($modulo in "flet_web", "fastapi", "uvicorn", "starlette", "pydantic", "pydantic_core", "watchfiles",
                        "playwright", "pytest", "_pytest", "tkinter") {
        $argumentos += @("--exclude-module", $modulo)
    }
    & $python -c $arranque @argumentos | Out-Host
    if ($LASTEXITCODE -ne 0) { throw "flet pack fallo (codigo $LASTEXITCODE)." }
}

function Sin-Firma([string]$carpeta) {
    # Los .exe, .dll y .pyd sin una firma valida (los de Python y Microsoft ya vienen firmados).
    @(Get-ChildItem $carpeta -Recurse -File -Include *.exe, *.dll, *.pyd |
        Where-Object { (Get-AuthenticodeSignature $_.FullName).Status -ne "Valid" } | ForEach-Object { $_.FullName })
}

function Firmar-Carpeta([string]$carpeta) {
    # El cliente de Flet va comprimido dentro del paquete: se saca, se firma por dentro y se vuelve a comprimir.
    $zip = Get-ChildItem $carpeta -Recurse -File -Filter "flet-windows.zip" | Select-Object -First 1
    if (-not $zip) { throw "No se encontro el cliente de Flet (flet-windows.zip) en $carpeta." }
    $cliente = "$trabajo\cliente-flet"
    & $python "$raiz\instalador\cliente_flet.py" extraer $zip.FullName $cliente | Out-Host
    if ($LASTEXITCODE -ne 0) { throw "No se pudo descomprimir el cliente de Flet." }
    $delCliente = Sin-Firma $cliente
    & $firmador @delCliente
    & $python "$raiz\instalador\cliente_flet.py" comprimir $zip.FullName $cliente | Out-Host
    if ($LASTEXITCODE -ne 0) { throw "No se pudo volver a comprimir el cliente de Flet." }
    Remove-Item -Recurse -Force $cliente
    $propios = Sin-Firma $carpeta
    & $firmador @propios
    $quedan = (Sin-Firma $carpeta).Count
    Write-Host ("   Firmados: {0} archivos del programa y {1} del cliente de Flet" -f $propios.Count, $delCliente.Count) -ForegroundColor Green
    if ($quedan) {
        Write-Host "   $quedan archivos firmados con un certificado que este equipo no reconoce (autofirmado?): Windows no lo aceptara." -ForegroundColor Yellow
    }
}

function Mostrar([string]$ruta) {
    Write-Host ("   {0} lista ({1:N1} MB)" -f (Split-Path $ruta -Leaf), ((Get-Item $ruta).Length / 1MB)) -ForegroundColor Green
}

if ($Formato -ne "instalador") {
    Write-Host "-- Portable (un solo archivo)" -ForegroundColor Cyan
    Empaquetar "salida" $false
    $exe = "$trabajo\salida\EnviaPro.exe"
    if (-not (Test-Path $exe)) { throw "No se encontro $exe." }
    if ($firmar) { & $firmador $exe }
    $destino = "$raiz\dist\EnviaPro-$version.exe"
    Copy-Item $exe $destino -Force
    Mostrar $destino
}

if ($Formato -ne "portable") {
    Write-Host "-- Instalador" -ForegroundColor Cyan
    Empaquetar "carpeta" $true
    $carpeta = "$trabajo\carpeta\EnviaPro"
    if (-not (Test-Path "$carpeta\EnviaPro.exe")) { throw "No se encontro $carpeta\EnviaPro.exe." }
    if ($firmar) { Firmar-Carpeta $carpeta }
    $definiciones = @("/DVersion=$version", "/DCarpeta=$carpeta", "/DSalida=$raiz\dist", "/DEditor=$editor",
                      "/DIcono=$raiz\src\assets\icon.ico", "/DImagenGrande=$trabajo\imagenes\asistente.png",
                      "/DImagenChica=$trabajo\imagenes\asistente-chica.png")
    if ($firmar) {
        # Inno Setup firma el instalador y el desinstalador con el mismo script ($q son comillas y $f el archivo).
        $definiciones += @("/DFirmado", ('/Sfirma=powershell.exe -NoProfile -ExecutionPolicy Bypass -File $q' + $firmador + '$q $f'))
    }
    & $iscc /Q @definiciones "$raiz\instalador\EnviaPro.iss" | Out-Host
    if ($LASTEXITCODE -ne 0) { throw "Inno Setup fallo (codigo $LASTEXITCODE)." }
    Mostrar "$raiz\dist\EnviaPro-$version-instalador.exe"
}

Set-Location $raiz
Write-Host "Listo: carpeta dist\" -ForegroundColor Green
