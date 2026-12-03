import json, re, sys, collections
sys.path.insert(0, ".")
from tuneps.matcher import normalize
import openpyxl
ns = json.load(open(sys.argv[1]))
wb = openpyxl.load_workbook("reports/marche_drapeaux_secteur_public_2026-10-15.xlsx", read_only=True)
known = set()
for s in ("Avis 100 % drapeaux", "Avis mixtes (non comptés)"):
    for r in list(wb[s].iter_rows(values_only=True))[1:]:
        if r[5]: known.add(str(r[5]).strip())
pub = collections.Counter(n["published_at"][:10] for n in ns)
print("max published", max(pub), "min", min(pub))
FLAG = re.compile(r"\b(dra+p+e?a?u?a?x?|drapeu?x|flags?|fanions?|oriflam+es?|pavoisements?|pavillon national|"
                  r"[وبلف]*(ال)?اعلام|[وبلف]*(ال)?علم|[وبلف]*(ال)?رايه|[وبلف]*(ال)?رايات|بيارق|اوريفلام|"
                  r"علامات (ال)?زينه|معالم (ال|لل)?زي?نه)\b")
seen = {}
for n in ns:
    if n["published_at"][:10] < "2026-10-15": continue
    t = normalize(" | ".join([n["title_fr"], n["title_ar"], n["title_en"]]))
    if FLAG.search(t) and not re.search(r"\bdrap\b", t.replace("drapeau", "")) or FLAG.search(t):
        seen[n["number"]] = n
print(len(seen))
cands = [n for n in seen.values() if n["number"] not in known]
json.dump(cands, open(sys.argv[2], "w"), ensure_ascii=False)
for n in sorted(cands, key=lambda n: n["published_at"]):
    print(n["number"], n["mod_seq"], n["published_at"][:10], "|", n["buyer"][:40], "|", n["title_fr"][:90], "|", n["title_ar"][:80])
