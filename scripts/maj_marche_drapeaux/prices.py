import json, sys, threading
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0, ".")
import openpyxl
from tuneps.client import TunepsClient
from tuneps.results import ResultsClient
S = sys.argv[1]
cands = json.load(open(f"{S}/cands.json"))
todo = [(n["source"], n["number"], n["mod_seq"]) for n in cands]
wb = openpyxl.load_workbook("reports/marche_drapeaux_secteur_public_2026-10-15.xlsx", read_only=True)
for s in ("Avis 100 % drapeaux", "Avis mixtes (non comptés)"):
    for r in list(wb[s].iter_rows(values_only=True))[1:]:
        if r[0] == 2026 and r[10] is None:
            todo.append((r[4], str(r[5]).strip(), "00"))
print(len(todo))
loc = threading.local()
def go(t):
    if not hasattr(loc, "rc"): loc.rc = ResultsClient(TunepsClient())
    for _ in range(3):
        lots = loc.rc.priced_lots(*t)
        if lots: break
    return t[1], {k: [[b.company, b.price, b.rank] for b in v] for k, v in lots.items()}
with ThreadPoolExecutor(4) as ex:
    out = dict(ex.map(go, todo))
json.dump(out, open(f"{S}/prices.json", "w"), ensure_ascii=False, indent=0)
for k, v in out.items():
    print(k, {l: sorted(p for _, p, _ in b) for l, b in v.items()})
