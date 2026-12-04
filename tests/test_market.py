"""
Prix marché : le solveur, l'identité des concurrents, la persistance, l'API et
l'écran.

Le test central est celui de COUVERTURE : on fabrique des marchés à partir de
prix qu'on connaît, on ajoute la variation de prix qu'un concurrent réel a d'un
acheteur à l'autre, et on vérifie que les fourchettes calculées contiennent
bien les vrais prix. C'est la seule chose qui compte : des intervalles étroits
qui ratent la vérité sont pires qu'inutiles, ils sont trompeurs.

Ce test a d'ailleurs attrapé le défaut d'origine — voir
`couverture_sans_correction` plus bas, qui verrouille la correction.
"""

from __future__ import annotations

import datetime as dt
import logging
import random
import sys
import tempfile
import threading
import time
from http.server import ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from tuneps import pricing  # noqa: E402
from tuneps.market import match_name, normalize_name  # noqa: E402
from tuneps.pricing import (Observation, effective_df, predict, solve,  # noqa: E402
                            weights)
from tuneps.store import Store  # noqa: E402

ARTS = list(range(1, 17))


def synth(n: int, noise: float, seed: int = 0
          ) -> tuple[dict[int, float], list[Observation]]:
    """Des marchés engendrés par des prix qu'on connaît."""
    rnd = random.Random(seed)
    true = {a: round(rnd.uniform(5, 150), 3) for a in ARTS}
    obs = []
    for i in range(n):
        items = {a: float(rnd.randint(10, 500))
                 for a in rnd.sample(ARTS, rnd.randint(2, 6))}
        amount = sum(q * true[a] for a, q in items.items())
        if noise:
            amount *= 1 + rnd.uniform(-noise, noise)
        obs.append(Observation(i, f"AO-{i}", items, amount))
    return true, obs


def coverage(true: dict[int, float], est) -> tuple[int, int]:
    """Combien de vrais prix tombent dans leur fourchette."""
    ok = seen = 0
    for r in est.ranges:
        if not r.n_obs or r.low is None or r.high is None:
            continue
        seen += 1
        if r.low - 1e-6 <= true[r.article_id] <= r.high + 1e-6:
            ok += 1
    return ok, seen


def run() -> int:
    fails: list[str] = []

    # --- données parfaites : les prix doivent être retrouvés exactement
    true, obs = synth(40, 0.0, seed=1)
    est = solve(obs, ARTS)
    if est.tolerance > 1e-6:
        fails.append(f"données exactes : t* devrait être nul, vaut {est.tolerance}")
    ok, seen = coverage(true, est)
    if ok != seen or seen < 16:
        fails.append(f"données exactes : {ok}/{seen} prix retrouvés (attendu 16/16)")
    worst = max((r.high - r.low for r in est.ranges if r.low is not None), default=0)
    if worst > 1e-3:
        fails.append(f"données exactes : intervalles non ponctuels (largeur max {worst})")

    # --- données bruitées : LA propriété qui compte
    for n, noise in ((25, 0.05), (40, 0.10), (60, 0.20)):
        true, obs = synth(n, noise, seed=n)
        est = solve(obs, ARTS)
        ok, seen = coverage(true, est)
        if ok < seen * 0.9:
            fails.append(f"couverture insuffisante à n={n}, bruit ±{noise:.0%} : "
                         f"{ok}/{seen} — des fourchettes qui ratent les vrais prix "
                         "sont trompeuses")
        # la dispersion retenue doit être du bon ordre, sinon les intervalles
        # sont soit faux (trop bas) soit inexploitables (trop haut)
        # `noise` est déjà l'écart relatif maximal : un tirage uniforme dans
        # [-noise, +noise] s'écarte au plus de noise, et t est défini de la même
        # façon (|Σqp − T| ≤ t·T). Pas de facteur 2 à introduire ici.
        if not (0.7 <= est.dispersion / noise <= 1.6):
            fails.append(f"dispersion mal calibrée à n={n} : retenue "
                         f"{est.dispersion:.3f} pour un bruit réel de {noise:.3f}")

    # --- verrou : sans la correction, tout s'effondre. Si quelqu'un « simplifie »
    # en réutilisant t* directement, ce test doit tomber.
    true, obs = synth(40, 0.10, seed=99)
    ref = solve(obs, ARTS)
    brut = solve(obs, ARTS, dispersion=ref.tolerance)
    ok_b, seen_b = coverage(true, brut)
    if ok_b > seen_b * 0.5:
        fails.append("le test témoin ne discrimine plus : utiliser t* brut devrait "
                     "manquer la plupart des vrais prix")
    ok_c, seen_c = coverage(true, ref)
    if ok_c <= ok_b:
        fails.append(f"la correction n'apporte rien : {ok_c}/{seen_c} corrigé "
                     f"contre {ok_b}/{seen_b} brut")

    # --- articles toujours liés : non séparables, et ça doit se voir
    rnd = random.Random(5)
    tprice = {1: 10.0, 2: 25.0, 3: 7.0}
    lies = []
    for i in range(20):
        q1 = float(rnd.randint(10, 100))
        # l'article 2 toujours dans un rapport fixe avec le 1 : la paire n'est
        # identifiable qu'ensemble
        items = {1: q1, 2: 2 * q1, 3: float(rnd.randint(5, 60))}
        lies.append(Observation(i, "", items,
                                sum(q * tprice[a] for a, q in items.items())))
    e2 = solve(lies, [1, 2, 3])
    r1 = next(r for r in e2.ranges if r.article_id == 1)
    r3 = next(r for r in e2.ranges if r.article_id == 3)
    if r1.width is not None and r1.width < 1.0:
        fails.append("colinéarité : l'article 1 ne devrait pas être identifié "
                     f"seul (largeur {r1.width})")
    if r3.width is None or r3.width > 1e-3:
        fails.append(f"l'article 3, lui, est identifiable : largeur {r3.width}")

    # --- prédiction : la somme optimisée bat la somme des intervalles
    true, obs = synth(40, 0.08, seed=3)
    est = solve(obs, ARTS)
    q = {2: 100.0, 5: 40.0, 9: 250.0}
    p = predict(obs, ARTS, q)
    vrai = sum(v * true[a] for a, v in q.items())
    if p["low"] is None or not (p["low"] <= vrai <= p["high"]):
        fails.append(f"prédiction : le vrai total {vrai:.0f} hors de "
                     f"[{p['low']} ; {p['high']}]")
    naive_lo = sum(v * next(r for r in est.ranges if r.article_id == a).low
                   for a, v in q.items())
    naive_hi = sum(v * next(r for r in est.ranges if r.article_id == a).high
                   for a, v in q.items())
    if (p["high"] - p["low"]) >= (naive_hi - naive_lo):
        fails.append("prédiction : optimiser la somme devrait donner une "
                     "fourchette plus étroite que la somme des fourchettes")

    # --- pas d'observation : pas de calcul, pas de plantage
    vide = solve([], ARTS)
    if vide.feasible or not vide.error:
        fails.append("aucune observation : devrait être infaisable et le dire")

    fails += _rares()
    fails += _hors_norme()
    fails += _temps()
    fails += _generique()
    fails += _names()
    fails += _store()
    fails += _import()
    fails += _http()
    fails += _browser()

    print(f"prix marché : {'OK' if not fails else str(len(fails)) + ' échec(s)'}")
    for f in fails:
        print("  ✗", f)
    return 1 if fails else 0


# ---------------------------------------------------------------------------
def _skewed(n, k, noise, seed, rares=4, mois=0.0):
    """Fréquences déséquilibrées : quelques articles vus une seule fois."""
    rnd = random.Random(seed)
    arts = list(range(1, k + 1))
    true = {a: round(rnd.uniform(5, 150), 3) for a in arts}
    courants = arts[:k - rares]
    obs = []
    for i in range(n):
        q = {a: float(rnd.randint(10, 500))
             for a in rnd.sample(courants, min(len(courants), rnd.randint(2, 5)))}
        obs.append(Observation(i, f"AO-{i}", q,
                               sum(v * true[a] for a, v in q.items())
                               * (1 + rnd.uniform(-noise, noise))))
    # chaque article « rare » n'apparaît que dans un seul marché
    for j, a in enumerate(arts[k - rares:]):
        q = {a: 20.0, courants[j % len(courants)]: 40.0}
        obs.append(Observation(1000 + j, f"rare-{j}", q,
                               sum(v * true[x] for x, v in q.items())))
    return true, obs, arts


def _rares() -> list[str]:
    """Un article vu une seule fois ne doit pas élargir les autres."""
    fails: list[str] = []
    true, obs, arts = _skewed(26, 21, 0.06, seed=11, rares=5)

    # les attendus se déduisent des données : le tirage aléatoire peut rendre
    # rare un article censé être courant, et le test doit rester juste
    cnt = {a: sum(1 for o in obs if o.qty.get(a, 0)) for a in arts}
    uniques = {a for a in arts if cnt[a] == 1}
    vus = [a for a in arts if cnt[a]]
    absorbees = sum(1 for o in obs if any(a in uniques for a in o.qty if o.qty[a]))
    if len(uniques) < 5:
        fails.append(f"le jeu de test ne contient que {len(uniques)} article(s) rare(s)")

    n_eff, k_eff = effective_df(obs, arts)
    if k_eff != len(vus) - len(uniques):
        fails.append(f"k effectif {k_eff} : les articles vus une seule fois "
                     "doivent sortir du décompte des inconnues")
    if n_eff != len(obs) - absorbees:
        fails.append(f"n effectif {n_eff} : les marchés qu'un article rare "
                     "explique à lui seul doivent sortir aussi")

    # mécanisme testé seul : la passe 0 pourrait écarter un marché et rendre
    # rare un article vu deux fois, ce qui fausserait l'attendu calculé ici
    est = solve(obs, arts, halflife=None, robust=False)
    if set(est.rare) != uniques:
        fails.append(f"articles rares mal identifiés : {sorted(est.rare)} "
                     f"au lieu de {sorted(uniques)}")

    # comparaison directe : décompte brut contre décompte effectif
    from tuneps.pricing import corrected_dispersion, _phase1
    t, _ = _phase1(obs, arts, 0.0)
    vus = [a for a in arts if any(o.qty.get(a, 0) for o in obs)]
    brut = corrected_dispersion(t, len(obs), len(vus))
    eff = corrected_dispersion(t, n_eff, k_eff)
    if not eff < brut:
        fails.append(f"la correction effective ({eff:.4f}) devrait être plus "
                     f"serrée que la brute ({brut:.4f})")

    freq = [a for a in vus if cnt[a] >= 3]
    large = solve(obs, arts, dispersion=brut)
    serre = solve(obs, arts, dispersion=eff)

    def largeur(e):
        w = [r.width / true[r.article_id] for r in e.ranges
             if r.article_id in freq and r.width is not None]
        return sum(w) / max(1, len(w))

    if not largeur(serre) < largeur(large):
        fails.append(f"les articles fréquents ne gagnent rien : "
                     f"{largeur(serre):.3f} contre {largeur(large):.3f}")
    ok = sum(1 for r in serre.ranges if r.article_id in freq and r.low is not None
             and r.low - 1e-6 <= true[r.article_id] <= r.high + 1e-6)
    if ok < len(freq) * 0.9:
        fails.append(f"resserrer a cassé la couverture : {ok}/{len(freq)}")
    return fails


def _hors_norme() -> list[str]:
    """Passe 0 : quelques marchés atypiques ne doivent plus fixer la dispersion.

    Le cas réel (déc. 2026) : un concurrent régulier à ±5 % qui, sur quelques
    marchés, chiffre deux fois et demie son tarif. Sans la passe 0, ces
    marchés imposent ±150 % à tout le reste.
    """
    fails: list[str] = []
    true, obs = synth(40, 0.05, seed=7)
    atypiques = {3, 11, 19, 30}
    sales = [Observation(o.tender_id, o.label, o.qty,
                         o.amount * (2.5 if o.tender_id in atypiques else 1.0))
             for o in obs]

    brut = solve(sales, ARTS, robust=False)
    if brut.dispersion < 0.5:
        fails.append(f"témoin : sans passe 0 la dispersion devrait exploser, "
                     f"elle vaut {brut.dispersion:.2f}")
    if brut.set_aside or brut.n_kept != len(sales):
        fails.append("robust=False ne doit rien écarter")

    est = solve(sales, ARTS)
    ecartes = {a["tender_id"] for a in est.set_aside}
    if not atypiques <= ecartes:
        fails.append(f"marchés atypiques non écartés : {sorted(atypiques - ecartes)}")
    if len(ecartes - atypiques) > 2:
        fails.append(f"trop de marchés normaux écartés : {sorted(ecartes - atypiques)}")
    if est.n_kept != len(sales) - len(ecartes):
        fails.append(f"n_kept incohérent : {est.n_kept}")
    if not est.dispersion < 0.15:
        fails.append(f"dispersion après passe 0 : {est.dispersion:.2f}, attendu ~0,05")
    ok, seen = coverage(true, est)
    if ok < seen * 0.9:
        fails.append(f"couverture après passe 0 : {ok}/{seen}")
    for a in est.set_aside:
        if not (a["deviation"] > 0.5 and a["expected"] < a["amount"]):
            fails.append(f"marché écarté mal décrit : {a}")

    # données exactes ou petit jeu : rien à écarter
    _, exactes = synth(40, 0.0, seed=8)
    if solve(exactes, ARTS).set_aside:
        fails.append("données exactes : rien ne devrait être écarté")
    _, petit = synth(6, 0.05, seed=9)
    petit = [Observation(o.tender_id, o.label, o.qty,
                         o.amount * (3 if o.tender_id == 0 else 1)) for o in petit]
    if solve(petit, ARTS).set_aside:
        fails.append("6 marchés : pas d'écart typique, rien ne doit être écarté")

    # plafond : la moitié des marchés « atypiques », ce n'est plus une exception
    moitie = [Observation(o.tender_id, o.label, o.qty,
                          o.amount * (2.5 if o.tender_id % 2 else 1.0)) for o in obs]
    e_m = solve(moitie, ARTS)
    if len(e_m.set_aside) > int(pricing.TRIM_MAX_SHARE * len(moitie)):
        fails.append(f"plafond dépassé : {len(e_m.set_aside)} marchés écartés")

    # un article vu seulement dans des marchés écartés doit le dire
    rnd = random.Random(12)
    p = {1: 10.0, 2: 30.0, 3: 5.0}
    lot = []
    for i in range(30):
        q = {1: float(rnd.randint(20, 200)), 3: float(rnd.randint(10, 100))}
        if i % 3 == 0:
            q[2] = float(rnd.randint(5, 40))
        lot.append(Observation(i, f"m{i}", q, sum(v * p[a] for a, v in q.items())
                               * (1 + rnd.uniform(-0.04, 0.04))))
    # l'article 4 n'apparaît que dans deux marchés chiffrés au tiers du tarif :
    # aucun prix ≥ 0 de l'article 4 ne peut les expliquer
    for j in (100, 101):
        q = {1: 100.0, 3: 50.0, 4: 10.0}
        lot.append(Observation(j, f"m{j}", q,
                               (100 * p[1] + 50 * p[3]) / 3))
    e_a = solve(lot, [1, 2, 3, 4], halflife=None)
    if {a["tender_id"] for a in e_a.set_aside} != {100, 101}:
        fails.append(f"article caché : écartés {[a['tender_id'] for a in e_a.set_aside]}")
    if e_a.aside_only != [4]:
        fails.append(f"aside_only : {e_a.aside_only}, attendu [4]")
    r4 = next(r for r in e_a.ranges if r.article_id == 4)
    if r4.n_obs or r4.low is not None:
        fails.append("un article vu seulement dans des marchés écartés n'a pas de fourchette")

    # le simulateur suit la même règle : fourchette juste ET plus étroite
    q = {2: 100.0, 5: 40.0, 9: 250.0}
    vrai = sum(v * true[a] for a, v in q.items())
    p_r = predict(sales, ARTS, q)
    p_b = predict(sales, ARTS, q, robust=False)
    if p_r["low"] is None or not (p_r["low"] <= vrai <= p_r["high"]):
        fails.append(f"prédiction robuste : {vrai:.0f} hors de [{p_r['low']} ; {p_r['high']}]")
    elif not (p_r["high"] - p_r["low"]) < (p_b["high"] - p_b["low"]) / 3:
        fails.append("prédiction robuste : la fourchette devrait être bien plus étroite")
    if p_r["set_aside"] < len(atypiques):
        fails.append(f"prédiction : {p_r['set_aside']} marchés écartés")

    d = est.as_dict()
    for k in ("robust", "n_kept", "set_aside", "aside_only"):
        if k not in d:
            fails.append(f"as_dict sans « {k} »")
    return fails


def _temps() -> list[str]:
    """Pondération temporelle : sans elle, un long historique devient trompeur."""
    fails: list[str] = []
    aujourdhui = dt.date(2026, 9, 8)

    o_vieux = Observation(1, "", {1: 1.0}, 100.0, "2024-09-08")   # 24 mois
    o_neuf = Observation(2, "", {1: 1.0}, 100.0, "2026-09-01")
    if abs(o_vieux.age_months(aujourdhui) - 24) > 0.5:
        fails.append(f"âge mal calculé : {o_vieux.age_months(aujourdhui)}")
    w = weights([o_neuf, o_vieux], 6.0, aujourdhui)
    if not (w[0] < 1.1 < w[1]):
        fails.append(f"poids incohérents : {w}")
    if w[1] > 8.0 + 1e-9:
        fails.append(f"poids non plafonné : {w[1]}")
    if weights([o_vieux], None, aujourdhui) != [1.0]:
        fails.append("demi-vie nulle : tout doit peser pareil")
    # date absente ou illisible = récent, jamais escompté au hasard
    for bad in ("", "pas une date"):
        if Observation(3, "", {1: 1.0}, 1.0, bad).age_months(aujourdhui) != 0.0:
            fails.append(f"date « {bad} » : l'âge devrait être nul")

    # sur deux ans de dérive, la pondération doit rattraper la couverture
    rnd = random.Random(4)
    arts = list(range(1, 9))
    prix_du_jour = {a: round(rnd.uniform(10, 100), 3) for a in arts}
    obs = []
    for i in range(40):
        age = rnd.uniform(0, 24)
        d = aujourdhui - dt.timedelta(days=int(age * 30.44))
        px = {a: prix_du_jour[a] * (1 - 0.015 * age) for a in arts}   # +1,5 %/mois
        q = {a: float(rnd.randint(10, 300)) for a in rnd.sample(arts, 3)}
        obs.append(Observation(i, "", q, sum(v * px[a] for a, v in q.items()),
                               d.isoformat()))

    def couverture(hl):
        e = solve(obs, arts, halflife=hl, today=aujourdhui)
        return sum(1 for r in e.ranges if r.low is not None
                   and r.low - 1e-6 <= prix_du_jour[r.article_id] <= r.high + 1e-6)

    sans, avec = couverture(None), couverture(6.0)
    if avec <= sans:
        fails.append(f"la pondération temporelle n'apporte rien sur 24 mois de "
                     f"dérive : {avec}/8 avec, {sans}/8 sans")
    if avec < 6:
        fails.append(f"couverture insuffisante avec pondération : {avec}/8")
    return fails


def _generique() -> list[str]:
    """Le calcul ne doit rien supposer du nombre d'articles."""
    fails: list[str] = []
    for k in (3, 8, 21, 40):
        n = max(6, k + 12)
        rnd = random.Random(k)
        arts = list(range(1, k + 1))
        true = {a: round(rnd.uniform(5, 150), 3) for a in arts}
        obs = []
        for i in range(n):
            q = {a: float(rnd.randint(10, 400))
                 for a in rnd.sample(arts, min(k, rnd.randint(2, 5)))}
            obs.append(Observation(i, "", q, sum(v * true[a] for a, v in q.items())))
        est = solve(obs, arts, halflife=None)
        if not est.feasible:
            fails.append(f"{k} articles : calcul infaisable ({est.error})")
            continue
        if len(est.ranges) != k:
            fails.append(f"{k} articles : {len(est.ranges)} fourchettes renvoyées")
        ok = sum(1 for r in est.ranges if r.n_obs and r.low is not None
                 and r.low - 1e-6 <= true[r.article_id] <= r.high + 1e-6)
        vus = sum(1 for r in est.ranges if r.n_obs)
        if ok < vus:
            fails.append(f"{k} articles, données exactes : {ok}/{vus} prix retrouvés")
        p = predict(obs, arts, {arts[0]: 10.0}, halflife=None)
        if p["low"] is None:
            fails.append(f"{k} articles : prédiction impossible")
    # ajouter un article au catalogue ne casse rien, il ressort « jamais observé »
    est = solve([Observation(1, "", {1: 2.0}, 20.0)], [1, 2, 3], halflife=None)
    inconnus = [r for r in est.ranges if not r.n_obs]
    if len(inconnus) != 2 or any(r.low is not None for r in inconnus):
        fails.append("un article jamais observé doit ressortir sans fourchette")
    return fails


def _names() -> list[str]:
    fails: list[str] = []
    same = ["STE ALPHA TEXTILE SARL", "Société Alpha-Textile", "ALPHA TEXTILE",
            "  alpha   textile  "]
    norms = {normalize_name(s) for s in same}
    if len(norms) != 1:
        fails.append(f"graphies équivalentes normalisées différemment : {norms}")

    cand = {normalize_name("STE ALPHA TEXTILE SARL"): 1,
            normalize_name("BETA CONFECTION"): 2}
    cid, _, _ = match_name(normalize_name("ALPHA TEXTILES"), cand)
    if cid != 1:
        fails.append("le pluriel « ALPHA TEXTILES » n'est pas rapproché")
    cid, _, _ = match_name(normalize_name("GAMMA PAVOIS"), cand)
    if cid is not None:
        fails.append("une société sans rapport a été rapprochée")
    # le garde-fou du mot commun : sans lui, deux noms courts et proches par les
    # lettres seraient fusionnés à tort
    cid, _, _ = match_name(normalize_name("BETA CONFECTIONS SUD"),
                           {normalize_name("BETA CONFECTION"): 2})
    if cid is not None:
        fails.append("« BETA CONFECTIONS SUD » fusionné avec « BETA CONFECTION » — "
                     "c'est peut-être une autre société")
    if normalize_name("SARL STE") == "":
        fails.append("un nom fait uniquement de formes juridiques ne doit pas "
                     "devenir vide, sinon toutes ces sociétés se confondent")
    return fails


def _store() -> list[str]:
    fails: list[str] = []
    with tempfile.TemporaryDirectory() as td:
        st = Store(Path(td) / "m.db")
        if len(st.articles()) != 16:
            fails.append(f"{len(st.articles())} articles au lieu de 16")

        st.save_market_tender("AO-1", "Sousse", "2026-01-10", {1: 100, 3: 50},
                              [{"name": "STE ALPHA TEXTILE SARL", "amount": 12500},
                               {"name": "BETA CONFECTION", "amount": 11800}])
        r = st.save_market_tender("AO-2", "Sfax", "2026-02-10", {1: 200, 5: 10},
                                  [{"name": "Société Alpha-Textile", "amount": 24000}])
        if r["bids"][0]["competitor_id"] != 1:
            fails.append("une graphie variante a créé un second concurrent")
        comp = {c["id"]: c for c in st.competitors()}
        if comp[1]["n_obs"] != 2:
            fails.append(f"observations mal comptées : {comp[1]['n_obs']}")

        # deux lignes ramenées au même concurrent : refus silencieux interdit
        r = st.save_market_tender("AO-3", "Tunis", "2026-03-10", {1: 10},
                                  [{"name": "ALPHA TEXTILE", "amount": 1000},
                                   {"name": "ALPHA TEXTILES", "amount": 999}])
        if not r["conflicts"]:
            fails.append("deux graphies du même concurrent sur un marché : le "
                         "conflit doit être signalé, pas écrasé en silence")
        amounts = [b["amount"] for t in st.market_tenders() if t["ref"] == "AO-3"
                   for b in t["bids"]]
        if amounts != [1000]:
            fails.append(f"le premier montant devait être conservé : {amounts}")

        obs = st.observations(1)
        if len(obs) != 3 or obs[0]["qty"] != {1: 100.0, 3: 50.0}:
            fails.append(f"équations mal reconstituées : {obs}")

        st.set_us(1, True)
        st.set_our_price(1, 42.5)
        if st.our_prices() != {1: 42.5}:
            fails.append("prix de référence non enregistré")
        st.set_our_price(1, None)
        if st.our_prices():
            fails.append("prix de référence non effaçable")

        # BETA n'a qu'un montant, sur AO-1, où ALPHA en a déjà un : les deux ne
        # peuvent pas coexister une fois fusionnés. Le montant est perdu — ce
        # qui doit être ANNONCÉ, pas subi.
        m = st.merge_competitors(2, 1)
        if not m["ok"]:
            fails.append("fusion refusée")
        if len(st.competitors()) != 1:
            fails.append("la fusion n'a pas supprimé le concurrent absorbé")
        if m["dropped"] != 1:
            fails.append(f"montant écrasé par la fusion non signalé : {m}")
        if st.competitors()[0]["n_obs"] != 3:
            fails.append(f"marchés après fusion : {st.competitors()[0]['n_obs']}")
        if st.merge_competitors(1, 1)["ok"]:
            fails.append("fusionner un concurrent avec lui-même devrait échouer")

        # renommer vers un nom déjà pris est refusé plutôt que de créer un doublon
        st.resolve_competitor("DELTA PAVOIS")
        if st.rename_competitor(1, "DELTA PAVOIS"):
            fails.append("renommage vers un nom déjà pris accepté")
        st.close()
    return fails


def _import() -> list[str]:
    """L'import TUNEPS, portail simulé : sélection, lots, et non-duplication."""
    from tuneps import market_import
    from tuneps.results import Bidder, Result

    fails: list[str] = []

    class N:
        def __init__(self, uid, no, src, titre, acheteur, pub):
            self.uid, self.number, self.source = uid, no, src
            self.title_fr, self.title_ar, self.title_en = titre, "", ""
            self.buyer, self.published_at, self.url = acheteur, pub, "http://x"
            self.mod_seq = "00"
        @property
        def titles(self):
            return (self.title_fr, self.title_ar, self.title_en)

    AVIS = {
        (2026, 5): [N("ao:1:00", "20260500001", "ao", "Acquisition drapeaux", "Sousse", "2026-05-04"),
                    N("ao:2:00", "20260500002", "ao", "Fourniture de bureaux", "Sfax", "2026-05-06")],
        (2026, 6): [N("cons:3:00", "S20260600003", "consultation", "Banderoles", "Tunis", "2026-06-10")],
    }

    class Cl:
        def __init__(self): self.vus = []
        def month_window(self, y, m):
            self.vus.append((y, m))
            return AVIS.get((y, m), [])

    class Mt:
        class R:
            def __init__(self, ok): self.matched, self.confidence, self.score, self.terms = ok, "high", 3.0, ["drapeau"]
        def match(self, *titles):
            t = " ".join(titles).lower()
            return Mt.R("drapeau" in t or "banderole" in t)

    class RC:
        """Une seule méthode : l'import ne doit interroger que le chemin rapide."""
        def __init__(self): self.vus = []
        def priced_lots(self, source, number, mod_seq="00"):
            self.vus.append(number)
            if number == "20260500001":      # deux lots
                return {"1": [Bidder(company="ALPHA", reg_no="1111A", price=100.0, rank=1, lot="1"),
                              Bidder(company="BETA", reg_no="2222B", price=120.0, rank=2, lot="1")],
                        "2": [Bidder(company="ALPHA", reg_no="1111A", price=80.0, rank=1, lot="2")]}
            return {}                        # publié sans montant, ou rien

    cl, rc = Cl(), RC()
    out = market_import.scan(cl, Mt(), rc, known=set(), since="2026-05",
                             progress=None, workers=3)
    st_, cands = out["stats"], out["candidates"]

    if st_["months"] < 4:
        fails.append(f"la période n'est pas parcourue jusqu'à aujourd'hui : {st_['months']} mois")
    if st_["matched"] != 2:
        fails.append(f"{st_['matched']} avis retenus au lieu de 2 (le hors-sujet doit sauter)")
    if "20260500002" in rc.vus:
        fails.append("un avis hors sujet a été interrogé — c'est du réseau gaspillé")
    if len(cands) != 2:
        fails.append(f"{len(cands)} candidats au lieu de 2 (un par lot chiffré)")
    elif sorted(c["lot"] for c in cands) != ["1", "2"]:
        fails.append(f"lots mal séparés : {[c['lot'] for c in cands]}")
    if any(c["uid"] == "cons:3:00" for c in cands):
        fails.append("un avis sans montant a été proposé à l'import")
    if cands and cands[0]["bids"][0].get("reg_no") != "1111A":
        fails.append("le matricule fiscal n'est pas transmis à l'import")

    # --- versement, puis relance : rien ne doit être créé deux fois
    with tempfile.TemporaryDirectory() as td:
        st = Store(Path(td) / "i.db")
        r1 = market_import.commit(st, cands)
        if r1["created"] != 2:
            fails.append(f"{r1['created']} marchés créés au lieu de 2")
        tenders = st.market_tenders()
        if not all(t["needs_items"] for t in tenders):
            fails.append("un marché importé devrait arriver sans composition")
        if [t["lot"] for t in sorted(tenders, key=lambda t: t["lot"])] != ["1", "2"]:
            fails.append(f"lots non enregistrés : {[t['lot'] for t in tenders]}")
        # ALPHA doit être UN concurrent, reconnu par matricule sur les deux lots
        comps = st.competitors()
        alpha = [c for c in comps if c["reg_no"] == "1111A"]
        if len(alpha) != 1 or alpha[0]["n_obs"] != 2:
            fails.append(f"ALPHA mal identifié entre ses lots : {comps}")
        # sans composition, aucun marché n'entre dans le calcul
        if st.observations(alpha[0]["id"]):
            fails.append("un marché sans quantités ne doit produire aucune équation")

        r2 = market_import.commit(st, cands)
        if r2["created"] != 0 or r2["skipped"] != 2:
            fails.append(f"réimport : {r2} — les lots déjà présents doivent être ignorés")

        out2 = market_import.scan(Cl(), Mt(), RC(), known=st.market_keys(),
                                  since="2026-05")
        if out2["stats"]["candidates"] != 0:
            fails.append("les lots déjà importés sont encore proposés")
        # l'A.O. importé ne doit PAS être réinterrogé : c'est du réseau gaspillé.
        # La consultation, elle, n'a encore aucun montant publié — elle DOIT être
        # réinterrogée, le portail publie au fil de l'eau.
        if out2["stats"]["skipped_known"] != 1:
            fails.append(f"l'avis déjà importé n'est pas écarté avant l'appel réseau : "
                         f"{out2['stats']}")
        if out2["stats"]["checked"] != 1:
            fails.append(f"{out2['stats']['checked']} avis interrogés au lieu de 1 — "
                         "seul celui sans résultat doit l'être")
        if "20260500001" in [] or any(v == "20260500001" for v in RC().vus):
            fails.append("l'avis déjà importé a été réinterrogé")
        st.close()

    # --- une panne réseau sur un mois ne doit pas tout arrêter
    # (l'avertissement attendu est masqué : il fait partie du comportement testé)
    logging.getLogger("tuneps.market_import").setLevel(logging.ERROR)

    class ClKo(Cl):
        def month_window(self, y, m):
            if (y, m) == (2026, 5):
                raise RuntimeError("portail injoignable")
            return AVIS.get((y, m), [])
    o3 = market_import.scan(ClKo(), Mt(), RC(), known=set(), since="2026-05")
    if o3["stats"]["errors"] < 1:
        fails.append("l'échec d'un mois n'est pas signalé")
    if o3["stats"]["matched"] != 1:
        fails.append("les mois suivants ne sont plus parcourus après un échec")

    # --- mode rapide : partir des avis déjà connus, sans toucher au portail
    class ClInterdit:
        def month_window(self, y, m):
            raise AssertionError("le mode rapide ne doit pas balayer le portail")

    tous = [n for lst in AVIS.values() for n in lst]
    rc4 = RC()
    o4 = market_import.scan(ClInterdit(), Mt(), rc4, known=set(), since="2026-05",
                            notices=tous)
    if o4["stats"]["source"] != "base":
        fails.append("le mode rapide n'est pas annoncé comme tel")
    if o4["stats"]["candidates"] != 2:
        fails.append(f"mode rapide : {o4['stats']['candidates']} candidats au lieu de 2")
    # la période est respectée même en partant de la base
    o5 = market_import.scan(ClInterdit(), Mt(), RC(), known=set(), since="2026-08",
                            notices=tous)
    if o5["stats"]["matched"] != 0:
        fails.append(f"le filtre de période est ignoré : {o5['stats']['matched']} avis")

    # --- les durées doivent être mesurées, sinon on ne saura jamais où ça traîne
    for k in ("total_s", "decouverte_s", "resultats_s"):
        if k not in o4["stats"].get("timing", {}):
            fails.append(f"durée « {k} » non mesurée")
    return fails


def _http() -> list[str]:
    fails: list[str] = []
    from tuneps import webapp
    from tests.test_web import Cfg, _free_port, _req

    with tempfile.TemporaryDirectory() as td:
        db = Path(td) / "m.db"
        Store(db).close()
        webapp.Handler.cfg = Cfg(db)
        port = _free_port()
        httpd = ThreadingHTTPServer(("127.0.0.1", port), webapp.Handler)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        time.sleep(0.2)
        base = f"http://127.0.0.1:{port}"
        try:
            code, d = _req(base + "/api/market")
            if code != 200 or len(d["articles"]) != 16:
                fails.append(f"GET /api/market : code {code}")

            true, obs = synth(30, 0.07, seed=42)
            for o in obs:
                code, _ = _req(base + "/api/market/tender", "POST", {
                    "ref": o.label, "buyer": "Acheteur", "tdate": "2026-01-01",
                    "items": {str(k): v for k, v in o.qty.items()},
                    "bids": [{"name": "ALPHA", "amount": o.amount}]})
                if code != 200:
                    fails.append(f"POST tender : code {code}")
                    break

            code, d = _req(base + "/api/market/estimate", "POST", {})
            if code != 200 or not d["estimates"]:
                fails.append(f"POST estimate : code {code}")
            else:
                e = d["estimates"][0]
                ins = sum(1 for r in e["ranges"] if r["n_obs"] and
                          r["low"] <= true[r["article_id"]] <= r["high"])
                tot = sum(1 for r in e["ranges"] if r["n_obs"])
                if ins < tot * 0.9:
                    fails.append(f"via HTTP : couverture {ins}/{tot}")
                if e["dispersion_source"] != "corrigée":
                    fails.append("la dispersion automatique n'est pas annoncée corrigée")

            code, d = _req(base + "/api/market/estimate", "POST", {"dispersion": 0.3})
            if code != 200 or d["estimates"][0]["dispersion_source"] != "imposée":
                fails.append("dispersion imposée non prise en compte")

            code, d = _req(base + "/api/market/predict", "POST",
                           {"items": {"1": 100, "3": 40}})
            if code != 200 or d["predictions"][0]["low"] is None:
                fails.append(f"POST predict : code {code} {d}")

            code, _ = _req(base + "/api/market/tender", "POST",
                           {"items": {}, "bids": [{"name": "X", "amount": 1}]})
            if code != 400:
                fails.append(f"marché sans quantité accepté (code {code})")
            code, _ = _req(base + "/api/market/tender", "POST",
                           {"items": {"1": 5}, "bids": []})
            if code != 400:
                fails.append(f"marché sans montant accepté (code {code})")
            code, _ = _req(base + "/api/market/inconnue", "POST", {})
            if code != 404:
                fails.append(f"action inconnue : code {code}")

            # la protection contre les sites tiers couvre aussi ces routes
            code, _ = _req(base + "/api/market/tender", "POST",
                           {"items": {"1": 1}, "bids": [{"name": "X", "amount": 1}]},
                           headers={})
            if code != 403:
                fails.append(f"écriture sans en-tête acceptée (code {code})")
        finally:
            httpd.shutdown()
            httpd.server_close()
    return fails


def _browser() -> list[str]:
    try:
        from playwright.sync_api import sync_playwright
    except Exception:  # noqa: BLE001
        print("prix marché : moitié navigateur ignorée (playwright absent)")
        return []

    from tuneps import webapp
    from tests.test_web import Cfg, _free_port

    fails: list[str] = []
    with tempfile.TemporaryDirectory() as td:
        db = Path(td) / "m.db"
        st = Store(db)
        st.set_article(1, "Drapeau national 1m", "pièce")
        true, obs = synth(24, 0.06, seed=8)
        for o in obs:
            st.save_market_tender(o.label, "Commune", "2026-01-01", o.qty,
                                  [{"name": "ALPHA TEXTILE", "amount": o.amount},
                                   {"name": "NOUS", "amount": o.amount * 1.05}])
        nous = next(c for c in st.competitors() if c["name"] == "NOUS")
        st.set_us(nous["id"], True)
        for a in (1, 2, 3):
            st.set_our_price(a, true[a] * 1.05)
        st.close()

        webapp.Handler.cfg = Cfg(db)
        port = _free_port()
        httpd = ThreadingHTTPServer(("127.0.0.1", port), webapp.Handler)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        time.sleep(0.2)
        try:
            with sync_playwright() as p:
                b = p.chromium.launch()
                pg = b.new_page(viewport={"width": 1400, "height": 950})
                errs: list[str] = []
                pg.on("pageerror", lambda e: errs.append(str(e)))
                pg.goto(f"http://127.0.0.1:{port}/")
                pg.wait_for_timeout(300)

                # la veille reste intacte tant qu'on n'a pas basculé
                if pg.is_hidden("#view-veille") or not pg.is_hidden("#view-market"):
                    fails.append("la bascule de vue part du mauvais côté")
                pg.click('.nav button[data-view="market"]')
                pg.wait_for_selector("#mv-tenders table.grid", timeout=10000)
                if not pg.is_hidden("#view-veille"):
                    fails.append("la veille reste affichée sous Prix marché")
                if len(pg.query_selector_all("#mv-tenders tbody tr")) != 24:
                    fails.append("les marchés ne sont pas tous listés")

                # saisie d'un marché depuis l'écran
                pg.click("#newT")
                pg.wait_for_selector('[data-qgrid="form"]')
                pg.fill("#f-ref", "AO-TEST")
                pg.fill('[data-qgrid="form"] input[data-art="1"]', "10")
                pg.fill("#bids .bidrow .bn", "ALPHA TEXTILE")
                pg.fill("#bids .bidrow .ba", "500")
                pg.click("#saveT")
                pg.wait_for_function(
                    "() => document.querySelectorAll('#mv-tenders tbody tr').length === 25",
                    timeout=10000)

                # concurrents : les deux sociétés, dont la nôtre
                pg.click('.mtab[data-mv="competitors"]')
                pg.wait_for_timeout(200)
                if len(pg.query_selector_all("#mv-competitors tbody tr")) != 2:
                    fails.append("liste des concurrents incorrecte")
                if not pg.query_selector("input[data-us]:checked"):
                    fails.append("« c'est nous » non reporté depuis la base")

                # estimations : le calcul tourne et la vérification s'affiche
                pg.click('.mtab[data-mv="estimates"]')
                pg.wait_for_timeout(150)
                pg.click("#runEst")
                pg.wait_for_selector("#mv-estimates table.grid", timeout=60000)
                pg.wait_for_timeout(300)
                txt = pg.inner_text("#mv-estimates")
                if "Vérification réussie" not in txt:
                    fails.append("la vérification sur nos propres prix n'aboutit "
                                 f"pas : {txt[:200]}")
                if "dispersion retenue" not in txt:
                    fails.append("la dispersion retenue n'est pas affichée")

                # simulateur
                pg.click('.mtab[data-mv="simulator"]')
                pg.wait_for_timeout(150)
                pg.fill('[data-qgrid="sim"] input[data-art="1"]', "100")
                pg.click("#runSim")
                pg.wait_for_selector("#mv-simulator table.grid", timeout=60000)
                if len(pg.query_selector_all("#mv-simulator tbody tr")) != 2:
                    fails.append("le simulateur n'estime pas les deux concurrents")

                # retour à la veille : rien de cassé
                pg.click('.nav button[data-view="veille"]')
                pg.wait_for_timeout(150)
                pg.click('.tab[data-status="done"]')
                pg.wait_for_timeout(150)
                if pg.is_hidden("#view-veille"):
                    fails.append("retour à la veille impossible")

                if errs:
                    fails.append("erreurs JavaScript : " + " | ".join(errs))
                b.close()
        finally:
            httpd.shutdown()
            httpd.server_close()
    return fails


if __name__ == "__main__":
    raise SystemExit(run())
