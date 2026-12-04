#!/usr/bin/env python3
"""
Consolider le jeu de données « Prix marché » sur UN seul ensemble cohérent.

Pourquoi : la base contient deux lots mélangés — l'ancien (saisi/importé à la
main lors des premiers essais) et les 31 marchés reconstitués en déc. 2026 à
partir des cahiers des charges. Les mélanger fausse l'estimation si les
conventions diffèrent (surtout la guirlande : comptée en mètres, 1 = 10 m,
dans le lot de décembre).

Les 31 marchés de décembre portent la note « dépouillement des cahiers des
charges » et un acheteur vide ; tout le reste est « l'ancien lot ».

SÛR ET RÉVERSIBLE
-----------------
- Une sauvegarde complète de la base est écrite AVANT toute suppression
  (data/tuneps-backup-AAAAMMJJ-HHMMSS.db). Pour tout annuler : arrêter le
  service web, remettre cette sauvegarde à la place de la base, redémarrer.
- Sans --apply : ne touche à rien, montre seulement ce qui serait supprimé.

    # 1) voir l'état, rien n'est modifié :
    .venv/bin/python scripts/consolider_prix_marche.py
    # 2) garder le lot de décembre, retirer l'ancien :
    .venv/bin/python scripts/consolider_prix_marche.py --apply --garder decembre
    # (ou l'inverse : --garder ancien)
"""
from __future__ import annotations

import argparse
import datetime as dt
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tuneps import config as config_mod          # noqa: E402
from tuneps.store import Store                    # noqa: E402

MARQUE = "dépouillement des cahiers"              # note des 31 marchés de décembre


def est_decembre(t: dict) -> bool:
    return MARQUE in (t.get("note") or "")


def sauvegarder(db_path: Path) -> Path:
    ts = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    dest = db_path.parent / f"tuneps-backup-{ts}.db"
    src = sqlite3.connect(str(db_path))
    dst = sqlite3.connect(str(dest))
    with dst:
        src.backup(dst)
    src.close(); dst.close()
    return dest


def main() -> int:
    p = argparse.ArgumentParser(description="Consolider le jeu de données prix marché")
    p.add_argument("--config")
    p.add_argument("--apply", action="store_true", help="appliquer (sinon simulation)")
    p.add_argument("--garder", choices=["decembre", "ancien"], default="decembre",
                   help="quel lot conserver (défaut : decembre)")
    a = p.parse_args()

    cfg = config_mod.load(a.config)
    st = Store(cfg.db_path)
    try:
        tenders = st.market_tenders()
        dec = [t for t in tenders if est_decembre(t)]
        anc = [t for t in tenders if not est_decembre(t)]
        with_items = lambda L: sum(1 for t in L if not t["needs_items"])  # noqa: E731

        print(f"Base : {cfg.db_path}")
        print(f"  Lot décembre (cahiers) : {len(dec):3} marchés "
              f"({with_items(dec)} avec quantités)")
        print(f"  Ancien lot             : {len(anc):3} marchés "
              f"({with_items(anc)} avec quantités)")
        garde, vire = (dec, anc) if a.garder == "decembre" else (anc, dec)
        print(f"\n--garder {a.garder} -> on CONSERVE {len(garde)}, on RETIRE {len(vire)} marché(s).")
        if vire:
            print("  À retirer :")
            for t in vire[:40]:
                print(f"    {t['tdate'][:10]:10} {t['ref'][:16]:16} {(t['buyer'] or '—')[:34]}")
            if len(vire) > 40:
                print(f"    … et {len(vire) - 40} de plus")

        if not a.apply:
            print("\n(simulation — rien n'a été modifié ; ajouter --apply pour exécuter)")
            return 0

        bak = sauvegarder(Path(cfg.db_path))
        print(f"\nSauvegarde écrite : {bak}")
        n = sum(1 for t in vire if st.delete_market_tender(t["id"]))
        rest = st.market_tenders()
        print(f"Retirés : {n} marché(s). Il reste {len(rest)} marché(s) "
              f"({sum(1 for t in rest if not t['needs_items'])} avec quantités).")
        orph = [c for c in st.competitors() if c["n_obs"] == 0]
        if orph:
            print(f"({len(orph)} concurrent(s) sans offre restante — sans effet sur les calculs)")
        print("Pour annuler : arrêter le service, remettre la sauvegarde, redémarrer.")
    finally:
        st.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
