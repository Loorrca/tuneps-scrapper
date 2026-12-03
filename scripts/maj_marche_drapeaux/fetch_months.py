import json, sys
sys.path.insert(0, ".")
from tuneps.client import TunepsClient
c = TunepsClient(timeout=120)
out = []
for y, m in ((2026, 9), (2026, 10), (2026, 11)):
    ns = c.month_window(y, m)
    print(y, m, len(ns), flush=True)
    out += [n.as_dict() for n in ns]
json.dump(out, open(sys.argv[1], "w"), ensure_ascii=False)
