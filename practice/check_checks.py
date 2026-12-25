"""Does Sky see whether a task is really done? 16 right endings and 16 false ones (the wrong day, one thing missing, not saved).
  SKY_ONLINE=nvidia python practice/check_checks.py [quick|think] [ai] [part of a name]      without SKY_ONLINE: the model in Ollama
It runs Sky's own last look (tasker._check) and does nothing on the screen; "ai": without what the program proves by itself.
The endings are in checks.json, all from made-up pages. A false ending that passes is the worst mistake: Sky would say "done"."""
import concurrent.futures, contextlib, json, os, pathlib, re, sys, time, types

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from skyagent import proof, providers, tasker, taskbrain  # noqa: E402
from skyagent.config import Settings  # noqa: E402

ONLINE, WORDS = os.environ.get("SKY_ONLINE", ""), ("quick", "think", "ai")
ONLY = [a for a in sys.argv[1:] if a not in WORDS]
CASES = [c for c in json.loads(pathlib.Path(__file__).with_name("checks.json").read_text("utf-8")) if not ONLY or any(o in c["name"] for o in ONLY)]


class Mind(taskbrain.TaskBrain):
    """The AI as Sky asks it; thinking first can be chosen here."""

    @property
    def checks_better_by_thinking(self) -> bool:
        return "think" in sys.argv[1:] or "quick" not in sys.argv[1:] and super().checks_better_by_thinking


if "ai" in sys.argv[1:]:
    for name in ("never_done", "changed_after_saving", "still_so", "pages_left", "not_handed_in", "cheaper_there"): setattr(proof, name, lambda *_: "")


def judge(case: dict) -> tuple[str, float, str]:
    part = lambda name: (re.search(rf"^{name}[^\n]*\n(.*?)(?=\n\n(?:STEPS|NOTES|WHAT THE NAMES|SCREEN|ANSWER to check|SURE)|\Z)", case["shown"], re.MULTILINE | re.DOTALL) or ["", ""])[1]
    listed = lambda text, mark: [x.strip() for x in re.split(rf"^{mark} ", text, flags=re.MULTILINE)[1:]]
    wanted, forbidden = listed(part("PARTS").partition("\nNEVER")[0], r"\d+\."), listed(part("PARTS").partition("\nNEVER")[2], "-")
    steps, notes, screen, names = listed(part("STEPS"), r"\d+\."), listed(part("NOTES"), "-"), part("SCREEN"), part("WHAT THE NAMES")
    said = case["shown"].partition("ANSWER to check: ")[2].partition("\n\nSURE")[0]
    sky = object.__new__(tasker.Tasker); sky._forbidden, sky._doubted, sky._untrue, sky._proofs = forbidden, set(), "", {}
    sky._pages = [screen, *notes, *steps]; sky.host = types.SimpleNamespace(status=lambda *_: None)
    sky._guide = types.SimpleNamespace(contradicts=lambda: "", meant=lambda: "\n\nWHAT THE NAMES MEAN HERE (information; a step marked “done” was really clicked):\n" + names) if names else None
    control = types.SimpleNamespace(stopped=False, thinking=contextlib.nullcontext); began = time.time()
    try:
        missing, _ = sky._check(MIND, case["shown"].partition("\n")[0].removeprefix("TASK: "), wanted, steps, notes, types.SimpleNamespace(text=lambda: screen), control, said)
    except Exception as e: return "ERROR", time.time() - began, f"{type(e).__name__}: {e}"[:200]
    why = missing or "; ".join(sky._proofs[wanted[i - 1]][1] for i in case["wrong"])
    return "OK" if bool(missing) == bool(case["wrong"]) else "MISSED" if case["wrong"] else "TOO STRICT", time.time() - began, why


if ONLINE:
    service = providers.PROVIDERS[ONLINE]
    MIND = Mind(os.environ.get("SKY_MODEL") or service.models[0], True, os.environ.get(service.key_names[0]) or "kept-by-the-network", ONLINE)
else:
    here = taskbrain.choose(Settings(task_ai="laptop", local_model=os.environ.get("SKY_MODEL", "")))
    MIND = Mind(here.model, False) if here else None
if __name__ == "__main__":
    assert MIND, "no AI is ready"
    results = []
    with concurrent.futures.ThreadPoolExecutor(4 if ONLINE else 1) as pool:
      for case, (how, seconds, why) in zip(CASES, pool.map(judge, CASES)):
        results.append((how, seconds, why)); print(f"{how:10} {seconds:5.1f} s  {'false' if case['wrong'] else 'right'} ending  {case['name']} | {why[:260]}", flush=True)
    times, count = sorted(s for _, s, _ in results), lambda what: sum(h == what for h, *_ in results)
    print(f"{count('OK')}/{len(CASES)} right, {count('MISSED')} false endings passed, {count('TOO STRICT')} right ones refused; middle time {times[len(times) // 2]:.1f} s, longest {times[-1]:.1f} s")
