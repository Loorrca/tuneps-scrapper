#!/usr/bin/env python3
"""
Verser dans « Prix marché » le jeu de données reconstitué depuis TUNEPS
(décembre 2026).

D'OÙ VIENNENT CES CHIFFRES
--------------------------
76 consultations « drapeaux » dépouillées une à une, en trois lots : la
composition (article + quantité) vient du bordereau des prix joint à l'avis,
les montants déposés viennent des résultats publiés par TUNEPS.
  - lots 1 et 2 : 31 cahiers Word / PDF texte (2025 – mars 2026) ;
  - lot 3 : 45 cahiers de sept. – déc. 2026, y compris des scans et des
    bordereaux manuscrits lus à l'œil.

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
  l'article 10 (~200-280 DT) sont deux articles DISTINCTS. Les confondre
  faisait exploser la dispersion — c'est l'erreur que le modèle a signalée
  lui-même.
- Article 10 « Drapeau présidentiel satin + socle » : le drapeau de cérémonie
  en satin, à cravate et frange, sur pied (bois, inox, métal doré) — celui des
  réunions officielles. « Fanion à cravate avec socle », « raya sur pied »,
  « drapeau avec support » : c'est le même article (précisé par Hamma, déc.
  2026). L'ancien article 14 « fanion satin + cravate » faisait doublon.
- Oriflammes distinguées par LONGUEUR : 4 = 1,5 m, 14 = 2 m, 23 = 3 m. Sans
  longueur indiquée, c'est 1,5 m. Une 1 m x 0,5 va avec 1,5 m ; une
  2,5 m x 0,7 avec 3 m (surface plus proche). Les mélanger donnait des
  fourchettes ±44 % : la plupart des anciens cahiers étaient des 3 m.
- Marchés écartés volontairement : lots multiples (composition non
  attribuable à un lot), avis en réalité dominés par du linge d'hôpital, des
  parapluies ou des travaux, et (lot 3) les cahiers dont le produit sort du
  standard ou dont la composition est incertaine : satin à motif découpé
  cousu, maille micro-perforée, drapeaux imprimés, fiche technique de tissu
  imposée (STT), taille du drapeau non précisée, unité de guirlande douteuse.
  Les cahiers aux spécifications extravagantes qui restent dans le jeu sont
  mis de côté par l'estimateur (passe 0), pas ici.
- Article 13 « Drapeau moyen (~1x0.7m) » : 1x0.7, 1x0.75, 1.1x0.75, 1.2x0.8.
  Courant dans les commandes des écoles et des CRDA, trop petit pour 1x1.5.
- Drapeau 3x4 / 4x3 : article 21 existant (« drapeau 3/4 »), vu une seule
  fois — il ne contraint rien, il évite de fausser l'article 3.
- Guirlande sans longueur indiquée : 10 m par guirlande, comme convenu. Quand
  le cahier donne la longueur (5 m, 6 m, 25 m), c'est elle qui compte.

Relancer ce script ne crée pas de doublon. Les marchés qu'il a lui-même versés
(reconnus à leur note) sont remis à jour s'ils ont changé ici — c'est ainsi
qu'une correction de composition atteint la base du Pi. Un marché saisi à la
main ou importé de TUNEPS sous le même avis n'est jamais touché.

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

# --- catalogue d'articles -------------------------------------------------




ART={1:"Drapeau 1x1.5m",2:"Drapeau 2x1.5m",3:"Drapeau grand (3x2/1.5x3)",4:"Oriflamme 1.5m",
 5:"Guirlande petit 30/20 (m)",6:"Drapeau bureau PM",7:"Petit drapeau (papier/<=0.75m)",
 8:"Banderole / lafta",9:"Guirlande grand 40/30 (m)",10:"Drapeau présidentiel satin + socle",
 11:"Cadre bois + drapeau",12:"Porte-drapeau mural",
 13:"Drapeau moyen (~1x0.7m)",14:"Oriflamme 2m",23:"Oriflamme 3m"}
ARTS=list(ART)
N={"0430915E":"Saidi Mohamed","0722616T":"souad zakhama","0879426D":"COTUFAD","1086786Z":"TEX BANNER",
 "1295596J":"ste arraya","1333127X":"MAISON BOUZID","1411444V":"ZCOM PRINT","1488253H":"FEKI",
 "1498518V":"chaabane","1562293L":"World Design","1754185Z":"TOUT AV","1831441D":"ABIR OTHMAN",
 "1766633R":"1766633R","1890938D":"top drapeau","1962692Z":"MASTERFLAG","0293404S":"0293404S",
 "B24111752011":"Forteen Comm","B0467572016":"Ali Hedhli","B12372003":"B12372003","1378663L":"1378663L",
 "1790310P":"1790310P","1671944G":"1671944G",
 "0033172A":'التعاضدية الصناعية للمكفوفين بالبلاد التونسية',
 "00477755":'HFAIDHIA ABDERRAZAK',
 "0541900N":'عبد الوهاب بن عبد السلام بن العربي صميده',
 "0831410N":'LIBRAIRIE BEN MANSOUR',
 "0909534A":'Espace Meubles et decors',
 "1044599S":'STE NOUR EL MAARIFA EDITION ET DISTRIBUTION',
 "1283547K":'RANDA BOUSSADIA',
 "1363956V":'JENDOUBI MAKREM',
 "1403213J":'STE ELMANARA DE DISTRIBUTION',
 "1444271W":'impex',
 "1474305E":'TBM incendie',
 "1758081J":'sami bouani',
 "1877565N":'TALINE TRADE SOLUTION',
 "1882087M":'ALINAYA DORE DE COMMERCE',
 "1931525N":'FILALI TOP TRADE',
 "1962610E":'MON UNIFORME',
 "B1687922011":'Société Arabia informatique'}

T=[
 ("705",{1:400,5:50,4:10},{"0430915E":3277.581,"0722616T":2990,"0879426D":3710.025,"1086786Z":6898.906,
   "1295596J":3773.966,"1411444V":7145.295,"1488253H":6959.001,"1754185Z":9579.5,"1831441D":3610},"2025-01-15"),
 ("100261",{1:50,5:5000,23:600},{"0430915E":10071.922,"0879426D":8474.477,"1086786Z":13220.9,
   "1295596J":10696.91,"1498518V":8178,"1890938D":11490.164},"2025-11-15"),
 ("101281",{1:200,2:200,5:2000,4:200},{"0430915E":8413.3,"0879426D":6840,"1086786Z":10576.6,
   "1295596J":8845.8,"1498518V":6120,"1890938D":13461.28},"2025-11-15"),
 ("303204",{1:100,2:50,3:2,5:5000,7:70,23:1000},{"0430915E":14668.529,"0879426D":13635.86,
   "1295596J":14529.769,"1333127X":16839.1,"1498518V":13259.932,"1890938D":14662.218},"2026-03-15"),
 ("401470",{1:240,2:100,5:8000,23:150},{"0879426D":15170,"1086786Z":14134.13,"1295596J":10384.31,
   "1333127X":18720,"1498518V":13030.5,"1890938D":41405.455},"2026-04-15"),
 ("500092",{10:6,1:20},{"0430915E":2235.534,"0879426D":2034,"1086786Z":1706.698,"1295596J":1716.719,
   "1333127X":2230,"1890938D":7319.571},"2026-05-15"),
 ("1010667",{8:50,2:100,1:100,9:6000,14:400},{"0430915E":14122.325,"0722616T":15315,"1086786Z":19712.94,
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
 ("404346",{1:100,2:50,3:2,5:5000,7:70,23:1000},{"0293404S":20047.692,"0430915E":16023.611,
   "0722616T":13839,"1086786Z":20887.219,"1295596J":12972.347,"1498518V":12211.5,"1890938D":15849.455},"2025-04-15"),
 ("701383",{1:150,12:3},{"0430915E":1298.052,"0722616T":1695,"1890938D":5128.507},"2025-07-15"),
 ("802673",{1:120,2:100,5:4000,23:100},{"1086786Z":9903.66,"1295596J":5817.2,"1498518V":6612},"2025-08-15"),
 ("1004296",{1:20,6:20,10:6},{"1295596J":2043.174,"1671944G":2237.2,"1890938D":2908.598},"2025-10-15"),
 # --- 2e lot de cahiers lus (déc. 2026) ---
 ("S20250700757",{1:50},{"0430915E":691.093,"1498518V":803.25,"1890938D":841.33},"2025-07-15"),
 ("S20251005747",{1:20},{"0430915E":300.475,"0879426D":183.987,"1086786Z":384.608,"1890938D":360.57},"2025-10-15"),
 ("S20251101320",{2:50},{"0430915E":1111.758,"1086786Z":1442.3,"1498518V":714,"1890938D":1802.85},"2025-11-15"),
 ("S20251200571",{1:45},{"0430915E":676.069,"0879426D":449.996,"1044599S":2274.09,"1086786Z":865.35,"1498518V":517.5},"2025-12-15"),
 ("S20260102016",{1:40,2:8,3:36,5:1500,14:120},{"0430915E":4815.966,"0879426D":4060.058,"1295596J":4312.417},"2026-01-15"),
 ("S20260102539",{1:70,6:10},{"0879426D":1049.967,"1333127X":1382.185,"1369302L":5729.85,"1890938D":1261.995},"2026-01-15"),
 ("S20260204009",{5:5000,1:20,3:4},{"0879426D":3703.952,"1295596J":3557.624,"1333127X":4200},"2026-02-15"),
 ("S20260207019",{3:202,2:200,5:2500,1:100,14:100,23:100},{"0430915E":28254.265,"0879426D":30785.099,"1333127X":47595.24},"2026-02-15"),
 ("S20260207826",{1:30},{"0879426D":300,"1333127X":480,"1562293L":428.4,"1890938D":1406.223},"2026-02-15"),
 ("S20260301523",{1:50},{"0430915E":450.713,"0879426D":459.999,"1044599S":1071,"1086786Z":721.15,"1333127X":540.855,"1766633R":1041.25,"1890938D":901.425,"B1687922011":661.045},"2026-03-15"),
 # --- 3e lot (déc. 2026) : cahiers lus y compris scans manuscrits ; dates = date limite ---
 ("S20260803972",{10:5},{"1086786Z":5047.98,"1890938D":7211.4,"1962692Z":3990.308},"2026-09-08"),
 ("S20260902310",{10:5},{"0430915E":7632.065,"0879426D":8292.0,"1444271W":3272.5,"1890938D":7608.027,"1962692Z":6009.5},"2026-09-17"),
 ("S20260902706",{10:10,11:5},{"0430915E":8924.108,"0879426D":5999.999,"1086786Z":7211.4,"1295596J":4927.79,"1890938D":9975.77,"1962692Z":6129.69},"2026-09-23"),
 ("S20261100710",{8:50,9:30000,1:100},{"0430915E":14113.325,"0879426D":38255.0,"1086786Z":29161.2,"1333127X":40090.0},"2026-11-17"),
 ("S20261100677",{1:50,2:10,9:2500,14:300},{"0430915E":9128.431,"0879426D":6274.891,"1086786Z":8701.756,"1333127X":8293.11},"2026-11-13"),
 ("S20261101673",{10:2,6:7},{"0879426D":775.0,"1086786Z":805.274,"1333127X":915.0,"1890938D":802.869,"1962692Z":730.755},"2026-11-13"),
 ("S20261008657",{2:100,6:5},{"0430915E":3233.111,"1086786Z":1971.155},"2026-10-29"),
 ("S20261101144",{5:10500,6:10,2:90,21:19,10:3,14:800},{"0430915E":39325.567,"1086786Z":19230.98,"1295596J":19003.006,"1333127X":28530.0,"1890938D":46080.846},"2026-11-13"),
 ("S20260803471",{1:10},{"0879426D":150.0,"1890938D":600.95,"1962692Z":192.3},"2026-09-08"),
 ("S20260904081",{2:40,1:40,5:5000,4:200},{"0430915E":8954.155,"0722616T":7046.0,"0879426D":7250.0,"1295596J":4525.04,"1962692Z":5757.12},"2026-09-21"),
 ("S20260904087",{1:150,5:2000},{"0430915E":3203.064,"0722616T":2390.5,"0879426D":3000.0,"1444271W":5652.0,"1962692Z":2163.4},"2026-09-22"),
 ("S20260900084",{1:150,5:2250},{"0430915E":4768.538,"0722616T":2347.5,"0879426D":3150.0,"1086786Z":4651.35,"1498518V":2509.95,"1877565N":12048.75,"1962610E":13125.0,"1962692Z":3064.875},"2026-09-21"),
 ("S20260906693",{2:30},{"0430915E":703.112,"0879426D":449.991,"1086786Z":721.14,"1444271W":892.5,"1474305E":2320.5,"1882087M":714.0,"1962692Z":432.684},"2026-09-22"),
 ("S20260909325",{13:100},{"0033172A":1500.0,"1962692Z":961.52},"2026-10-02"),
 ("S20260909053",{1:48,3:3},{"1962692Z":555.267,"0430915E":611.887,"0879426D":681.0,"1086786Z":998.559},"2026-10-01"),
 ("S20260909484",{1:150},{"0430915E":1352.138,"1363956V":1350.0,"1962692Z":1153.82},"2026-10-12"),
 ("S20260908438",{2:25,3:25},{"0879426D":3149.999,"1086786Z":2103.325,"1295596J":1171.852,"1890938D":11418.05,"1962692Z":1442.28},"2026-10-14"),
 ("S20261001773",{1:10},{"0430915E":150.238,"1086786Z":360.57,"1962692Z":216.34},"2026-10-16"),
 ("S20261009433",{1:30},{"1962692Z":445.32,"0831410N":600.0,"1890938D":612.969,"1086786Z":649.02,"1403213J":690.0},"2026-10-29"),
 ("S20261102224",{1:100,13:100,5:800,10:5},{"0879426D":4010.0,"1086786Z":6009.5,"1890938D":4819.619,"1962692Z":3168.14},"2026-11-16"),
 ("S20261103072",{1:100},{"0430915E":901.425,"0879426D":1200.0,"1086786Z":1989.0,"1931525N":2994.04,"1962692Z":999.9},"2026-11-20"),
 ("S20261009980",{1:200,5:120,14:20},{"0722616T":1848.0,"1295596J":1888.906,"1962692Z":2038.422,"1498518V":2189.6,"0430915E":2338.897},"2026-11-18"),
 ("S20260900290",{1:20,2:20},{"1962692Z":528.84,"0430915E":697.102,"1766633R":1999.2},"2026-09-04"),
 ("S20260901340",{1:250},{"0430915E":1712.708,"1044599S":7437.5,"1295596J":1802.85,"1444271W":3570.0,"1962692Z":3004.75},"2026-09-16"),
 ("S20260904104",{5:3000,2:50,1:60,4:100},{"0722616T":3290.0,"0879426D":3869.925,"1295596J":3173.016,"1444271W":4308.0,"1962692Z":4219.859},"2026-09-16"),
 ("S20260901498",{1:300},{"1962692Z":2307.6,"1086786Z":3450.0,"0879426D":3600.0,"B0467572016":4140.0,"1444271W":4284.0,"1890938D":5408.55,"1044599S":9000.0},"2026-09-18"),
 ("S20260901036",{1:300,6:40,10:2},{"0430915E":4483.087,"0879426D":5299.912,"1295596J":4903.744,"1333127X":6310.05,"1444271W":6307.0,"1498518V":4736.2,"1962692Z":4999.896},"2026-09-21"),
 ("S20260906178",{1:250,5:1500,14:150},{"1086786Z":4200.5,"0430915E":4519.144,"0879426D":4950.0,"1890938D":6940.973,"1882087M":9698.5},"2026-09-23"),
 ("S20260905804",{13:700,1:20},{"1962692Z":4360.84,"1890938D":5829.215,"1295596J":7018.96},"2026-09-24"),
 ("S20261001053",{13:700,1:20},{"00477755":7466.6,"0430915E":5059.999,"0722616T":4308.0,"0879426D":5140.0,"1086786Z":7163.18,"1890938D":5829.215},"2026-10-16"),
 ("S20260904719",{1:20,5:1000,4:30},{"0430915E":1251.765,"0879426D":1020.0,"1086786Z":1874.95,"1962692Z":925.48},"2026-09-25"),
 ("S20260904168",{5:1000,13:50,6:3,9:200,4:200},{"0430915E":4891.733,"0879426D":3484.933,"1086786Z":4759.524,"1295596J":2870.137,"1962692Z":4099.921},"2026-09-30"),
 ("S20260906407",{1:20,2:10},{"1962692Z":456.722,"0879426D":479.991,"0430915E":570.903,"1890938D":793.254,"1474305E":1915.9},"2026-10-01"),
 ("S20260909716",{1:25,2:5},{"0430915E":480.76,"1283547K":1275.0,"1758081J":4035.0,"1962692Z":372.59},"2026-10-05"),
 ("S20260909605",{10:6,6:10},{"0430915E":1826.888,"1890938D":2091.306,"1962692Z":1670.64,"B24111752011":2262.0},"2026-10-07"),
 ("S20260909030",{2:100,13:50,5:1250,23:50},{"0430915E":4717.458,"0879426D":4099.981,"1086786Z":5047.98,"1295596J":3293.206,"1962692Z":3305.225},"2026-10-09"),
 ("S20261001414",{1:100,10:2},{"1086786Z":3124.94,"1890938D":3124.94,"1962692Z":2019.192},"2026-10-14"),
 ("S20261002227",{1:300},{"0430915E":9833.586,"1890938D":5414.55},"2026-10-26"),
 ("S20261006434",{13:150},{"1444271W":2499.0,"1890938D":1261.995},"2026-10-26"),
 ("S20261001041",{5:2000,1:50,4:50},{"0430915E":2596.104,"1086786Z":4086.46,"1962692Z":1953.088},"2026-10-27"),
 ("S20261008206",{1:12,2:12},{"1962692Z":346.147,"1562293L":528.36,"1086786Z":576.912,"0430915E":620.18,"1890938D":793.254},"2026-10-27"),
 ("S20261001011",{1:100},{"0430915E":1021.615,"0541900N":2100.0,"1086786Z":2163.4},"2026-10-16"),
 ("S20261008141",{1:20},{"0430915E":300.475,"1962692Z":336.532,"1086786Z":600.95,"0909534A":714.0},"2026-10-23"),
 ("S20261007652",{5:2000,1:200,2:150},{"0430915E":6063.586,"1086786Z":9615.1,"1295596J":6081.65,"1562293L":7388.0,"1962692Z":4879.85},"2026-11-03"),
 ("S20261009637",{1:50},{"0430915E":1111.758,"1086786Z":1081.7,"1962692Z":600.95,"B1687922011":691.092},"2026-11-09"),
 ("S20261010262",{1:30,2:15},{"0430915E":1231.948,"1086786Z":1081.71,"1295596J":721.14,"1890938D":1388.195,"1962692Z":721.14,"B1687922011":848.04},"2026-11-04"),
 ("S20261009719",{1:10,13:10,5:40},{"0430915E":325.955,"1962692Z":2288.418,"1086786Z":2836.484},"2026-11-03"),
 ("S20261104212",{13:200,1:150},{"0430915E":2746.342,"0879426D":3200.0,"1086786Z":6129.7,"1890938D":4867.695,"1962692Z":3305.15},"2026-11-23"),
]

# « c'est nous » : matricule fiscal de Tex Banner, confirmé par Hamma
NOUS = "1086786Z"
NOTE = "importé du dépouillement des cahiers des charges (déc. 2026)"


def charger(st: Store, dry: bool = False) -> dict:
    # 1. libellés d'articles ; ceux qui manquent (ex. 23) sont créés à leur id
    existants = {a["id"] for a in st.articles()}
    for aid, label in ART.items():
        if dry:
            continue
        if aid not in existants:
            st.db.execute("INSERT INTO articles (id, label, unit) VALUES (?,?,?)",
                          (aid, label, ""))
            st.db.commit()
        st.set_article(aid, label)

    # 2. marchés + montants
    # Les nôtres (reconnus à la note) sont remis à jour s'ils ont changé ; un
    # marché d'une autre origine sous le même avis n'est jamais touché.
    deja = {(m["uid"], m["lot"] or ""): m for m in st.market_tenders() if m["uid"]}
    connus = st.market_keys()
    cree = saute = maj = 0
    conflits: list[dict] = []
    for tid, comp, bids, tdate in T:
        uid = f"consultation:{tid if tid.startswith('S') else 'S' + tid}:00"
        items = {a: float(q) for a, q in comp.items()}
        tender_id = None
        if (uid, "") in connus:
            m = deja.get((uid, ""))
            if m is None or m.get("note") != NOTE:
                saute += 1
                continue
            stocke = {int(a): float(q) for a, q in m["items"].items()}
            montants = sorted(round(b["amount"], 3) for b in m["bids"])
            if (stocke == items and m["tdate"] == tdate
                    and montants == sorted(round(v, 3) for v in bids.values())):
                saute += 1
                continue
            tender_id = m["id"]
        if dry:
            maj += tender_id is not None
            cree += tender_id is None
            continue
        r = st.save_market_tender(
            ref=tid, buyer="", tdate=tdate, items=items,
            bids=[{"name": N.get(reg, reg), "reg_no": reg, "amount": amt}
                  for reg, amt in bids.items()],
            note=NOTE, uid=uid, lot="", tender_id=tender_id)
        conflits.extend(r.get("conflicts") or [])
        connus.add((uid, ""))
        if tender_id is None:
            cree += 1
        else:
            maj += 1

    # 3. « c'est nous »
    if not dry:
        for c in st.competitors():
            if (c.get("reg_no") or "") == NOUS:
                st.set_us(c["id"], True)
                break
    return {"cree": cree, "maj": maj, "saute": saute, "conflits": conflits}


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
        print(f"Marchés   : {r['cree']} versé(s), {r['maj']} mis à jour, "
              f"{r['saute']} déjà à jour")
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
