; Instalador de EnvíaPro (Inno Setup 6). Lo compila build_windows.ps1, que pasa rutas y versión con /D:
;   ISCC.exe /DVersion=1.0.0 /DCarpeta=...\EnviaPro /DIcono=...\icon.ico /DSalida=...\dist EnviaPro.iss
;
; - Se instala para el usuario actual (sin permisos de administrador) en %LOCALAPPDATA%\Programs\EnviaPro;
;   el asistente permite elegir «para todos los usuarios».
; - Si el programa está abierto (mutex EnviaPro-Abierto) pide cerrarlo antes de actualizar o desinstalar.
; - Al desinstalar NO borra los datos (campañas, teléfonos, lista «No contactar») salvo que se confirme dos veces.
; - Con /DFirmado (build_windows.ps1 con certificado) firma el instalador y el desinstalador con la herramienta
;   «firma» que le pasa /Sfirma=... Sin firma, avisa si el «Control inteligente de aplicaciones» de Windows está
;   activado: ese equipo bloquearía el programa al abrirlo («Imagen incorrecta … 0xc0e90002»).

#ifndef Version
  #define Version "1.0.0"
#endif
#ifndef Carpeta
  #error Falta /DCarpeta (la carpeta con EnviaPro.exe que arma flet pack --onedir)
#endif
#ifndef Salida
  #define Salida "..\dist"
#endif
#ifndef Editor
  #define Editor "Dev_Dayuuu"
#endif

#define Nombre "EnvíaPro"
#define Id "EnviaPro"
#define Exe "EnviaPro.exe"

[Setup]
AppId={{B03BC455-1295-4853-A1A0-380EE7B02400}
AppName={#Nombre}
AppVersion={#Version}
AppVerName={#Nombre} {#Version}
AppPublisher={#Editor}
AppCopyright=(c) 2026 {#Editor}
VersionInfoVersion={#Version}.0
VersionInfoCompany={#Editor}
VersionInfoDescription=Instalador de {#Id}
VersionInfoProductName={#Id}
DefaultDirName={autopf}\{#Id}
DefaultGroupName={#Nombre}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
WizardStyle=modern
WizardSizePercent=110
#ifdef Icono
SetupIconFile={#Icono}
#endif
#ifdef ImagenGrande
WizardImageFile={#ImagenGrande}
#endif
#ifdef ImagenChica
WizardSmallImageFile={#ImagenChica}
#endif
UninstallDisplayIcon={app}\{#Exe}
UninstallDisplayName={#Nombre}
OutputDir={#Salida}
OutputBaseFilename={#Id}-{#Version}-instalador
Compression=lzma2/ultra64
SolidCompression=yes
LZMAUseSeparateProcess=yes
AppMutex=EnviaPro-Abierto
CloseApplications=yes
RestartApplications=no
ShowLanguageDialog=no
#ifdef Firmado
SignTool=firma
SignedUninstaller=yes
#endif

[Languages]
Name: "es"; MessagesFile: "compiler:Languages\Spanish.isl"

[CustomMessages]
es.TareaEscritorio=Crear un acceso directo en el escritorio
es.GrupoAccesos=Accesos directos:
es.AbrirAhora=Abrir EnvíaPro
es.Consejo=Al abrirlo por primera vez, EnvíaPro le guía para agregar sus cuentas: WhatsApp vinculado con código QR, Telegram o un teléfono Android conectado por cable USB.
es.ControlInteligente=Este equipo tiene activado el «Control inteligente de aplicaciones» de Windows.%n%nEsta versión de EnvíaPro no tiene firma digital, así que Windows bloqueará partes del programa y la ventana no se abrirá.%n%nPara usarlo aquí, desactívelo en Seguridad de Windows › Control de aplicaciones y navegador › Configuración del Control inteligente de aplicaciones. Puede instalar ahora y desactivarlo después.%n%n¿Desea continuar con la instalación?
es.BorrarDatos=¿Borrar también los datos de EnvíaPro de este equipo (campañas, teléfonos, lista «No contactar», ajustes y herramientas descargadas)?%n%nElija «No» para conservarlos (recomendado).
es.BorrarDatos2=Los datos se borrarán de forma definitiva, incluida la lista «No contactar». ¿Desea continuar?

[Tasks]
Name: "escritorio"; Description: "{cm:TareaEscritorio}"; GroupDescription: "{cm:GrupoAccesos}"

[Files]
Source: "{#Carpeta}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[InstallDelete]
; Una actualización no mezcla librerías nuevas con restos de la versión anterior.
Type: filesandordirs; Name: "{app}\_internal"

[Icons]
Name: "{autoprograms}\{#Nombre}"; Filename: "{app}\{#Exe}"; Comment: "Envíos masivos de WhatsApp y Telegram"
Name: "{autodesktop}\{#Nombre}"; Filename: "{app}\{#Exe}"; Tasks: escritorio

[Run]
Filename: "{app}\{#Exe}"; Description: "{cm:AbrirAhora}"; Flags: nowait postinstall skipifsilent

[Code]
#ifndef Firmado
// 1 = el Control inteligente de aplicaciones bloquea lo que no tiene firma (0 = apagado, 2 = solo evaluando).
function InitializeSetup(): Boolean;
var
  Estado: Cardinal;
begin
  Result := True;
  if RegQueryDWordValue(HKLM64, 'SYSTEM\CurrentControlSet\Control\CI\Policy', 'VerifiedAndReputablePolicyState', Estado) and (Estado = 1) then
    Result := SuppressibleMsgBox(CustomMessage('ControlInteligente'), mbError, MB_YESNO, IDYES) = IDYES;
end;
#endif

procedure CurPageChanged(CurPageID: Integer);
begin
  if CurPageID = wpFinished then
    WizardForm.FinishedLabel.Caption := WizardForm.FinishedLabel.Caption + #13#10#13#10 + CustomMessage('Consejo');
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  Datos, Adb: String;
  Codigo: Integer;
begin
  if CurUninstallStep = usPostUninstall then
  begin
    Datos := ExpandConstant('{localappdata}\{#Id}');
    if DirExists(Datos) and not UninstallSilent then
      if MsgBox(CustomMessage('BorrarDatos'), mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then
        if MsgBox(CustomMessage('BorrarDatos2'), mbError, MB_YESNO or MB_DEFBUTTON2) = IDYES then
        begin
          // El servidor de ADB descargado queda abierto y bloquearía su carpeta.
          Adb := Datos + '\herramientas\platform-tools\adb.exe';
          if FileExists(Adb) then
            Exec(Adb, 'kill-server', '', SW_HIDE, ewWaitUntilTerminated, Codigo);
          DelTree(Datos, True, True, True);
        end;
  end;
end;
