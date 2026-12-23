"""Offline diagnostic probes for Sky Agent 0.9.0, run from root with -m review.check_behavior.

Only synthetic screen elements, mock input, in-memory storage and fake events.
Each line describes observed behavior, not the expected behavior after repair.
"""

import asyncio
import json
from queue import Queue
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from server.pay import Razorpay
from server.store import Store
from skyagent import agent, inputs, instant, offline, safety, sense, skills, ui
from skyagent.config import Settings
from skyagent.winapi import Rect
from tests.test_offline import FakeHost, element, observation


def check_ui():
    app = agent.Agent(Settings(), FakeHost())
    chat = observation(elements=[
        element(1, "edit", "Search or start a new chat", editable=True),
        element(2, "edit", "Type a message to Alex", editable=True, value="Draft A"),
        element(3, "button", "Send"),
        element(4, "document", "WhatsApp"),
    ])
    chat.elements[-1].rect = Rect(0, 0, 1400, 900)
    bar = observation(elements=[element(5, "edit", "Address and search bar", editable=True, focused=True)])
    control = MagicMock()
    events = []
    with (patch.object(inputs, "press", side_effect=lambda key, *_: events.append(key)),
          patch.object(inputs, "type_text", side_effect=lambda text, *a, **kw: events.append("type " + text)),
          patch.object(inputs, "click", side_effect=lambda *a, **kw: events.append("click")),
          patch.object(inputs, "_send", side_effect=AssertionError("no native input allowed")),
          patch.object(app, "_observe", return_value=bar),
          patch.object(agent.screen, "selected_text_length", return_value=0),
          patch.object(agent.screen, "observe", return_value=chat) as observe):
        ctx = agent.TurnContext(chat)
        app._place_to_type(ctx, control)
        app._do_type_text({"text": "hi"}, ctx, control)
        app._after_typing("hi", ctx, control, True)
        print("Unfocused browser, two fields:", events)
        print("Dry-run description:", app._describe("type", {"text": "hi"}, agent.TurnContext(chat)))
        events.clear()

        def confirm(reason, *unused):
            print("Confirmed preview:", reason.replace("\n", " / "))
            chat.elements[1].value = "Draft B"
            observe.reset_mock()
            return True

        app.host.confirm = confirm
        app._do_click({"id": 3}, agent.TurnContext(chat), control)
        print("After draft changed during approval:", events, "screen.observe calls after Allow:", observe.call_count)
        events.clear()
        app._numbered = [element(1, "button", "Original")]
        different = observation(elements=[element(1, "button", "Other")])
        print("Changed numbered screen:", app._do_click_number({"n": 1}, agent.TurnContext(different), control), events)
    title = "Kiran Example2006 1:28 PM"
    label = title + " Draft: sample text"
    duplicates = sense.World([sense.Thing(n, "control") for n in [title, label, label]], browser=True)
    print("Repeated chat alternatives:", sense.read(["Click Booshing."], duplicates))
    rows = [(element(n, "dataitem", "Alex"), "Alex") for n in (1, 2)]
    print("Two exact name matches:", skills.choose("Alex", rows))
    print("Non-password OTP field:", safety.for_typing(element(6, "edit", "Verification code"), "000000", chat).level.name)
    world = sense.World([sense.Thing("(125) WhatsApp", "tab")], browser=True)
    for text in ("Erase everything", "Delete the message", "Try to delete the message",
                 "Go back to the same row, a tab, whatsapp tab.", "Go back to the same tab.",
                 "Go back to the WhatsApp tab", "Go to the WhatsApp tab", "Previous tab", "Click the first contact"):
        reading = sense.read([text], world)
        direct = instant.parse(reading.text)
        plan = offline.understand(reading.text, spoken=True)
        print(text, "=>", direct or (plan.kind, plan.steps))
    pending = SimpleNamespace(speaker=MagicMock(), tasks=Queue(), research={}, waiting=[],
                              control=None, pending=None, incoming=Queue(), utterances=Queue())
    for q in [pending.incoming, pending.utterances]:
        q.put("pre-stop placeholder")
    ui.App.stop(pending)
    print("After stop, still queued (incoming, utterances):", pending.incoming.qsize(), pending.utterances.qsize())


async def check_plans():
    store = Store(":memory:")
    key = store.new_key("trial", 0)
    customer = store.find(key).id
    store.add_subscription("old", customer, "basic")
    store.add_subscription("new", customer, "pro")
    pay = Razorpay(store, {}, None)

    async def mock_cancel(path, body):
        return {}

    pay._post = mock_cancel
    for which, end in (("new", 2100000200), ("old", 2100000100)):
        event = {"event": "subscription.charged", "payload": {"subscription": {"entity": {"id": which, "current_end": end}}}}
        await pay.report(json.dumps(event).encode())
        print("Charge for", which, "=> plan", store.find(key).plan, "live subscriptions", store.subscriptions(customer))


if __name__ == "__main__":
    check_ui()
    asyncio.run(check_plans())
