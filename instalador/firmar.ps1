# Firma digital (Authenticode) de EnviaPro. Sin firma, Windows desconfia del programa: el "Control inteligente de
# aplicaciones" de Windows 11 (Smart App Control) lo bloquea ("Imagen incorrecta ... Estado del error 0xc0e90002"),
# SmartScreen avisa al instalar y algunos antivirus y directivas de empresa lo frenan.
#
# La usan build_windows.ps1 (todos los .exe, .dll y .pyd del paquete y del cliente de Flet) e Inno Setup (instalador y
# desinstalador). Se activa con UNA de estas variables de entorno:
#   ENVIAPRO_FIRMA_HUELLA   huella SHA1 de un certificado instalado en Windows (token USB o almacen del usuario)
#   ENVIAPRO_FIRMA_PFX      ruta de un archivo .pfx; su contrasena va en ENVIAPRO_FIRMA_CLAVE
#   ENVIAPRO_FIRMA_ARGS     argumentos propios de signtool, por ejemplo para Trusted Signing de Azure:
#                           /dlib "C:\...\Azure.CodeSigning.Dlib.dll" /dmdf "C:\...\metadata.json"
# Opcional: ENVIAPRO_FIRMA_SELLO, servidor de sello de tiempo (por defecto http://timestamp.digicert.com; "ninguno"
# para no sellar, y entonces la firma deja de valer cuando vence el certificado).
#
# El certificado tiene que ser de firma de codigo y de una autoridad que Windows reconozca (OV, EV o Trusted Signing).
# Uno autofirmado sirve para probar este script, pero Windows no lo acepta.
#
# Usa signtool (Windows SDK) si esta instalado; si no, Set-AuthenticodeSignature (mas lento, sin ENVIAPRO_FIRMA_ARGS).
#
#   powershell -ExecutionPolicy Bypass -File instalador\firmar.ps1 archivo.exe otra.dll ...

param([Parameter(ValueFromRemainingArguments = $true)][string[]]$Archivos)

$ErrorActionPreference = "Stop"
$archivos = @($Archivos | Where-Object { $_ })
if ($archivos.Count -eq 0) { exit 0 }

$huella = ("$env:ENVIAPRO_FIRMA_HUELLA" -replace '[^0-9A-Fa-f]', '').ToUpper()
$pfx = "$env:ENVIAPRO_FIRMA_PFX".Trim()
$clave = "$env:ENVIAPRO_FIRMA_CLAVE"
$extra = "$env:ENVIAPRO_FIRMA_ARGS".Trim()
$sello = "$env:ENVIAPRO_FIRMA_SELLO".Trim()
if (-not $sello) { $sello = "http://timestamp.digicert.com" }
if ($sello -eq "ninguno") { $sello = "" }
if (-not ($huella -or $pfx -or $extra)) {
    throw "Falta el certificado: define ENVIAPRO_FIRMA_HUELLA, ENVIAPRO_FIRMA_PFX o ENVIAPRO_FIRMA_ARGS."
}
if ($pfx -and -not $huella -and -not $extra -and -not (Test-Path $pfx)) { throw "No existe el certificado $pfx." }

function Buscar-Signtool {
    $enRuta = Get-Command signtool.exe -ErrorAction SilentlyContinue
    if ($enRuta) { return $enRuta.Source }
    $kits = "${env:ProgramFiles(x86)}\Windows Kits\10\bin"
    if (-not (Test-Path $kits)) { return $null }
    $hallado = Get-ChildItem $kits -Recurse -Filter signtool.exe -ErrorAction SilentlyContinue |
        Where-Object { $_.Directory.Name -eq "x64" } | Sort-Object FullName -Descending | Select-Object -First 1
    if ($hallado) { return $hallado.FullName }
    return $null
}

$signtool = Buscar-Signtool
if ($signtool) {
    $base = @("sign", "/fd", "SHA256")
    if ($sello) { $base += @("/tr", $sello, "/td", "SHA256") }
    if ($extra) {
        $base += @([regex]::Matches($extra, '"[^"]*"|\S+') | ForEach-Object { $_.Value.Trim('"') })
    } elseif ($huella) {
        $base += @("/sha1", $huella)
        if (-not (Test-Path "Cert:\CurrentUser\My\$huella") -and (Test-Path "Cert:\LocalMachine\My\$huella")) {
            $base += "/sm"
        }
    } else {
        $base += @("/f", $pfx)
        if ($clave) { $base += @("/p", $clave) }
    }
    # De a 40 archivos por llamada: la linea de comandos de Windows tiene un limite.
    for ($i = 0; $i -lt $archivos.Count; $i += 40) {
        $lote = $archivos[$i..([Math]::Min($i + 39, $archivos.Count - 1))]
        $ErrorActionPreference = "Continue"          # signtool escribe en stderr: que no corte antes de leer el codigo
        $salida = & $signtool @base @lote 2>&1 | ForEach-Object { "$_" }
        $codigo = $LASTEXITCODE
        $ErrorActionPreference = "Stop"
        if ($codigo -ne 0) {
            $salida | Where-Object { $_ -notmatch "^\s*$" } | Out-Host
            throw "signtool no pudo firmar (codigo $codigo)."
        }
    }
} else {
    if ($extra) { throw "ENVIAPRO_FIRMA_ARGS necesita signtool: instala el Windows SDK (winget install Microsoft.WindowsSDK.10.0.26100)." }
    if ($huella) {
        $cert = Get-ChildItem "Cert:\CurrentUser\My\$huella", "Cert:\LocalMachine\My\$huella" -ErrorAction SilentlyContinue |
            Select-Object -First 1
        if (-not $cert) { throw "No se encontro el certificado $huella en el almacen de Windows." }
    } else {
        $cert = New-Object System.Security.Cryptography.X509Certificates.X509Certificate2($pfx, $clave)
    }
    if (-not $cert.HasPrivateKey) { throw "El certificado no trae su clave privada: no sirve para firmar." }
    foreach ($archivo in $archivos) {
        $parametros = @{ FilePath = $archivo; Certificate = $cert; HashAlgorithm = "SHA256" }
        if ($sello) { $parametros.TimestampServer = $sello }
        $firma = Set-AuthenticodeSignature @parametros
        if (-not $firma.SignerCertificate -or $firma.SignerCertificate.Thumbprint -ne $cert.Thumbprint) {
            throw "No se pudo firmar ${archivo}: $($firma.StatusMessage)"
        }
    }
}
exit 0
