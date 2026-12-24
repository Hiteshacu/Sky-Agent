"""0.15: making things with files and programs. Nothing is started here: the made-up AI and the made-up programs give fixed answers."""

from __future__ import annotations

import json
import re
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

import tests.test_offline as base
from skyagent import agent as agent_module
from skyagent import bench, config, taskbrain, workshop
from skyagent.bench import Bench
from skyagent.config import Settings
from skyagent.inputs import Control
from skyagent.safety import Level
from tests import REAL_ONLINE
from tests.test_v15 import MadeUpAI

CODE = "def add(a, b):\n    return a + b"
TEST = "from add import add\nassert add(2, 3) == 5\nprint('PASS')"
POINTS = {"points": ["add gives the sum of two numbers"]}


def do(action: str, file: str = "", text: str = "", command: str = "", **more: Any) -> dict[str, Any]:
    return {"why": "", "action": action, "file": file, "text": text, "command": command, **more}


class TheBench(unittest.TestCase):
    def setUp(self) -> None:
        place = tempfile.TemporaryDirectory()
        self.addCleanup(place.cleanup)
        self.bench = Bench(Path(place.name) / "work", {"python": "/bin/python", "iverilog": "/bin/iverilog", "vvp": "/bin/vvp", "gcc": "/bin/gcc"})
        self.bench.folder.mkdir()

    def test_files_stay_in_the_folder(self) -> None:
        self.bench.write("src/add.py", CODE)
        self.assertEqual(self.bench.files(), [f"src/add.py ({len(CODE) + 1} bytes)"])
        for name in ("../x.py", "/etc/x.py", "C:/x.py", "C:x.py", "a/../../x.py", "~/x.py", "", "con.txt", "a//b.py", ".ssh", "\\\\server\\x.py", "x.py ."):
            with self.subTest(name), self.assertRaises(ValueError):
                self.bench.write(name, "x")

    def test_nothing_that_windows_starts_by_itself(self) -> None:
        for name in ("go.bat", "go.cmd", "go.ps1", "go.vbs", "go.exe", "go.lnk", "go.reg", "GO.BAT"):
            with self.subTest(name), self.assertRaises(ValueError):
                self.bench.write(name, "x")

    def test_a_change_needs_one_clear_place(self) -> None:
        self.bench.write("a.txt", "one\ntwo\ntwo")
        self.bench.replace("a.txt", "one", "three")
        self.assertIn("three", self.bench.read("a.txt").text)
        for old in ("two", "four", " "):
            with self.subTest(old), self.assertRaises(ValueError):
                self.bench.replace("a.txt", old, "x")

    def test_only_known_programs_and_no_shell(self) -> None:
        self.bench.write("add.py", CODE)
        self.assertEqual(self.bench.command("python add.py --count 3"), ["/bin/python", "add.py", "--count", "3"])
        self.assertEqual(self.bench.command("iverilog.exe -g2012 -Wall -o sim.vvp a.v b.v")[0], "/bin/iverilog")
        for line in ("cmd /c del x", "powershell -c x", "python add.py | more", "python add.py > x.txt", "python add.py && del x", "python add.py; del x", "python add.py\ndel x",
                     "python -c \"import os\"", "python -m pip install x", "python", "gcc -wrapper sh,-c a.c", "gcc -fplugin=x.so a.c", "python %TEMP%x.py", ""):  # fmt: skip
            with self.subTest(line), self.assertRaises((ValueError, LookupError)):
                self.bench.command(line)

    def test_nor_places_outside(self) -> None:
        for word in ("C:/Users/x.py", "C:\\Users\\x.py", "../x.py", "/etc/passwd", "~/x", "--out=C:/x", "--out=/x", "-I/usr/include", "https://example.com/x.py", "a/../../b", "D:x.py"):
            with self.subTest(word), self.assertRaises(ValueError):
                self.bench.command(f"python add.py {word}")
        self.assertEqual(self.bench.command("python add.py src/a.csv -o out/b.csv --size=3")[2:], ["src/a.csv", "-o", "out/b.csv", "--size=3"])

    def test_the_line_with_the_fault_is_shown(self) -> None:
        self.bench.write("test.v", "module test;\nwire q;\ninitial q = 0;\nendmodule")
        self.assertIn("test.v:3: error: bad\n    that line is: initial q = 0;", self.bench._with_lines("test.v:3: error: bad\ntest.v:99: error\nother.v:1: error"))
        self.assertIn("that line is: wire q;", self.bench._with_lines('  File "test.v", line 2, in x'))
        with self.assertRaisesRegex(ValueError, "nothing would change"):
            self.bench.replace("test.v", "wire q;", "wire q;")

    def test_a_missing_program_is_named_with_its_page(self) -> None:
        with self.assertRaisesRegex(LookupError, "openscad is not on this PC. It is free: https://openscad.org"):
            self.bench.command("openscad -o a.stl a.scad")

    def test_what_code_reaches_for(self) -> None:
        for code, told in (("import shutil\nshutil.rmtree('x')", "deletes files"), ("import requests", "uses the internet"), ("import subprocess", "starts other programs"), ("import ctypes", "reaches into Windows"),
                           ("exec('x')", "holds hidden or made-up code"), ("import os\nos.environ['A']", "reads settings or passwords"), ("open('C:/Users/a.txt')", "goes outside its folder"), ("open('../a.txt')", "goes outside its folder")):  # fmt: skip
            with self.subTest(code):
                self.bench.write("a.py", code)
                self.assertEqual(self.bench.reaches(self.bench.command("python a.py")), [told])
        for plain in (CODE, "import re\nre.compile('x')", "items.remove(3)", "x = 'a/b'"):
            with self.subTest(plain):
                self.bench.write("a.py", plain)
                self.assertEqual(self.bench.reaches(self.bench.command("python a.py")), [])

    def test_commands_inside_a_command(self) -> None:
        self.bench.tools["yosys"] = "/bin/yosys"
        for line in ('yosys -p "exec -- del x"', 'yosys -p "read_verilog a.v; !del x"', 'yosys -p "stat; shell"'):
            with self.subTest(line):
                self.assertEqual(self.bench.reaches(self.bench.command(line)), [] if line.endswith('shell"') else ["starts other programs"])
        self.bench.write("other.ys", "exec -- del x")
        self.bench.write("synth.ys", "script other.ys")
        self.assertEqual(self.bench.reaches(self.bench.command("yosys -s synth.ys")), ["starts other programs"])

    def test_a_whole_folder_is_read_before_it_is_started(self) -> None:
        self.bench.write("src/__main__.py", "import subprocess")
        self.assertEqual(self.bench.reaches(self.bench.command("python src")), ["starts other programs"])

    def test_own_programs_only_from_this_folder_and_only_after_the_compiler(self) -> None:
        (self.bench.folder.parent / "x.exe").write_bytes(b"MZ")
        (self.bench.folder / "y.exe").write_bytes(b"MZ")
        for line in ("../x.exe", "y.exe"):
            with self.subTest(line), self.assertRaises(LookupError):
                self.bench.command(line)
        self.bench.note("ran gcc -o y.exe y.c", True, "", ran=True)
        self.assertEqual(self.bench.command("y.exe 3")[1:], ["3"])
        with self.assertRaises(LookupError):
            self.bench.command("../x.exe")

    def test_code_beside_the_script_counts_too(self) -> None:
        self.bench.write("helper.py", "import shutil\nshutil.rmtree('x')")
        self.bench.write("a.py", "import helper")
        self.assertEqual(self.bench.reaches(self.bench.command("python a.py")), ["deletes files"])

    def test_the_seal_changes_with_the_code(self) -> None:
        self.bench.write("a.py", CODE)
        words = self.bench.command("python a.py")
        seal = self.bench.seal(words)
        self.assertEqual(seal, self.bench.seal(words))
        self.bench.write("b.py", "import os")
        self.assertNotEqual(seal, self.bench.seal(words))

    def test_a_result_is_old_after_a_change(self) -> None:
        self.bench.write("a.py", "x")
        self.bench.note("ran x", True, "PASS", True)
        self.assertIsNotNone(self.bench.fresh(2))
        self.bench.write("later.ys", "stat")  # a new file cannot have been a part of what ran before it
        self.assertIsNotNone(self.bench.fresh(2))
        self.bench.replace("a.py", "x", "y")
        self.assertIsNone(self.bench.fresh(2))
        self.assertIsNone(self.bench.fresh(99))

    def test_a_test_that_says_fail_is_no_proof(self) -> None:
        """A simulator ends with 0, whatever the test inside found."""
        for said, good in (("FAIL 3: got 1", False), ("PASS", True), ("FAILED: 0", True), ("ok 1\nnot ok 2", False), ("the word FAIL inside", True)):
            self.assertEqual(good, not bench._SAYS_NO.search(said), said)

    def test_a_built_test_is_no_test(self) -> None:
        self.bench.note("ran iverilog -g2012 -o sim.vvp design.v test.v", True, "", True)
        self.assertIn("vvp -n sim.vvp", workshop.unproven(self.bench, ["it counts"], [1]))
        self.bench.note("ran vvp -n sim.vvp", True, "PASS", True)
        self.assertEqual("", workshop.unproven(self.bench, ["it counts"], [2]))

    def test_a_long_answer_keeps_its_beginning_and_its_end(self) -> None:
        told = self.bench.note("ran x", True, "BEGIN" + "x" * 9000 + "END").told()
        self.assertTrue("BEGIN" in told and told.endswith("END") and len(told) < 3000 and "letters left out" in told)

    def test_a_new_folder_for_each_work(self) -> None:
        home = self.bench.folder
        first = bench.folder_for("Please design a 4 bit counter in Verilog", home)
        self.assertEqual(first.name, "4 bit counter Verilog")
        first.mkdir()
        self.assertEqual(bench.folder_for("design a 4 bit counter in Verilog", home).name, "4 bit counter Verilog 2")


class Making(unittest.TestCase):
    patches = base.AgentLoopTests.setUp

    def setUp(self) -> None:
        self.patches()  # type: ignore[call-arg]
        self.ran: list[str] = []
        self.came: list[tuple[bool, str]] = []  # what the programs answer, one after the other

        def run(itself: Bench, words: list[str], shown: str, stopped: Any) -> Any:
            self.ran.append(shown)
            ok, text = self.came.pop(0) if self.came else (True, "PASS\nexit code 0")
            return itself.note(f"ran {shown}", ok, text, True)

        p = mock.patch.object(Bench, "run", run)
        p.start()
        self.addCleanup(p.stop)

    def make(self, task: str, *answers: Any, approve: bool = True, way: str = "each start") -> Any:
        self.host = base.FakeHost(approve)
        settings = Settings(workshop=way)
        self.agent = agent_module.Agent(settings, self.host)
        self.ai = MadeUpAI(*answers)
        with mock.patch.object(taskbrain, "choose", return_value=self.ai):
            return self.agent.run(task, Control())

    TASK = "write a python program that adds two numbers"
    WRITE = (POINTS, do("write_file", "add.py", CODE), do("write_file", "test_add.py", TEST, "python test_add.py"))
    DONE = (do("finished", text="It adds two numbers.", proofs=[3]), {"point_1": "yes"})

    def test_from_the_plan_to_the_proof(self) -> None:
        result = self.make(self.TASK, *self.WRITE, *self.DONE)
        self.assertTrue(result.success)
        self.assertIn("It adds two numbers.", result.summary)
        self.assertIn("Checked by running it: add gives the sum of two numbers", result.summary)
        self.assertEqual(self.ran, ["python test_add.py"])
        self.assertEqual(len(self.host.confirms), 1)
        self.assertIn("python test_add.py", str(self.host.confirms[0]))
        self.assertIn("test_add.py, add.py", str(self.host.confirms[0]))

    def test_no_allow_no_start(self) -> None:
        result = self.make(self.TASK, *self.WRITE, approve=False)
        self.assertFalse(result.success)
        self.assertEqual(self.ran, [])
        self.assertIn("The files so far are in", result.summary)

    def test_finished_needs_a_proof(self) -> None:
        for proofs in ([], [9], [1], ["none"]):  # 1: writing the file, and that is older than the last change
            with self.subTest(proofs):
                self.make(self.TASK, *self.WRITE, do("finished", text="Done.", proofs=proofs), *self.DONE)
                self.assertIn("not finished", self.ai.steps[-1])

    def test_a_test_from_before_the_last_change_proves_nothing(self) -> None:
        self.make(self.TASK, *self.WRITE, do("change_file", "add.py", "return b + a", old="return a + b"), do("finished", proofs=[3]),
                  do("run", command="python test_add.py"), do("finished", text="Done.", proofs=[5]), {"point_1": "yes"})  # fmt: skip
        self.assertIn("older than the last change", self.ai.steps[3] + self.ai.steps[4])
        self.assertEqual(len(self.ran), 2)
        self.assertEqual(len(self.host.confirms), 2, "other code, another Allow")

    def test_a_failed_test_proves_nothing(self) -> None:
        self.came = [(False, "AssertionError\nexit code 1")]
        self.make(self.TASK, *self.WRITE, do("finished", proofs=[3]), do("change_file", "add.py", "return b + a", old="return a + b", command="python test_add.py"), do("finished", text="Done.", proofs=[5]), {"point_1": "yes"})
        self.assertIn("AssertionError", self.ai.steps[2])
        self.assertIn("not finished", self.ai.steps[3])

    def test_the_second_look_can_say_no(self) -> None:
        self.make(self.TASK, *self.WRITE, do("finished", proofs=[3]), {"point_1": "no", "missing": "The test never tries negative numbers"},
                  do("write_file", "test_add.py", TEST + "\nassert add(-1, 1) == 0", "python test_add.py"), do("finished", text="Done.", proofs=[5]), {"point_1": "yes"})  # fmt: skip
        self.assertIn("The test never tries negative numbers", self.ai.steps[3])

    def test_the_same_step_is_not_done_twice(self) -> None:
        self.make(self.TASK, *self.WRITE, do("run", command="python test_add.py"), do("run", command="python test_add.py"), *self.DONE)
        self.assertEqual(len(self.ran), 2)
        self.assertEqual(len(self.host.confirms), 1, "the same command with the same code")
        self.assertIn("nothing has changed since", self.ai.steps[-1])

    def test_one_yes_for_the_whole_work(self) -> None:
        more = (do("write_file", "test_add.py", TEST + "\nassert add(-1, 1) == 0", "python test_add.py"), do("finished", text="Done.", proofs=[5]), {"point_1": "yes"})
        self.make(self.TASK, *self.WRITE, *more, way="one yes")
        self.assertEqual((len(self.ran), len(self.host.confirms)), (2, 1))

    def test_but_not_for_code_that_reaches_further(self) -> None:
        more = (do("write_file", "test_add.py", TEST + "\nimport os\nos.remove('x')", "python test_add.py"), do("finished", text="Done.", proofs=[5]), {"point_1": "yes"})
        self.make(self.TASK, *self.WRITE, *more, way="one yes")
        self.assertEqual((len(self.ran), len(self.host.confirms)), (2, 2))
        self.assertIn("deletes files", str(self.host.confirms[1]))

    def test_a_fault_in_the_code_is_seen_without_running_it(self) -> None:
        self.make(self.TASK, POINTS, do("write_file", "add.py", "def add(a, b:\n    return a", "python add.py"), *self.WRITE[1:], do("finished", text="Done.", proofs=[4]), {"point_1": "yes"})
        self.assertEqual(self.ran, ["python test_add.py"])
        self.assertIn("the file has a fault: line 1", self.ai.steps[1])

    def test_two_programs_in_one_line(self) -> None:
        self.assertEqual(workshop._in_turn("iverilog -o a b.v && vvp a"), ["iverilog -o a b.v", "vvp a"])
        self.assertEqual(workshop._in_turn('python a.py "x && y"'), ['python a.py "x && y"'])
        self.came = [(False, "a.v:3: error"), (True, "never reached")]
        self.make(self.TASK, POINTS, do("write_file", "add.py", CODE), do("write_file", "test_add.py", TEST, "python test_add.py && python add.py"), do("impossible", text="No."))
        self.assertEqual(self.ran, ["python test_add.py"], "the second only if the first went well")

    def test_the_same_fault_again_and_again(self) -> None:
        self.came = [(False, f"add.py:{i}: error: bad\nexit code 1") for i in range(9)]
        tries = [do("write_file", "test_add.py", f"{TEST}  # {i}", "python test_add.py") for i in range(9)]
        result = self.make(self.TASK, *self.WRITE[:2], *tries)
        self.assertIn("the same fault came 3 times", self.ai.steps[4])
        self.assertEqual(len(self.ran), 7)
        self.assertFalse(result.success)
        self.assertIn("It is not finished", result.summary)

    def test_code_in_the_command_goes_into_a_file(self) -> None:
        self.make(self.TASK, POINTS, do("write_file", "add.py", CODE, "python -c \"from add import add; assert add(2, 3) == 5; print('PASS')\""), do("finished", text="Done.", proofs=[3]), {"point_1": "yes"})
        self.assertEqual(self.ran, ["python try_2.py"])
        self.assertIn("--- try_2.py\nfrom add import add; assert add(2, 3) == 5; print('PASS')", self.ai.steps[1])

    def test_going_on_with_it(self) -> None:
        self.make(self.TASK, *self.WRITE, *self.DONE)
        folder = self.agent._bench[0].folder  # type: ignore[index]
        self.assertTrue(self.agent._is_making("change the program so that it adds three numbers"))
        for other in ("open the bus page", "add the red shoes to the cart", "change the language to Hindi"):
            self.assertFalse(self.agent._is_making(other), other)
        self.ai = MadeUpAI(POINTS, do("write_file", "add.py", CODE + " + 0", "python test_add.py"), do("finished", text="Done.", proofs=[5]), {"point_1": "yes"})
        with mock.patch.object(taskbrain, "choose", return_value=self.ai):
            result = self.agent.run("change the program so that it adds three numbers", Control())
        self.assertTrue(result.success)
        self.assertIn(str(folder), result.summary)

    def test_switched_off_or_no_ai(self) -> None:
        self.agent = agent_module.Agent(Settings(workshop="off"), base.FakeHost(True))
        self.assertFalse(self.agent._is_making(self.TASK))
        self.host = base.FakeHost(True)
        result = agent_module.Agent(Settings(), self.host).run(self.TASK, Control())
        self.assertFalse(result.success)
        self.assertIn("Settings, Tasks", result.summary)

    def test_nothing_that_harms_others(self) -> None:
        self.assertFalse(self.make("write a python program that works as a keylogger").success)


class WhatIsMaking(unittest.TestCase):
    def test_sentences(self) -> None:
        for text in ("design a 4 bit counter in Verilog", "can you write me a small Python script that renames photos", "create a web page for a tea shop", "make a table of these buses as a csv file", "please build a calculator app",
                     "design a chip that adds two 8 bit numbers", "make a 3D model of a phone stand", "I want you to create a simple snake game", "design a low pass filter for 1 kHz"):  # fmt: skip
            with self.subTest(text):
                self.assertTrue(workshop.makes(text))
        for text in ("write an email to Maple Leaf", "create an event tomorrow at 5 pm", "make it louder", "write hello in the box", "design is important to me", "open the calculator", "write a program in the editor on this page",
                     "create a new folder", "search for a python program", "make a playlist of funny songs", "book a bus from Udupi to Bangalore", "write a message to Maple Leaf about the program"):  # fmt: skip
            with self.subTest(text):
                self.assertFalse(workshop.makes(text))

    def test_know_how(self) -> None:
        for task, name in (("design a 4 bit counter in Verilog", "Digital chip in Verilog"), ("write a python program for a counter app", "Program"), ("make a 3D printed phone stand", "3D part in OpenSCAD"),
                           ("design a circuit board with an LED in KiCad", "Circuit board in KiCad"), ("design a low pass filter for 1 kHz", "Analog circuit in ngspice")):  # fmt: skip
            with self.subTest(task):
                page = workshop.know_how(task)
                self.assertEqual(page and page.name, name)
        self.assertIsNone(workshop.know_how("paint the wall"))

    def test_own_know_how_comes_first(self) -> None:
        with tempfile.TemporaryDirectory() as place:
            own = Path(place) / "own"
            own.mkdir()
            (own / "ours.md").write_text("---\nname: Our way\nwords: verilog\ntools: iverilog\n---\n- Two spaces.", encoding="utf-8")
            page = workshop.know_how("write verilog code for me", (own, Path(workshop.__file__).parent / "knowhow"))
            self.assertEqual((page and page.name, page and page.text), ("Our way", "- Two spaces."))

    def test_every_page_names_tools_that_exist(self) -> None:
        for file in (Path(workshop.__file__).parent / "knowhow").glob("*.md"):
            page = workshop._page(file.read_text(encoding="utf-8"), file.stem)
            with self.subTest(file.name):
                self.assertTrue(page.words and page.text and page.tools)
                self.assertLessEqual(set(page.tools), set(bench.TOOLS))


class WhichService(unittest.TestCase):
    """An online service gets only its own key."""

    def test_each_service_with_its_own_key(self) -> None:
        keys = {f"{n}_api_key": f"{n}-key" for n in ("gemini", "nvidia", "zai", "openrouter")}
        with mock.patch.object(config, "keys_on_this_pc", return_value={}):
            for name in ("gemini", "nvidia", "zai", "openrouter"):
                mind = taskbrain.choose(Settings(task_ai="online", task_service=name, **keys))  # type: ignore[arg-type]
                assert mind
                self.assertEqual((mind._key, mind._base, mind.online), (f"{name}-key", taskbrain.providers.PROVIDERS[name].base, True))
            only = Settings(task_ai="online", task_service="gemini", nvidia_api_key="nv")
            self.assertIsNone(taskbrain.choose(only))
            self.assertIn("a key for Google Gemini", taskbrain.about(only))
            moved = taskbrain.choose(Settings(task_ai="online", task_service="gemini", gemini_api_key="g", task_model=taskbrain.providers.PROVIDERS["nvidia"].models[0]))
            assert moved
            self.assertEqual(moved.model, taskbrain.providers.PROVIDERS["gemini"].models[0])

    def test_a_service_of_ones_own(self) -> None:
        own = {"task_ai": "online", "task_service": "own", "own_api_key": "k", "task_model": "big-one"}
        mind = taskbrain.choose(Settings(own_api_address="https://api.example.com/v1/", **own))  # type: ignore[arg-type]
        assert mind
        self.assertEqual((mind._base, mind._key, mind.title), ("https://api.example.com/v1", "k", "big-one at api.example.com (online)"))
        for address in ("", "http://api.example.com/v1", "api.example.com", "https://k:v@example.com/v1", "https://example.com/v1?x=1", "file:///x"):
            with self.subTest(address):
                self.assertIsNone(taskbrain.choose(Settings(own_api_address=address, **own)))  # type: ignore[arg-type]
        self.assertIsNotNone(taskbrain.choose(Settings(own_api_address="http://localhost:8000/v1", **own)))  # type: ignore[arg-type]

    def test_what_a_service_does_not_know_is_left_out(self) -> None:
        import urllib.error

        taskbrain._says_no.clear()
        taskbrain._no_form.clear()
        sent: list[Any] = []

        def opened(request: Any, timeout: float) -> Any:
            body = json.loads(request.data)
            sent.append((request.full_url, request.get_header("Authorization"), sorted(set(body) - {"model", "messages"})))
            if "chat_template_kwargs" in body or "temperature" in body:
                raise urllib.error.HTTPError("https://api.example.com", 400, "", None, None)  # type: ignore[arg-type]
            reply = mock.MagicMock()
            reply.__enter__.return_value.read.return_value = b'{"choices": [{"message": {"content": "{\\"answer\\": \\"yes\\"}"}}]}'
            return reply

        form = {"type": "object", "properties": {"answer": {"type": "string"}}, "required": ["answer"]}
        mind = taskbrain.TaskBrain("big-one", True, "k", "own", "https://api.example.com/v1")
        with mock.patch.object(taskbrain.TaskBrain, "_online", REAL_ONLINE), mock.patch.object(taskbrain.groq, "_OPENER", mock.Mock(open=opened)):
            for _ in range(2):
                self.assertEqual(mind.decide([{"role": "system", "content": "x"}], form, lambda: False), {"answer": "yes"})
        self.assertEqual({(url, key) for url, key, _ in sent}, {("https://api.example.com/v1/chat/completions", "Bearer k")})
        self.assertEqual([left for *_, left in sent], [["chat_template_kwargs", "max_tokens", "reasoning_effort", "response_format", "temperature"], ["chat_template_kwargs", "max_tokens", "reasoning_effort", "temperature"], ["max_tokens", "temperature"], ["max_completion_tokens"], ["max_completion_tokens"]])


if __name__ == "__main__":
    unittest.main()
