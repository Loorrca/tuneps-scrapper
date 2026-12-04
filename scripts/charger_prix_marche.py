#!/usr/bin/env python3
"""
Verser dans « Prix marché » le jeu de données reconstitué depuis TUNEPS
(décembre 2026).

D'OÙ VIENNENT CES CHIFFRES
--------------------------
21 consultations « drapeaux » dont le cahier des charges était lisible ont été
dépouillées une à une : la composition (article + quantité) vient du bordereau
des prix joint à l'avis, les montants déposés viennent des résultats publiés
par TUNEPS. 104 observations, 21 concurrents.

CONVENTIONS RETENUES — à relire avant d'ajouter des marchés à la main
---------------------------------------------------------------------
- Guirlandes : comptées en MÈTRES, 1 guirlande = 10 m. Vérifié sur les données :
  un cahier annonçant « de 20 pièces par 16 m » s'ajuste bien mieux à 10 m
  qu'à 16 m (dispersion de chaabane 0,135 -> 0,045). Les soumissionnaires
  chiffrent sur une base de 10 m quoi qu'annonce le document.
- Les drapeaux sont regroupés PAR TAILLE ; la matière (tergal, satin) et le
  motif (national, ville, pays étranger) ne sont PAS distingués. C'est un choix
  : le distinguer multiplierait les inconnues sans multiplier les équations.
- « Drapeau bureau PM » (petit drapeau de bureau, quelques dinars) et
  « Drapeau + support/socle bois » (~200-280 DT) sont deux articles DISTINCTS.
  Les confondre faisait exploser la dispersion — c'est l'erreur que le modèle
  a signalée lui-même.
- Marchés écartés volontairement : lots multiples (composition non
  attribuable à un lot), cahiers scannés, et avis en réalité dominés par du
  linge d'hôpital, des parapluies ou des travaux.

Relancer ce script ne crée pas de doublon : les couples (avis, lot) déjà
présents sont ignorés.

    ./veille ... non ; lancer directement :
    python3 scripts/charger_prix_marche.py            # base de config.yaml
    python3 scripts/charger_prix_marche.py --dry-run  # montrer sans écrire
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from tuneps import config as config_mod          # noqa: E402
from tuneps.store import Store                   # noqa: E402

# --- catalogue d'articles (ids 1..12) --------------------------------------




ART={1:"Drapeau 1x1.5m",2:"Drapeau 2x1.5m",3:"Drapeau grand (3x2/1.5x3)",4:"Oriflamme",
 5:"Guirlande petit 30/20 (m)",6:"Drapeau bureau PM",7:"Petit drapeau (papier/<=0.75m)",
 8:"Banderole / lafta",9:"Guirlande grand 40/30 (m)",10:"Drapeau + support/socle bois",
 11:"Cadre bois + drapeau",12:"Porte-drapeau mural"}
ARTS=list(ART)
N={"0430915E":"Saidi Mohamed","0722616T":"souad zakhama","0879426D":"COTUFAD","1086786Z":"TEX BANNER",
 "1295596J":"ste arraya","1333127X":"MAISON BOUZID","1411444V":"ZCOM PRINT","1488253H":"FEKI",
 "1498518V":"chaabane","1562293L":"World Design","1754185Z":"TOUT AV","1831441D":"ABIR OTHMAN",
 "1766633R":"1766633R","1890938D":"top drapeau","1962692Z":"MASTERFLAG","0293404S":"0293404S",
 "B24111752011":"Forteen Comm","B0467572016":"Ali Hedhli","B12372003":"B12372003","1378663L":"1378663L",
 "1790310P":"1790310P","1671944G":"1671944G"}

T=[
 ("705",{1:400,5:50,4:10},{"0430915E":3277.581,"0722616T":2990,"0879426D":3710.025,"1086786Z":6898.906,
   "1295596J":3773.966,"1411444V":7145.295,"1488253H":6959.001,"1754185Z":9579.5,"1831441D":3610},"2025-01-15"),
 ("100261",{1:50,5:5000,4:600},{"0430915E":10071.922,"0879426D":8474.477,"1086786Z":13220.9,
   "1295596J":10696.91,"1498518V":8178,"1890938D":11490.164},"2025-11-15"),
 ("101281",{1:200,2:200,4:200,5:2000},{"0430915E":8413.3,"0879426D":6840,"1086786Z":10576.6,
   "1295596J":8845.8,"1498518V":6120,"1890938D":13461.28},"2025-11-15"),
 ("303204",{1:100,2:50,3:2,5:5000,4:1000,7:70},{"0430915E":14668.529,"0879426D":13635.86,
   "1295596J":14529.769,"1333127X":16839.1,"1498518V":13259.932,"1890938D":14662.218},"2026-03-15"),
 ("401470",{1:240,2:100,5:8000,4:150},{"0879426D":15170,"1086786Z":14134.13,"1295596J":10384.31,
   "1333127X":18720,"1498518V":13030.5,"1890938D":41405.455},"2026-04-15"),
 ("500092",{10:6,1:20},{"0430915E":2235.534,"0879426D":2034,"1086786Z":1706.698,"1295596J":1716.719,
   "1333127X":2230,"1890938D":7319.571},"2026-05-15"),
 ("1010667",{8:50,2:100,1:100,4:400,9:6000},{"0430915E":14122.325,"0722616T":15315,"1086786Z":19712.94,
   "1295596J":11525.53,"1890938D":34758.948,"1962692Z":11138.45},"2026-10-15"),
 ("300288",{1:15,7:10,5:50,6:7},{"0430915E":443.501,"0879426D":386.5,"1333127X":370,"1562293L":498.7,
   "1766633R":991,"1890938D":621.983},"2026-03-15"),
 ("207864",{1:250,2:100,5:6000},{"0430915E":8689.737,"0879426D":6581.5,"1333127X":7900,
   "1562293L":13685,"1890938D":11333.917},"2026-02-15"),
 ("903027",{1:150},{"1086786Z":2884.5,"1295596J":1442.25,"1498518V":1494,"1890938D":5228.265},"2025-09-15"),
 ("100893",{1:350},{"0430915E":2734.323,"1086786Z":5889.31,"1411444V":6436.175,"B24111752011":5206.25},"2025-01-15"),
 ("203221",{8:60,5:1500,1:8,3:2},{"0430915E":3337.676,"0722616T":2900,"0879426D":3071.942,
   "1086786Z":3547.962,"1295596J":2721.274,"1333127X":3395},"2025-02-15"),
 ("203772",{1:50},{"0722616T":500,"0879426D":445.002,"B0467572016":675,"B12372003":1075},"2025-02-15"),
 ("300504",{1:50},{"0430915E":450.713,"0722616T":550,"1086786Z":721.15,"1498518V":500},"2025-03-15"),
 ("301545",{10:19},{"0430915E":4453.04,"0722616T":13500,"0879426D":4180.009,"1086786Z":4110.498,
   "1295596J":4242.707,"1333127X":7067.172,"1562293L":6128.5},"2025-03-15"),
 ("302827",{6:5,10:2,11:2},{"1086786Z":1724.723,"1378663L":1521.008},"2025-03-15"),
 ("401553",{1:20},{"1086786Z":288.46},"2025-04-15"),
 ("404346",{1:100,2:50,3:2,5:5000,4:1000,7:70},{"0293404S":20047.692,"0430915E":16023.611,
   "0722616T":13839,"1086786Z":20887.219,"1295596J":12972.347,"1498518V":12211.5,"1890938D":15849.455},"2025-04-15"),
 ("701383",{1:150,12:3},{"0430915E":1298.052,"0722616T":1695,"1890938D":5128.507},"2025-07-15"),
 ("802673",{1:120,2:100,5:4000,4:100},{"1086786Z":9903.66,"1295596J":5817.2,"1498518V":6612},"2025-08-15"),
 ("1004296",{1:20,6:20,10:6},{"1295596J":2043.174,"1671944G":2237.2,"1890938D":2908.598},"2025-10-15"),
 # --- 2e lot de cahiers lus (déc. 2026) ---
 ("S20250700757",{1:50},{"0430915E":691.093,"1498518V":803.25,"1890938D":841.33},"2025-07-15"),
 ("S20251005747",{1:20},{"0430915E":300.475,"0879426D":183.987,"1086786Z":384.608,"1890938D":360.57},"2025-10-15"),
 ("S20251101320",{2:50},{"0430915E":1111.758,"1086786Z":1442.3,"1498518V":714,"1890938D":1802.85},"2025-11-15"),
 ("S20251200571",{1:45},{"0430915E":676.069,"0879426D":449.996,"1044599S":2274.09,"1086786Z":865.35,"1498518V":517.5},"2025-12-15"),
 ("S20260102016",{1:40,2:8,3:36,4:120,5:1500},{"0430915E":4815.966,"0879426D":4060.058,"1295596J":4312.417},"2026-01-15"),
 ("S20260102539",{1:70,6:10},{"0879426D":1049.967,"1333127X":1382.185,"1369302L":5729.85,"1890938D":1261.995},"2026-01-15"),
 ("S20260204009",{5:5000,1:20,3:4},{"0879426D":3703.952,"1295596J":3557.624,"1333127X":4200},"2026-02-15"),
 ("S20260207019",{3:202,2:200,5:2500,1:100,4:200},{"0430915E":28254.265,"0879426D":30785.099,"1333127X":47595.24},"2026-02-15"),
 ("S20260207826",{1:30},{"0879426D":300,"1333127X":480,"1562293L":428.4,"1890938D":1406.223},"2026-02-15"),
 ("S20260301523",{1:50},{"0430915E":450.713,"0879426D":459.999,"1044599S":1071,"1086786Z":721.15,"1333127X":540.855,"1766633R":1041.25,"1890938D":901.425,"B1687922011":661.045},"2026-03-15"),
]

# « c'est nous » : matricule fiscal de Tex Banner, confirmé par Hamma
NOUS = "1086786Z"


def charger(st: Store, dry: bool = False) -> dict:
    # 1. libellés d'articles
    for aid, label in ART.items():
        if not dry:
            st.set_article(aid, label)

    # 2. marchés + montants
    connus = st.market_keys()
    cree = saute = 0
    conflits: list[dict] = []
    for tid, comp, bids, tdate in T:
        uid = f"consultation:{tid if tid.startswith('S') else 'S' + tid}:00"
        if (uid, "") in connus:
            saute += 1
            continue
        if dry:
            cree += 1
            continue
        r = st.save_market_tender(
            ref=tid, buyer="", tdate=tdate,
            items={a: q for a, q in comp.items()},
            bids=[{"name": N.get(reg, reg), "reg_no": reg, "amount": amt}
                  for reg, amt in bids.items()],
            note="importé du dépouillement des cahiers des charges (déc. 2026)",
            uid=uid, lot="")
        conflits.extend(r.get("conflicts") or [])
        connus.add((uid, ""))
        cree += 1

    # 3. « c'est nous »
    if not dry:
        for c in st.competitors():
            if (c.get("reg_no") or "") == NOUS:
                st.set_us(c["id"], True)
                break
    return {"cree": cree, "saute": saute, "conflits": conflits}


def main() -> int:
    p = argparse.ArgumentParser(description="Verser le jeu de données « prix marché »")
    p.add_argument("--config")
    p.add_argument("--dry-run", action="store_true")
    a = p.parse_args()
    cfg = config_mod.load(a.config)
    st = Store(cfg.db_path)
    try:
        r = charger(st, dry=a.dry_run)
        print(f"Base      : {cfg.db_path}")
        print(f"Marchés   : {r['cree']} versé(s), {r['saute']} déjà présent(s)")
        print(f"Articles  : {len(ART)} libellés posés")
        print(f"Concurrents : {len(st.competitors())}")
        if r["conflits"]:
            print(f"/!\\ {len(r['conflits'])} montant(s) en conflit — voir l'écran Concurrents")
        if a.dry_run:
            print("(--dry-run : rien n'a été écrit)")
    finally:
        st.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
