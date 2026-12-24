"""Office work for real, on files made for it:  python practice/office.py receipts rename ...   (none = all; those with * need the task AI)

Everything lies in a temporary folder that stands for Desktop, Documents, Downloads and Pictures. Each result is judged by a
check that the AI never sees. SKY_MODEL, SKY_ONLINE as in hidden.py. No program is opened."""
import datetime, os, re, sys, tempfile, time, zipfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from unittest import mock
from skyagent import agent as A, apps, files, graph, inputs, product, providers, reading, tables, taskbrain, workshop
from skyagent.config import Settings
from skyagent.inputs import Control
ONLINE = os.environ.get("SKY_ONLINE", "").replace("1", "nvidia")
real_online = taskbrain.TaskBrain._online
def refuse(*_, **__): raise AssertionError("not in this test")
inputs._send = refuse; inputs.release_modifiers = lambda: None
if not ONLINE: taskbrain.TaskBrain._online = refuse
A.Graph = lambda path, keep=None: graph.Graph(None)

def pdf(path, *lines):
    """The smallest PDF with some lines of text."""
    text = b"BT /F1 12 Tf 60 780 Td 18 TL " + b" ".join(b"(" + re.sub(rb"([()\\])", rb"\\\1", l.encode("latin-1")) + b") Tj T*" for l in lines) + b" ET"
    parts = [b"<</Type/Catalog/Pages 2 0 R>>", b"<</Type/Pages/Kids[3 0 R]/Count 1>>", b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 595 842]/Contents 4 0 R/Resources<</Font<</F1 5 0 R>>>>>>", b"<</Length %d>>stream\n%s\nendstream" % (len(text), text), b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>"]
    out, at = b"%PDF-1.4\n", []
    for i, p in enumerate(parts, 1): at.append(len(out)); out += b"%d 0 obj%s endobj\n" % (i, p)
    out_at = len(out); path.write_bytes(out + b"xref\n0 6\n0000000000 65535 f \n" + b"".join(b"%010d 00000 n \n" % a for a in at) + b"trailer<</Size 6/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF" % out_at)
def word(path, *lines):
    import docx
    d = docx.Document(); [d.add_paragraph(l) for l in lines]; d.save(str(path))
def when(path, *day): t = datetime.datetime(*day, 12).timestamp(); os.utime(path, (t, t))

def world(root):
    P = {n: root / n for n in ("Desktop", "Documents", "Downloads", "Pictures", "Music", "Videos")}
    [p.mkdir() for p in P.values()]; D = P["Downloads"]
    pdf(D / "scan_0012.pdf", "GREEN GROCER", "12 Lake Road", "Receipt no. 5531", "Date: 03/12/2026", "Apples 2.40", "Bread 1.80", "Milk 1.10", "TOTAL 5.30", "Paid by card, thank you")
    pdf(D / "receipt-hardware.pdf", "Hill Hardware Store", "Receipt", "14 December 2026", "Hammer 12.00", "Nails 3.50", "Subtotal 15.50", "Tax 1.55", "Total to pay 17.05")
    word(D / "receipt books.docx", "Corner Bookshop", "Receipt  2026-11-28", "Atlas of birds   24.00", "Bookmark   1.50", "Total: 25.50", "Given 30.00, change 4.50")
    (D / "receipt_cafe.txt").write_text("CAFE MAPLE LEAF\nreceipt #88\n21 Dec 2026 10:15\n2 x Coffee  6.40\nCake  3.20\nTotal  9.60\n", encoding="utf-8")
    pdf(D / "INV-2041.pdf", "Birch Printing Ltd", "INVOICE 2041", "Invoice date: 5 October 2026", "Due date: 4 November 2026", "Bill to: Maple Leaf", "500 flyers", "Amount due: 180.00")
    pdf(D / "document(3).pdf", "Willow Web Services", "Invoice number WW-77", "Issued 19 November 2026", "Hosting, one year", "Total 96.00", "Pay within 30 days")
    pdf(D / "energy.pdf", "North Power", "Your electricity bill for October", "Used: 214 kWh", "Please pay 41.20 by 20 November 2026")
    pdf(D / "guide.pdf", "How to care for tomato plants", "Water them in the morning.", "Give them sun.")
    for n in ("photo one.jpg", "photo two.jpg", "Screenshot 2026-12-01.png", "Screenshot 2026-12-08.png"): (D / n).write_bytes(b"picture " + n.encode() * 50)
    (D / "photo one copy.jpg").write_bytes((D / "photo one.jpg").read_bytes()); (D / "big film.mp4").write_bytes(b"0" * 3_000_000); (D / "song.mp3").write_bytes(b"1" * 9000); (D / "running.zip.crdownload").write_bytes(b"x")
    when(D / "photo one.jpg", 2026, 12, 2)
    rows = [("Date", "Region", "Product", "Units", "Revenue")] + [(f"2026-{1 + i % 6:02}-{1 + i:02}", ("North", "South", "East")[i % 3], ("Kettle", "Lamp", "Chair", "Rug")[i % 4], 2 + i % 5, round(20.5 + 13.25 * i, 2)) for i in range(24)]
    (P["Documents"] / "sales.csv").write_text("\n".join(",".join(map(str, r)) for r in rows), encoding="utf-8")
    tables.write(P["Documents"] / "expenses.xlsx", [tables.Table(["Item", "Cost"], [["Rent", 500], ["Food", 210.4], ["Bus", 40], ["Food", 210.4]], "Year")])
    tables.write(P["Documents"] / "budget.xlsx", [tables.Table(["Item", "Cost"], [["Rent", 480], ["Food", 210.4], ["Gifts", 60]], "Plan")])
    word(P["Documents"] / "garden notes.docx", "Garden plan for spring", "We want to plant tomatoes, beans and marigolds.", "The soil is heavy clay, so we need 40 bags of compost.", "Maple waters on Mondays, Birch on Thursdays.", "The fence must be repaired before 15 March.", "The budget is 350 in total; 120 is spent already.")
    return P
def sheet(host, column=None): t = tables.read(host.a._made); return t if column is None else t.values(next(c for c in t.columns if column in c.lower()))
SALES = lambda P: tables.read(P["Documents"] / "sales.csv")
def total_by(P, key, only=None):
    t, r = SALES(P), {}
    for row in t.rows:
        if only is None or only(row): r[row[t.columns.index(key)]] = round(r.get(row[t.columns.index(key)], 0) + row[4], 2)
    return r
def months(P, product):
    t = {}
    for r in SALES(P).rows:
        if r[2] == product: k = f"{r[0]:%B %Y}"; t[k] = t.get(k, 0) + r[4]
    return t
def deck_ok(P, r, h):
    import pptx
    s = pptx.Presentation(str(h.a._made)).slides; return len(s) == 6 and all(len([x for x in p.shapes if x.has_text_frame and len(x.text_frame.text) > 40]) for p in list(s)[1:])
TASKS = {
    "sort": ("sort the files in my Downloads folder into folders by type", lambda P, r, h: (P["Downloads"] / "PDF" / "guide.pdf").exists() and (P["Downloads"] / "Screenshots").is_dir() and (P["Downloads"] / "running.zip.crdownload").exists() and len(h.confirms) == 1 and sum(p.is_file() for p in P["Downloads"].rglob("*")) == h.files),
    "undo": (["sort the files in my Downloads folder into folders by type", "undo the last sorting of files"], lambda P, r, h: sorted(p.name for p in P["Downloads"].iterdir()) == h.before),
    "same": ("find duplicate files in my Downloads folder", lambda P, r, h: "photo one copy.jpg" in r.summary and "1 file is" in r.summary),
    "screenshots": ("move all screenshots from Downloads to a folder called Review", lambda P, r, h: len([p for q in P.values() for p in q.rglob("Review/Screenshot*.png")]) == 2),
    "holiday": ("rename the photos in my Downloads folder to Holiday 1, 2, 3", lambda P, r, h: len(list(P["Downloads"].glob("Holiday *"))) == 3),
    "zip": ("zip the pdf files in my Downloads folder", lambda P, r, h: len(zipfile.ZipFile(P["Downloads"].parent / "Downloads.zip").namelist()) == 6),
    "find": ("find the PDF about the electricity bill", lambda P, r, h: r.summary.startswith("energy.pdf")),
    "region": ("open sales.csv and show the total by region", lambda P, r, h: all(f"{k}: {tables.shown(float(v))}" in r.summary for k, v in total_by(P, "Region").items())),
    "chart": ("make a bar chart from sales.csv by product", lambda P, r, h: "xl/charts/chart1.xml" in zipfile.ZipFile(h.a._made).namelist() and dict(tables.read_all(h.a._made)[0].rows) == total_by(P, "Product")),
    "total": ("add a total row to the expenses table in my Documents", lambda P, r, h: "960.80" in r.summary and len(sheet(h).rows) == 4),
    "twice": ("find the duplicates in expenses.xlsx", lambda P, r, h: len(sheet(h).rows) == 3),
    "differ": ("compare the two files budget.xlsx and expenses.xlsx and tell me what is different", lambda P, r, h: all(w in r.summary for w in ("Gifts", "Bus", "480", "500"))),
    "receipts*": ("put the receipts in my Downloads folder into a spreadsheet with date, shop and total", lambda P, r, h: sorted(zip([str(d)[:10] for d in sheet(h, "date")], sheet(h, "total"))) == sorted([("2026-11-28", 25.5), ("2026-03-12" if tables.month_first() else "2026-12-03", 5.3), ("2026-12-14", 17.05), ("2026-12-21", 9.6)]) and all(any(w in str(s).lower() for w in ("grocer", "hardware", "bookshop", "maple")) for s in sheet(h, "shop"))),
    "rename*": ("rename the invoices in my Downloads folder to date and company name", lambda P, r, h: any(p.name.startswith("2026-10-05 Birch") for p in P["Downloads"].iterdir()) and any(p.name.startswith("2026-11-19 Willow") for p in P["Downloads"].iterdir())),
    "question*": ("which month was the weakest for Kettle in sales.csv", lambda P, r, h: r.summary.startswith((lambda t: min(t, key=lambda k: t[k]))(months(P, "Kettle")))),
    "slides*": ("make a presentation with five slides about electric cars", deck_ok),
    "document*": ("make a Word document from garden notes.docx that says who does what and what is still to be paid", lambda P, r, h: all(w in reading.text_of(h.a._made) for w in ("Maple", "Birch", "350")) and ("230" in reading.text_of(h.a._made) or "120" in reading.text_of(h.a._made))),
}
class Host:
    def __init__(self): self.confirms = []; self.a = None
    def confirm(self, text, level, countdown): self.confirms.append(text); return True
    def own_window(self, _): return False
    def target_window(self): return 0
    def ask(self, q): return None
    def status(self, text, *_): print("     .", text[:150].replace("\n", " "), flush=True)
    def __getattr__(self, _): return lambda *a, **k: None
def one(name):
    said, check = TASKS[name]
    with tempfile.TemporaryDirectory(prefix="sky-office-", ignore_cleanup_errors=True) as t:
        root = Path(t); P = world(root); h = Host(); h.files = sum(p.is_file() for p in P["Downloads"].iterdir()); h.before = sorted(p.name for p in P["Downloads"].iterdir())
        place = lambda n: P.get({"downloads": "Downloads", "documents": "Documents", "desktop": "Desktop", "pictures": "Pictures", "music": "Music", "videos": "Videos"}.get(files._CALLED.get(k := re.sub(r"^(?:my|the) | folder$", "", n.strip().lower()), k), ""))
        with mock.patch.object(files, "place", place), mock.patch.object(workshop, "home", lambda: P["Documents"] / "Sky Agent"), mock.patch.object(apps, "open_file", lambda p: 0), mock.patch.object(product, "data_dir", lambda: root / "data"):
            s = Settings.load(); s.task_ai = "laptop"; s.local_model = os.environ.get("SKY_MODEL") or s.local_model
            if ONLINE: s.task_ai, s.task_service, s.task_model = "online", ONLINE, os.environ.get("SKY_MODEL", ""); setattr(s, f"{ONLINE}_api_key", os.environ.get(providers.PROVIDERS[ONLINE].key_names[0]) or "kept-by-the-network")
            a = h.a = A.Agent(s, h); a.mind.save = lambda: None; a._focus_target = lambda: None; a._log = lambda *x, **k: None; began = time.time()
            for sentence in [said] if isinstance(said, str) else said: r = a.run(a.heard([sentence]).text, Control(), mode="drive")
            took = time.time() - began
            try: ok = bool(check(P, r, h))
            except Exception as error: ok = False; print("     check:", repr(error)[:300])
        print("OK  " if ok else "FAIL", name, "|", r.summary[:700].replace("\n", " / "), f"| {took:.1f}s | {len(h.confirms)} times asked", flush=True); return ok
if __name__ == "__main__":
    wanted = [x for x in sys.argv[1:]] or list(TASKS); wanted = [n for n in TASKS if n.rstrip("*") in {w.rstrip("*") for w in wanted}] if wanted != ["fast"] else [n for n in TASKS if n[-1] != "*"]
    R = [one(n) for n in wanted]; print(f"{sum(R)}/{len(R)}", flush=True); os._exit(sum(R) < len(R))
