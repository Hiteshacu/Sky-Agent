"""Designing real objects:  python practice/design_things.py case holder hook mug stand   (needs the task AI; SKY_MODEL as in hidden.py)

--fixed: with answers of our own instead of an AI. --blender: with the real Blender, whose window is shown and photographed.
The pages about the phone are a small web of our own (web.py). Each result is judged from the files for the printer, by checks that
know nothing of the plan: how large it is, where one can look through, what fits into it.
"""
import json, os, struct, sys, tempfile, time, zipfile, re
from pathlib import Path
sys.path[:0] = [str(Path(__file__).resolve().parent.parent), str(Path(__file__).resolve().parent)]
import numpy as np
from manifold3d import Manifold, Mesh
from skyagent import agent as A, apps, design, product, solid, taskbrain, workshop
from skyagent.config import Settings
from skyagent.inputs import Control
import web
from design_answers import FIXED
WORK = Path(os.environ.get("SKY_WORK") or tempfile.mkdtemp(prefix="sky-design-"))
workshop.home = lambda: WORK
web.stand_in(web.SIZES)
FIX, BLENDER = "--fixed" in sys.argv, "--blender" in sys.argv
if BLENDER and sys.platform == "win32" and not (os.environ.get("GITHUB_ACTIONS") or os.environ.get("SKY_REAL")):
    sys.exit("this ends every Blender on the computer; set SKY_REAL=1 where nobody works")
if not BLENDER: design.blender = lambda: ""


class Thing:
    """The finished object, read from the files."""

    def __init__(self, folder):
        self.folder, self.parts = folder, []
        for p in sorted(folder.glob("*.stl")):
            raw = p.read_bytes(); n = struct.unpack_from("<I", raw, 80)[0]
            t = np.frombuffer(raw, dtype=[("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")], count=n, offset=84)["v"].reshape(-1, 3)
            points, at = np.unique(np.round(t, 4), axis=0, return_inverse=True)
            m = Mesh(points.astype("f4"), at.reshape(-1, 3).astype("u4")); m.merge(); self.parts.append((p.stem, Manifold(m)))
        self.all = solid._all(m for _, m in self.parts)
        assert not self.all.is_empty(), "the files hold no closed solid"
        self.size = solid.extent(self.all); self.low = self.all.bounding_box()[:3]; self.pieces = len(self.all.decompose())
    def through(self, axis):
        """mm² that one can look through, inside its outline, along one direction, as single openings."""
        turn = {"x": (0, -90, 0), "y": (90, 0, 0), "z": (0, 0, 0)}[axis]
        flat = self.all.rotate(turn).project(); open_ = sorted((c.area() for c in (flat.hull() - flat).decompose() if c.area() > 1), reverse=True)
        outer = sorted((abs(area(p)) for p in flat.to_polygons() if area(p) < 0), reverse=True)  # holes run the other way round
        return outer if outer or not open_ else []
    def hollow(self): return self.all.hull().volume() - self.all.volume()
    def rooms(self, z):
        """How many closed-in rooms a cut at this height shows, and how large they are."""
        return sorted((abs(area(p)) for p in self.all.slice(self.low[2] + z).to_polygons() if area(p) < 0), reverse=True)
    def stands(self):
        p, f = solid.corners(self.all); t = p[f]; v = np.einsum("ij,ij->i", t[:, 0], np.cross(t[:, 1], t[:, 2])); c = (t.sum(1) / 4 * v[:, None]).sum(0) / v.sum()
        foot = p[p[:, 2] < self.low[2] + 0.3][:, :2]; hull = Manifold.hull_points(np.concatenate([np.c_[foot, np.zeros(len(foot))], np.c_[foot, np.ones(len(foot))]]))
        return bool(hull.volume() > 0 and hull.winding_number([(c[0], c[1], 0.5)])[0]) if len(foot) > 2 else False
    def colours(self): return re.findall(r'displaycolor="(#\w{6})', zipfile.ZipFile(next(self.folder.glob("*.3mf"))).read("3D/3dmodel.model").decode())


def area(p): x, y = np.asarray(p)[:, 0], np.asarray(p)[:, 1]; return float((x * np.roll(y, -1) - np.roll(x, -1) * y).sum() / 2)
def near(a, b, by=0.05): return all(abs(x - y) <= by for x, y in zip(sorted(a), sorted(b)))
def placed(t):
    """How far the camera opening is from the nearer end, and is the wall open in the middle of the other end, where the socket is?"""
    m = t.all if t.size[1] > t.size[0] else t.all.rotate((0, 0, 90)); b = m.bounding_box(); holes = [np.asarray(p) for p in m.project().to_polygons() if area(p) < 0]
    if not holes: return {"camera from the end": -1, "socket open": False}
    big = max(holes, key=lambda p: abs(area(p))); top, bottom = b[4] - big[:, 1].max(), big[:, 1].min() - b[1]; x = (b[0] + b[3]) / 2
    end = b[1] if top < bottom else b[4]; plug = [(Manifold.cube((8, 12, 2.4), True).translate((x, end, z)) ^ m).volume() < 0.5 for z in np.arange(b[2] + 2.5, b[5] - 2.5, 0.3)]
    return {"camera from the end": round(float(min(top, bottom)), 1), "socket open": any(plug)}
def case(t, r):
    h, w, d = 149.7, 71.9, 8.7; long, wide, deep = sorted(t.size, reverse=True)
    phone = Manifold.batch_hull([Manifold.cylinder(d - 0.2, 13.5, -1, 64, True).translate((x * (w / 2 - 13.5), y * (h / 2 - 13.5), 0)) for x in (1, -1) for y in (1, -1)]); lies = t.size[1] == long
    phone = phone if lies else phone.rotate((0, 0, 90)); b = t.all.bounding_box(); fits = False
    for z in np.arange(b[2], b[5], 0.2):  # is there a place in it where the phone goes?
        fits = fits or (phone.translate(((b[0] + b[3]) / 2, (b[1] + b[4]) / 2, z + d / 2)) ^ t.all).volume() < 0.5 and z + d <= b[5] + 1
    camera = t.through("z"); right = placed(t)
    corners = min((Manifold.cube((9, 9, 2), True).translate((x, y, b[2] + z)) ^ t.all).volume() for x in (b[0] + 5, b[3] - 5) for y in (b[1] + 5, b[4] - 5) for z in (4, 7)); right["corners closed"] = corners > 8  # a square room in a round shell has slits there
    return {**right, "size": [round(x, 1) for x in t.size], "fits": bool(fits), "camera": [round(c) for c in camera[:3]], "ok": bool(fits and corners > 8 and h + 1 < long < h + 12 and w + 1 < wide < w + 12 and d < deep < d + 9 and camera and 1800 < camera[0] < 4500 and t.pieces == 1 and 2 < right["camera from the end"] < 11 and right["socket open"])}
def holder(t, r): rooms = [a for a in t.rooms(60) if a > 100]; return {"size": [round(x, 2) for x in t.size], "rooms": [round(a) for a in rooms], "ok": near(t.size, (80, 80, 100)) and len(rooms) == 4 and min(rooms) > 0.5 * max(rooms) and t.pieces == 1 and t.stands()}
def hook(t, r):
    holes = [[a for a in t.through(x) if 15 < a < 26] for x in "xyz"]; return {"size": [round(x, 1) for x in t.size], "holes": [[round(a, 1) for a in h] for h in holes], "ok": any(abs(x - 40) < 0.05 for x in t.size) and any(len(h) == 2 for h in holes) and t.pieces == 1}
def mug(t, r):
    room = [a for a in t.rooms(45) if a > 1000]; return {"size": [round(x, 1) for x in t.size], "inside": [round(a) for a in room], "genus": max(m.genus() for _, m in t.parts), "parts": len(t.parts), "wide": (wide := round(solid.extent(t.all.slice(t.low[2] + 4).hull().extrude(1) if hasattr(t.all.slice(1), "extrude") else t.all)[1], 1)), "ok": abs(wide - 80) < 1 and abs(t.size[2] - 90) < 1.6 and len(room) == 1 and any(abs(x - 80) < 6 for x in t.size[:2]) and any(m.genus() >= 1 for _, m in t.parts)}
def leans(t):
    """Is there a place where a phone (75 x 12 x 150 mm) stands on something and leans back against something, 5 to 35 degrees?"""
    phone = Manifold.cube((74.6, 11.8, 150)).translate((-37.3, -11.8, 0)); b = t.all.bounding_box(); mid = t.all.translate(tuple(-(b[i] + b[i + 3]) / 2 for i in range(2)) + (-b[2],))
    for turned in (mid.rotate((0, 0, a)) for a in (0, 90, 180, 270)):
        for angle in range(6, 36, 3):
            tilted = phone.rotate((-angle, 0, 0))
            for y in np.arange(-60, 61, 3.0):
                for z in np.arange(1, 41, 2.0):
                    at = tilted.translate((0, float(y), float(z)))
                    if (at ^ turned).volume() < 1 and (at.translate((0, 0, -3)) ^ turned).volume() > 5 and (h := (at.translate((0, 4, 0)) ^ turned)).volume() > 50 and h.bounding_box()[5] - z > 40: return angle
    return 0
def stand(t, r): a = leans(t); return {"size": [round(x, 1) for x in t.size], "stands": t.stands(), "the phone leans by": a, "ok": t.stands() and t.pieces == 1 and 40 < max(t.size) < 260 and a > 0}
def thick(t, r): rooms = t.rooms(60); return {"size": [round(x, 2) for x in t.size], "rooms": [round(a) for a in rooms], "ok": near(t.size, (80, 80, 100)) and len(rooms) == 4 and abs(solid.thinnest(t.all)[0] - 3) < 0.05}
def red(t, r): return {"colours": t.colours(), "ok": bool(t.colours()) and t.colours()[0].lower() == "#dc2626" and thick(t, r)["ok"]}
T = {
    "case": [("please design the back cover of Maple Phone 8 Pro", case)],
    "ask": [("please design the phone case", case)],
    "holder": [("make a pen holder 80 x 80 x 100 mm with 4 compartments", holder), ("make the walls 3 mm thick", thick), ("make it red", red)],
    "hook": [("design a wall hook 40 mm wide with two screw holes of 5 mm to hang up a bag", hook)],
    "mug": [("open Blender and design a mug 90 mm high and 80 mm wide with a handle and the name Maple on it", mug)],
    "stand": [("design a stand for my phone, it is 75 mm wide and 12 mm thick in its case", stand)],
}


class Host:
    def confirm(self, *a): return True
    def ask(self, q): print("     ? " + q[:200], flush=True); return "Maple Phone 8 Pro"
    def status(self, text, *_): print(f"     . {time.time() - began:5.0f} s " + str(text)[:330].replace("\n", " / "), flush=True)
    def own_window(self, h): return False
    def target_window(self): return 0
    def __getattr__(self, _): return lambda *a, **k: None


class Fixed:
    title, online = "fixed answers", False
    def __init__(self, answers): self.answers = list(answers)
    def decide(self, messages, form, stop, most=0, deep=False): return self.answers.pop(0)


def photos(name, seconds=22):
    """What the window of the real Blender shows while the parts come one by one."""
    from skyagent import winapi
    import subprocess
    if sys.platform != "win32": return
    from PIL import ImageGrab
    Path("pictures").mkdir(exist_ok=True); ends = time.time() + seconds; n = 0
    while time.time() < ends: ImageGrab.grab().save(f"pictures/{name}-{n}.png"); n += 1; time.sleep(3.5)
    told = Path(tempfile.gettempdir()) / "sky-blender.txt"; print("     Blender says:", told.read_text(encoding="utf-8", errors="replace")[-1500:].replace("\n", " / ") if told.exists() else "nothing", flush=True)
    print("     all windows:", [(w.process, w.title[:50]) for w in winapi.app_windows()], subprocess.run(["tasklist", "/FI", "IMAGENAME eq blender.exe", "/V", "/FO", "CSV", "/NH"], capture_output=True, text=True).stdout.strip()[:300], flush=True)
    print("     windows:", [w.title[:60] for w in winapi.app_windows() if "blender" in w.process.lower()], flush=True)
    subprocess.run(["taskkill", "/F", "/IM", "blender.exe"], capture_output=True)  # only on a computer that nobody works on


if os.environ.get("SKY_TRACE"):
    real = taskbrain.TaskBrain.decide
    def decide(self, messages, form, stop, most=260, deep=False):
        b = time.time(); a = real(self, messages, form, stop, most, deep)
        with open(os.environ["SKY_TRACE"], "a", encoding="utf-8") as f: f.write(json.dumps({"seconds": round(time.time() - b, 1), "shown": messages[-1]["content"], "answer": a}, ensure_ascii=False) + "\n")
        return a
    taskbrain.TaskBrain.decide = decide
good = total = 0
for name in [x for x in sys.argv[1:] if x in T] or T:
    s = Settings(local_model=os.environ.get("SKY_MODEL", "")); a = A.Agent(s, Host()); a.mind.save = lambda: None
    if FIX: fixed = Fixed(FIXED[name]); a._task_brain = lambda fixed=fixed: fixed
    if not BLENDER: a._open_it = lambda path: ""
    for task, judge in T[name]:
        began = time.time(); total += 1; a.mode = "drive"; a._request = task; own = a._design_wish(task)
        if own is None: print("FAIL", name, "| not understood as a design:", task, flush=True); continue
        try: r = a._design(own, Control(), [])
        except Exception as e:
            print("FAIL", name, "|", type(e).__name__, str(e)[:300], flush=True)
            if FIX: raise
            continue
        took = time.time() - began
        if BLENDER: photos(f"{name}-{T[name].index((task, judge))}")
        try: found = judge(Thing(a._designed.folder), r)
        except Exception as e: found = {"ok": False, "why": f"{type(e).__name__}: {e}"[:200]}
        ok = bool(r and r.success and found["ok"] and (not BLENDER or sys.platform != "win32" or "Blender shows" in r.summary)); good += ok
        print("OK  " if ok else "FAIL", name, "|", task, "|", (r.summary if r else "None").replace("\n", " / ")[:1100], "| judge:", found, f"| {took:.0f} s", flush=True)
print(f"{good}/{total}"); print("files in", WORK); sys.exit(good != total)
