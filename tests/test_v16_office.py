"""Office work without the mouse: files, tables, papers, things for later, and showing. Everything in a temporary folder."""

import os
import tempfile
import time
import unittest
import zipfile
from datetime import date, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest import mock

from skyagent import agent as agents
from skyagent import apps, bench, desk, files, jobs, later, papers, product, reading, tables, teacher, workshop
from skyagent.config import Settings
from skyagent.inputs import Control
from skyagent.safety import Level

from .test_offline import FakeHost

NAMES = {"downloads": "Downloads", "documents": "Documents", "desktop": "Desktop", "pictures": "Pictures"}


class Folder(unittest.TestCase):
    def setUp(self) -> None:
        self._t = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self._t.cleanup)
        self.root = Path(self._t.name)
        for n in NAMES.values():
            (self.root / n).mkdir()

        def place(name: str) -> Path | None:
            key = name.strip().lower().removeprefix("my ").removesuffix(" folder")
            return self.root / NAMES[files._CALLED.get(key, key)] if files._CALLED.get(key, key) in NAMES else None

        for target, attribute, new in ((files, "place", place), (workshop, "home", lambda: self.root / "Documents" / "Sky Agent"), (product, "data_dir", lambda: self.root / "data"), (apps, "open_file", lambda p: 0)):
            patch = mock.patch.object(target, attribute, new)
            patch.start()
            self.addCleanup(patch.stop)
        self.down = self.root / "Downloads"

    def put(self, *names: str, where: str = "Downloads") -> None:
        for n in names:
            (self.root / where / n).write_text(f"this is {n}", encoding="utf-8")

    def agent(self, approve: bool = True) -> agents.Agent:
        a = agents.Agent(Settings(), FakeHost(approve))
        a._focus_target = lambda: None  # type: ignore[method-assign]
        a._log = lambda *_, **__: None  # type: ignore[method-assign]
        a.later = later.Later(self.root / "later.json")
        return a

    def say(self, sentence: str, approve: bool = True, a: agents.Agent | None = None) -> agents.RunResult:
        self.a = a or self.agent(approve)
        return self.a.run(sentence, Control())


class FolderThenOpen(Folder):
    def test_the_rest_is_no_name(self) -> None:
        with mock.patch.object(apps, "show_folder", return_value=7) as shown:
            result = self.say("make a folder named my app in documents and open it in vs code")
            self.assertEqual((result.success, shown.call_args.args[1:]), (True, (self.root / "Documents" / "my app", "vs code")), result)
            self.say("create a folder called trip then open it")
            self.assertEqual(shown.call_args.args[2], "")
        wish = files.wish("make a folder named salt and pepper in documents")
        assert wish is not None
        self.assertEqual(wish.to, "documents/salt and pepper")
        self.assertIsNone(files.wish("make a folder named maple and make a python file in it called reverse"))


class ProgramNames(unittest.TestCase):
    def test_a_missing_word_is_another_program(self) -> None:
        index = apps.AppIndex(Path("never-written.json"))
        index._apps = [apps.App("Visual Studio", "a"), apps.App("Notepad", "b")]
        self.assertIsNone(index.find("vs code"))
        self.assertEqual(getattr(index.find("note pad"), "name", ""), "Notepad")  # said a little differently
        self.assertEqual(getattr(index.find("visual studo"), "name", ""), "Visual Studio")
        index._apps.append(apps.App("Visual Studio Code", "c"))
        self.assertEqual(getattr(index.find("vs code"), "target", ""), "c")


class FolderInAProgram(unittest.TestCase):
    def test_the_program_gets_the_folder_and_only_its_name_in_a_window_proves_it(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as t:
            menu = Path(t) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Visual Studio Code"
            menu.mkdir(parents=True)
            link = menu / "Visual Studio Code.lnk"
            link.write_bytes(b"")
            folder = Path(t) / "my app"
            folder.mkdir()
            index = apps.AppIndex(Path(t) / "index.json")
            index._apps = [apps.App("Visual Studio Code", "Some.Name")]
            old, new = SimpleNamespace(hwnd=1, title="notes - Visual Studio Code"), SimpleNamespace(hwnd=2, title="my app - Visual Studio Code")
            windows = [old]
            started: list[Any] = []

            def start(what: Any, arguments: str = "") -> None:
                started.append((str(what), arguments))
                windows.append(new)

            with mock.patch.dict(os.environ, {"APPDATA": t}), mock.patch.object(apps.os, "startfile", start, create=True), mock.patch.multiple(apps.winapi, app_windows=lambda: list(windows), focus_window=mock.DEFAULT, foreground_window=lambda: 1, root_window=lambda h: h, user32=mock.DEFAULT):
                self.assertEqual(apps.show_folder(index, folder, "vs code"), 2)
                self.assertEqual(started, [(str(link), f'"{folder}"')])
                new.title = "Welcome - Visual Studio Code"
                with mock.patch.object(apps.time, "sleep"), mock.patch.object(apps.time, "monotonic", side_effect=[0.0, 1.0, 99.0]):
                    self.assertEqual(apps.show_folder(index, folder, "vs code"), 0)  # a window came, but not with this folder


class FilesTests(Folder):
    def test_sorting_shows_the_plan_first_and_can_be_taken_back(self) -> None:
        self.put("a.pdf", "b.PDF", "c.jpg", "d.xlsx", "Screenshot 1.png", "link.lnk", "half.zip.crdownload", "~$open.docx")
        before = sorted(p.name for p in self.down.iterdir())
        r = self.say("sort the files in my Downloads folder into folders by type")
        self.assertTrue(r.success, r.summary)
        [(asked, level)] = self.a.host.confirms  # type: ignore[attr-defined]
        self.assertEqual(level, Level.ALLOW)
        self.assertIn("PDF (2): a.pdf, b.PDF", asked)
        self.assertEqual({p.name for p in (self.down / "PDF").iterdir()}, {"a.pdf", "b.PDF"})
        self.assertTrue((self.down / "Screenshots" / "Screenshot 1.png").exists())
        for left in ("link.lnk", "half.zip.crdownload", "~$open.docx"):  # shortcuts, running downloads and open files stay
            self.assertTrue((self.down / left).exists())
        self.assertTrue(self.say("undo the last sorting of files").success)
        self.assertEqual(sorted(p.name for p in self.down.iterdir()), before)

    def test_without_allow_nothing_moves(self) -> None:
        self.put("a.pdf", "b.jpg")
        r = self.say("sort the files in my Downloads folder by type", approve=False)
        self.assertFalse(r.success)
        self.assertEqual(sorted(p.name for p in self.down.iterdir()), ["a.pdf", "b.jpg"])

    def test_no_file_is_written_over(self) -> None:
        self.put("Screenshot 1.png")
        (self.root / "Desktop" / "Review").mkdir()
        (self.root / "Desktop" / "Review" / "Screenshot 1.png").write_text("the old one")
        self.assertTrue(self.say("move all screenshots from Downloads to a folder called Review").success)
        self.assertEqual({p.read_text() for p in (self.root / "Desktop" / "Review").iterdir()}, {"the old one", "this is Screenshot 1.png"})

    def test_a_new_file_with_the_old_name_stays_when_work_is_taken_back(self) -> None:
        self.put("a.pdf")
        self.say("move the PDF files from my Downloads to Documents")
        (self.down / "a.pdf").write_text("newer")
        r = self.say("undo the last sorting")
        self.assertFalse(r.success)
        self.assertEqual((self.down / "a.pdf").read_text(), "newer")
        self.assertTrue((self.root / "Documents" / "a.pdf").exists())

    def test_which_files_are_meant(self) -> None:
        self.put("photo.jpg", "Screenshot 2.png", "invoice 7.pdf", "guide.pdf", "INV-12.docx")
        os.utime(self.down / "guide.pdf", (0, 0))
        every = files.inside(self.down)
        named = lambda what: [p.name for p in files.pick(every, what)]  # noqa: E731
        self.assertEqual(named("all PDF files"), ["guide.pdf", "invoice 7.pdf"])
        self.assertEqual(named("my photos"), ["photo.jpg"])
        self.assertEqual(named("the invoices"), ["INV-12.docx", "invoice 7.pdf"])
        self.assertEqual(named("files older than two weeks"), ["guide.pdf"])
        self.assertEqual(named("pdf files from today"), ["invoice 7.pdf"])

    def test_other_words_for_it(self) -> None:
        w = files.wish("my Downloads folder is a mess, please tidy it up")
        self.assertEqual((w.do, w.where), ("sort", "Downloads"))  # type: ignore[union-attr]
        self.assertIsNone(files.wish("put the receipts in my Downloads folder into a spreadsheet with total"))

    def test_new_names(self) -> None:
        self.put("x.jpg", "y.jpg")
        every = files.inside(self.down)
        plan = files.renamed(every, "Holiday 1, 2, 3")
        self.assertEqual(sorted(b.name for _, b in plan.moves), ["Holiday 01.jpg", "Holiday 02.jpg"])  # type: ignore[union-attr]
        self.assertIsNone(files.renamed(every, "date and company name"))  # that has to be read in the files
        self.assertEqual(files.clean_name('a:b/c "d"?.'), "a b c d")
        self.assertEqual(files.clean_name("con"), "con file")

    def test_same_files_zip_and_unzip(self) -> None:
        self.put("a.txt", "c.txt")
        (self.down / "b.txt").write_bytes((self.down / "a.txt").read_bytes())
        r = self.say("find duplicate files in my Downloads folder")
        self.assertIn("1 file is", r.summary)
        self.assertEqual(len(list(self.down.iterdir())), 3)  # only told, nothing deleted
        self.assertTrue(self.say("zip the folder called Downloads").success)
        with zipfile.ZipFile(self.root / "Downloads.zip") as z:
            self.assertEqual(len(z.namelist()), 3)
        with zipfile.ZipFile(self.down / "bad.zip", "w") as z:
            z.writestr("../../out.txt", "x")
        self.assertRaises(ValueError, files.unpacked, self.down / "bad.zip")
        self.assertFalse((self.root / "out.txt").exists())

    def test_a_file_is_found_by_its_words_and_a_program_is_not_started(self) -> None:
        self.put("n1.txt", "setup.exe")
        (self.down / "n2.txt").write_text("Your electricity bill for October")
        self.assertIn("n2.txt", self.say("find the document about the electricity bill").summary)
        self.assertIn("did not open", self.a._open_safely(self.down / "setup.exe"))

    def test_what_is_no_work_with_files(self) -> None:
        for other in ("sort the list by price", "open the first result", "move the mouse to the left", "put the music to 30 percent", "delete the last message", "find the cheapest bus from Udupi to Bangalore",
                      "clean the text up", "copy this text", "rename this chat to Family", "open the Downloads folder", "find the login button on this page"):
            self.assertIsNone(files.wish(other), other)


class TableTests(Folder):
    def sales(self) -> tables.Table:
        return tables.Table(["Region", "Product", "Units", "Revenue"], [["North", "Kettle", 3, 300.5], ["South", "Kettle", 5, 500], ["North", "Lamp", 10, 250], ["South", "Lamp", 1, 25]], "sales")

    def test_numbers_and_dates(self) -> None:
        for text, value in (("₹1,20,000.50", 120000.5), ("1.234,50 €", 1234.5), ("(12.00)", -12), ("1.2K", 1200), ("$1,299.00", 1299), ("0123", None), ("2026-01-02", None), ("3.4M views", None)):
            self.assertEqual(tables.number(text), value, text)
        self.assertEqual(tables.day("3 Dec 2026"), date(2026, 12, 3))
        self.assertIsNone(tables.day("3/4/2026"))
        self.assertEqual(tables.days(["3/4/2026", "12/24/2026"]), [date(2026, 3, 4), date(2026, 12, 24)])
        self.assertTrue(tables.unclear("03/12/2026"))

    def test_questions_are_computed(self) -> None:
        t = self.sales()
        for question, answer in (("show the total by region", "North: 550.50; South: 525"), ("which product sold best", "Kettle has the highest Revenue: 800.50"), ("total revenue in the north", "550.50"),
                                 ("how many sales over 260 revenue", "is 2"), ("top 2 products by revenue", "Kettle 800.50; Lamp 275")):
            q = tables.asked(question, t)
            self.assertIsNotNone(q, question)
            self.assertIn(answer, tables.worked_out(q, t)[0], question)  # type: ignore[arg-type]
        for unclear in ("total revenue before March", "revenue per customer", "which month sold best"):  # no number is better than a wrong one
            self.assertIsNone(tables.asked(unclear, t), unclear)

    def test_months_come_out_of_the_dates(self) -> None:
        t = tables.Table(["Date", "Product", "Revenue"], [[date(2026, 2, 3), "Lamp", 10], [date(2026, 1, 9), "Lamp", 40], [date(2026, 1, 5), "Rug", 5], [date(2026, 2, 20), "Lamp", 20]], "sales")
        for question, answer in (("which month was the weakest for Lamp", "February 2026 has the lowest Revenue where Product is Lamp: 30"), ("show the revenue by month", "January 2026: 45; February 2026: 30"), ("total revenue in February", "is 30"), ("which weekday sold best", "Friday")):
            q = tables.asked(question, t)
            assert q is not None, question
            told, behind = tables.worked_out(q, t)
            self.assertIn(answer, told, question)
            self.assertNotIn("Quarter", behind.columns)

    def test_what_stood_on_a_page_does_not_become_a_formula(self) -> None:
        bad = tables.Table(["a", "b"], [["=1+1", 2]])
        path = tables.write(self.root / "x.xlsx", [bad])
        import openpyxl

        self.assertEqual(openpyxl.load_workbook(path).active["A2"].data_type, "s")  # type: ignore[union-attr,index]
        self.assertIn("'=1+1", tables.write(self.root / "x.csv", [bad]).read_text("utf-8-sig"))

    def test_files_are_changed_only_in_a_copy(self) -> None:
        path = tables.write(self.root / "Documents" / "sales.xlsx", [self.sales()])
        old = path.read_bytes()
        r = self.say("add a total row to the sales table in my Documents")
        self.assertIn("1,075.50", r.summary)
        r = self.say("make a bar chart from sales.xlsx by region")
        self.assertTrue(r.success, r.summary)
        with zipfile.ZipFile(self.a._made) as z:  # type: ignore[arg-type]
            self.assertIn("xl/charts/chart1.xml", z.namelist())
        self.assertEqual(path.read_bytes(), old)
        self.assertEqual(len(tables.read(self.root / "Documents" / "sales with total.xlsx").rows), 4)  # its total is not counted as a row

    def test_the_wishes(self) -> None:
        for sentence, do, columns in (("put the receipts in my Downloads folder into a spreadsheet with date, shop and total", "papers", ["date", "shop", "total"]),
                                      ("collect the names and prices of the first five laptops on this page into an Excel file", "page", ["name", "price"]), ("which product sold best in sales.xlsx", "ask", []), ("compare a.xlsx and b.xlsx", "compare", [])):
            w = desk.sheet_wish(sentence)
            self.assertEqual((w.do, w.columns), (do, columns), sentence)  # type: ignore[union-attr]
        for other in ("write a Python program that reads sales.csv", "open Excel", "make a table of these buses", "copy this table into Google Sheets", "book a table for two"):
            self.assertIsNone(desk.sheet_wish(other), other)

    def test_only_what_stands_in_the_paper_counts(self) -> None:
        self.put("r.txt")
        (self.down / "receipt 1.txt").write_text("Hill Hardware\nReceipt\n14 December 2026\nTotal 17.05")
        mind = SimpleNamespace(online=False, title="an AI", decide=lambda *_: {"c1": "14 December 2026", "c2": "Hill Hardware", "c3": "99.00"})
        with mock.patch.object(agents.Agent, "_task_brain", lambda _: mind):
            r = self.say("put the receipts in my Downloads folder into a spreadsheet with date, shop and total")
        [row] = tables.read(self.a._made).rows  # type: ignore[arg-type]
        self.assertEqual([str(row[0])[:10], row[1], row[-1]], ["2026-12-14", "Hill Hardware", "receipt 1.txt"])
        self.assertNotIn("99.00", r.summary)  # it is not in the paper; "99" alone may be in the name of the test folder
        self.assertIn("Left empty", r.summary)

    def test_the_words_beside_the_buttons_go_into_the_table(self) -> None:
        from skyagent import screen
        from skyagent.winapi import Rect, WindowInfo

        texts = [(Rect(20, 100 + 60 * i, 120, 120 + 60 * i), n) for i, n in enumerate(("Maple Air", "Birch Pro"))] + [(Rect(300, 100 + 60 * i, 380, 120 + 60 * i), p) for i, p in enumerate(("$540.00", "$810.00"))]
        buttons = [screen.Element(i + 1, "button", "Add to basket", Rect(500, 100 + 60 * i, 600, 120 + 60 * i)) for i in range(2)]
        page = screen.Observation(WindowInfo(1, "Shop - Personal - Microsoft Edge", "x", "msedge.exe", 1), Rect(0, 0, 800, 600), Rect(0, 0, 800, 600), buttons, "", None, texts)
        shown: list[str] = []

        def decide(messages: Any, *_: Any) -> dict[str, Any]:
            shown.append(messages[-1]["content"])
            return {"rows": [{"c1": "Maple Air", "c2": "$540.00"}, {"c1": "Birch Pro", "c2": "$999.00"}]}

        with mock.patch.multiple(agents.Agent, _task_brain=lambda _: SimpleNamespace(online=False, title="an AI", decide=decide), _settled_screen=lambda *_: page, _do_scroll=lambda *_: "already at the bottom"):
            r = self.say("collect the names and prices on this page into an Excel file")
        self.assertIn("$810.00", shown[0])
        self.assertTrue(r.success, r.summary)
        self.assertEqual(tables.read(self.a._made).rows, [["Maple Air", 540], ["Birch Pro", None]])  # type: ignore[arg-type]
        self.assertIn("Shop 20", r.summary)

    def test_papers_go_online_only_after_a_yes(self) -> None:
        (self.down / "receipt 1.txt").write_text("Receipt\nTotal 17.05")
        mind = SimpleNamespace(online=True, title="Claude (online)", decide=lambda *_: self.fail("it was sent"))
        with mock.patch.object(agents.Agent, "_task_brain", lambda _: mind):
            self.assertFalse(self.say("put the receipts in my Downloads folder into a spreadsheet with total", approve=False).success)
        self.assertIn("go to Claude", self.a.host.confirms[0][0])  # type: ignore[attr-defined]


class PaperTests(Folder):
    def test_slides_and_word(self) -> None:
        pages = [{"title": f"Part {i}", "points": ["one", "two"]} for i in range(5)]
        mind = SimpleNamespace(online=False, title="an AI", decide=lambda *_, **__: {"title": "Electric cars", "slides": pages})
        with mock.patch.object(agents.Agent, "_task_brain", lambda _: mind):
            r = self.say("make a presentation with five slides about electric cars")
        self.assertTrue(r.success, r.summary)
        self.assertIn("Part 4", reading.text_of(self.a._made))  # type: ignore[arg-type]
        path = papers.word(self.root / "n.docx", "Notes", "# Plan\n- **buy** soil\n| a | b |\n|---|---|\n| 1 | 2 |\nEnd")
        text = reading.text_of(path)
        for w in ("Plan", "buy soil", "1 | 2", "End"):
            self.assertIn(w, text)
        self.assertNotEqual(papers.word(path, "Notes", "again"), path)  # never over an old one

    def test_wishes(self) -> None:
        self.assertEqual(desk.paper_wish("make a Word document from these notes").source, "screen")  # type: ignore[union-attr]
        self.assertEqual(desk.paper_wish("save that as a Word file").source, "last")  # type: ignore[union-attr]
        letter = desk.paper_wish("write a letter to my landlord and save it as a Word document")
        self.assertEqual((letter.source, letter.about), ("topic", "a letter to my landlord"))  # type: ignore[union-attr]
        study = desk.study_wish("research our three biggest competitors and put their prices into a table")
        self.assertEqual((study.topic, study.into, study.columns), ("our three biggest competitors", "table", ["prices"]))  # type: ignore[union-attr]
        for other in ("open Word", "change the title of this slide to Winter plan", "write a letter to my landlord", "go to the next slide", "what does this word mean"):
            self.assertIsNone(desk.paper_wish(other), other)


class LaterTests(Folder):
    NOW = datetime(2026, 12, 24, 16, 20)  # a Thursday

    def test_times(self) -> None:
        for sentence, text, due in (("remind me at 5 pm to call Maple", "Call Maple", "24 17:00"), ("remind me to check the oven in 20 minutes", "Check the oven", "24 16:40"), ("wake me up at 7", "It is time", "25 07:00"),
                                    ("remind me on Friday at half past five that my class begins", "Your class begins", "25 17:30"), ("remind me in an hour and a half to eat", "Eat", "24 17:50"), ("in 10 minutes open YouTube", "open YouTube", "24 16:30")):
            i = later.understood(sentence, self.NOW)
            assert isinstance(i, later.Item)
            self.assertEqual((i.text, datetime.fromtimestamp(i.at).strftime("%d %H:%M")), (text, due), sentence)
        i = later.understood("every Monday at 9 am open the sales page and tell me the numbers", self.NOW)
        self.assertEqual((i.do, i.every, datetime.fromtimestamp(i.at).day), ("task", "days 0 09:00", 28))  # type: ignore[union-attr]
        self.assertEqual(later.understood("set an alarm for 6:30 tomorrow morning", self.NOW).text, "It is time")  # type: ignore[union-attr]
        self.assertRaises(ValueError, later.understood, "remind me to call Maple", self.NOW)
        for other in ("tell me when the next bus goes", "book a cab at 5 pm", "wait a minute", "when is my next meeting", "add dentist to my calendar tomorrow at 3 pm", "play music in the kitchen", "set the timer on this page to 5 minutes"):
            self.assertIsNone(later.understood(other, self.NOW), other)

    def test_due_again_and_missed(self) -> None:
        store = later.Later(self.root / "l.json")
        now = time.time()
        store.add(later.Item("say", "once", now - 5))
        store.add(later.Item("task", "long ago", now - 5000))
        store.add(later.Item("say", "always", now - 5, "minutes 60"))
        store = later.Later(self.root / "l.json")  # a restart
        self.assertEqual([(i.text, missed) for i, missed in store.due(now)], [("once", False), ("long ago", True), ("always", False)])
        self.assertEqual(store.due(now), [])
        self.assertEqual([i.text for i in store.items], ["always"])
        self.assertIn("Every hour", store.told())

    def test_saying_listing_and_cancelling(self) -> None:
        a = self.agent()
        self.assertIn("Check the oven", self.say("remind me in 20 minutes to check the oven", a=a).summary)
        self.assertIn("oven", self.say("what reminders do I have", a=a).summary)
        self.assertIn("Cancelled", self.say("cancel the oven reminder", a=a).summary)
        self.assertEqual(a.later.items, [])
        self.assertIn("Your 5 minute timer", str(a.aside("set a 5 minute timer")))  # also in the middle of a task

    def test_watching(self) -> None:
        shown = ["Build\nrunning step 3"]
        w = later.Watcher(lambda _: shown[0], lambda *_: None, lambda: self.down)
        ready, ends, load = (later.understood(s) for s in ("wait until the page shows Ready and then click Download", "let me know when the build is done", "tell me when the download is finished"))
        assert isinstance(ready, later.Item) and isinstance(ends, later.Item) and isinstance(load, later.Item)
        self.assertEqual(ready.then, "click Download")
        self.put("old.txt", "film.mp4.crdownload")
        for i in (ready, ends, load):
            w.begin(i, 5, "Terminal")
            self.assertEqual(w.ready(i), "")
        shown[0] = "Build\nrunning step 4"
        self.assertEqual((w.ready(ready), w.ready(ends)), ("", ""))
        shown[0] = "Build\nfinished in 20 s\nReady"
        self.assertIn("Ready", w.ready(ready))
        self.assertIn("Terminal", w.ready(ends))
        (self.down / "film.mp4.crdownload").rename(self.down / "film.mp4")
        self.assertIn("film.mp4", w.ready(load))


class ShowingTests(Folder):
    def test_wishes(self) -> None:
        for sentence, kind in (("circle the send button", "mark"), ("show me where to click to remove the background", "where"), ("teach me step by step how to make a pivot table here", "teach")):
            self.assertEqual((teacher.wish(sentence) or ("",))[0], kind, sentence)
        for other in ("show me how the weather is", "teach me something about India", "mark it as read", "mark for review", "Mark is my brother and he added me", "mark the correct answer", "show me the cheapest bus", "teach me", "click the send button", "show me my reminders"):
            self.assertIsNone(teacher.wish(other), other)

    def test_the_pupil_clicks_and_not_the_teacher(self) -> None:
        a = self.agent()
        answers = iter([{"done": False, "number": 0, "say": "Click Insert."}, {"done": True, "number": 0, "say": "That is a pivot table."}])
        mind = SimpleNamespace(online=False, title="an AI", decide=lambda *_: next(answers))
        page = SimpleNamespace(window=SimpleNamespace(hwnd=1, title="Book"), elements=[], texts=[])
        from skyagent import tasker

        with mock.patch.multiple(a, _task_brain=lambda: mind, _words=lambda _: [], _settled_screen=lambda *_: page, _until_done=lambda *_: ""), mock.patch.object(tasker, "view", lambda *_: tasker.View()), mock.patch("skyagent.screen.change_signature", lambda _: ""):
            r = a.run("teach me how to make a pivot table", Control())
        self.assertEqual((r.success, r.summary), (True, "That is a pivot table."))
        self.assertEqual(a.host.messages, ["1. Click Insert."])  # type: ignore[attr-defined]
        self.assertFalse(a.teaching)


class ClockTests(Folder):
    """The part of the window that looks what is due: a real App is not built, no program starts."""

    def ring(self, *items: later.Item, words: str = "") -> tuple[list[str], list[str]]:
        import queue

        from skyagent import ui

        turns = iter([False] * 4 + [True])
        a = SimpleNamespace(later=later.Later(self.root / "l.json"), watcher=later.Watcher(lambda _: words, lambda *_: None, lambda: self.down))
        for i in items:
            a.later.add(i)
        told: list[str] = []
        jobs_: list[str] = []
        app = SimpleNamespace(agent=a, era=1, closing=SimpleNamespace(wait=lambda _: next(turns)), ui_queue=queue.Queue(), add_job=lambda j: jobs_.append(j.text), _ring=told.append)
        with mock.patch("skyagent.winapi.focus_window", lambda *_, **__: True):
            ui.App._remind(app)  # type: ignore[arg-type]
        while not app.ui_queue.empty():
            app.ui_queue.get()()
        self.assertEqual(a.later.items, [])
        return told, jobs_

    def test_reminders_ring_and_work_begins(self) -> None:
        now = time.time()
        told, begun = self.ring(later.Item("say", "Call Maple", now - 1), later.Item("task", "open Notepad", now - 1))
        self.assertEqual((told, begun), (["Reminder: Call Maple", "It is time: open Notepad"], ["open Notepad"]))

    def test_missed_work_is_told_and_not_done(self) -> None:
        told, begun = self.ring(later.Item("task", "send the report", time.time() - 9000))
        self.assertEqual(begun, [])
        self.assertIn("I did not do this: send the report", told[0])

    def test_what_was_awaited_goes_on(self) -> None:
        i = later.understood("wait until the page shows Ready and then click Download")
        assert isinstance(i, later.Item)
        i.watch.update(window=5, name="Page", before="")
        i.made = time.time()
        told, begun = self.ring(i, words="Status\nReady")
        self.assertEqual(begun, ["click Download"])
        self.assertIn("Ready", told[0])


class SmallTests(unittest.TestCase):
    def test_the_check_of_the_office_files(self) -> None:
        from skyagent import __main__ as main

        self.assertEqual(main._office(), "")

    def test_work_on_the_page_is_a_job(self) -> None:
        for sentence in ("scroll through the comments and tell me what people complain about", "test the sign up form of this page and tell me what does not work", "play it at double speed", "write a post here: we open on Monday"):
            self.assertTrue(jobs.is_job(sentence), sentence)
        self.assertTrue(jobs.is_job("search a train from Mysore to Chennai on Sunday morning and list the options"))
        self.assertFalse(jobs.is_job("scroll down"))

    def test_a_3d_part_is_measured(self) -> None:
        with tempfile.TemporaryDirectory() as t:
            p = Path(t) / "a.stl"
            c = [(0, 0, 0), (10, 0, 0), (0, 20, 0), (0, 0, 30)]
            faces = [(0, 2, 1), (0, 1, 3), (1, 2, 3), (0, 3, 2)]
            p.write_text("solid a\n" + "".join("facet normal 0 0 0\nouter loop\n" + "".join("vertex %g %g %g\n" % c[i] for i in f) + "endloop\nendfacet\n" for f in faces) + "endsolid a")
            self.assertEqual(bench.measured(p), "10 mm along x, 20 mm along y, 30 mm along z, 1000 cubic mm of material")

    def test_windows_side_by_side(self) -> None:
        from skyagent import instant

        [c] = instant.parse("put Chrome on the left side of the screen") or []
        self.assertEqual((c.action, c.args["do"], c.args["name"]), ("window", "left", "Chrome"))


if __name__ == "__main__":
    unittest.main()
