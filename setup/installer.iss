; Built by setup/build.bat. Installs for this Windows user only, so no administrator is needed.
#ifndef Source
  #define Source "..\build\dist\BitaqaDesk"
#endif
#ifndef Out
  #define Out "..\build"
#endif
#define Version "1.2.0"

[Setup]
AppId={{7B1E0F52-3C0B-4C55-9C6B-6B1D5B9E7A31}
AppName=Bitaqa Desk
AppVersion={#Version}
AppPublisher=A7medAmine
DefaultDirName={localappdata}\Programs\Bitaqa Desk
PrivilegesRequired=lowest
DisableProgramGroupPage=yes
DisableDirPage=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
AppMutex=BitaqaDeskRunning
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
SetupIconFile=..\web\icon.ico
UninstallDisplayIcon={app}\BitaqaDesk.exe
OutputDir={#Out}
OutputBaseFilename=BitaqaDesk-Setup-{#Version}

[Tasks]
Name: desktop; Description: "Put an icon on the desktop"
Name: startup; Description: "Start with Windows (it stays locked until you type the password)"; Flags: unchecked

[InstallDelete]
Type: filesandordirs; Name: "{app}\_internal"
Type: filesandordirs; Name: "{app}\extension"

[Files]
Source: "{#Source}\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion
Source: "..\extension\*"; DestDir: "{app}\extension"; Flags: recursesubdirs ignoreversion
Source: "..\usb-phone.bat"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{userprograms}\Bitaqa Desk"; Filename: "{app}\BitaqaDesk.exe"
Name: "{userprograms}\Bitaqa Desk - phone by USB"; Filename: "{app}\usb-phone.bat"
Name: "{userdesktop}\Bitaqa Desk"; Filename: "{app}\BitaqaDesk.exe"; Tasks: desktop
Name: "{userstartup}\Bitaqa Desk"; Filename: "{app}\BitaqaDesk.exe"; Parameters: "--quiet"; Tasks: startup

[Run]
Filename: "{app}\BitaqaDesk.exe"; Description: "Open Bitaqa Desk"; Flags: nowait postinstall skipifsilent

[Messages]
ConfirmUninstall=Remove %1 from this PC?%n%nYour customers are NOT deleted. They stay in the folder AppData\Local\Bitaqa Desk.
