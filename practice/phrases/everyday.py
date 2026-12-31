"""What exactly would Sky do with everyday sentences? Nothing is clicked, no AI is asked.  python practice/phrases/everyday.py [-v] [everyday.txt …]"""
import pathlib
import re
import sys
from unittest import mock

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent))
import tests  # noqa: E402,F401  keeps the user's files, programs and memory out of it
from skyagent import agent as am  # noqa: E402
from skyagent import talk, taskbrain  # noqa: E402
from skyagent.agent import RunResult  # noqa: E402
from skyagent.config import Settings  # noqa: E402
from skyagent.inputs import Control  # noqa: E402
from tests.test_offline import FakeHost  # noqa: E402

KINDS = {"later": "watch", "paper": "table", "mark": "guide", "where": "guide", "teach": "guide"}


def steps(sentence: str) -> str:
    """The way and every step with its details, such as "do: open_app notepad; type hello"."""
    seen: list[str] = []
    agent, asked = am.Agent(Settings(), FakeHost(True)), []
    agent.host.ask = lambda question: asked.append(" ".join(question.split()))  # nobody answers  # type: ignore[method-assign]

    def note(word: str):
        return lambda *a, **_: (seen.append(f"{word}: {a[0] if a else ''}"), RunResult(word, True, []))[1]

    def instantly(commands, *_):
        seen.append("do: " + "; ".join(f"{c.action} " + " ".join(str(v) for v in c.args.values()) for c in commands))
        return RunResult("do", True, [])

    def planned(plan, *_):
        seen.append("; ".join(f"{s.kind}: {s.instruction}" for s in plan.steps) or f"{plan.kind}: {plan.reply}")
        return RunResult("", True, [])

    parts = {"_run_instant": instantly, "_run_plan": planned, "_make": note("make"), "_run_job": note("job"), "_run_guide": note("guide"),
             "_focus_target": lambda: None, "_go_own_way": lambda own, *_: note(KINDS.get(own[0], own[0]))(own[1])}
    with mock.patch.multiple(agent, **parts), mock.patch.object(taskbrain, "choose", return_value=mock.Mock()):
        result = agent.run(sentence, Control())
    if seen and seen[0].startswith("unknown") and len(sentence.split()) >= 4 and not talk.is_talk(sentence):
        return "job: " + sentence  # Agent._in_other_words: what no rule knows is tried step by step
    return " | ".join(seen) or f"asks: {asked[0]}" if asked and not seen else " | ".join(seen) or "said: " + result.summary


def main() -> None:
    names = [a for a in sys.argv[1:] if a.endswith(".txt")] or ["everyday.txt"]
    count: dict[str, list[int]] = {}
    for line in (row for name in names for row in (HERE / name).read_text(encoding="utf-8").splitlines()):
        if not line or line[0] == "#":
            continue
        area, want, sentence = line.replace("\\|", "\0").split("|", 1)[0], *line.split("|", 1)[1].rsplit("|", 1)
        want = want.replace("\0", "|")
        got = " ".join(steps(sentence).split())
        good = bool(re.match(want, got.removeprefix("do: "), re.IGNORECASE) or re.match(want, got, re.IGNORECASE))
        count.setdefault(area, [0, 0])[0] += good
        count[area][1] += 1
        if not good or "-v" in sys.argv:
            print("ok " if good else "BAD", f"{area:7}| {sentence:62} | {got[:150]}")
    print(", ".join(f"{a} {n}/{of}" for a, (n, of) in count.items()))
    print(sum(n for n, _ in count.values()), "/", sum(of for _, of in count.values()))


if __name__ == "__main__":
    main()
