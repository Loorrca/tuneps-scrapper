import json, sys, copy, statistics, datetime as dt, collections
import openpyxl
S = sys.argv[1]
SRC = "reports/marche_drapeaux_secteur_public_2026-10-15.xlsx"
OUT = "reports/marche_drapeaux_secteur_public_2026-11-30.xlsx"
cands = {n["number"]: n for n in json.load(open(f"{S}/cands.json"))}
prices = json.load(open(f"{S}/prices.json"))

EXCLU = {"20261002116", "20261002329", "S20261008221", "S20261100669"}
MIXTES = {"S20261010667": "لافت", "S20261100211": "banderol", "S20261100710": "banderol, guirland, لافت",
          "S20261101144": "produits de festivite"}
TERMES = {"S20261007652": "drapeaux, رايات, اعلام الزينه", "S20261008141": "drapeau, علم الجمهوريه",
    "S20261008206": "drapeau, علم تونس", "S20261008657": "drapeaux, اقتناء اعلام", "S20261009433": "علم تونس",
    "S20261009637": "drapeau, علم الجمهوريه", "S20261009658": "drapeaux, اقتناء اعلام",
    "S20261009719": "drapeaux, اعلام", "S20261009980": "اقتناء اعلام", "S20261010262": "drapeau",
    "S20261010426": "drapeaux, اعلام", "S20261100677": "الاعلام", "S20261101211": "drapeaux",
    "S20261101673": "اعلام", "S20261102224": "اقتناء اعلام", "S20261102537": "drapeaux",
    "S20261102919": "drapeaux, اعلام", "S20261103072": "drapeaux", "S20261104212": "drapeaux, الاعلام",
    "S20261105454": "drapeau", "S20261105943": "drapeuax, اقتناء اعلام", "S20261106553": "اقتناء الاعلام",
    "S20261010667": "اقتناء اعلام", "S20261100211": "drapeaux", "S20261100710": "drapeaux, اعلام",
    "S20261101144": "drapeaux, اعلام"}
NEWTYPE = {"Prison civile Mornaguia": "Sécurité, défense & prisons",
    "السجن المدني ببرج العامري": "Sécurité, défense & prisons",
    "Ecole Supérieure des Ingénieurs de Medjez El Bab": "Éducation, université & jeunesse",
    "Faculté de Médecine DE Dentaire de Monastir": "Éducation, université & jeunesse",
    "Centre culturel et sportif des jeunes  d’el menzah": "Éducation, université & jeunesse",
    "Commissariat Régionale de la Jeunesse et des sports de jendouba": "Éducation, université & jeunesse",
    "Hôpital de circonscription de Amdoun": "Santé", "Commune Cherahil": "Communes",
    "Conseil Régional du gouvernorat de Mednine": "Gouvernorats & régions",
    "Société des Industries Pharmceutiques de Tunisie": "Entreprises, offices & autres"}
# relances repérées à la main (« 2ème fois », « للمرة الثانية »), même acheteur, < 120 jours
RELANCES = {"S20260900986": "S20261010426", "S20261008657": "S20261105943"}

def price(source, no):
    """Offre minimale par lot, lots additionnés ; millimes puis prix unitaires écartés."""
    lots = prices.get(no) or {}
    total, n_off, corr = 0.0, 0, []
    mill = unit = 0
    for lot, bs in lots.items():
        ps = [p for _, p, _ in bs if p and p > 0]
        lim = 200000 if source == "consultation" else 5000000
        ps2 = []
        for p in ps:
            if p >= lim: p /= 1000; mill += 1
            ps2.append(p)
        med = statistics.median(ps2)
        keep = [p for p in ps2 if p >= 0.1 * med]
        unit += len(ps2) - len(keep)
        n_off += len(ps2)
        total += min(keep)
    if mill: corr.append("millimes corrigés")
    if unit: corr.append(f"{unit} prix unitaire(s) écarté(s)")
    if not lots: return 0, None, "pas de prix publié", None
    status = "prix unitaire probable" if n_off == 1 and total < 300 else "ok"
    return n_off, round(total, 3), status, ", ".join(corr) or None

wb = openpyxl.load_workbook(SRC)
ws100, wsmix = wb["Avis 100 % drapeaux"], wb["Avis mixtes (non comptés)"]
H = [c.value for c in ws100[1]]
col = {h: i + 1 for i, h in enumerate(H)}
types = {}
for ws in (ws100, wsmix):
    for r in ws.iter_rows(min_row=2, values_only=True):
        if r[3]: types[r[3]] = r[2]
types.update(NEWTYPE)

# 1. avis 2026 déjà listés mais sans prix au 15/10 : nouvelle lecture
refreshed = []
for ws in (ws100, wsmix):
    for row in ws.iter_rows(min_row=2):
        no = str(row[col["N°"] - 1].value or "").strip()
        if row[0].value == 2026 and row[col["Offre minimale (TND)"] - 1].value is None and prices.get(no):
            n_off, mn, st, corr = price(row[col["Source"] - 1].value, no)
            row[col["Offres"] - 1].value, row[col["Offre minimale (TND)"] - 1].value = n_off, mn
            row[col["Statut"] - 1].value, row[col["Corrections"] - 1].value = st, corr
            refreshed.append((ws.title, no, mn, st))

# 2. nouveaux avis publiés du 15/10 au 30/11
new = {"100": [], "mix": []}
for no, n in sorted(cands.items(), key=lambda kv: kv[1]["published_at"]):
    if no in EXCLU: continue
    kind = "mix" if no in MIXTES else "100"
    ws = wsmix if kind == "mix" else ws100
    n_off, mn, st, corr = price(n["source"], no)
    vals = [2026, n["published_at"][:10], types[n["buyer"]], n["buyer"], n["source"], no,
            n["title_fr"], n["title_ar"], TERMES[no], n_off, mn, st, None, MIXTES.get(no), corr, n["url"]]
    r = ws.max_row + 1
    for j, v in enumerate(vals, 1):
        c = ws.cell(r, j, v); src = ws.cell(r - 1, j)
        if src.has_style: c._style = copy.copy(src._style)
    new[kind].append(vals)

# 3. relances : l'avis remplacé sort du total
for ws in (ws100, wsmix):
    for row in ws.iter_rows(min_row=2):
        no = str(row[col["N°"] - 1].value or "").strip()
        if no in RELANCES:
            row[col["Relance remplacée"] - 1].value = "oui"
            c = row[col["Corrections"] - 1]
            c.value = ", ".join(x for x in (c.value, f"relancé par {RELANCES[no]}") if x)

def rows(ws): return [r for r in ws.iter_rows(min_row=2, values_only=True) if r[5]]
R100, RMIX = rows(ws100), rows(wsmix)
ok = lambda r: r[11] == "ok" and not r[12]

# 4. Marché par an : ligne 2026
wy = wb["Marché par an"]
for row in wy.iter_rows(min_row=2):
    y = row[0].value
    if y == 2026:
        a = [r for r in R100 if r[0] == y]; m = [r for r in RMIX if r[0] == y]; k = [r for r in a if ok(r)]
        km = [r for r in m if ok(r)]
        vals = [y, len(a) + len(m), len({r[3] for r in k}), len(k), round(sum(r[10] for r in k), 3),
                round(statistics.median(r[10] for r in k), 3), max(r[10] for r in k), len(km),
                round(sum(r[10] for r in km), 3), len([r for r in a if r[11] != "ok"]),
                len([r for r in a + m if r[12]]), "année partielle (au 30/11/2026)"]
        for c, v in zip(row, vals): c.value = v
    elif isinstance(row[0].value, str) and "15 octobre 2026" in row[0].value:
        row[0].value = row[0].value.replace("15 octobre 2026", "30 novembre 2026")

# 5. Par type d'acheteur et Acheteurs, recalculés
K = [r for r in R100 if ok(r)]
wt = wb["Par type d'acheteur"]
by = collections.defaultdict(float); cnt = collections.Counter(); buy = collections.defaultdict(set)
for r in K:
    by[(r[2], r[0])] += r[10]; cnt[r[2]] += 1; buy[r[2]].add(r[3])
for row in wt.iter_rows(min_row=2):
    t = row[0].value
    if not t: continue
    ys = range(2019, 2027)
    if t == "TOTAL":
        vals = [round(sum(r[10] for r in K if r[0] == y)) for y in ys]
        vals += [round(sum(r[10] for r in K)), len(K), len({r[3] for r in K})]
    else:
        vals = [round(by[(t, y)]) for y in ys]
        vals += [round(sum(by[(t, y)] for y in ys)), cnt[t], len(buy[t])]
    for c, v in zip(row[1:], vals): c.value = v

wa = wb["Acheteurs"]
agg = collections.defaultdict(lambda: [None, 0.0, 0, set()])
for r in K:
    g = agg[r[3]]; g[0] = r[2]; g[1] += r[10]; g[2] += 1; g[3].add(r[0])
lines = sorted(([b, t, round(s), n, len(ys), round(s / len(ys))] for b, (t, s, n, ys) in agg.items()),
               key=lambda l: -l[2])
style = [copy.copy(c._style) for c in wa[2]]
wa.delete_rows(2, wa.max_row)
for i, l in enumerate(lines, 2):
    for j, v in enumerate(l, 1):
        wa.cell(i, j, v)._style = copy.copy(style[j - 1])

wb.save(OUT)
json.dump({"refreshed": refreshed, "new": new}, open(f"{S}/delta.json", "w"), ensure_ascii=False, indent=1)
print("refreshed", refreshed)
for k, v in new.items():
    print(k, len(v), round(sum(x[10] for x in v if x[11] == "ok"), 3))
    for x in v: print("  ", x[1], x[5], x[3][:35], x[9], x[10], x[11], x[14])
# comparaison 1er janvier – 30 novembre
for y in (2023, 2024, 2025, 2026):
    k = [r for r in K if r[0] == y and r[1][5:] <= "11-30"]
    k15 = [r for r in K if r[0] == y and r[1][5:] <= "10-14"]
    print(y, "jan-30nov", len(k), round(sum(r[10] for r in k)), " | 15oct-30nov", len(k) - len(k15), round(sum(r[10] for r in k) - sum(r[10] for r in k15)), "| full", round(sum(r[10] for r in K if r[0]==y)))
for row in wy.iter_rows(min_row=1, max_row=10, values_only=True): print(row)
