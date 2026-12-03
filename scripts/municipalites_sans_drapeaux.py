#!/usr/bin/env python3
"""
Quelles municipalités tunisiennes n'ont JAMAIS publié sur TUNEPS d'avis portant
sur des drapeaux, banderoles ou guirlandes ?

Usage (depuis la racine du projet tuneps-scrapper) :

    ./.venv/bin/python scripts/municipalites_sans_drapeaux.py Municipalites_Liste.xlsx
    ./.venv/bin/python scripts/municipalites_sans_drapeaux.py Municipalites_Liste.xlsx --depuis 2019-01 --refresh

Principe
--------
1. Télécharge TOUT l'historique TUNEPS, mois par mois (appels d'offres +
   consultations), via la fenêtre mensuelle de tuneps.client. Chaque mois
   est mis en cache dans data/cache_mois/ : seuls les deux derniers mois sont
   re-téléchargés lors des exécutions suivantes (--refresh force tout).
   (On n'utilise pas la recherche « like %mot% » côté serveur : elle est
   sensible à la casse — « %drapeau% » ne trouve pas « DRAPEAUX ».)
2. Repère les acheteurs municipaux (« Commune de … », « بلدية … »,
   « Mairie de … ») et les rattache à la liste officielle des communes
   (nom FR ou AR, tolérant aux variantes de translittération).
3. Applique le dictionnaire drapeaux / banderoles / guirlandes (FR, AR, EN)
   avec la normalisation et les exclusions de tuneps.matcher
   (« إعلامية » ≠ « أعلام », « guirlandes lumineuses » écartées, etc.).
4. Produit un classeur Excel :
     - Jamais               -> la réponse : communes actives sur TUNEPS mais
                               sans aucun avis drapeaux/banderoles/guirlandes
     - Absentes de TUNEPS   -> aucune publication rattachée (à vérifier :
                               souvent un nom d'acheteur non reconnu)
     - Synthèse             -> les 350 communes
     - Avis drapeaux        -> le détail des avis trouvés, avec lien
     - Acheteurs à rattacher-> acheteurs municipaux non reconnus
     - Rattachements        -> acheteur TUNEPS -> commune, pour contrôle

Corrections manuelles : data/alias_municipalites.csv
    acheteur;id_commune
    Commune Ennadhour;1616
(une ligne par acheteur ; id_commune vide ou 0 = ignorer cet acheteur)
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import logging
import re
import sys
from collections import defaultdict
from difflib import SequenceMatcher
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import openpyxl  # noqa: E402
from openpyxl.styles import Alignment, Font, PatternFill  # noqa: E402
from openpyxl.utils import get_column_letter  # noqa: E402

from tuneps import keywords as K  # noqa: E402
from tuneps.client import TunepsClient  # noqa: E402
from tuneps.matcher import Matcher, normalize, strip_ar_prefix  # noqa: E402

log = logging.getLogger("municipalites")

# ---------------------------------------------------------------------------
# Dictionnaire — modifiez librement. Un seul terme suffit.
# Comparaison après normalisation (casse, accents, hamza, ة/ه, diacritiques),
# avec tolérance aux fautes de frappe (difflib, seuil FUZZY_THRESHOLD) et
# préfixes arabes (ال، و، ب، بال…) gérés par tuneps.matcher.
# ---------------------------------------------------------------------------
FLAG_TERMS = [
    # français — drapeaux
    "drapeau", "drapeaux", "porte drapeau", "mat de drapeau", "mats de drapeaux",
    "pavoisement", "oriflamme", "oriflammes", "fanion", "fanions",
    # français — banderoles
    "banderole", "banderoles", "banderolle", "banderolles", "bandrole", "bandroles",
    "banniere", "bannieres", "x banner", "xbanner",
    # français — guirlandes
    "guirlande", "guirlandes",
    # arabe — drapeaux (أعلام / راية / بيرق, et les formules tunisiennes
    # « علامات / معالم الزينة » = drapeaux décoratifs)
    "علم", "أعلام", "اعلام", "العلم الوطني", "الأعلام الوطنية",
    "راية", "رايات", "الراية الوطنية", "بيرق", "بيارق",
    "علامات زينة", "علامات الزينة", "معالم زينة", "معالم الزينة", "أوريفلام",
    # arabe — banderoles
    "لافتة", "لافتات", "يافطة", "يافطات",
    # arabe — guirlandes
    "أشرطة زينة", "اشرطة زينة", "أشرطة الزينة", "شرائط زينة", "شرائط الزينة",
    "شريط زينة", "شرائط أعلام", "أشرطة أعلام",
    # anglais
    "flag", "flags", "banner", "banners", "garland", "garlands", "bunting",
]

# Expressions RETIRÉES du titre avant la recherche (et non pas : « titre
# écarté »). Ainsi « لافتات إعلامية … banderole » garde « banderole ».
REMOVE_PHRASES = K.EXCLUSIONS + [
    # إعلام / الإعلام = information, médias (pas des drapeaux)
    "الاعلام و الاتصال", "خدمات الاعلام", "لجنه الاعلام", "اعلام المواطنين",
    "لاعلام", "اعلام العموم", "اعلام لارشاد العموم", "دعوه للترشح", "لافتات الشوارع", "النموذجيه للعلم",
    # علم = science / toponyme / place
    "يوم العلم", "بلديه العلم", "ساحه العلم", "place du drapeau",
    "plaque de rue modele drapeau", "drap housse",
    # sport : drapeaux de corner
    "راية الركنية", "الركنيه", "corner",
    # rubans lumineux
    "اشرطه ضوئيه", "اشرطة ضوئية",
]

# « لافتة / لافتات / banner » désigne souvent un PANNEAU (signalisation,
# noms de rues, enseigne lumineuse). Si ce sont les seuls termes trouvés et
# qu'un de ces mots est présent, l'avis n'est pas retenu — sauf mention
# explicite de tissu (قماش، tissu، bâche…).
SIGN_ONLY_TERMS = {"لافته", "لافتات", "يافطه", "يافطات", "banner", "banners"}
SIGNAGE_CONTEXT = [
    "توجيهي", "توجيهيه", "توجبهيه", "ارشاد", "لارشاد", "مروريه", "اسماء", "اسامي",
    "الانهج", "الاحياء", "ضوئيه", "رقميه", "معدن", "حديديه", "تشوير", "اشهاريه",
    "توعويه", "داله", "مخفضات", "الطرقات", "plexiglas",
    "signalisation", "panneau", "panneaux", "enseigne", "enseignes",
    "directionnel", "directionnels", "plaque", "plaques", "noms de rues",
]
TEXTILE = ["قماش", "القماش", "tissu", "bache", "baches", "tergale"]

FUZZY_THRESHOLD = 0.88

# Rattachements vérifiés à la main sur les noms d'acheteurs réellement
# présents sur TUNEPS (octobre 2026) — homonymes ou translittérations trop
# éloignées pour l'appariement automatique. data/alias_municipalites.csv
# a priorité sur cette table.
BUILTIN_ALIASES = {
    "Commune Ez-Zouhour": 4223,          # Kasserine (celle de Sousse s'écrit « ezzouhour sousse »)
    "Commune ezzouhour sousse": 3113,
    "Commune d’EL Kossour": 2320,        # El Ksour (Kef)
    "Commune matmata nouvelle": 5118,
    "Commune Matmata Ancienne": 5117,
    "Commune Cebbela": 4313,             # Cebalet / سبالة
    "Commune de Tazarka": 1517,          # « Tazeka » dans la liste
    "Commune Ghraiba": 3422,             # El Gheraiba
    "Commune Ajim": 5217,                # Djerba Ajim
    "Mairie de Tunis": 1111,
}

CACHE_DIR = ROOT / "data" / "cache_mois"
ALIAS_FILE = ROOT / "data" / "alias_municipalites.csv"

# ---------------------------------------------------------------------------
# 1. Téléchargement mensuel avec cache
# ---------------------------------------------------------------------------


def months_between(start: dt.date, end: dt.date):
    y, m = start.year, start.month
    while (y, m) <= (end.year, end.month):
        yield y, m
        m += 1
        if m == 13:
            y, m = y + 1, 1


def fetch_history(client: TunepsClient, start: dt.date, refresh: bool) -> list[dict]:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    today = dt.date.today()
    months = list(months_between(start, today))
    recent = set(months[-2:])  # mois courant + précédent : toujours rafraîchis
    out: list[dict] = []
    for i, (y, m) in enumerate(months, 1):
        f = CACHE_DIR / f"{y:04d}{m:02d}.json"
        if f.exists() and not refresh and (y, m) not in recent:
            out.extend(json.loads(f.read_text(encoding="utf-8")))
            continue
        notices = [n.as_dict() for n in client.month_window(y, m)]
        log.info("[%d/%d] %04d-%02d : %d avis", i, len(months), y, m, len(notices))
        if notices:
            f.write_text(json.dumps(notices, ensure_ascii=False), encoding="utf-8")
        else:
            # 0 avis = échec réseau probable : on ne met pas en cache un mois vide
            log.warning("%04d-%02d : aucun avis reçu (non mis en cache)", y, m)
        out.extend(notices)
    # dédoublonnage (un avis modifié garde le même numéro : on garde chaque uid)
    seen, uniq = set(), []
    for n in out:
        uid = f"{n['source']}:{n['number']}:{n['mod_seq']}"
        if uid not in seen:
            seen.add(uid)
            uniq.append(n)
    return uniq


# ---------------------------------------------------------------------------
# 2. Rattachement acheteur TUNEPS -> commune
# ---------------------------------------------------------------------------

_MUNI_RE = re.compile(r"^(commune|municipalite|mairie|بلديه)\b")
_DROP_LEAD = {"commune", "municipalite", "mairie", "de", "d", "du", "des", "la", "le", "l", "les", "بلديه"}
_ARTICLES = {"el", "al", "le", "la", "l", "d", "de", "du", "des", "et",
             "ez", "en", "er", "es", "ech", "ed", "ej", "eth", "edh", "et"}
_DIGRAPHS = [("dj", "j"), ("ou", "u"), ("w", "u"), ("sh", "ch"), ("kh", "k"),
             ("gh", "g"), ("dh", "d"), ("th", "t"), ("q", "k"), ("ph", "f"),
             ("y", "i"), ("ee", "i")]


def is_municipal_buyer(buyer: str) -> bool:
    n = normalize(buyer)
    return bool(_MUNI_RE.match(n)) and not n.startswith("agence")


def _is_ar(s: str) -> bool:
    return any("؀" <= c <= "ۿ" for c in s)


def fr_tokens(name: str) -> list[str]:
    toks = normalize(name).split()
    while toks and toks[0] in _DROP_LEAD:
        toks.pop(0)
    out = []
    for t in toks:
        if t in _ARTICLES:
            continue
        t = re.sub(r"^e([bcdfghjklmnpqrstvxz])\1", r"\1", t)   # ezzahra -> zahra
        if t.startswith("el") and len(t) > 5:                    # elhamma -> hamma
            t = t[2:]
        out.append(t)
    return out


def phon(s: str) -> str:
    for a, b in _DIGRAPHS:
        s = s.replace(a, b)
    return re.sub(r"(.)\1+", r"\1", s)  # lettres doublées


def fr_key(name: str) -> str:
    return phon("".join(fr_tokens(name)))


def skeleton(key: str) -> str:
    return re.sub(r"[aeiouh]", "", key)


def ar_key(name: str) -> str:
    toks = normalize(name).split()
    toks = [t for t in toks if t != "بلديه"]
    toks = [t[2:] if t.startswith("ال") and len(t) > 3 else t for t in toks]
    return "".join(toks)


class CommuneIndex:
    def __init__(self, communes: list[dict]):
        self.communes = communes
        for c in communes:
            c["_fr"] = fr_key(c["nom_fr"])
            c["_frtok"] = {phon(t) for t in fr_tokens(c["nom_fr"])}
            c["_ar"] = ar_key(c["nom_ar"])
            c["_gov"] = {phon(t) for t in fr_tokens(c["gouvernorat"])}

    def _score(self, buyer: str, c: dict) -> tuple[float, str]:
        if _is_ar(buyer):
            b = ar_key(buyer)
            if b == c["_ar"]:
                return 1.0, "exact AR"
            return SequenceMatcher(None, b, c["_ar"]).ratio(), "flou AR"
        toks = [phon(t) for t in fr_tokens(buyer)]
        b = "".join(toks)
        if b == c["_fr"]:
            return 1.0, "exact FR"
        # acheteur suivi du gouvernorat (« Commune ezzouhour sousse »)
        no_gov = "".join(t for t in toks if t not in c["_gov"])
        if no_gov and no_gov != b and no_gov == c["_fr"]:
            return 0.97, "exact FR + gouvernorat"
        r = SequenceMatcher(None, b, c["_fr"]).ratio()
        if len(b) >= 4 and r >= 0.75 and skeleton(b) == skeleton(c["_fr"]):
            return max(r, 0.92), "consonnes FR"
        if toks and (set(toks) <= c["_frtok"] or c["_frtok"] <= set(toks)):
            return max(r, 0.80), "inclusion FR"
        return r, "flou FR"

    def match(self, buyer: str) -> tuple[dict | None, float, str, list]:
        scored = sorted(((*self._score(buyer, c), c) for c in self.communes),
                        key=lambda x: x[0], reverse=True)
        best, second = scored[0], scored[1]
        top = [(f"{s[2]['id']} {s[2]['nom_fr']}", round(s[0], 2)) for s in scored[:3]]
        if best[0] >= 0.99 and second[0] < 0.99:
            return best[2], best[0], best[1], top
        floor = 0.88 if best[1].startswith("flou") else 0.80
        if best[0] >= floor and best[0] - second[0] >= 0.05:
            return best[2], best[0], best[1], top
        return None, best[0], "ambigu / non trouvé", top


def load_aliases() -> dict[str, int]:
    out = dict(BUILTIN_ALIASES)
    if not ALIAS_FILE.exists():
        return out
    with ALIAS_FILE.open(encoding="utf-8") as f:
        for row in csv.reader(f, delimiter=";"):
            if len(row) >= 2 and row[0].strip() and row[0].strip().lower() != "acheteur":
                out[row[0].strip()] = int(row[1]) if row[1].strip().isdigit() else 0
    return out


def write_alias_template(unmatched: list[str]) -> None:
    existing = load_aliases() if ALIAS_FILE.exists() else {}
    todo = [b for b in unmatched if b not in existing]
    if not todo:
        return
    new = not ALIAS_FILE.exists()
    with ALIAS_FILE.open("a", encoding="utf-8", newline="") as f:
        w = csv.writer(f, delimiter=";")
        if new:
            w.writerow(["acheteur", "id_commune"])
        for b in todo:
            w.writerow([b, ""])


# ---------------------------------------------------------------------------
# 2bis. Détection drapeaux / banderoles / guirlandes
# ---------------------------------------------------------------------------

# « إعلام » écrit avec hamza sous l'alif = information ; les drapeaux s'écrivent
# « أعلام » ou « اعلام ». La normalisation confond les deux : on neutralise donc
# la forme « إعلام » AVANT de normaliser.
_INFO_RE = re.compile(r"(?<![\w\u0600-\u06ff])(و|ب|ل|ف|لل|ال|وال|بال|فال|كال|ولل|وبال)?إعلام(ي|ية|يه|ات)?(?![\w\u0600-\u06ff])")


class FlagMatcher:
    def __init__(self):
        self.m = Matcher(core=FLAG_TERMS, secondary=[], context=[], exclusions=[],
                         fuzzy_threshold=FUZZY_THRESHOLD)
        self.remove = sorted({normalize(p) for p in REMOVE_PHRASES if normalize(p)}, key=len, reverse=True)
        self.signage = [normalize(w) for w in SIGNAGE_CONTEXT]
        self.textile = [normalize(w) for w in TEXTILE]

    def clean(self, text: str | None) -> str:
        t = normalize(_INFO_RE.sub(" معلومه ", text or ""))
        # expressions (plusieurs mots) : retirées telles quelles, préfixes compris
        # (« ليوم العلم » contient « يوم العلم »)
        for p in self.remove:
            if " " in p:
                t = t.replace(p, " ")
        # mots isolés : retirés seulement s'ils forment un mot entier, préfixes
        # arabes admis — « لاعلام » ne doit pas avaler « الاعلام » (drapeaux)
        single = {p for p in self.remove if " " not in p}
        toks = [w for w in t.split() if not any(c in single for c in strip_ar_prefix(w))]
        return " ".join(toks)

    def match(self, *titles: str | None) -> str:
        """Termes trouvés (chaîne vide = pas un avis drapeaux/banderoles/guirlandes)."""
        return self.explain(*titles)[0]

    def explain(self, *titles: str | None) -> tuple[str, str]:
        """(termes trouvés, motif de rejet). Rejet « panneau » = لافتات de signalisation."""
        texts = [self.clean(t) for t in titles if t]
        r = self.m.match(*texts)
        if not r.matched:
            return "", ""
        found = ", ".join(sorted(set(r.terms)))
        hay = " " + " ".join(texts) + " "
        if set(r.terms) <= SIGN_ONLY_TERMS:
            toks = set(hay.split())
            def has(w):
                return (" " + w + " ") in hay if " " in w else any(t == w or t.endswith(w) for t in toks)
            if any(has(w) for w in self.signage) and not any(w in hay for w in self.textile):
                return "", f"panneau ({found})"
        return found, ""


# ---------------------------------------------------------------------------
# 3. Lecture de la liste des communes
# ---------------------------------------------------------------------------

def load_communes(path: Path) -> list[dict]:
    wb = openpyxl.load_workbook(path, read_only=True)
    ws = wb.active
    rows = ws.iter_rows(values_only=True)
    header = [str(h).strip() if h else "" for h in next(rows)]
    ix = {h: i for i, h in enumerate(header)}
    need = ["Libelle_gouvernorat_Fr", "id_commune", "Libelle_commune", "Libelle_commune_fr"]
    missing = [h for h in need if h not in ix]
    if missing:
        sys.exit(f"Colonnes manquantes dans {path.name} : {missing}")
    out = []
    for r in rows:
        if not r or r[ix["id_commune"]] is None:
            continue
        out.append({
            "id": int(r[ix["id_commune"]]),
            "gouvernorat": str(r[ix["Libelle_gouvernorat_Fr"]] or "").strip(),
            "gouvernorat_ar": str(r[ix["Libelle_gouvernorat"]] or "").strip() if "Libelle_gouvernorat" in ix else "",
            "nom_ar": str(r[ix["Libelle_commune"]] or "").strip(),
            "nom_fr": str(r[ix["Libelle_commune_fr"]] or "").strip(),
        })
    return out


# ---------------------------------------------------------------------------
# 4. Excel
# ---------------------------------------------------------------------------

HEAD = Font(bold=True, color="FFFFFF")
HEAD_FILL = PatternFill("solid", fgColor="1F4E78")
FILLS = {
    "JAMAIS": PatternFill("solid", fgColor="F8CBAD"),
    "OUI": PatternFill("solid", fgColor="C6EFCE"),
    "ABSENTE DE TUNEPS": PatternFill("solid", fgColor="EDEDED"),
}


def add_sheet(wb, title, header, rows, widths=None, status_col=None):
    ws = wb.create_sheet(title)
    ws.append(header)
    for c in ws[1]:
        c.font, c.fill = HEAD, HEAD_FILL
        c.alignment = Alignment(vertical="center", wrap_text=True)
    for r in rows:
        ws.append(r)
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions
    for i, w in enumerate(widths or [], 1):
        ws.column_dimensions[get_column_letter(i)].width = w
    if status_col is not None:
        for row in ws.iter_rows(min_row=2):
            fill = FILLS.get(row[status_col].value)
            if fill:
                for c in row:
                    c.fill = fill
    return ws


# ---------------------------------------------------------------------------

def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("communes_xlsx", type=Path, help="Municipalites_Liste.xlsx")
    ap.add_argument("--depuis", default="2019-01", help="premier mois analysé (AAAA-MM), défaut 2019-01")
    ap.add_argument("--refresh", action="store_true", help="re-télécharger tous les mois (ignore le cache)")
    ap.add_argument("--sortie", type=Path, default=None, help="fichier Excel de sortie")
    ap.add_argument("-v", "--verbose", action="store_true")
    a = ap.parse_args()

    logging.basicConfig(level=logging.DEBUG if a.verbose else logging.INFO,
                        format="%(asctime)s %(levelname)s %(message)s", datefmt="%H:%M:%S")

    communes = load_communes(a.communes_xlsx)
    by_id = {c["id"]: c for c in communes}
    log.info("%d communes chargées", len(communes))

    y, m = (int(x) for x in a.depuis.split("-"))
    client = TunepsClient(ca_cache=ROOT / "data" / "tuneps-ca.pem")
    notices = fetch_history(client, dt.date(y, m, 1), a.refresh)
    log.info("%d avis dans l'historique", len(notices))

    # --- acheteurs municipaux -> communes
    idx = CommuneIndex(communes)
    aliases = load_aliases()
    buyers = defaultdict(int)
    for n in notices:
        if is_municipal_buyer(n["buyer"]):
            buyers[n["buyer"]] += 1

    buyer_to_id: dict[str, int] = {}
    link_rows, unmatched = [], []
    for b, cnt in sorted(buyers.items(), key=lambda x: -x[1]):
        if b in aliases:
            if aliases[b]:
                buyer_to_id[b] = aliases[b]
                c = by_id.get(aliases[b])
                link_rows.append([b, cnt, aliases[b], c["nom_fr"] if c else "?", c["gouvernorat"] if c else "", 1.0, "alias manuel"])
            continue
        c, score, how, top = idx.match(b)
        if c:
            buyer_to_id[b] = c["id"]
            link_rows.append([b, cnt, c["id"], c["nom_fr"], c["gouvernorat"], round(score, 2), how])
        else:
            unmatched.append((b, cnt, top))
    write_alias_template([u[0] for u in unmatched])
    log.info("%d acheteurs municipaux, %d rattachés, %d à rattacher à la main",
             len(buyers), len(buyer_to_id), len(unmatched))

    # --- détection drapeaux / banderoles / guirlandes
    matcher = FlagMatcher()
    total = defaultdict(int)
    hits = defaultdict(list)
    rejected = defaultdict(list)
    for n in notices:
        cid = buyer_to_id.get(n["buyer"])
        if not cid:
            continue
        total[cid] += 1
        terms, why = matcher.explain(n["title_fr"], n["title_ar"], n["title_en"])
        if terms:
            hits[cid].append((n, terms))
        elif why:
            rejected[cid].append((n, why))

    # --- synthèse
    synth, jamais, absentes, detail, ecartes = [], [], [], [], []
    buyers_of = defaultdict(list)
    for b, cid in buyer_to_id.items():
        buyers_of[cid].append(b)
    for c in communes:
        cid = c["id"]
        h = sorted(hits[cid], key=lambda x: x[0]["published_at"])
        if h:
            status = "OUI"
        elif total[cid]:
            status = "JAMAIS"
        else:
            status = "ABSENTE DE TUNEPS"
        last = h[-1][0] if h else None
        row = [c["gouvernorat"], cid, c["nom_ar"], c["nom_fr"], status, total[cid], len(h),
               last["published_at"][:10] if last else "", last["number"] if last else "",
               " | ".join(sorted(buyers_of[cid]))]
        synth.append(row)
        if status == "JAMAIS":
            jamais.append(row[:6] + [len(rejected[cid]), row[9]])
            for n, why in rejected[cid]:
                ecartes.append([c["gouvernorat"], c["nom_fr"], n["number"], n["published_at"][:10],
                                n["title_fr"], n["title_ar"], why, n["url"]])
        elif status == "ABSENTE DE TUNEPS":
            absentes.append(row[:4])
        for n, terms in h:
            detail.append([c["gouvernorat"], c["nom_fr"], c["nom_ar"], n["source"], n["number"],
                           n["published_at"][:10], n["title_fr"], n["title_ar"], terms, n["url"]])

    out = a.sortie or ROOT / "reports" / f"municipalites_drapeaux_{dt.date.today():%Y-%m-%d}.xlsx"
    out.parent.mkdir(parents=True, exist_ok=True)
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    add_sheet(wb, "Jamais", ["Gouvernorat", "id", "Commune (AR)", "Commune (FR)", "Statut",
                             "Avis TUNEPS (tous objets)", "Avis « لافتات » écartés (panneaux)",
                             "Acheteur(s) TUNEPS"],
              jamais, [14, 7, 22, 26, 10, 12, 14, 45], status_col=4)
    add_sheet(wb, "Absentes de TUNEPS", ["Gouvernorat", "id", "Commune (AR)", "Commune (FR)"],
              absentes, [14, 7, 22, 26])
    add_sheet(wb, "Synthèse", ["Gouvernorat", "id", "Commune (AR)", "Commune (FR)", "Statut",
                               "Avis TUNEPS (tous objets)", "Avis drapeaux/banderoles/guirlandes",
                               "Dernier avis — date", "Dernier avis — n°", "Acheteur(s) TUNEPS"],
              synth, [14, 7, 22, 26, 18, 12, 14, 12, 15, 45], status_col=4)
    add_sheet(wb, "Avis drapeaux", ["Gouvernorat", "Commune (FR)", "Commune (AR)", "Source", "N°",
                                    "Publié le", "Objet (FR)", "Objet (AR)", "Termes trouvés", "Lien"],
              detail, [14, 22, 18, 12, 15, 11, 60, 50, 22, 40])
    add_sheet(wb, "Écartés (panneaux)", ["Gouvernorat", "Commune (FR)", "N°", "Publié le",
                                         "Objet (FR)", "Objet (AR)", "Motif", "Lien"],
              ecartes, [14, 22, 15, 11, 60, 50, 24, 40])
    add_sheet(wb, "Acheteurs à rattacher", ["Acheteur TUNEPS", "Nb avis", "Meilleurs candidats (score)"],
              [[b, cnt, " ; ".join(f"{n} ({s})" for n, s in top)] for b, cnt, top in unmatched],
              [50, 9, 80])
    add_sheet(wb, "Rattachements", ["Acheteur TUNEPS", "Nb avis", "id", "Commune (FR)", "Gouvernorat",
                                    "Score", "Méthode"],
              link_rows, [50, 9, 7, 26, 14, 7, 22])
    wb.save(out)

    n_j, n_o, n_a = (sum(1 for r in synth if r[4] == s) for s in ("JAMAIS", "OUI", "ABSENTE DE TUNEPS"))
    print()
    print(f"  Communes ayant déjà publié drapeaux/banderoles/guirlandes : {n_o}")
    print(f"  Communes actives sur TUNEPS mais JAMAIS sur ce sujet       : {n_j}")
    print(f"  Communes sans aucun avis rattaché (absentes / à vérifier)  : {n_a}")
    if unmatched:
        print(f"  Acheteurs municipaux non rattachés : {len(unmatched)} -> complétez {ALIAS_FILE}")
    print(f"\n  Rapport : {out}")


if __name__ == "__main__":
    main()
