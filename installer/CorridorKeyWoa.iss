; Installer CorridorKey Woa (per utente, nessun permesso di amministratore).
; Compilato da build_installer.ps1. Python incluso; il resto si scarica al primo avvio.
#define AppName "CorridorKey Woa"
#ifndef AppVersion
  #define AppVersion "1.0.0"
#endif
#define Src ".."

[Setup]
AppId={{6E3B8C51-2A7F-4C5E-9E0B-3C2F0A7B1D44}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher=Woa Studio
DefaultDirName={localappdata}\Programs\CorridorKeyWoa
DisableDirPage=yes
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir={#Src}\dist
OutputBaseFilename=CorridorKeyWoa_Setup_{#AppVersion}
SetupIconFile={#Src}\app\assets\icon.ico
UninstallDisplayIcon={app}\app\assets\icon.ico
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
CloseApplications=yes

[Languages]
Name: "it"; MessagesFile: "compiler:Languages\Italian.isl"

[Files]
Source: "{#Src}\build\pyx\python\*"; DestDir: "{app}\python"; Flags: recursesubdirs ignoreversion createallsubdirs
Source: "{#Src}\app\*"; DestDir: "{app}\app"; Excludes: "__pycache__,*.pyc,icon.png"; Flags: recursesubdirs ignoreversion createallsubdirs
Source: "{#Src}\LICENSE"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#Src}\README.md"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{userdesktop}\{#AppName}"; Filename: "{app}\python\pythonw.exe"; Parameters: """{app}\app\launch.pyw"""; WorkingDir: "{app}"; IconFilename: "{app}\app\assets\icon.ico"
Name: "{userprograms}\{#AppName}"; Filename: "{app}\python\pythonw.exe"; Parameters: """{app}\app\launch.pyw"""; WorkingDir: "{app}"; IconFilename: "{app}\app\assets\icon.ico"

[Run]
Filename: "{app}\python\pythonw.exe"; Parameters: """{app}\app\launch.pyw"""; WorkingDir: "{app}"; Description: "Avvia {#AppName} e completa l'installazione (scarica circa 9 GB)"; Flags: postinstall nowait skipifsilent

[UninstallDelete]
Type: filesandordirs; Name: "{app}\runtime"
Type: filesandordirs; Name: "{app}\python"
Type: filesandordirs; Name: "{app}\app"
