"""Fetch every bidder (company, tax id, price, rank, status) for each flag
notice listed in reports/marche_drapeaux_secteur_public_2026-10-15.xlsx.
Read-only: one public TUNEPS request per notice. Run from the project root:
    .venv/bin/python scripts/bidders_drapeaux.py
Writes reports/bidders_drapeaux.csv
"""
import csv, sys, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import openpyxl
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tuneps.client import TunepsClient
from tuneps.results import ResultsClient

SRC = Path("reports/marche_drapeaux_secteur_public_2026-10-15.xlsx")
OUT = Path("reports/bidders_drapeaux.csv")
wb = openpyxl.load_workbook(SRC, read_only=True, data_only=True)
notices = []
for sheet, kind in (("Avis 100 % drapeaux", "flags"), ("Avis mixtes (non comptés)", "mixed")):
    it = wb[sheet].iter_rows(values_only=True); h = next(it)
    for r in it:
        d = dict(zip(h, r))
        if d.get("N°"):
            notices.append((kind, d["Année"], d["Publié le"], d["Acheteur"], d["Source"], str(d["N°"]).strip(), d.get("Objet (FR)") or ""))
print(len(notices), "notices", flush=True)

local = __import__("threading").local()
def rc():
    if not hasattr(local, "c"):
        local.c = ResultsClient(TunepsClient())
    return local.c

def fetch(n):
    kind, year, pub, buyer, src, no, obj = n
    source = "consultation" if src == "consultation" else "ao"
    for attempt in range(3):
        try:
            res = rc().for_notice(source, no, "00")
            if res.error and attempt < 2:
                time.sleep(2); continue
            return n, res
        except Exception as e:
            time.sleep(2)
    return n, None

rows, done = [], 0
with ThreadPoolExecutor(max_workers=4) as ex:
    for n, res in ex.map(fetch, notices):
        done += 1
        if done % 50 == 0: print(done, "/", len(notices), flush=True)
        kind, year, pub, buyer, src, no, obj = n
        if res is None or not res.bidders:
            rows.append([kind, year, pub, buyer, src, no, obj, "", "", "", "", "", "", "", "no_result" if res is None or not res.error else "error:" + res.error])
            continue
        for b in res.bidders:
            rows.append([kind, year, pub, buyer, src, no, obj, b.lot, b.company, b.reg_no, b.price, b.rank, b.retained, b.status_label, "ok"])
OUT.parent.mkdir(exist_ok=True)
with OUT.open("w", newline="", encoding="utf-8") as f:
    w = csv.writer(f)
    w.writerow(["kind", "year", "published", "buyer", "source", "number", "object", "lot", "company", "reg_no", "price", "rank", "retained", "status", "fetch"])
    w.writerows(rows)
print("wrote", OUT, len(rows), "rows", flush=True)
