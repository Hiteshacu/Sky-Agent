"""0.12: talking with Sky, what it remembers, instructions in other words, and hearing quiet voices."""

from __future__ import annotations

import io
import random
import shutil
import tarfile
import tempfile
import time
import unittest
from array import array
from pathlib import Path
from typing import Any
from unittest import mock

import tests.test_offline as base
from skyagent import agent as agent_module
from skyagent import ears, instant, offline, reword, sense, talk, voice
from skyagent.config import Settings
from skyagent.groq import ChatReply
from skyagent.inputs import Control
from skyagent.memory import Memory
from skyagent.sense import Thing, World

WORLD = World([Thing("Home", "control"), Thing("Save", "control"), *sense.on_this_pc(["Notepad", "Calculator", "Settings"], ["chrome", "edge"], [], [])])


def kinds(text: str, **options: Any) -> list[str]:
    plan = offline.understand(text, **options)
    return [s.kind for s in plan.steps] or [plan.kind]


class Sorting(unittest.TestCase):
    def test_talk(self) -> None:
        for text in ("Hi Can u hear me ?", "how are you", "I am feeling tired today", "you are not working properly", "tell me a joke", "thank you", "is anyone there?", "do you like cricket", "my name is Maple",
                     "what should I eat tonight", "can we chat", "good night", "that was not what I asked for", "give me some advice", "are you listening"):  # fmt: skip
            with self.subTest(text):
                self.assertTrue(offline.only_talk(text))
                self.assertIn(kinds(text)[0], ("talk", "groq"))

    def test_instructions(self) -> None:
        for text in ("Please open WhatsApp in the browser.", "would you mind closing this tab", "can you open Notepad", "help me open the calculator", "I need my mail", "it is too loud", "check my email", "take me to Facebook"):
            with self.subTest(text):
                self.assertFalse(offline.only_talk(text))
                self.assertFalse(talk.is_talk(text))

    def test_both(self) -> None:
        self.assertEqual(kinds("open notepad and tell me a joke"), ["desktop", "talk"])
        self.assertEqual(kinds("what is the capital of France and open calculator"), ["groq", "desktop"])
        self.assertEqual(kinds("open the calculator, what is my name?"), ["desktop", "talk"])
        self.assertIn("YouTube", offline.understand("open YouTube and tell me who created it").steps[1].instruction)
        self.assertEqual(sense.read(["open the calculator, what's my name?"], WORLD).text, "open Calculator then what's my name")

    def test_what_sky_can_do_is_not_an_instruction(self) -> None:
        self.assertIn("Yes, I can", offline.understand("can you open apps for me?").reply)
        self.assertEqual([c.action for c in instant.parse("can you open Notepad") or ()], ["open_app"])
        self.assertIn("remember", offline.understand("what can you do").reply)

    def test_people_in_the_room(self) -> None:
        self.assertEqual(kinds("they said the meeting is moved to the other building", spoken=True), ["ignore"])
        self.assertEqual(kinds("okay", spoken=True), ["ignore"])
        self.assertEqual(kinds("it was a really long day at the office", spoken=True, talking=True), ["talk"])

    def test_an_instruction_heard_wrongly_wins_over_a_statement(self) -> None:
        self.assertEqual(sense.conversation(["That is everything", "Erase everything"]), "")
        self.assertTrue(sense.conversation(["Can you hear me?", "Can you here me?"]))

    def test_every_fixed_phrase_is_understood(self) -> None:
        for table in (instant._KEY_NAMES, instant._BROWSER_KEYS, instant._CLICK_HERE, instant._AGAIN):
            for phrase in table:
                for text in (phrase, f"please {phrase}", f"{phrase} please", f"can you {phrase}"):
                    if phrase != "search now" or text == phrase:
                        self.assertIsNotNone(instant.parse(text), text)

    def test_talk_that_names_an_instruction(self) -> None:
        for text in ("Why did you close my tab?", "Did you send the message already?", "What does the send button do?", "He never replied to my message", "I hate it when people delete my messages", "What happens if I delete a system file?"):
            self.assertTrue(offline.only_talk(text), text)
            self.assertIsNone(instant.parse(text), text)
        for text in ("Keep in mind that I don't eat meat", "Please note that my office is in Whitefield"):
            self.assertEqual(kinds(sense.conversation([text]) or text), ["remember"])

    def test_exams(self) -> None:
        self.assertEqual(kinds("answer the questions in this online test"), ["desktop"])
        self.assertIn("do not answer exams", offline.understand("give me the answers for my exam").reply)
        for text in ("when is my exam", "do you remember when my exam is", "give me some tips for my interview"):
            self.assertNotIn("do not answer", offline.understand(text).reply, text)


class InTheBrowser(unittest.TestCase):
    def test_a_site_in_the_browser(self) -> None:
        for text, browser in {"Please open WhatsApp in the browser.": None, "open whatsapp web in the browser": None, "open WhatsApp in my browser": None, "in the browser open WhatsApp": None,
                              "open WhatsApp on Chrome browser": "chrome", "go to WhatsApp using Edge": "edge", "open WhatsApp on the web": None}.items():  # fmt: skip
            with self.subTest(text):
                (command,) = instant.parse(text) or [None]
                assert command is not None
                self.assertEqual((command.action, command.args["url"], command.args.get("browser")), ("open_url", "https://web.whatsapp.com/", browser))
                self.assertEqual(sense.read([text], WORLD).score >= sense.SURE, True)

    def test_an_unknown_site_is_looked_for(self) -> None:
        self.assertEqual([(c.action, c.args) for c in instant.parse("open maple travels in the browser") or ()], [("web_search", {"query": "maple travels"})])

    def test_other_meanings_stay(self) -> None:
        self.assertEqual([c.action for c in instant.parse("open the Maple profile in Chrome") or ()], ["open_profile"])
        self.assertEqual([c.action for c in instant.parse("turn on dark mode") or ()], ["turn"])


class Remembering(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "memory.json"
        self.mind = Memory(self.path)

    def test_facts_are_said_back(self) -> None:
        for told, question, answer in (("my name is Maple", "what is my name", "Your name is Maple."), ("I have an exam on Friday", "when is my exam", "You have an exam on Friday."), ("Leaf is my sister", "who is my sister", "Your sister is Leaf."),
                                       ("I live in Bangalore", "where do I live", "You live in Bangalore."), ("remember I parked my car in B2", "where did I park my car", "You parked your car in B2.")):  # fmt: skip
            with self.subTest(told):
                self.assertIsNotNone(self.mind.learn(told))
                self.assertTrue(str(self.mind.command(question)).startswith(answer), self.mind.command(question))
        self.assertEqual(Memory(self.path).command("what is my name"), "Your name is Maple.")  # also after a new start

    def test_moods_and_secrets_are_not_kept(self) -> None:
        for text in ("I am very tired", "my laptop is slow", "I have a question", "i love it", "what is my name?"):
            self.assertIsNone(self.mind.learn(text), text)
        for text in ("my wifi password is hello123", "remember that my ATM pin is 1234", "remember my card number is 4111 1111 1111 1111"):
            self.assertIn("do not keep passwords", str(self.mind.learn(text)))
        self.mind.said("my password is hello123", "ok", "talk")
        self.assertFalse(self.mind.facts or self.mind.turns)

    def test_a_new_fact_replaces_the_old_one_and_forgetting_is_complete(self) -> None:
        self.mind.learn("my exam is on Friday")
        self.mind.learn("my exam is on Monday")
        self.assertEqual(len(self.mind.facts), 1)
        self.mind.said("my exam is on Monday", "Good luck!", "talk")
        self.assertIn("forgotten", str(self.mind.command("forget my exam")))
        self.assertIn("not told me", str(self.mind.command("when is my exam")))
        self.assertNotIn("Monday", self.path.read_text(encoding="utf-8"))
        self.mind.learn("my name is Maple")
        self.mind.command("forget everything")
        self.assertFalse(self.mind.facts or self.mind.turns)

    def test_it_is_used_in_instructions_but_not_in_messages(self) -> None:
        self.mind.learn("my manager is Maple Leaf")
        self.mind.learn("my phone number is 98765 43210")
        self.assertEqual(self.mind.fill("message my manager saying my manager is great"), "message Maple Leaf saying my manager is great")
        self.assertEqual(self.mind.fill("type my phone number"), "type 98765 43210")
        for text in ("who is my manager", "open Calculator then who's my manager", "open the calculator, what's my phone number?"):
            self.assertEqual(self.mind.fill(text), text)

    def test_own_words_for_an_instruction(self) -> None:
        self.assertIn("start work", str(self.mind.command("when I say start work open Excel")))
        self.assertEqual(self.mind.learned("Start work!"), "open Excel")

    def test_the_conversation(self) -> None:
        self.mind.said("open Chrome", "Opened Chrome.", "do")
        self.mind.said("tell me about rain", "Rain is water.", "talk")
        self.assertIn("tell me about rain", str(self.mind.command("what did I just say?")))
        self.assertIn("Opened Chrome", str(self.mind.command("what did you do")))
        self.assertEqual(self.mind.last_question(), "tell me about rain")
        self.mind.keep_talk = lambda: False
        self.mind.save()
        self.assertNotIn("rain", self.path.read_text(encoding="utf-8"))

    def test_the_list_in_the_settings(self) -> None:
        self.mind.learn("my name is Maple")
        self.mind.learn("my exam is on Friday")
        self.mind.correct("my name is Maple\nmy bus is at 8")
        self.assertEqual([f.about for f in self.mind.facts], ["name", "bus"])


class OtherWords(unittest.TestCase):
    """What the small AI suggests is only done if it is really what was said."""

    def test_what_may_be_done_at_once(self) -> None:
        for words, answer in (("fire up excel", "open excel"), ("get me back to the last page", "go back"), ("it is too loud", "volume down"), ("bring notepad to the front", "switch to notepad")):
            idea = reword.check(words, answer)
            self.assertTrue(idea and idea.sure, words)

    def test_what_is_asked_first(self) -> None:
        for words, answer in (("I need my letters", "open gmail"), ("I like music", "volume up"), ("I am done with notepad", "close notepad"), ("the blue thing please", "click blue thing")):
            idea = reword.check(words, answer)
            self.assertTrue(idea and not idea.sure, words)

    def test_what_is_never_done(self) -> None:
        for words, answer in (("bring notepad to the front", "minimize notepad"), ("put chrome away", "close this tab\ngo back\nminimize calculator\nnew tab"), ("open the door", "message Maple saying hi"), ("don't open chrome", "open chrome"),
                              ("write to him", "type hello"), ("switch the page", "close this tab"), ("nice", "none"), ("remove it", "delete the file")):  # fmt: skip
            self.assertIsNone(reword.check(words, answer), words)


class FakeBrain:
    def __init__(self, *answers: str) -> None:
        self.answers, self.seen = list(answers), []  # type: ignore[var-annotated]

    def chat(self, _: Any, messages: Any, on_text: Any = None, **__: Any) -> ChatReply:
        self.seen.append(messages)
        text = self.answers.pop(0)
        if on_text:
            for piece in text.split(" "):
                on_text(piece + " ")
        return ChatReply("fake", text, [], {}, {})


class Conversation(unittest.TestCase):
    def setUp(self) -> None:
        self.host = base.FakeHost()
        self.agent = agent_module.Agent(Settings(), self.host)
        self.shown: list[str] = []
        self.host.answering = self.shown.append  # type: ignore[attr-defined]
        self.did: list[tuple[str, Any]] = []
        for name, value in (("_execute", lambda action, args, *_: self.did.append((action, args)) or f"did {action}"), ("look", lambda fresh=False: WORLD), ("_locked", lambda _: ""), ("_focus_target", lambda: None)):
            setattr(self.agent, name, value)
        for patch in (mock.patch.object(agent_module.brain, "installed", return_value=True), mock.patch.object(agent_module, "write_log")):
            patch.start()
            self.addCleanup(patch.stop)

    def say(self, text: str, *ai: str, answer: str | None = None) -> str:
        self.agent.brain = FakeBrain(*ai)  # type: ignore[assignment]
        self.asked: list[str] = []
        self.host.ask = lambda q: self.asked.append(q) or answer  # type: ignore[method-assign, func-returns-value]
        return self.agent.run(self.agent.heard([text]).text, Control(), spoken=True).summary

    def test_the_reported_case(self) -> None:
        self.assertEqual(self.say("Hi Can u hear me ?", "Yes, I can hear you. How can I help you today?"), "Yes, I can hear you.")
        self.assertEqual(self.shown[0], "Yes, I can hear you.")
        self.assertFalse(self.did)

    def test_it_never_claims_to_have_done_something(self) -> None:
        self.assertEqual(self.say("how is it going?", "All good. I have opened Chrome for you."), "All good.")

    def test_thanks_complaints_and_what_sky_is_need_no_ai(self) -> None:
        self.assertEqual(self.say("thank you so much"), "You're welcome!")
        self.assertIn("sorry", self.say("you are not listening to me"))
        self.assertIn("not a person", self.say("are you a real person"))

    def test_advice_is_for_the_ai_and_steps_are_for_the_web(self) -> None:
        self.assertEqual((kinds("how can I sleep better"), kinds("why is the sky blue")), (["groq"], ["groq"]))
        self.assertEqual((kinds("how do I take a screenshot in Windows"), kinds("how to make tea")), (["lookup"], ["lookup"]))
        self.assertIn("can be wrong", self.say("why is the sky blue", "Because of the air."))

    def test_another_one(self) -> None:
        self.say("tell me a joke", "Knock knock.")
        self.say("another one", "Who is there?")
        self.assertEqual(self.agent.brain.seen[0][-1]["content"], "tell me another joke")  # type: ignore[attr-defined]

    def test_a_question_inside_an_instruction_uses_the_memory(self) -> None:
        self.say("my name is Maple")
        self.assertIn("Your name is Maple.", self.say("open Notepad, what's my name?"))
        self.assertEqual([a for a, _ in self.did], ["open_app"])

    def test_reply_and_action(self) -> None:
        said = self.say("tell me a joke and open Notepad", "Why did the hen cross the road?")
        self.assertIn("hen", said)
        self.assertEqual([a for a, _ in self.did], ["open_app"])

    def test_the_conversation_is_known_to_the_ai(self) -> None:
        self.say("my name is Maple")
        self.say("tell me about rain", "Rain is water that falls from clouds.")
        self.say("why does it fall", "Because of gravity.")
        sent = self.agent.brain.seen[0]  # type: ignore[attr-defined]
        self.assertIn("Maple", sent[0]["content"])
        self.assertIn("Rain is water", str(sent))

    def test_a_suggestion_is_asked_about_once(self) -> None:
        self.say("I need my letters", "open gmail", answer="yes")
        self.assertEqual((len(self.asked), [a for a, _ in self.did]), (1, ["open_app"]))
        self.say("I need my letters")
        self.assertEqual((len(self.asked), [a for a, _ in self.did]), (0, ["open_app", "open_app"]))

    def test_no_means_no(self) -> None:
        self.assertIn("other words", self.say("I need my letters", "open gmail", answer="no"))
        self.assertFalse(self.did)
        self.assertFalse(self.agent.mind.phrases)

    def test_look_it_up_and_try_again(self) -> None:
        self.say("tell me about black holes", "They are dense.")
        with mock.patch.object(self.agent, "_run_instant", return_value=agent_module.RunResult("Searched.", True)) as run:
            self.say("look it up")
        self.assertIn("black holes", str(run.call_args[0][0]))
        self.say("open Notepad")
        self.say("try again")
        self.assertEqual([a for a, _ in self.did], ["open_app", "open_app"])

    def test_the_person_i_told_about(self) -> None:
        self.say("my manager is Maple Leaf")
        self.say("message my manager on WhatsApp saying I am late")
        self.assertEqual(self.did[0][1]["person"], "Maple Leaf")


class Hearing(unittest.TestCase):
    @staticmethod
    def sound(level: int, blocks: int) -> list[array[int]]:
        rng = random.Random(1)
        return [array("h", (rng.randint(-level, level) for _ in range(voice.BLOCK))) for _ in range(blocks)]

    def test_a_quiet_voice_counts_and_loud_noise_does_not(self) -> None:
        quiet, loud = self.sound(150, 20), self.sound(6000, 20)
        heard = voice.Segmenter(lambda _: True)
        for block in quiet:
            heard.feed(block)
        self.assertTrue(heard.active)
        deaf = voice.Segmenter(lambda _: False)
        for block in loud:
            deaf.feed(block)
        self.assertFalse(deaf.active)

    def test_the_detector_comes_with_the_program(self) -> None:
        detector = ears.speech_detector()
        assert detector is not None
        self.assertFalse(any(detector(b) for b in self.sound(3000, 40)))

    def test_a_dead_microphone_is_told_once(self) -> None:
        said: list[int] = []
        listener = voice.Listener(lambda _: None, lambda _: None, on_dead=lambda: said.append(1), timeout=60)

        class Stream:
            def __init__(self, callback: Any, **_: Any) -> None:
                self.callback = callback

            def __enter__(self) -> None:
                for _ in range(260):
                    self.callback(bytes(voice.BLOCK * 2), 0, None, None)

            def __exit__(self, *_: Any) -> None: ...

        with mock.patch.dict("sys.modules", sounddevice=mock.Mock(RawInputStream=Stream)):
            listener.start()
            deadline = time.monotonic() + 5
            while not said and time.monotonic() < deadline:
                time.sleep(0.02)
            time.sleep(0.2)
            listener.stop()
        self.assertEqual(said, [1])


_really_installed = ears.installed  # the tests below put their own in its place


class BetterHearing(unittest.TestCase):
    """The larger recognition for doubtful sentences: beside the two quick ones, and never at the cost of hearing nothing."""

    def setUp(self) -> None:
        self.here = {"large", ears.SECOND, ears.BETTER}
        self.made: list[str] = []
        self.broken = ""

        def make(encoder: str, **_: Any) -> str:
            name = "ultra" if "ultra" in encoder else "110m"
            self.made.append(name)
            if name == self.broken:
                raise RuntimeError("bad file")
            return name

        kit = mock.Mock()
        kit.OfflineRecognizer.from_transducer = make
        for patch in (mock.patch.dict("sys.modules", sherpa_onnx=kit), mock.patch.object(ears, "installed", self.here.__contains__), mock.patch.object(ears, "memory_gb", side_effect=lambda: self.memory), mock.patch.object(ears.Ears, "_read", return_value="")):
            patch.start()
            self.addCleanup(patch.stop)
        self.memory = 16.0
        self.ears = ears.Ears()

    def second(self, better: bool) -> str:
        self.ears.better = better
        self.assertTrue(self.ears.load())
        return self.ears.second

    def test_it_can_be_switched_off_and_is_never_part_of_the_first_download(self) -> None:
        self.assertTrue(Settings().exact_hearing)
        self.assertEqual((self.second(False), self.ears.judges), (ears.SECOND, False))
        self.assertNotIn(ears.BETTER, ears.wanted())

    def test_on_and_off_again(self) -> None:
        self.assertEqual([(self.second(on), self.ears.judges) for on in (True, True, False)], [(ears.SECOND, True), (ears.SECOND, True), (ears.SECOND, False)])
        self.assertEqual(self.made, ["110m", "ultra"])

    def test_the_same_sentence_is_judged_once(self) -> None:
        self.second(True)
        words = array("h", [3000, -3000] * 8000)
        with mock.patch.object(ears.Ears, "_read", return_value="open Word") as read:
            self.assertEqual([self.ears.judge(words), self.ears.judge(words + array("h", bytes(3200)))], ["open Word"] * 2)
            self.assertEqual(read.call_count, 1)

    def test_a_download_that_is_stopped_while_unpacking_is_not_lost(self) -> None:
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(ears, "DATA_DIR", Path(folder)):
            name = ears.MODELS[ears.BETTER][0]
            packed = Path(folder) / "made.tar.bz2"
            with tarfile.open(packed, "w:bz2") as tar:
                for file in (*ears._SECOND_FILES, "README.md", "encoder.int8.weights"):
                    member = tarfile.TarInfo(f"{name}/{file}")
                    member.size = 3
                    tar.addfile(member, io.BytesIO(b"abc"))
            stop = [True]
            with mock.patch.object(ears, "fetch", lambda _url, _size, _digest, target, *_: shutil.copy(packed, target)):
                with self.assertRaises(ears.Stopped):
                    ears.download(ears.BETTER, stopped=lambda: stop[0])
                self.assertEqual([p.name for p in (Path(folder) / "speech").iterdir()], [f"{name}.tar.bz2.part"])
                stop[0] = False
                ears.download(ears.BETTER, stopped=lambda: stop[0])
            self.assertEqual(len(list(ears.folder(ears.BETTER).iterdir())), 6)
            ears.remove(ears.BETTER)
            self.assertEqual(list((Path(folder) / "speech").iterdir()), [])

    def test_without_the_numbers_of_its_encoder_it_is_not_there(self) -> None:
        """An archive from before 25 December 2026 has no such file, and the recogniser of today's archive does not load without it."""
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(ears, "folder", lambda model: Path(folder) / model):
            for model in (ears.SECOND, ears.BETTER):
                (Path(folder) / model).mkdir()
                for file in ears._SECOND_FILES:
                    (Path(folder) / model / file).write_bytes(b"abc")
            self.assertEqual([_really_installed(m) for m in (ears.SECOND, ears.BETTER)], [True, False])
            (Path(folder) / ears.BETTER / "encoder.int8.weights").write_bytes(b"abc")
            self.assertTrue(_really_installed(ears.BETTER))

    def test_the_usual_one_stays_if_it_is_missing_broken_or_the_pc_is_small(self) -> None:
        self.broken = "ultra"
        self.assertEqual(self.second(True), ears.SECOND)
        self.here.discard(ears.BETTER)
        self.assertEqual(self.second(True), ears.SECOND)
        self.here.add(ears.BETTER)
        self.broken, self.memory = "", 8.0
        self.assertEqual(self.second(True), ears.SECOND)
        self.assertFalse(ears.better_possible() or self.ears.judges)


if __name__ == "__main__":
    unittest.main()
