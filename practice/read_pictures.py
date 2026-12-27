"""On real Windows: programs that stand only in a picture, as Windows reads them (quiz.laid_out). Prints how much is right and the texts, which
practice/right_answers.py can give to a real AI later:   python practice/read_pictures.py <file for the texts>"""
import difflib, json, pathlib, sys
root = pathlib.Path(__file__).resolve().parent.parent
sys.path[:0] = [str(root), str(root / "practice")]
from PIL import Image, ImageDraw, ImageFont  # noqa: E402
import programs  # noqa: E402
from skyagent import ocr, quiz  # noqa: E402

out, good = [], []
for i, (_, question, choices, right) in enumerate(programs.make(4, 2)):
    dark, size = i % 2, (15, 18, 22)[i % 3]
    font = ImageFont.truetype("consola.ttf" if i % 4 else "arial.ttf", size)
    lines = question.split("\n")
    picture = Image.new("RGB", (max(int(font.getlength(x)) for x in lines) + 40, round(1.45 * size * len(lines)) + 30), "#1e1e2e" if dark else "white")
    for n, line in enumerate(lines):
        ImageDraw.Draw(picture).text((18, 14 + round(1.45 * size * n)), line, font=font, fill="#e6e6e6" if dark else "#202020")
    read = quiz.laid_out(ocr.lines(picture))
    good.append(difflib.SequenceMatcher(None, "".join(question.split()), "".join(read.split()), autojunk=False).ratio())
    out.append([question, read, choices, right])
print(f"{len(out)} pictures; of the letters are right: {100 * sum(good) / len(good):.0f} % in the middle, the worst {100 * min(good):.0f} %")
print("TEXTS " + json.dumps(out))
if len(sys.argv) > 1:
    pathlib.Path(sys.argv[1]).write_text(json.dumps(out))
sys.exit(min(good) < 0.5 or sum(good) / len(good) < 0.8)
