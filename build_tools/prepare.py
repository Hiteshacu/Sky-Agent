"""Makes the icon, the version details and the installer script from product.json."""

import json
import sys
import uuid
from pathlib import Path

here = Path(__file__).parent
sys.path.insert(0, str(here.parent))
from skyagent import look, product  # noqa: E402

look.symbol(512).save(here / "icon.ico", sizes=[(s, s) for s in (16, 24, 32, 48, 64, 128, 256)])

numbers = ", ".join([*product.VERSION.split("."), "0"])
rows = {"FileDescription": product.NAME, "ProductName": product.NAME, "FileVersion": product.VERSION, "ProductVersion": product.VERSION}
strings = ", ".join(f"StringStruct({k!r}, {v!r})" for k, v in rows.items())
(here / "version.txt").write_text(
    f"VSVersionInfo(ffi=FixedFileInfo(filevers=({numbers}), prodvers=({numbers})), kids=[StringFileInfo([StringTable('040904B0', "
    f"[{strings}])]), VarFileInfo([VarStruct('Translation', [1033, 1200])])])", encoding="utf-8")
folder = "".join(c for c in product.NAME if c.isalnum() or c in " -_").strip()  # as in product.data_dir
exe = "".join(c for c in product.NAME if c.isalnum()) or "App"
app_id = uuid.uuid5(uuid.NAMESPACE_DNS, exe.lower() + ".windows.app")  # stays the same, so updates replace the old version
(here / "installer.iss").write_text(f"""; Made by prepare.py; changes here are overwritten.
[Setup]
AppId={{{{{app_id}}}
AppName={product.NAME}
AppVersion={product.VERSION}
DefaultDirName={{autopf}}\\{product.NAME}
PrivilegesRequired=lowest
DisableProgramGroupPage=yes
DisableDirPage=yes
OutputDir=..\\dist
OutputBaseFilename={exe}-Setup-{product.VERSION}
SetupIconFile=icon.ico
UninstallDisplayIcon={{app}}\\{exe}.exe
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
Source: "..\\dist\\app\\*"; Excludes: "\\{exe}.exe"; DestDir: "{{app}}"; Flags: recursesubdirs ignoreversion
; last, so that the new program never starts with half of its parts
Source: "..\\dist\\app\\{exe}.exe"; DestDir: "{{app}}"; Flags: ignoreversion
[Icons]
Name: "{{autoprograms}}\\{product.NAME}"; Filename: "{{app}}\\{exe}.exe"
Name: "{{autodesktop}}\\{product.NAME}"; Filename: "{{app}}\\{exe}.exe"; Tasks: desktop
Name: "{{userstartup}}\\{product.NAME}"; Filename: "{{app}}\\{exe}.exe"; Tasks: startup
[InstallDelete]
; only the notes about the versions of parts; two of them for one part would be confusing
Type: filesandordirs; Name: "{{app}}\\_internal\\*.dist-info"
[UninstallDelete]
; the downloaded AI and speech recognition; settings, notes and reports stay
Type: filesandordirs; Name: "{{localappdata}}\\{folder}\\ai"
Type: filesandordirs; Name: "{{localappdata}}\\{folder}\\speech"
Type: filesandordirs; Name: "{{localappdata}}\\{folder}\\updates"
[Run]
Filename: "{{app}}\\{exe}.exe"; Flags: nowait; Check: StartsNow
Filename: "{{app}}\\{exe}.exe"; Description: "Start {product.NAME}"; Flags: nowait postinstall skipifsilent
[Code]
// An update that the program started itself (skyagent/updates.py): /UPDATE=1, and /AGAIN=<its path> if it shall be started again.
var
  Done: Boolean;
  Mark: LongWord;

function MakeMark(Security: LongWord; Owned: LongWord; Name: String): LongWord;
external 'CreateMutexW@kernel32.dll stdcall';
function CloseMark(Handle: LongWord): LongWord;
external 'CloseHandle@kernel32.dll stdcall';

// The program leaves at once if it sees this mark. So it has to be gone before the program is started, not only when the installer ends.
procedure Ready;
begin
  if Mark <> 0 then
    CloseMark(Mark);
  Mark := 0;
end;

function StartsAgain: Boolean;
begin
  Result := ExpandConstant('{{param:AGAIN|}}') <> '';
end;

// The user wanted to start the program while it was being replaced (guard._being_replaced): it starts when that is over.
function Wanted: String;
begin
  Result := ExpandConstant('{{localappdata}}\\{folder}\\updates\\again');
end;

function StartsNow: Boolean;
begin
  Result := StartsAgain or FileExists(Wanted);
  DeleteFile(Wanted);
  Ready;
end;

function InitializeSetup: Boolean;
var
  I: Integer;
begin
  if ExpandConstant('{{param:UPDATE|0}}') = '1' then
  begin
    if CheckForMutexes('Local\\{exe}-setup') then  // one is at it already
    begin
      if StartsAgain then
        SaveStringToFile(Wanted, '1', False);
      Done := True;
      Result := False;
      exit;
    end;
    Mark := MakeMark(0, 0, 'Local\\{exe}-setup');
    DeleteFile(Wanted);
    for I := 1 to 300 do  // the program is just ending: up to a minute
    begin
      if not CheckForMutexes('Local\\{exe}-runs') then
        break;
      Sleep(200);
    end;
    Sleep(500);
  end;
  Result := True;
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep = ssPostInstall then
    Done := True;
end;

procedure DeinitializeSetup;
var
  Code: Integer;
begin
  Ready;
  if StartsAgain and not Done then  // it did not work: go on with the old one
    Exec(ExpandConstant('{{param:AGAIN|}}'), '', '', SW_SHOWNORMAL, ewNoWait, Code);
end;
""", encoding="utf-8")
print(exe)
