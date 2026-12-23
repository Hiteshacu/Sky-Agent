"""Read-only probes. Run from repo root with .venv/Scripts/python.exe -B -m review.check_v010."""
import json
from pathlib import Path
from unittest.mock import MagicMock, patch
from skyagent import apps, instant, offline, sense, ui, writing
from skyagent.config import Settings
from tests.test_offline import observation, element
from skyagent.agent import Agent
from skyagent.winapi import Rect
from types import SimpleNamespace
from tests.test_offline import FakeHost

def main():
    for phrase in ("Click on Google Chrome", "open Chrome with Hitesh", "Hitesh",
                   "In the To section please write Hitesh ACU", "Please write Hitesh ACU",
                   "Go back delete everything", "delete everything", "erase everything",
                   "delete everything that you have written in the To section",
                   "go back to the To section of the email", "cancel the email",
                   "in the new tab please open WhatsApp", "Send", "please send it",
                   "delete", "Can you delete the message?", "Can delete the message",
                   "delete the message for me", "delete the message for everyone", "Then open recent"):
        plan = offline.understand(phrase, spoken=True)
        print(phrase, "=>", [(c.action, c.args) for c in instant.parse(phrase) or []],
              plan.kind, plan.steps)
    names = [x['name'] for x in json.loads(Path("data/app_index.json").read_text(encoding='utf-8-sig'))]
    installed = sense.on_this_pc(names, ["chrome", "firefox"], [], [])
    gmail = sense.World(installed + [sense.Thing(n, 'field') for n in ("To", "Subject", "Message Body")], focus="text", browser=True)
    for phrase in ("In the To section please write Hitesh ACU", "please write Hitesh ACU", "go back delete everything", "cancel the email", "in the new tab please open WhatsApp", "delete everything that you have written in the To section", "send", "go back to the To section of the email"):
        print("mail", phrase, sense.read([phrase], gmail))
    for menu in ([], [sense.Thing("Open Recent", "control")]):
        world = sense.World(installed+menu)
        for heard in (["Then open resent"], ["Then open recent"], ["Then open resent", "Then open recent"], ["Open Recent"], ["click on Google Chrome"], ["Can delete the message"]):
            print("menu =", bool(menu), heard, sense.read(heard, world))
    stub = MagicMock(pending=None)
    stub.ears.readings.return_value = []
    stub._special.side_effect = lambda readings: ui.App._special(stub, readings)
    try:
        print("silence", ui.App._understood(stub, bytes(44), MagicMock()))
    except IndexError as exc:
        print("silence", type(exc).__name__, str(exc))
    agent = Agent(Settings(), FakeHost())
    empty = observation(elements=[])
    with patch.object(writing.screen, 'observe', return_value=empty):
        print("missing composer, recorded send =", agent._went_out("example", "Test", empty.window.hwnd, MagicMock()))
    field = element(1, "edit", "Subject", editable=True, focused=True)
    old = element(2, "edit", "To", editable=True, value="Previous recipient")
    page = observation(elements=[field,old])
    agent._typed = writing.Typed("Previous recipient", 0., page.window.hwnd, old)
    box, words = agent._unsent(page)
    print("empty Subject, prior To, proposed clear target =", box.name if box else None, words)
    agent._sent = writing.Sent("a"*120+"END", "Test", page.window.hwnd, 0.)
    page.texts = [(Rect(800,100,920,120), "a"*120+"END"),
                  (Rect(800,150,920,170), "a"*120+"OTHER")]
    with patch.object(writing.skills, "chat_name", return_value=""):
        candidate = agent._last_outgoing(page)
        print("old send, unknown chat and matching prefix, selected suffix =", candidate.name[120:] if candidate else None)
    other = observation(elements=[element(9, "button", "Delete file")])
    with patch.object(agent, "_do_click", return_value="intercepted") as click:
        agent._do_delete_message({}, SimpleNamespace(observation=other), MagicMock())
        print("no composer, proposed unrelated click =", click.call_args.args[0])
    stub.ears.readings.return_value = ["Type example"]
    stub.agent = agent
    stub.settings.wake_word = False
    with (patch.object(agent.host, "target_window", return_value=1234),
          patch.object(agent, "_note_spot"), patch("skyagent.aware.winapi.window_text",return_value="Test"),
          patch("skyagent.aware._page_is_there",return_value=False),
          patch("skyagent.aware.screen.observe", side_effect=[empty, RuntimeError("simulated unreadable window")])):
        try:
            ui.App._early(stub, [], 0.4)
        except RuntimeError as error:
            print("exception propagated out of listening callback =", error)

if __name__ == "__main__":
    main()
