; Made by prepare.py; changes here are overwritten.
[Setup]
AppId={{4c1be167-1591-556e-8380-2934b1520a13}
AppName=Sky Agent
AppVersion=0.14.0
DefaultDirName={autopf}\Sky Agent
PrivilegesRequired=lowest
DisableProgramGroupPage=yes
DisableDirPage=yes
OutputDir=..\dist
OutputBaseFilename=SkyAgent-Setup-0.14.0
SetupIconFile=icon.ico
UninstallDisplayIcon={app}\SkyAgent.exe
Compression=lzma2/max
SolidCompression=yes
MinVersion=10.0.17763
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
CloseApplications=yes
WizardStyle=modern
[Tasks]
Name: desktop; Description: "Put an icon on the desktop"
Name: startup; Description: "Start when I sign in to Windows"; Flags: unchecked
[Files]
Source: "..\dist\app\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion
[Icons]
Name: "{autoprograms}\Sky Agent"; Filename: "{app}\SkyAgent.exe"
Name: "{autodesktop}\Sky Agent"; Filename: "{app}\SkyAgent.exe"; Tasks: desktop
Name: "{userstartup}\Sky Agent"; Filename: "{app}\SkyAgent.exe"; Tasks: startup
[UninstallDelete]
; the downloaded AI and speech recognition; settings, notes and reports stay
Type: filesandordirs; Name: "{localappdata}\Sky Agent\ai"
Type: filesandordirs; Name: "{localappdata}\Sky Agent\speech"
[Run]
Filename: "{app}\SkyAgent.exe"; Description: "Start Sky Agent"; Flags: nowait postinstall skipifsilent
