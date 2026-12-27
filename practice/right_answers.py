"""How many questions does the AI of a key get right, and how long does each one take? The program's own way (choices.vote), nothing is clicked.
    NVIDIA_API_KEY=… python practice/right_answers.py programs [seed] [each]        programs whose results are computed here
    …                                                 exam <folder of csv files> [seed] [each]   question, four choices, right letter in each row
    …                                                 formulas [seed] [each]
    …                                                 pictures <file>               what practice/read_pictures.py wrote on Windows
It asks one question every --gap seconds (2.1), because a free key takes 30 a minute from each model."""
import concurrent.futures, copy, csv, os, pathlib, random, sys, threading, time
root = pathlib.Path(__file__).resolve().parent.parent
sys.path[:0] = [str(root), str(root / "practice")]
import json  # noqa: E402
from types import SimpleNamespace as N  # noqa: E402
import programs  # noqa: E402
from skyagent import choices, providers, taskbrain  # noqa: E402

GAP = float(sys.argv.pop(sys.argv.index("--gap") + 1)) if "--gap" in sys.argv else 2.1
args = [a for a in sys.argv[1:] if a != "--gap"]
what, rest = args[0], args[1:]
items = []
if what == "exam":
    for f in sorted(pathlib.Path(rest[0]).glob("*.csv")):
        rows = list(csv.reader(f.open(encoding="utf-8"))); random.Random(int(rest[1]) if len(rest) > 1 else 1).shuffle(rows)
        items += [(f.stem, r[0], r[1:5], r[5], "") for r in rows[: int(rest[2]) if len(rest) > 2 else 1]]
elif what == "formulas":  # drawn and read here
    import formulas
    from skyagent import quiz, reader
    for ask, im, four, right in formulas.make(int(rest[0]) if rest else 1, int(rest[1]) if len(rest) > 1 else 2):
        found = reader.lines(im)[0]
        items.append(("formula", ask, four, right, "THE TEXT IN THE PICTURE of this question, as a program read it (single letters and signs may be wrong, such as l for 1):\n" + quiz.laid_out(found)))
elif what == "pictures":
    items = [("picture", "What will be the output of the following program?", c, r, f"THE TEXT IN THE PICTURE of this question, as a program read it (single letters and signs may be wrong, such as l for 1):\n{read}")
             for _, read, c, r in json.loads(pathlib.Path(rest[0]).read_text())]
else:
    items = [(*q, "") for q in programs.make(int(rest[0]) if rest else 1, int(rest[1]) if len(rest) > 1 else 2)]
service = os.environ.get("SKY_ONLINE", "nvidia")
brain = taskbrain.TaskBrain(providers.PROVIDERS[service].models[0], True, os.environ[providers.PROVIDERS[service].key_names[0]], service)
deep, old = [], taskbrain.TaskBrain.decide


def decide(self, *a, **k):
    began = time.monotonic()
    try: return old(self, *a, **k)
    finally:
        if k.get("deep"): deep.append((self.last.split("/")[-1][:24], round(time.monotonic() - began, 1)))


taskbrain.TaskBrain.decide = decide


def one(item):
    kind, question, options, right, around = item; began = time.monotonic()
    try: letter, sure = choices.vote(copy.copy(brain), N(text=question, options=[N(name=x) for x in options]), N(stopped=False, has_messages=False), around)
    except Exception as error: letter, sure = None, repr(error)[:120]
    return kind, question[:70], right, None if letter is None else chr(65 + letter), sure, time.monotonic() - began


with concurrent.futures.ThreadPoolExecutor(8) as pool:
    asked = []
    for item in items: asked.append(pool.submit(one, item)); time.sleep(GAP)
    done = [a.result() for a in asked]
took = sorted(d[5] for d in done); sure = [d for d in done if d[4] is True]
print(f"{what}: right {sum(d[2] == d[3] for d in done)}/{len(done)} | said sure {len(sure)}, right {sum(d[2] == d[3] for d in sure)} | middle {took[len(took) // 2]:.1f} s, 9 of 10 under {took[int(len(took) * 0.9)]:.1f} s, longest {took[-1]:.1f} s | thought about {len(deep)}: {deep}")
for d in done:
    if d[2] != d[3]: print("   wrong:", d)
os._exit(0)
