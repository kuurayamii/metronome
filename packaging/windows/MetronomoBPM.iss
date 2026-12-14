; Instalador de Windows (Inno Setup 6.3 o superior: https://jrsoftware.org/isinfo.php).
;
; Empaqueta dist\MetronomoBPM\ (salida de PyInstaller). Lo normal es usar construir.ps1, que hace
; los dos pasos. A mano, desde la raíz del repositorio:
;
;     iscc /DAppVersion=0.1.0 packaging\windows\MetronomoBPM.iss
;
; Resultado: dist\MetronomoBPM-Setup-<versión>.exe
;
; Se instala por usuario (%LOCALAPPDATA%\Programs) sin pedir permisos de administrador; el
; asistente deja elegir instalarlo para todos. Desinstalar no borra los ajustes ni la biblioteca de
; BPM, que están en los directorios de usuario (platformdirs).

#ifndef AppVersion
  #error Falta la versión: compila con iscc /DAppVersion=X.Y.Z (construir.ps1 la toma de pyproject.toml)
#endif

#define AppName "Metrónomo BPM"
#define AppExe "MetronomoBPM.exe"
#define Raiz AddBackslash(SourcePath) + "..\.."

[Setup]
; El AppId identifica la app entre versiones: no lo cambies o las actualizaciones se instalarán aparte.
AppId={{C72ED12A-FEA0-48B9-982B-90EB75E35786}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher=kuurayamii
AppPublisherURL=https://github.com/kuurayamii/metronome
DefaultDirName={autopf}\MetronomoBPM
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir={#Raiz}\dist
OutputBaseFilename=MetronomoBPM-Setup-{#AppVersion}
SetupIconFile={#Raiz}\packaging\icono\icono.ico
UninstallDisplayIcon={app}\{#AppExe}
UninstallDisplayName={#AppName}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes

[Languages]
Name: "es"; MessagesFile: "compiler:Languages\Spanish.isl"

[Tasks]
Name: "escritorio"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
; Reemplaza la carpeta entera en cada actualización para no dejar librerías de versiones anteriores.
Source: "{#Raiz}\dist\MetronomoBPM\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[InstallDelete]
Type: filesandordirs; Name: "{app}\_internal"

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppExe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; Tasks: escritorio

[Run]
Filename: "{app}\{#AppExe}"; Description: "{cm:LaunchProgram,{#AppName}}"; Flags: nowait postinstall skipifsilent
