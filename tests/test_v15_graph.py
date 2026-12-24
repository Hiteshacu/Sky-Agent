"""0.15: what is said after a task goes on with it; what was done is kept as a graph; and every instruction is checked."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

import tests.test_offline as base
from skyagent import agent as agent_module
from skyagent import followups, graph, jobs, taskbrain, tasker
from skyagent.config import Settings
from skyagent.graph import Graph
from skyagent.inputs import Control
from skyagent.screen import Element
from skyagent.winapi import Rect
from tests.test_v15 import WHOLE, LongerTasks, MadeUpAI, step

BUS = "open red bus and search bus"


class WhatBelongsTogether(unittest.TestCase):
    def test_details_are_put_into_the_task(self) -> None:
        task = BUS
        for said, whole in (
            ("from Barkur to Bangalore", f"{BUS} from Barkur to Bangalore"),
            ("tomorrow", f"{BUS} from Barkur to Bangalore tomorrow"),
            ("make it Friday", f"{BUS} from Barkur to Bangalore on Friday"),
            ("okay, from Udupi to Mysore instead", f"{BUS} on Friday from Udupi to Mysore"),
            ("after 9 pm", f"{BUS} on Friday from Udupi to Mysore after 9 pm"),
            ("under 900 rupees", f"{BUS} on Friday from Udupi to Mysore after 9 pm under 900 rupees"),
            ("for two people", f"{BUS} on Friday from Udupi to Mysore after 9 pm under 900 rupees for two people"),
        ):
            with self.subTest(said):
                task = followups.merged(said, task)
                self.assertEqual(task, whole)
        self.assertEqual(followups.given(task), {"from": "Udupi", "to": "Mysore", "day": "Friday", "time": "after 9 pm", "price": "under 900 rupees", "count": "two people"})

    def test_one_thing_for_another(self) -> None:
        for said, whole in (("Mangalore instead of Bangalore", "search bus from Barkur to Mangalore"), ("change Barkur to Udupi", "search bus from Udupi to Bangalore"), ("not Bangalore but Mysore", "search bus from Barkur to Mysore")):
            self.assertEqual(followups.merged(said, "search bus from Barkur to Bangalore"), whole)

    def test_other_sentences_stay_what_they_are(self) -> None:
        for said in ("I went from home to school", "open YouTube", "play a funny song", "good morning", "listen to music", "nice to meet you", "type tomorrow", "go to Gmail", "he comes tomorrow",
                     "what is the capital of France", "which is the largest planet", "tell me a joke", "who is the best player in the world", "show me the way to Mysore", "just kidding", "without a doubt", "from where are you", "best wishes", "stop",
                     "message Maple that I will be late tomorrow", "in the morning I drink tea"):  # fmt: skip
            with self.subTest(said):
                self.assertEqual((followups.looks_like_one(said), followups.merged(said, BUS)), (False, ""))
        for said, task in (("to Bangalore", "find a recipe"), ("tomorrow", "look for shoes"), ("tomorrow", "open Notepad"), ("from Barkur to Bangalore", "scroll down")):
            self.assertEqual(followups.merged(said, task), "", said)

    def test_the_next_step_with_what_is_on_the_screen(self) -> None:
        for said in ("sort by price", "the cheapest one", "which one is the cheapest", "show me the seats", "open the cheapest one and tell me the seats", "only AC ones"):
            self.assertTrue(followups.next_step(said), said)

    def test_other_ways_to_say_it(self) -> None:
        for said, added in (("sorry, Mangalore to Bangalore", "from Mangalore to Bangalore"), ("I meant Friday", "on Friday"), ("tomorrow night", "tomorrow night"), ("non AC sleeper", "non AC sleeper"),
                            ("change the date to 28 December", "on 28 December"), ("leaving after 8 pm", "after 8 pm")):  # fmt: skip
            self.assertEqual(followups.merged(said, BUS), f"{BUS} {added}")
        self.assertRegex(followups.merged("from Barkur to Bangalore on the 28th", BUS), r"Bangalore on 28 [A-Z][a-z]+$")

    def test_going_on(self) -> None:
        for said, what in (("continue", ""), ("go back to the bus search", "bus search"), ("continue with the bus", "bus"), ("resume where we left off", ""), ("go back", None), ("go back to the previous page", None), ("open YouTube", None)):
            self.assertEqual(followups.resumes(said), what, said)


class TheGraph(unittest.TestCase):
    def setUp(self) -> None:
        self.folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.folder.cleanup)
        self.path = Path(self.folder.name) / "memory.db"
        self.graph = self.begin()

    def begin(self, keep: bool = True) -> Graph:
        g = Graph(self.path, lambda: keep)
        self.addCleanup(g.close)
        return g

    def trip(self) -> None:
        self.graph.did(BUS, BUS, "opened redBus", True, "redBus", waiting=True)
        for said in ("from Barkur to Bangalore", "tomorrow", "make it Friday"):
            self.graph.did(said, self.graph.whole(said), "12 buses shown", True, "redBus", goes_on=True)

    def test_a_new_detail_closes_the_old_one(self) -> None:
        self.trip()
        now = self.graph.now
        assert now
        self.assertEqual(dict(self.graph.details(now.id)), {"from": "Barkur", "to": "Bangalore", "day": "Friday"})
        self.assertEqual(self.graph.details(now.id, old=True), [("day", "tomorrow")])
        self.assertEqual(self.graph.recall("which day was it before"), "Before it was: tomorrow.")
        self.assertIn("Barkur to Bangalore", self.graph.recall("what were we doing") or "")
        self.assertIn("from: Barkur", self.graph.for_ai())

    def test_another_task_and_back(self) -> None:
        self.trip()
        self.graph.did("open YouTube", "open YouTube", "opened YouTube", True, "YouTube")
        self.assertEqual(self.graph.whole("tomorrow"), "")
        back = self.graph.resume("the bus search")
        self.assertEqual(back and back.goal, f"{BUS} from Barkur to Bangalore on Friday")
        self.assertIsNone(self.graph.resume("the pizza"))
        self.assertRegex(self.graph.recall("which sites did I visit today") or "", r"YouTube .*redBus")
        self.assertIn("12 buses shown", self.graph.recall("what did I do on redBus") or "")
        self.assertIsNone(self.graph.recall("what is the time"))

    def test_it_lasts_only_while_it_is_the_same_piece_of_work(self) -> None:
        self.trip()
        assert self.graph.now
        self.graph.now.at -= graph.OPEN + 1
        self.assertEqual((self.graph.whole("on 28 December"), self.graph.for_ai()), ("", ""))

    def test_it_is_there_after_a_new_start(self) -> None:
        self.trip()
        self.graph.close()
        self.assertEqual(self.begin().whole("to Mysore"), f"{BUS} from Barkur on Friday to Mysore")

    def test_switched_off_nothing_stays_on_the_disk(self) -> None:
        self.trip()
        self.graph.close()
        off = self.begin(keep=False)
        self.assertFalse(self.path.exists())
        off.did(BUS, BUS, "opened redBus", True)  # it still knows what it is doing now
        self.assertTrue(off.whole("from Barkur to Bangalore"))
        self.assertFalse(self.path.exists())

    def test_messages_and_secrets_are_not_kept(self) -> None:
        self.graph.did("write an email to maple@example.com that I am sick", "write an email to maple@example.com that I am sick", "sent it to maple@example.com", True, "Gmail")
        self.graph.did("my password is Birch77", "my password is Birch77", "", True)
        self.graph.close()
        raw = self.path.read_bytes()
        for word in (b"maple", b"sick", b"Birch77"):
            self.assertNotIn(word, raw)

    def test_a_damaged_file_does_not_stop_sky(self) -> None:
        self.graph.close()
        self.path.write_bytes(b"rubbish " * 2000)
        again = self.begin()
        again.did(BUS, BUS, "opened redBus", True)
        self.assertTrue(again.whole("tomorrow"))

    def test_forgetting(self) -> None:
        self.trip()
        self.graph.did("find a recipe for soup", "find a recipe for soup", "Tomato soup", True)
        picture = self.path.with_suffix(".html")
        picture.write_text(self.graph.picture(), encoding="utf-8")
        self.assertEqual((self.graph.forget("the soup"), self.graph.forget("the pizza")), (1, 0))
        self.assertFalse(picture.exists())
        self.assertIsNone(self.graph.resume("soup"))
        self.assertNotIn(b"soup", self.path.read_bytes())
        self.assertEqual(self.graph.clear(), 4)
        self.assertEqual(self.graph.recall("what were we doing"), "We have not begun anything yet.")

    def test_the_picture_is_safe_and_whole(self) -> None:
        self.trip()
        self.graph.did("search <script>alert(1)</script>", "search <script>alert(1)</script>", "", True)
        page = self.graph.picture()
        self.assertNotIn("<script", page)
        self.assertNotIn("http", page)
        for word in ("redBus", "Barkur", "day (before)"):
            self.assertIn(word, page)


class InTheAgent(unittest.TestCase):
    patches = base.AgentLoopTests.setUp

    def setUp(self) -> None:
        self.patches()  # type: ignore[call-arg]
        self.host = base.FakeHost()
        self.agent = agent_module.Agent(Settings(), self.host)
        self.searched: list[str] = []
        opened = mock.patch.object(agent_module.Agent, "_do_visit_site", side_effect=lambda *_: "opened redBus")
        opened.start()
        self.addCleanup(opened.stop)
        for seen in (mock.patch.object(agent_module.Agent, "_words", staticmethod(lambda _: [])), mock.patch.object(agent_module.screen, "out_of_view", return_value=[])):
            seen.start()
            self.addCleanup(seen.stop)

    def say(self, words: str, spoken: bool = False) -> Any:
        real = agent_module.Agent._do_bus_search

        def search(agent: Any, args: Any, context: Any, control: Any) -> str:
            if "from" in args["text"]:
                self.searched.append(args["text"])
                return "12 buses shown"
            return real(agent, args, context, control)

        with mock.patch.object(agent_module.Agent, "_do_bus_search", search):
            return self.agent.run(self.agent.heard([words]).text if spoken else words, Control(), spoken=spoken)

    def test_the_words_of_the_owner(self) -> None:
        """"Open redBus and search a bus", and later "from Barkur to Bangalore"."""
        asked: list[str] = []
        self.host.ask = lambda q: asked.append(q) or ""  # type: ignore[method-assign,func-returns-value]
        first = self.say("please open red bus and search bus")
        self.assertTrue(first.success, first)
        self.assertIn("From where to where, and on which day?", first.summary)
        self.assertEqual((asked, self.searched), ([], []))  # opened, and nothing else was done
        self.assertTrue(self.say("from Barkur to Bangalore", spoken=True).success)
        self.assertTrue(self.say("tomorrow", spoken=True).success)
        self.assertTrue(self.say("make it Friday").success)
        self.assertEqual([s.split("from ")[1].lower() for s in self.searched], ["barkur to bangalore", "barkur to bangalore tomorrow", "barkur to bangalore on friday"])
        self.assertIn("barkur to bangalore on friday", self.say("what were we doing").summary.lower())

    def test_nothing_goes_on_without_a_task_before(self) -> None:
        self.say("from Barkur to Bangalore")
        self.assertEqual(self.searched, [])

    def test_what_was_sent_is_not_sent_again(self) -> None:
        self.agent.graph.did("order the bottle", "order the bottle", "ordered", True, "Shop")
        with mock.patch.object(agent_module.Agent, "_run_job") as job:
            result = self.agent.run("continue", Control())
        self.assertIn("I do not do that a second time", result.summary)
        job.assert_not_called()

    def test_forget_everything_empties_the_graph_too(self) -> None:
        self.say("open red bus and search bus")
        self.assertIn("things we did", self.say("forget everything").summary)
        self.assertIsNone(self.agent.graph.thread())


class EveryInstruction(unittest.TestCase):
    def test_sentences_are_parts_too(self) -> None:
        self.assertEqual(jobs.parts("Open the shop. Search for a bottle; sort by price and tell me the cheapest one, but do not buy it."), ["Open the shop", "Search for a bottle", "sort by price", "tell me the cheapest one"])
        self.assertEqual(jobs.rules("tell me the cheapest one, but do not buy it. Never sign in"), ["do not buy it", "Never sign in"])
        self.assertEqual((jobs.rules("open the form, do not sign in and submit it"), jobs.parts("open the form, do not sign in and submit it")), (["do not sign in and submit it"], ["open the form"]))
        self.assertEqual(jobs.parts("do not pay and tell me the price"), ["tell me the price"])
        self.assertEqual(jobs.parts("1. Open the shop 2. Search for a bottle 3. Tell me the price"), ["Open the shop", "Search for a bottle", "Tell me the price"])
        self.assertEqual(jobs.rules("search for a bottle without buying anything and tell me the price"), ["without buying anything"])
        self.assertEqual(jobs.rules("open the page and don't forget to save it"), [])

    def test_a_number_that_stood_nowhere_is_no_proof(self) -> None:
        shown = "clicked “Price”. Hill Queen ₹310, 09:30"
        self.assertEqual(tasker._not_there("Hill Queen costs ₹310 at 09:30", shown), "")
        self.assertEqual(tasker._not_there("Hill Queen costs ₹290", shown), "290")
        self.assertEqual(tasker._not_there("it says “Booking confirmed”", shown), "Booking confirmed")


class InALongerTask(LongerTasks):
    """With the made-up page and AI of test_v15."""

    def shop(self) -> None:
        self.rows[:] = [("button", "Add to basket"), ("button", "Add to basket")]
        page = self.page
        names = ("Copper bottle ★ 4.7 ₹799", "Steel bottle ★ 4.1 ₹349")

        def with_names() -> Any:
            seen = page()
            for i, name in enumerate(names, 1):
                seen.elements.append(Element(50 + i, "text", name, Rect(500, 100 + 60 * i, 900, 140 + 60 * i)))
            return seen

        self.page = with_names  # type: ignore[method-assign]

    def test_only_one_of_several_is_taken(self) -> None:
        """The real Qwen put all three bottles into the basket, although the best one was asked for."""
        self.shop()
        result = self.run_task("look for a bottle here and add the best rated one to my basket", step("click", 1), step("click", 3), WHOLE)
        self.assertEqual((self.clicked, result.success), (["Add to basket"], True))

    def test_but_several_if_they_were_asked_for(self) -> None:
        self.shop()
        self.run_task("look for bottles here and add all of them to my basket", step("click", 1), step("click", 3), step("finished", text="Both are in the basket."), WHOLE)
        self.assertEqual(len(self.clicked), 2)

    def test_what_was_forbidden_is_shown_and_checked(self) -> None:
        result = self.run_task("check the timings of River Song, select the 6 pm show and do not pay", step("click", 1), step("finished", text="The 6 pm show is chosen."), {**WHOLE, "kept_1": "yes"})
        self.assertIn("NEVER (the user said so):\n- do not pay", self.ai.steps[0])
        self.assertIn("✓ do not pay", result.summary)
        self.assertTrue(result.success)

    def test_an_answer_with_a_made_up_number_is_sent_back_once(self) -> None:
        self.run_task(self.CINEMA, step("click", 1), step("finished", text="It costs ₹450."), step("finished", text="The 6 pm show is chosen."), WHOLE)
        self.assertIn("450 in the answer stood on no screen", self.ai.steps[2])

    def test_a_proof_with_a_made_up_number_does_not_count(self) -> None:
        false = {**WHOLE, "proof_1": "the screen says 7:45 PM"}
        result = self.run_task(self.CINEMA, step("click", 1), step("finished", text="Done."), false, step("impossible", text="I cannot find it."))
        self.assertFalse(result.success)
        self.assertIn("Still missing", self.ai.steps[2])

    def test_a_detail_said_while_it_works_changes_the_task(self) -> None:
        control = Control()

        def change(_: str) -> dict[str, Any]:
            control.tell("make it three seats")
            return step("click", 1)

        self.run_task(self.CINEMA, change, step("finished", text="Three seats."), WHOLE, control=control)
        self.assertRegex(self.ai.steps[1], r"TASK: check the timings of River Song and select the 6 pm show for three seats\n")
        self.assertNotIn("two seats", self.ai.steps[1].split("STEPS SO FAR")[0])

    def test_earlier_steps_are_shown_as_information(self) -> None:
        agent = agent_module.Agent(Settings(), base.FakeHost(False))
        agent.graph.did("search bus from Barkur to Bangalore", "search bus from Barkur to Bangalore", "12 buses shown", True, "redBus")
        self.ai = MadeUpAI(step("click", 1), step("finished", text="Sorted."), WHOLE)
        with mock.patch.object(taskbrain, "choose", return_value=self.ai):
            agent.run("sort by price", Control())
        self.assertIn("EARLIER, done already with the same user (information", self.ai.steps[0])
        self.assertIn("from: Barkur", self.ai.steps[0])


for name in [n for n in dir(LongerTasks) if n.startswith("test_") and n not in InALongerTask.__dict__]:
    setattr(InALongerTask, name, None)  # those of the class above run in test_v15
del LongerTasks


if __name__ == "__main__":
    unittest.main()
