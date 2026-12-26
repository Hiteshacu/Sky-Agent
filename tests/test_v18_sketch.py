"""Drawing with the mouse, on a sheet made of pixels: no real window and no real mouse."""

import unittest
from unittest.mock import patch

from PIL import Image, ImageColor, ImageDraw

from skyagent import screen, sketch
from skyagent.inputs import Control
from skyagent.winapi import Rect

HOUSE = [
    {"name": "wall", "shape": "box", "points": [[20, 45], [80, 90]], "closed": "yes", "fill": "yellow", "colour": "black"},
    {"name": "roof", "shape": "line", "points": [[15, 45], [50, 10], [85, 45]], "closed": "yes", "fill": "red", "colour": "black"},
    {"name": "door", "shape": "box", "points": [[45, 65], [57, 90]], "closed": "yes", "fill": "none", "colour": "brown"},
    {"name": "smoke", "shape": "curve", "points": [[70, 25], [74, 18], [68, 12], [74, 5]], "closed": "no", "fill": "none", "colour": "grey"},
]


class Board:
    """A small Paint: buttons on top, a white sheet on grey."""

    AREA = Rect(100, 50, 1100, 750)
    NAMES = ("Select", "Pencil", "Fill", "Black", "Red", "Yellow", "Brown", "Gray")

    def __init__(self, names=NAMES, tool="Select", stubborn=(), squares=()):
        self.image = Image.new("RGB", (1000, 700), "#d0d4da")
        ImageDraw.Draw(self.image).rectangle((60, 80, 940, 660), fill="white")
        self.squares = [(c, (600 + 26 * i, 20)) for i, c in enumerate(squares)]  # colours without names, 18 pixels wide
        for c, (x, y) in self.squares:
            ImageDraw.Draw(self.image).rectangle((x, y, x + 17, y + 17), fill=c, outline="#444444")
        self.tool, self.colour, self.old, self.strokes, self.stubborn = tool, "black", [], 0, list(stubborn)
        self.buttons = [screen.Element(i, "Button", n, Rect(110 + 50 * i, 60, 150 + 50 * i, 90), selected=n == tool) for i, n in enumerate(names)]

    def seen(self, *_, **__):
        window = type("W", (), {"hwnd": 7, "title": "Maple Board", "process": "board.exe"})()
        o = screen.Observation(window, self.AREA, self.AREA, self.buttons, "")
        o._screenshot = self.grab()
        return o

    def grab(self, *_):
        return self.image.copy()

    def click(self, x, y, *_):
        for b in self.buttons:
            if b.rect.left <= x < b.rect.right and b.rect.top <= y < b.rect.bottom:
                if b.name in ("Select", "Pencil", "Fill"):
                    self.tool = b.name
                else:
                    self.colour = b.name.lower()
                return
        for c, (left, top) in self.squares:
            if left <= x - 100 < left + 18 and top <= y - 50 < top + 18:
                self.colour = c
                return
        if self.tool == "Fill":
            self.old.append(self.image.copy())
            ImageDraw.floodfill(self.image, (x - 100, y - 50), {"yellow": (255, 235, 0), "red": (230, 40, 40)}.get(self.colour) or ImageColor.getrgb(self.colour))

    def draw(self, points, _):
        self.strokes += 1
        self.old.append(self.image.copy())
        if self.tool == "Pencil" and self.strokes not in self.stubborn:
            ImageDraw.Draw(self.image).line([(x - 100, y - 50) for x, y in points], fill=self.colour, width=3)

    def press(self, *_):
        self.image = self.old.pop()


def drawing(board, rows, place="here"):
    a = sketch.Sketching()
    a._observe, a._ensure_target = board.seen, lambda: None
    a._until = lambda test, _control, seconds: next(((o, found) for _ in range(int(seconds * 4)) if (found := test(o := board.seen()))), (board.seen(), None))
    a.settings = None
    a.host = type("H", (), {"status": lambda *_: None, "point": lambda *_: None, "target_window": lambda _: 7})()
    a._task_brain = lambda: type("M", (), {"title": "AI", "online": False, "decide": lambda *_, **__: {"looks": "", "parts": rows}})()
    with patch.object(sketch.inputs, "click", board.click), patch.object(sketch.inputs, "draw", board.draw), patch.object(sketch.inputs, "press", board.press), patch.object(sketch.screen, "grab", board.grab), patch.object(Control, "sleep", lambda *_: None):
        return a._sketch(sketch.Wish("a house", place), Control(), []), a


class Words(unittest.TestCase):
    def test_what_is_to_be_drawn(self):
        for text, what, place in (("draw a house with a red roof in Paint", "a house with a red roof", "paint"), ("open paint and draw a cat", "a cat", "paint"), ("please draw a sun and two trees", "a sun and two trees", ""), ("sketch a car on the canvas", "a car", "here"), ("draw a flower here", "a flower", "here")):
            w = sketch.wish(text)
            self.assertEqual((w.what, w.place), (what, place), text)

    def test_what_is_not(self):
        for text in ("draw a circle around the search box", "draw a chart of the sales", "draw a conclusion", "draw a line under the title", "draw a table in Word", "paint the wall red", "draw a flowchart of the login", "withdraw 20 euros", "open the website and draw a winner", "make it red"):
            self.assertIsNone(sketch.wish(text), text)


class Sheets(unittest.TestCase):
    def test_the_white_sheet_not_the_grey_around_it(self):
        self.assertEqual(sketch.sheet(Board().image), (64, 80, 936, 656))

    def test_only_where_it_is_empty(self):
        board = Board()
        ImageDraw.Draw(board.image).ellipse((100, 120, 380, 600), outline="black", width=4)
        left = sketch.sheet(board.image)[0]
        self.assertGreaterEqual(left, 384)

    def test_no_sheet(self):
        self.assertIsNone(sketch.sheet(Image.effect_noise((800, 600), 90)))

    def test_the_picture_keeps_its_shape(self):
        strokes = sketch.strokes_of([{"name": "ball", "shape": "circle", "points": [[0, 0], [50, 50]]}])
        f = sketch.frame_in(Rect(0, 0, 900, 400), strokes)
        points = sketch.on_screen(strokes[0].points, f)
        xs, ys = [p[0] for p in points], [p[1] for p in points]
        self.assertAlmostEqual(max(xs) - min(xs), max(ys) - min(ys), delta=2)
        self.assertTrue(min(xs) >= 0 and max(xs) <= 900 and min(ys) >= 0 and max(ys) <= 400)


class Asked(unittest.TestCase):
    def test_a_circle_by_the_ends_of_its_middle_line(self):
        points = sketch.strokes_of([{"name": "sun", "shape": "circle", "points": [[37, 50], [83, 50]]}])[0].points
        self.assertAlmostEqual(max(p[1] for p in points) - min(p[1] for p in points), 46, 0)

    def test_only_what_was_asked_for_is_added(self):
        old = sketch.strokes_of([{"name": "wall", "shape": "box", "points": [[20, 60], [80, 100]]}])
        ball = lambda name, x, y, r: {"name": name, "shape": "circle", "points": [[x - r, y - r], [x + r, y + r]]}  # noqa: E731
        new = sketch.strokes_of([{"name": "house_body", "shape": "box", "points": [[20, 60], [80, 100]]}, ball("tree_top", 6, 60, 10), ball("sun_outer", 50, 20, 10), ball("middle", 50, 20, 8)])
        self.assertEqual([s.name for s in sketch.only_asked(new, old, "a sun")], ["sun_outer", "middle"])
        self.assertEqual([s.name for s in sketch.only_asked(new, old, "something nice")], ["tree_top", "sun_outer", "middle"])


class Apart(unittest.TestCase):
    def test_a_sun_is_not_drawn_over_the_house(self):
        house = sketch.strokes_of([{"name": "wall", "shape": "box", "points": [[20, 60], [80, 100]]}])
        sun = sketch.strokes_of([{"name": "sun", "shape": "circle", "points": [[40, 50], [70, 80]]}])
        self.assertEqual(sketch.on_the_sheet(sun, house, (0, 0, 100, 100)), list(sun))  # a round window stays
        ys = [p[1] for p in sketch.on_the_sheet(sun, house, (0, 0, 100, 100), apart=True)[0].points]
        self.assertLess(max(ys), 61)


class Drawings(unittest.TestCase):
    def test_a_house(self):
        board = Board()
        result, agent = drawing(board, HOUSE)
        self.assertTrue(result.success, result.summary)
        self.assertNotIn("Not", result.summary)
        f = agent._drawing.frame
        for place, colour in (((30, 60), (255, 235, 0)), ((50, 30), (230, 40, 40)), ((50, 75), (255, 235, 0)), ((95, 50), (255, 255, 255))):
            (x, y), = sketch.on_screen([place], f)
            self.assertEqual(board.image.getpixel((x - 100, y - 50)), colour, place)

    def test_a_stroke_that_did_not_come_is_drawn_again(self):
        board = Board(tool="Pencil", stubborn=(4,))
        result, _ = drawing(board, HOUSE)
        self.assertTrue(result.success, result.summary)
        self.assertEqual(board.strokes, 5)

    def test_a_page_whose_buttons_come_later(self):
        """Edge gave only its own buttons for a second or two after the page was there."""
        board, asked, seen = Board(), [], Board.seen
        board.seen = lambda *_: asked.append(1) or (o := seen(board)) and (setattr(o, "elements", o.elements if len(asked) > 5 else []) or o)
        result, _ = drawing(board, HOUSE)
        self.assertTrue(result.success, result.summary)

    def test_no_ink_at_all(self):
        result, agent = drawing(Board(names=("Select", "Red")), HOUSE)
        self.assertFalse(result.success)
        self.assertIn("nothing is drawn", result.summary)
        self.assertIsNone(agent._drawing)

    def test_no_colours_and_no_fill(self):
        result, _ = drawing(Board(names=("Select", "Pencil")), HOUSE)
        self.assertTrue(result.success)
        self.assertIn("brown", result.summary)
        self.assertIn("Not filled: wall, roof", result.summary)

    def test_a_palette_without_names(self):
        board = Board(names=("Select", "Pencil", "Fill"), squares=("#000000", "#7f7f7f", "#880015", "#ed1c24", "#ff7f27", "#fff200", "#22b14c", "#b97a57", "#ffffff"))
        result, agent = drawing(board, HOUSE)
        self.assertEqual(result.summary, "Drawn: wall, roof, door, smoke.")
        (x, y), = sketch.on_screen([(50, 30)], agent._drawing.frame)
        self.assertEqual(board.image.getpixel((x - 100, y - 50)), (0xED, 0x1C, 0x24))

    def test_colour_that_runs_out_is_taken_back(self):
        gap = [{"name": "wall", "shape": "box", "points": [[20, 20], [80, 80]], "fill": "none", "colour": "black"}, HOUSE[1]]
        board = Board(tool="Pencil")
        real = board.draw
        board.draw = lambda points, c: real(points[:-1] if len(points) == 4 else points, c)  # the roof stays open at the bottom
        result, _ = drawing(board, gap[1:])
        self.assertIn("Not filled: roof", result.summary)
        self.assertEqual(board.image.getpixel((70, 90)), (255, 255, 255))


class AsTheUserSaid(unittest.TestCase):
    """What a small AI planned in answer to "a house with a yellow wall and a red roof"."""

    @staticmethod
    def line(name, *points, fill="none", closed="no", shape="line"):
        return {"name": name, "shape": shape, "points": [list(p) for p in points], "closed": closed, "fill": fill, "colour": "black"}

    def test_the_sides_of_a_thing_become_one_shape(self):
        plan = sketch.strokes_of([self.line("roof_left", (20, 40), (50, 10)), self.line("roof_right", (80, 40), (50, 10)), self.line("wall", (20, 40), (80, 90), shape="box")])
        out, wrong = sketch.as_said(plan, "a house with a yellow wall and a red roof")
        self.assertEqual((wrong, [(s.name, s.fill, s.closed) for s in out]), ([], [("roof", "red", True), ("wall", "yellow", True)]))
        self.assertEqual(out[0].points, ((20, 40), (50, 10), (80, 40), (20, 40)))

    def test_what_cannot_be_put_right_is_told(self):
        plan = sketch.strokes_of([self.line("roof", (20, 40), (50, 10))])
        self.assertIn("one closed shape", sketch.as_said(plan, "a red roof")[1][0])
        self.assertIn("no part “door”", sketch.as_said(plan, "a green door")[1][0])
        self.assertEqual(sketch.as_said(plan, "a house")[1], [])

    def test_the_house_once_more_is_no_sun(self):
        there = [sketch.Stroke("wall", ((20, 60), (80, 100))), sketch.Stroke("roof", ((20, 60), (80, 30)))]
        again = [sketch.Stroke("left_wall", ((-30, 20), (17, 90))), sketch.Stroke("roof", ((19, 30), (81, 64)))]
        self.assertIn("plan only a sun", sketch._something_else(again, there, "a sun")[0])
        self.assertEqual(sketch._something_else([sketch.Stroke("sun_body", ((1, 1), (9, 9)))], there, "a sun"), [])
        self.assertEqual(sketch._something_else([sketch.Stroke("sun_body", ((1, 1), (9, 9)))], there, "eine Sonne"), [])  # another language
        self.assertEqual(sketch._something_else([sketch.Stroke("wall", ((1, 1), (9, 9)))], there, "a wall on the right"), [])
        self.assertEqual(sketch._something_else(again, [], "a house"), [])

    def test_what_lies_across_two_parts_is_in_the_way(self):
        def box(name, a, b, c, d):
            return sketch.Stroke(name, ((a, b), (c, b), (c, d), (a, d)), closed=True)

        house = [box("wall", 20, 60, 80, 100), box("window", 30, 70, 45, 85), box("roof", 20, 30, 80, 60)]
        self.assertTrue(sketch._across([box("sun_face", 40, 50, 60, 70), sketch.Stroke("sun_ray", ((50, 40), (50, 30)))], house, "a sun"))
        for name, *at in (("door", 55, 75, 65, 100), ("chimney", 60, 20, 66, 45), ("curtain", 28, 68, 47, 87), ("tree", 82, 40, 95, 100)):
            self.assertFalse(sketch._across([box(name, *at)], house, f"a {name}"), name)
        self.assertFalse(sketch._across([box("cross", 30, 40, 70, 90)], house, "a cross over the house"))  # the user named the place

    def test_a_sun_as_large_as_the_house_goes_beside_it(self):
        house = [sketch.Stroke("wall", ((20, 40), (80, 40), (80, 80), (20, 80)), fill="yellow", closed=True)]
        sun = [sketch.Stroke("sun_body", ((37, 40), (83, 40), (83, 80), (37, 80)), fill="yellow", closed=True), sketch.Stroke("ray_top", ((50, 39.5), (50, 28))), sketch.Stroke("ray_far", ((50, 92), (50, 99)))]
        space = Rect(0, 0, 1200, 750)
        d = sketch.Drawing(1, sketch.frame_in(space, house), space, list(house), space)
        asked = sketch.only_asked(sun, house, "a sun")
        self.assertEqual([s.name for s in asked], ["sun_body", "ray_top", "ray_far"])  # one ray belongs to it, so do the others
        placed = sketch.on_the_sheet(asked, house, d.range(), apart=True)
        xs, ys = [p[0] for s in placed for p in s.points], [p[1] for s in placed for p in s.points]
        self.assertTrue(min(xs) >= 80 or max(xs) <= 20 or min(ys) >= 80 or max(ys) <= 40, placed)

    def test_what_lies_beside_the_sheet_is_moved_onto_it(self):
        house = sketch.strokes_of([self.line("wall", (20, 60), (80, 100), shape="box"), self.line("roof", (20, 60), (50, 30), (80, 60), closed="yes")])
        sheet = Rect(0, 0, 900, 520)
        d = sketch.Drawing(1, sketch.frame_in(sheet, house), sheet, house, sheet)
        left, top, right, bottom = d.range()
        self.assertGreater(top, 15)  # the house fills the height, so the sky above it is gone
        sun = sketch.strokes_of([self.line("sun", (50, 5), (70, 25), shape="circle"), self.line("ray", (40, 15), (45, 15))])
        moved = sketch.on_the_sheet(sun, house, d.range())
        xs, ys = [p[0] for s in moved for p in s.points], [p[1] for s in moved for p in s.points]
        self.assertTrue(left < min(xs) and max(xs) < right and top < min(ys) and max(ys) < bottom)
        self.assertTrue(max(xs) < 21 or min(xs) > 79 or max(ys) < 30, (min(xs), max(xs), min(ys), max(ys)))  # beside the house, or above it
        self.assertEqual(sketch.on_the_sheet(moved, house, d.range()), moved)

    def test_the_ai_is_told_where_there_is_room(self):
        house = sketch.strokes_of([self.line("wall", (20, 60), (80, 100), shape="box"), self.line("roof", (20, 60), (50, 30), (80, 60), closed="yes")])
        sheet = Rect(0, 0, 900, 520)
        told = sketch._free(sketch.Drawing(1, sketch.frame_in(sheet, house), sheet, house, sheet))
        self.assertIn("on the left", told)
        self.assertNotIn("above", told)


if __name__ == "__main__":
    unittest.main()
