"""How exactly does an AI that can see point at things in a picture?  python practice/point_at.py [model in Ollama]
SKY_ONLINE=nvidia (or openai, grok): that service instead, with the key from its environment variable or kept by the network.
Draws made-up windows whose places are known, asks for them in several ways, and prints how far each answer is from the middle, in
thousandths of the picture. Sends nothing but these drawings, to Ollama on this PC or to the service that was named."""
import base64, io, json, os, pathlib, random, sys, time, urllib.request

from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from skyagent import answers, eyes, providers  # noqa: E402

ONLINE = os.environ.get("SKY_ONLINE", "")
MODEL = sys.argv[1] if len(sys.argv) > 1 else providers.PROVIDERS[ONLINE].models[0] if ONLINE else "qwen3.5:9b"
FONT = ImageFont.load_default(24)
BOX = {"type": "array", "items": {"type": "integer"}, "minItems": 4, "maxItems": 4}


def plan() -> tuple[Image.Image, dict[str, tuple[int, int]]]:
    """Lockers in rows, below the bar of a browser."""
    image = Image.new("RGB", (1280, 800), "white"); draw = ImageDraw.Draw(image); at = {}
    draw.rectangle((0, 0, 1280, 86), fill="#dee1e6"); draw.text((60, 120), "Green lockers are free", fill="#222", font=FONT)
    for r in range(3):
        for k in range(6):
            x, y, name = 60 + k * 135, 176 + r * 140, "ABC"[r] + str(k + 1)
            draw.rectangle((x, y, x + 110, y + 110), fill="#16a34a" if name in ("A4", "B2", "C5") else "#9ca3af"); draw.text((x + 38, y + 42), name, fill="white", font=FONT)
            at[name] = (x + 55, y + 55)
    return image, {n: at[n] for n in ("A4", "B2", "C5")}


def scattered() -> tuple[Image.Image, dict[str, tuple[int, int]]]:
    """Buttons in no order."""
    image = Image.new("RGB", (1100, 900), "#f4f4f5"); draw = ImageDraw.Draw(image); at = {}; free = random.Random(7)
    for name in ("Save", "Print", "Crop", "Undo", "Help"):
        while True:
            x, y = free.randrange(80, 1000), free.randrange(60, 840)
            if all(abs(x - a) > 160 or abs(y - b) > 70 for a, b in at.values()): break
        draw.rectangle((x - 60, y - 22, x + 60, y + 22), fill="#1d4ed8"); draw.text((x - 28, y - 14), name, fill="white", font=FONT); at[name] = (x, y)
    return image, at


# (name, what is asked, form of one thing, how the middle comes out of it)
WAYS = [
    ("middle and size", "x and y: the middle of the thing, w and h: its size, as whole numbers from 0 to 1000, where 0 is the left or upper edge of the picture and 1000 the right or lower one", {n: {"type": "integer"} for n in "xywh"}, lambda t, w, h: (t["x"], t["y"])),
    ("bbox_2d", "bbox_2d: its box as [left, top, right, bottom], whole numbers from 0 to 1000, where 0 is the left or upper edge of the picture and 1000 the right or lower one", {"bbox_2d": BOX}, lambda t, w, h: ((t["bbox_2d"][0] + t["bbox_2d"][2]) / 2, (t["bbox_2d"][1] + t["bbox_2d"][3]) / 2)),
    ("bbox in pixels", "bbox_2d: its box as [left, top, right, bottom] in pixels of the picture, which is {w} wide and {h} high", {"bbox_2d": BOX}, lambda t, w, h: ((t["bbox_2d"][0] + t["bbox_2d"][2]) * 500 / w, (t["bbox_2d"][1] + t["bbox_2d"][3]) * 500 / h)),
]


def ask(image: Image.Image, names: list[str], told: str, fields: dict[str, object]) -> list[dict[str, object]]:
    form = {"type": "object", "properties": {"things": {"type": "array", "items": {"type": "object", "properties": {"name": {"type": "string"}, **fields}, "required": ["name", *fields]}}}, "required": ["things"]}
    kept = io.BytesIO(); image.save(kept, "JPEG", quality=88)
    if ONLINE:
        p = providers.PROVIDERS[ONLINE]; key = os.environ.get(p.key_names[0]) or "kept-by-the-network"
        picture = f"data:image/jpeg;base64,{base64.b64encode(kept.getvalue()).decode()}"
        question = f"Where in this picture are these things: {', '.join(names)}?\nAnswer only with JSON: {{\"things\": [...]}}, for each its name as given and {told}."
        asked = {"model": MODEL, "max_tokens": 6000, "messages": [{"role": "user", "content": [{"type": "text", "text": question}, {"type": "image_url", "image_url": {"url": picture}}]}]}
        request = urllib.request.Request(p.base + "/chat/completions", json.dumps(asked).encode(), {"Content-Type": "application/json", "Authorization": f"Bearer {key}"})
        with urllib.request.urlopen(request, timeout=300) as reply: words = json.loads(reply.read())["choices"][0]["message"]["content"] or ""
        return (answers.read(words, form) or {"things": []})["things"]
    body = {"model": MODEL, "stream": False, "think": False, "format": form, "options": {"temperature": 0, "num_ctx": 8192, "num_predict": 700}, "messages": [{"role": "user", "content": f"Where in this picture are these things: {', '.join(names)}?\nAnswer with JSON: things, for each its name as given and {told}.", "images": [base64.b64encode(kept.getvalue()).decode()]}]}
    request = urllib.request.Request("http://127.0.0.1:11434/api/chat", json.dumps(body).encode(), {"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=1500) as reply: return json.loads(json.loads(reply.read())["message"]["content"])["things"]


for title, (picture, places) in (("rows", plan()), ("scattered", scattered()), ("part of the rows", (plan()[0].crop((300, 300, 940, 700)).resize((1280, 800)), {"C5": ((60 + 4 * 135 + 55 - 300) * 2, (176 + 280 + 55 - 300) * 2)}))):
    for way, told, fields, middle in WAYS:
        began, off = time.time(), {}
        try:
            for t in ask(picture, list(places), told.format(w=picture.width, h=picture.height), fields):
                if (at := places.get(str(t["name"]).strip())):
                    x, y = middle(t, picture.width, picture.height); off[t["name"]] = (round(x - at[0] * 1000 / picture.width), round(y - at[1] * 1000 / picture.height))
        except Exception as e: print("ERROR", title, way, type(e).__name__, str(e)[:200], flush=True); continue
        print(f"{title} | {way} | off by (across, down): {off} | {time.time() - began:.0f} s", flush=True)
assert eyes.LONGEST == 1280  # the pictures here are as large as Sky's
