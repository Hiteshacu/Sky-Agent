"""Questions with a formula that stands only in a picture, as on many quiz pages: fractions, powers, roots, sums. The picture is drawn and read
here with the program's own reader, the right result is computed.   python practice/formulas.py [seed] [each] shows what was read."""
import os, pathlib, random, sys
root = pathlib.Path(__file__).resolve().parent.parent
sys.path[:0] = [str(root)]
from PIL import Image, ImageDraw, ImageFont  # noqa: E402

FONT = next((f for f in ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "C:/Windows/Fonts/arial.ttf") if os.path.exists(f)), "DejaVuSans.ttf")


def font(size): return ImageFont.truetype(FONT, size)


def row(parts, size=44):
    """Text in one row; ("2", "up") stands small and raised, ("i", "down") lowered."""
    big, small = font(size), font(int(size * 0.6))
    x, pieces = 6, []
    for p in parts:
        t, how = p if isinstance(p, tuple) else (p, "")
        f = small if how else big
        pieces.append((x, {"up": 0, "down": int(size * 0.75), "": int(size * 0.2)}[how], t, f)); x += int(f.getlength(t)) + (2 if how else 4)
    im = Image.new("RGB", (x + 6, int(size * 1.6)), "white"); d = ImageDraw.Draw(im)
    for x, y, t, f in pieces: d.text((x, y), t, font=f, fill="#222")
    return im


def fraction(top, bottom, before=None):
    w = max(top.width, bottom.width) + 40; left = before.width + 6 if before else 0
    im = Image.new("RGB", (left + w, top.height + bottom.height + 34), "white"); d = ImageDraw.Draw(im)
    im.paste(top, (left + (w - top.width) // 2, 0)); d.rectangle((left, top.height + 14, left + w, top.height + 18), fill="#222"); im.paste(bottom, (left + (w - bottom.width) // 2, top.height + 32))
    if before: im.paste(before, (0, top.height + 16 - before.height // 2))
    return im


def framed(im):
    out = Image.new("RGB", (im.width + 160, im.height + 80), "white"); out.paste(im, (80, 40)); return out


def make(seed=1, each=2):
    r, out = random.Random(seed), []
    def add(ask, im, right, wrong):
        four = [right, *[w for w in dict.fromkeys(wrong) if w != right][:3]]; r.shuffle(four)
        assert len(four) == 4, four
        out.append((ask, framed(im), [str(x) for x in four], "ABCD"[four.index(right)]))
    for _ in range(each):
        n = r.randint(6, 14); add(f"How many trees does this formula give for n = {n}?", fraction(row([" n × (n+1) "]), row(["2"])), n * (n + 1) // 2, [n * (n + 1), n * (n + 1) // 2 + 3, n + 1, 2 * n])
        n = r.randint(3, 8); add(f"What does this formula give for n = {n}?", fraction(row(["n × (n+1) × (2n+1)"]), row(["6"])), n * (n + 1) * (2 * n + 1) // 6, [n * (n + 1) * (2 * n + 1), n * (n + 1) // 2, n * n, n ** 3])
        a, b, c = r.randint(2, 6) * 2, r.randint(2, 9), r.randint(2, 4); add(f"What is the value for a = {a}, b = {b}, c = {c}?", fraction(row([f"a", ("2", "up"), " + b"]), row(["c"]), row(["x = "])), f"{(a * a + b) / c:g}", [f"{(2 * a + b) / c:g}", f"{a * a + b / c:g}", f"{(a + b) / c:g}", f"{a * a + b}"])
        n = r.randint(4, 9); add(f"What is T(n) for n = {n}?", row(["T(n) = 2", ("n", "up"), " − 1"]), 2 ** n - 1, [2 * n - 1, 2 ** n, 2 ** (n - 1), n * n - 1])
        x = r.randint(2, 6); add(f"What is y if x = {x}?", row(["y = 3x", ("2", "up"), " − 2x + 1"]), 3 * x * x - 2 * x + 1, [3 * x * 2 - 2 * x + 1, 9 * x * x - 2 * x + 1, 3 * x * x + 2 * x + 1, 32 * x - 2 * x + 1])
        s, u, t = r.randint(3, 9) * 10, r.randint(1, 2) * 10, r.randint(2, 5); add(f"Which acceleration comes out for v = {s}, u = {u}, t = {t}?", fraction(row(["v − u"]), row(["t"]), row(["a = "])), f"{(s - u) / t:g}", [f"{s - u / t:g}", f"{(s + u) / t:g}", f"{(s - u) * t:g}", f"{s / t:g}"])
    return out


if __name__ == "__main__":
    from skyagent import reader
    from skyagent.quiz import laid_out
    for i, (ask, im, four, right) in enumerate(make(*(int(a) for a in sys.argv[1:3]))):
        im.save(f"{os.environ.get('SKY_OUT', '/tmp')}/formula{i}.png"); found, well = reader.lines(im); print(ask, four, right, well, "\n" + laid_out(found), flush=True)
    os._exit(0)
