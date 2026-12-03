"""Flag notices published from 15 Oct 2026 to today, with every bidder's price.
Read-only public TUNEPS requests. Run from the project root:
    .venv/bin/python scripts/bidders_drapeaux_recent.py
Writes reports/bidders_drapeaux_recent.csv (same columns as bidders_drapeaux.csv + deadline)
"""
import csv, re, sys, time, threading, datetime as dt
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tuneps.client import TunepsClient
from tuneps.results import ResultsClient

START = "2026-10-15"
FLAG = re.compile(r"drapeau|fanion|oriflamme|pavois|flag|أعلام|اعلام|الأعلام|الاعلام|رايات|الراية|راية|علم تونس|العلم التونسي|علم البلاد|علم وطني|اعلام الزينة|أعلام الزينة|علامات الزين|معالم الزين", re.I)
EXCL = re.compile(r"علم الأحياء|علم الاحياء|يوم العلم|drap de lit|draps|pavillon d|cour du drapeau|مستلزمات الإعلامية|الإعلامي|إعلامية|اعلامية|اعلامي|إعلام|الاعلام الآلي|إعلامي", re.I)
MIXED = re.compile(r"banderol|bannière|banniere|guirland|ruban|لافت|اشرط|أشرط|شريط|مواد الزين|linge|مفروشات|اقمشة|أقمشة|cachet|badge", re.I)

c = TunepsClient()
today = dt.date.today()
notices = []
y, m = 2026, 10
while (y, m) <= (today.year, today.month):
    notices += c.month_window(y, m)
    m += 1
    if m == 13: y, m = y + 1, 1
sel = []
for n in notices:
    text = " ".join(t for t in n.titles if t)
    if (n.published_at or "")[:10] < START: continue
    if not FLAG.search(text) or EXCL.search(text) and not re.search(r"drapeau|أعلام|راية", text, re.I): continue
    sel.append((n, "mixed" if MIXED.search(text) else "flags"))
print(len(notices), "notices scanned,", len(sel), "flag notices since", START, flush=True)
for n, k in sel: print(" ", k, n.number, n.published_at[:10], n.deadline_at[:10], n.buyer[:40], "|", (n.title_fr or n.title_ar)[:70])

local = threading.local()
def rc():
    if not hasattr(local, "c"): local.c = ResultsClient(TunepsClient())
    return local.c
def fetch(item):
    n, k = item
    for attempt in range(3):
        try:
            res = rc().for_notice(n.source, n.number, n.mod_seq or "00")
            if res.error and attempt < 2: time.sleep(2); continue
            return item, res
        except Exception: time.sleep(2)
    return item, None
rows = []
with ThreadPoolExecutor(max_workers=4) as ex:
    for (n, k), res in ex.map(fetch, sel):
        base = [k, n.published_at[:4], n.published_at[:10], n.buyer, n.source, n.number, n.title_fr or n.title_ar]
        if res is None or not res.bidders:
            rows.append(base + ["", "", "", "", "", "", "", "no_result", n.deadline_at[:10]]); continue
        for b in res.bidders:
            rows.append(base + [b.lot, b.company, b.reg_no, b.price if b.price is not None else "", b.rank, b.retained, b.status_label, "ok", n.deadline_at[:10]])
out = Path("reports/bidders_drapeaux_recent.csv")
with out.open("w", newline="", encoding="utf-8") as f:
    w = csv.writer(f)
    w.writerow(["kind","year","published","buyer","source","number","object","lot","company","reg_no","price","rank","retained","status","fetch","deadline"])
    w.writerows(rows)
print("wrote", out, len(rows), "rows;", sum(1 for r in rows if r[14] == "ok"), "bidder rows", flush=True)
