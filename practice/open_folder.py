"""Only for a computer of GitHub:  python practice/open_folder.py "<folder with Code.exe>"
"Make a folder ... and open it in VS Code", with the real Visual Studio Code and the real file explorer."""
import pathlib, subprocess, sys, tempfile, time
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from skyagent import apps, winapi

code = next(pathlib.Path(sys.argv[1]).glob("**/Code.exe"))
link = pathlib.Path.home() / "AppData/Roaming/Microsoft/Windows/Start Menu/Programs/Visual Studio Code.lnk"
subprocess.run(["powershell", "-NoProfile", "-Command", f"$s=(New-Object -ComObject WScript.Shell).CreateShortcut('{link}');$s.TargetPath='{code}';$s.Save()"], check=True)
index = apps.AppIndex(pathlib.Path(tempfile.mkdtemp()) / "index.json")
for _ in range(20):
    index.refresh()
    if index.find("visual studio code"): break
    time.sleep(3)
print("in the Start menu:", index.find("visual studio code"))
good = []
for name, program in (("maple shelf", ""), ("maple app", "vs code")):
    folder = pathlib.Path(tempfile.mkdtemp()) / name; folder.mkdir()
    hwnd, title = apps.show_folder(index, folder, program), ""
    for _ in range(30):
        title = next((w.title for w in winapi.app_windows() if name in w.title), "")
        if title: break
        time.sleep(1)
    good.append(bool(title)); print("OK  " if title else "FAIL", f"open the folder “{name}” in {program or 'the file explorer'} |", title or [w.title for w in winapi.app_windows()], "| window", hwnd)
print(f"{sum(good)}/{len(good)}"); sys.exit(not all(good))
