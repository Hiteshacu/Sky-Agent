"""Running a pupil's code, as the pages for practising do it."""
import os, pathlib, subprocess, sys, tempfile


def run_python(code,tests=""):
    """What a page for practising does on its own computer: run the code, then its tests. In an empty folder, a few seconds, without the keys of this PC."""
    with tempfile.TemporaryDirectory(prefix="sky-run-") as d:
        f=pathlib.Path(d)/"main.py"; f.write_text(code+"\n"+tests,encoding="utf-8")
        env={k:v for k,v in os.environ.items() if k in ("PATH","SYSTEMROOT","TEMP","TMP")}|{"PYTHONIOENCODING":"utf-8"}
        try: p=subprocess.run([sys.executable,"-I","-B",str(f)],cwd=d,env=env,capture_output=True,text=True,encoding="utf-8",errors="replace",timeout=10); return {"out":p.stdout[-4000:],"err":p.stderr.replace(str(f),"main.py")[-4000:]}
        except subprocess.TimeoutExpired: return {"out":"","err":"Time limit exceeded"}
