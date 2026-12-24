# Builds dist\<Name>-Setup-<version>.exe. Needs Python 3.13 and Inno Setup 6 (winget install JRSoftware.InnoSetup).
$ErrorActionPreference = "Stop"
$root = Split-Path $PSScriptRoot
$venv = "$root\.venv-build"
if (-not (Test-Path "$root\skyagent\product.json")) { Write-Warning "No skyagent\product.json: this will be the developer version, without the free trial and the account page (see LAUNCH.md)." }
if (-not (Test-Path "$venv\Scripts\python.exe")) {
    if ((& python --version 2>&1) -match "3\.13\.") { python -m venv $venv } else { py -3.13 -m venv $venv }
}
& "$venv\Scripts\python.exe" -m pip install -q --disable-pip-version-check -r "$root\requirements.txt" "pyinstaller==6.22.3"
if ($LASTEXITCODE) { throw "The build tools could not be installed" }
$env:SKY_EXE = & "$venv\Scripts\python.exe" "$PSScriptRoot\prepare.py"
if ($LASTEXITCODE) { throw "prepare.py failed" }
& "$venv\Scripts\python.exe" -m PyInstaller --noconfirm --log-level ERROR --distpath "$root\dist" --workpath "$root\dist\work" "$PSScriptRoot\sky.spec"
if ($LASTEXITCODE) { throw "PyInstaller failed" }
$iscc = "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe", "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe", "$env:ProgramFiles\Inno Setup 6\ISCC.exe" | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $iscc) { throw "Inno Setup 6 is missing: winget install JRSoftware.InnoSetup" }
& $iscc /Qp "$PSScriptRoot\installer.iss"
if ($LASTEXITCODE) { throw "The installer could not be made" }
Get-ChildItem "$root\dist\*Setup*.exe" | ForEach-Object { "{0}  {1:N1} MB" -f $_.FullName, ($_.Length / 1MB) }
