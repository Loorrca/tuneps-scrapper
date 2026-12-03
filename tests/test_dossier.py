"""
Dossiers d'avis : lecture des réponses réelles du portail, rangement des
pièces sur disque, purge des écartés, routes HTTP, et la page dans un vrai
navigateur.

Aucun appel réseau : les réponses ont été capturées sur www.tuneps.tn le
03/12/2026 (A.O. 20261200007, consultation S20261200895) et sont rejouées
telles quelles — champs et valeurs réels, listes raccourcies.
"""

from __future__ import annotations

import datetime as dt
import io
import json
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
import zipfile
from http.server import ThreadingHTTPServer
from urllib.parse import parse_qsl
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from tuneps import dossier as D  # noqa: E402
from tuneps.client import _from_bid, _from_shop  # noqa: E402
from tuneps.store import Store  # noqa: E402

# --------------------------------------------------------------------------
# Réponses du portail (payload), capturées le 03/12/2026
# --------------------------------------------------------------------------
AO_ROW = {   # ligne de bid/master/data, comme la veille la reçoit
    "bidNo": "20261200007", "bidModSeq": "00", "epBidMasterId": 140872,
    "bidNmFr": "Appel d'offre acquisition matériel informatique N° 25/2026",
    "bidNmAr": "طلب عروض عدد 25 لسنة 2026 المتعلق باقتناء معدات إعلامية",
    "bidNmEn": "", "bidInstNm": "Ministère des Domaines de l’Etat et des Affaires Foncières",
    "publicDt": "2026-12-01 09:28:49.769995", "bdRecvEndDt": "2026-12-18 10:00:00.0",
}
AO_MASTER = {
    "bidNo": "20261200007", "bidModSeq": "00", "epBidMasterId": "140872",
    "refNo": "Appel d'offre acquisition matériel informatique N° 25/2026",
    "internationalBidYnStrFr": "Appel d'offres national (part dinar)",
    "procedureTypeStrFr": "Appel d'offres ouvert",
    "bizKindStrFr": "Materiels informatiques", "pbkStrFr": "Fourniture de biens",
    "priceTypeStrFr": "Marché à prix unitaire", "evalMethodStrFr": "Moins disant",
    "consorYnStrFr": "Oui", "financialMethodStrFr": "Budget ",
    "guaranteeTypeStrFr": "Cautionnement",
    "biddingDocPrice": "0", "biddingDocPriceCurr": "TND",
    "bdRecvStartDt": "2026-12-01 09:30:00.0", "bdRecvEndDt": "2026-12-18 10:00:00.0",
    "bdOpenDt": "2026-12-18 10:30:00.0", "bidExpiredDays": "90",
    "executionPlaceStrFr": "TUNIS",
    "bdRecvAddrsFr": "ministère des Domaines de l’Etat et des Affaires Foncières "
                     "Avenue Mohamed V -1080- Tunis",
    "bdDepartFr": "Direction Générale de la Technologie de l’Information et de "
                  "l’Administration Electronique",
    "staffNm": "tejeddine rezgui", "frameworkYn": "N",
}
AO_LOTS = [{
    "affectationcheck": "Y", "bidCls": "1", "bidClsDtlDesc": "PC de Bureau",
    "bidClsNm": "PC de Bureau", "bidModSeq": "00", "bidNo": "20261200007",
    "budgetAmt": "450000", "budgetAmtCurr": "TND", "budgetAmtCurrF": "450000 TND",
    "cdNm": "Lot", "cdNmFr": "Lot", "epBidClsId": "1710955", "epBidTypCau": "1",
    "epBidTypEval": "1", "guaranteeAmount": "3800", "guaranteeAmountCurr": "TND",
    "guaranteeAmountCurrF": "3800 TND", "listLocalArticle": "",
}]
AO_PRODUCTS = [{
    "bidCls": "1", "bidModSeq": "00", "bidNo": "20261200007", "cateId": "43211508",
    "cateNm": "Ordinateurs personnels", "deliveryDays": "90",
    "deliveryEndDtStr": "20270221", "epBidClsDtlId": "73504", "qty": "110",
    "seqNo": "1", "unit": "PC",
}]
# deux pièces portant EXACTEMENT le même nom : cas réel
AO_FILES = [
    {"bidAttNodeRef": "c308c0d0-f809-442e-8218-973f77e44215;1.0", "bidModSeq": "00",
     "bidNo": "20261200007", "cdNm": "Specifications(AR)", "cdNmFr": "Cahier des charges_arabe",
     "docCd": "B01", "epBidAttachFileId": 199707,
     "fileNm": "كراس الشروط معدات اعلامية طلب العروض عدد25  لسنة 2026.docx", "seqNo": 1},
    {"bidAttNodeRef": "ba0b1158-b093-4e48-8f32-439994ac9958;1.0", "bidModSeq": "00",
     "bidNo": "20261200007", "cdNm": "Specifications(AR)", "cdNmFr": "Cahier des charges_arabe",
     "docCd": "B01", "epBidAttachFileId": 199708,
     "fileNm": "كراس الشروط معدات اعلامية طلب العروض عدد25  لسنة 2026.docx", "seqNo": 2},
]

SHOP_ROW = {
    "shopNo": "S20261200895", "shopModSeq": "00", "spShopMasterId": 382666,
    "shopNmFr": "Achat des articles du parc pour divers véhicules",
    "shopNmAr": "Achat des articles du parc pour divers véhicules", "shopNmEn": "",
    "instNm": "Hôpital Charles Nicolle de Tunis",
    "publicDt": "2026-12-03 14:52:01.120307", "spRecvEndDt": "2026-12-12 10:00:00.0",
}
SHOP_MASTER = {
    "bizKindStrFr": "Autres Fournitures", "epFr": "TUNIS", "instNm": "Hôpital Charles Nicolle de Tunis",
    "msFr": "Consultation nationale (part dinar)", "pbkStrFr": "Fourniture de biens",
    "refNo": "289/2026", "shopExpiredDays": 90, "shopModSeq": "00", "shopNo": "S20261200895",
    "spOpenDt": "2026-12-12 11:00:00.0", "spRecvEndDt": "2026-12-12 10:00:00.0",
    "spRecvStartDt": "2026-12-03 15:45:00.0", "spShopMasterId": 382666,
}
SHOP_LOTS = [
    {"budgetAmt": "500", "budgetAmtCurr": "TND", "cdNmFr": "Lot", "guaranteeAmount": "0",
     "guaranteeAmountCurr": "TND", "shopCls": "1", "shopClsDtlDesc": "PNEUS 185/65/15 ",
     "shopClsNm": "PNEUS 185/65/15 POUR DACIA LOGAN N°20365620", "spShopClsId": 868576},
    {"budgetAmt": "60", "budgetAmtCurr": "TND", "cdNmFr": "Lot", "guaranteeAmount": "0",
     "guaranteeAmountCurr": "TND", "shopCls": "2", "shopClsDtlDesc": "RETROVISEUR EXTERNE DROIT ",
     "shopClsNm": "RETROVISEUR EXTERNE DROIT POUR REAULT  N°20-141679", "spShopClsId": 868577},
    {"budgetAmt": "1200", "budgetAmtCurr": "TND", "cdNmFr": "Lot", "guaranteeAmount": "0",
     "guaranteeAmountCurr": "TND", "shopCls": "10", "shopClsDtlDesc": "COMPRESSEUR CLIMATISEUR",
     "shopClsNm": "COMPRESSEUR CLIMATISEUR POUR RD FOCUS N°20351387", "spShopClsId": 868579},
]
SHOP_FILES = [
    {"cdNmFr": "Documents techniques", "docCd": "B01", "fileNm": "20351387.pdf",
     "nodeRef": "b170fd79-5fa2-4b0d-ae57-c7b82429ef9b;1.0", "seqNo": 1,
     "shopModSeq": "00", "shopNo": "S20261200895", "spShopAttachFileId": 417421},
    {"cdNmFr": "Autres", "docCd": "B03", "fileNm": "LETTRE.docx",
     "nodeRef": "85ea47f8-480e-4414-9d7a-ba57be6fad5d;1.0", "seqNo": 4,
     "shopModSeq": "00", "shopNo": "S20261200895", "spShopAttachFileId": 417424},
]

PDF_BYTES = (b"%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n"
             b"2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj\n"
             b"3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 200 200]>>endobj\n"
             b"trailer<</Root 1 0 R>>\n%%EOF\n")


def make_docx(paragraphs: list[str], table: list[list[str]] | None = None) -> bytes:
    """Un .docx minimal mais réel : un zip avec word/document.xml."""
    w = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    esc = lambda s: s.replace("&", "&amp;").replace("<", "&lt;")  # noqa: E731
    body = "".join(f"<w:p><w:r><w:t xml:space=\"preserve\">{esc(p)}</w:t></w:r></w:p>"
                   for p in paragraphs)
    if table:
        rows = "".join("<w:tr>" + "".join(
            f"<w:tc><w:p><w:r><w:t>{esc(c)}</w:t></w:r></w:p></w:tc>" for c in r) + "</w:tr>"
            for r in table)
        body += f"<w:tbl>{rows}</w:tbl><w:p><w:r><w:t>Fin</w:t><w:tab/><w:t>du document</w:t></w:r></w:p>"
    xml = (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
           f'<w:document xmlns:w="{w}"><w:body>{body}</w:body></w:document>')
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr("word/document.xml", xml)
    return buf.getvalue()


DOCX_AR = make_docx(
    ["كراس الشروط الإدارية والفنية", "Article 1 — Objet du marché", "تقديم العروض عبر منظومة TUNEPS"],
    [["Article", "Quantité"], ["Drapeau national 150x225", "200"]])


# --------------------------------------------------------------------------
# portail simulé
# --------------------------------------------------------------------------
class Resp:
    def __init__(self, payload=None, body: bytes | None = None, status=200, ctype=None):
        self._payload, self._body, self.status_code = payload, body, status
        self.headers = {"Content-Type": ctype or ("application/octet-stream" if body is not None
                                                  else "application/json")}
        self.closed = False

    def raise_for_status(self):
        if self.status_code != 200:
            raise RuntimeError(f"HTTP {self.status_code}")

    def json(self):
        return {"code": "200", "payload": self._payload}

    def iter_content(self, chunk_size=1024):
        b = self._body or b""
        for i in range(0, len(b), chunk_size):
            yield b[i:i + chunk_size]

    def close(self):
        self.closed = True


class Portal:
    """Rejoue le portail. `fail` : fragments d'URL à faire échouer ; `blobs` :
    contenu des pièces, par référence de nœud."""
    timeout = 5

    def __init__(self):
        self.session = self
        self.calls: list[tuple[str, dict]] = []
        self.raw_queries: list[str] = []
        self.fail: set[str] = set()
        self.files_ao = [dict(f) for f in AO_FILES]
        self.files_shop = [dict(f) for f in SHOP_FILES]
        self.blobs = {
            AO_FILES[0]["bidAttNodeRef"]: DOCX_AR,
            AO_FILES[1]["bidAttNodeRef"]: make_docx(["Version française"]),
            SHOP_FILES[0]["nodeRef"]: PDF_BYTES,
            SHOP_FILES[1]["nodeRef"]: make_docx(["Lettre de consultation"]),
        }

    def downloads(self) -> list[str]:
        return [p.get("noderef") for u, p in self.calls if "downloadFile" in u]

    def get(self, url, params=None, timeout=None, stream=False, headers=None):  # noqa: ARG002
        if isinstance(params, str):          # chaîne déjà encodée, comme la page
            self.raw_queries.append(params)
            params = dict(parse_qsl(params))
        params = dict(params or {})
        self.calls.append((url, params))
        for frag in self.fail:
            if frag in url:
                return Resp(status=500)
        p = url.split("/api2/", 1)[1]
        if p == "portail/bid/master/140872":
            return Resp(AO_MASTER)
        if p == "portail/vBidCls/lot" and params.get("bidNo") == "20261200007":
            return Resp(AO_LOTS)
        if p == "portail/bid/data/product/20261200007":
            return Resp(AO_PRODUCTS)
        if p == "ged/vAttachFile/getByBidNo" and params.get("bidNo") == "20261200007":
            return Resp(self.files_ao)
        if p == "portail/vSpShopMaster/382666":
            return Resp(SHOP_MASTER)
        if p == "portail/vShopCls/lotShop" and params.get("shopNo") == "S20261200895":
            return Resp(SHOP_LOTS)
        if p == "ged/spShopAttachFile/getByShopNo" and params.get("shopNo") == "S20261200895":
            return Resp(self.files_shop)
        if p in ("ged/document/downloadFile", "ged-shop/document/downloadFile"):
            blob = self.blobs.get(params.get("noderef"))
            if blob is None:      # le vrai serveur répond 500 en JSON
                return Resp(payload=None, status=500)
            return Resp(body=blob)
        raise RuntimeError(f"point d'entrée non simulé : {url} {params}")


def _row(store: Store, uid: str):
    return store.notice(uid)


# --------------------------------------------------------------------------
def run() -> int:
    import logging
    logging.getLogger("tuneps").setLevel(logging.ERROR)   # pannes simulées : pas de bruit
    fails: list[str] = []
    fails += _unit()
    fails += _store_and_purge()
    fails += _http()
    fails += _after_scans()
    fails += _browser()
    if fails:
        print("ÉCHECS dossiers :")
        for f in fails:
            print("  -", f)
        return 1
    print("dossiers : OK")
    return 0


def _unit() -> list[str]:
    fails: list[str] = []

    # --- noms de fichiers
    for raw, seq, want in [
        ("../../etc/passwd", 3, "03__.._etc_passwd"),
        ("", 7, "07_fichier7"),
        ("كراس الشروط.docx", 1, "01_كراس الشروط.docx"),
        ("a\x00b‮.pdf", 2, "02_ab.pdf"),
    ]:
        got = D.safe_filename(raw, seq)
        if got != want:
            fails.append(f"safe_filename({raw!r}) = {got!r}, attendu {want!r}")
        if "/" in got or "\\" in got:
            fails.append(f"séparateur de chemin conservé : {got!r}")
    long = D.safe_filename("x" * 400 + ".pdf", 1)
    if not long.endswith(".pdf") or len(long) > 140:
        fails.append(f"nom long mal tronqué : {len(long)} car.")
    if D.dir_name("ao:20261200007:00") != "ao_20261200007_00":
        fails.append("dir_name inattendu")

    # --- texte d'un .docx : ordre, tableau, arabe
    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / "c.docx"
        p.write_bytes(DOCX_AR)
        text, trunc = D.docx_text(p)
        lines = text.splitlines()
        if lines[0] != "كراس الشروط الإدارية والفنية":
            fails.append(f"première ligne du .docx : {lines[:1]!r}")
        if "Drapeau national 150x225 | 200" not in text:
            fails.append(f"ligne de tableau absente : {text!r}")
        if "Fin\tdu document" not in text:
            fails.append("tabulation perdue")
        if trunc:
            fails.append("aperçu court annoncé tronqué")
        text, trunc = D.docx_text(p, limit=20)
        if not trunc or len(text) > 20:
            fails.append("limite d'aperçu ignorée")

    # --- A.O. : fiche, lots, produits, pièces
    portal = Portal()
    dc = D.DossierClient(client=portal)
    got = dc.details("ao", "20261200007", 140872)
    info = {p["k"]: p["v"] for p in got["info"]}
    for k, v in [("Mode de passation", "Appel d'offres ouvert"),
                 ("Prix du cahier des charges", "gratuit"),
                 ("Date limite", "2026-12-18 10:00"),
                 ("Validité de l'offre", "90 jours"),
                 ("Méthode d'évaluation", "Moins disant")]:
        if info.get(k) != v:
            fails.append(f"fiche A.O. : {k} = {info.get(k)!r}, attendu {v!r}")
    if got["lots"] != [{"lot": "1", "name": "PC de Bureau", "desc": "", "budget": 450000.0,
                        "currency": "TND", "guarantee": 3800.0, "guarantee_currency": "TND"}]:
        fails.append(f"lots A.O. mal lus : {got['lots']}")
    pr = got["products"][0] if got["products"] else {}
    if (pr.get("qty"), pr.get("unit"), pr.get("delivery_end")) != (110.0, "PC", "2027-02-21"):
        fails.append(f"produit A.O. mal lu : {pr}")
    if [a["node"] for a in got["attachments"]] != [f["bidAttNodeRef"] for f in AO_FILES]:
        fails.append("références des pièces A.O. mal lues (bidAttNodeRef)")
    if got["errors"]:
        fails.append(f"erreurs inattendues : {got['errors']}")

    # --- consultation : lots triés numériquement (10 après 2), pas de produits
    got = D.DossierClient(client=Portal()).details("consultation", "S20261200895", 382666)
    if [x["lot"] for x in got["lots"]] != ["1", "2", "10"]:
        fails.append(f"lots non triés numériquement : {[x['lot'] for x in got['lots']]}")
    if got["lots"][0]["desc"] != "PNEUS 185/65/15":
        fails.append(f"description de lot : {got['lots'][0]['desc']!r}")
    info = {p["k"]: p["v"] for p in got["info"]}
    if info.get("Type de commande") != "Fourniture de biens, Autres Fournitures":
        fails.append(f"type de commande consultation : {info.get('Type de commande')!r}")
    if got["products"]:
        fails.append("produits inventés pour une consultation")
    return fails


def _store_and_purge() -> list[str]:
    fails: list[str] = []
    with tempfile.TemporaryDirectory() as td:
        root = Path(td) / "dossiers"
        st = Store(Path(td) / "t.db")
        ao, shop = _from_bid(AO_ROW), _from_shop(SHOP_ROW)
        st.record(ao, "high", 3.0, ["x"])
        st.record(shop, "review", 1.0, ["y"])

        # --- construction : deux pièces homonymes -> deux fichiers distincts
        portal = Portal()
        dc = D.DossierClient(client=portal)
        d = D.build(_row(st, ao.uid), root, dc)
        stored = [f["stored"] for f in d["files"]]
        if len(set(stored)) != 2 or not all(stored):
            fails.append(f"pièces homonymes écrasées : {stored}")
        folder = root / D.dir_name(ao.uid)
        if (folder / stored[0]).read_bytes() != DOCX_AR:
            fails.append("contenu de la pièce altéré")
        if not d["ok"] or d["budget_total"] != 450000.0:
            fails.append(f"dossier A.O. : ok={d['ok']} budget={d['budget_total']}")
        if any(p.name.endswith(".part") for p in folder.iterdir()):
            fails.append("fichier .part laissé sur le disque")
        # la bonne passerelle, avec la référence exacte du portail
        urls = [u for u, _ in portal.calls if "downloadFile" in u]
        if not all("/api2/ged/document/downloadFile" in u for u in urls):
            fails.append(f"passerelle A.O. inattendue : {urls}")
        # même encodage que la page : « ; » -> %3B, espace -> %20 (pas de « + »)
        q = next((x for x in portal.raw_queries if x.startswith("noderef=")), "")
        if "%3B1.0" not in q or "%20" not in q or "+" in q:
            fails.append(f"encodage de la requête de téléchargement : {q[:120]}")
        st.save_dossier(ao.uid, d)

        # --- second passage : rien n'est retéléchargé
        portal2 = Portal()
        d2 = D.build(_row(st, ao.uid), root, D.DossierClient(client=portal2),
                     previous=st.get_dossier(ao.uid))
        if portal2.downloads():
            fails.append(f"pièces retéléchargées alors qu'elles sont là : {portal2.downloads()}")
        if [f["stored"] for f in d2["files"]] != stored:
            fails.append("noms de fichiers changés au rafraîchissement")

        # --- liste des pièces indisponible : on ne perd rien
        portal3 = Portal()
        portal3.fail.add("vAttachFile")
        d3 = D.build(_row(st, ao.uid), root, D.DossierClient(client=portal3),
                     previous=st.get_dossier(ao.uid))
        if not all((folder / s).is_file() for s in stored):
            fails.append("une panne du portail a effacé des pièces déjà rapatriées")
        if [f["stored"] for f in d3["files"]] != stored or d3["ok"]:
            fails.append(f"panne de la liste : fichiers={[f['stored'] for f in d3['files']]} "
                         f"ok={d3['ok']}")

        # --- l'acheteur retire une pièce : elle disparaît du disque aussi
        portal4 = Portal()
        portal4.files_ao = portal4.files_ao[:1]
        d4 = D.build(_row(st, ao.uid), root, D.DossierClient(client=portal4),
                     previous=st.get_dossier(ao.uid))
        if (folder / stored[1]).exists() or len(d4["files"]) != 1:
            fails.append("pièce retirée par l'acheteur toujours présente")

        # --- consultation : passerelle ged-shop ; pièce en échec puis rattrapée
        portal5 = Portal()
        portal5.blobs.pop(SHOP_FILES[1]["nodeRef"])
        d5 = D.build(_row(st, shop.uid), root, D.DossierClient(client=portal5))
        if d5["ok"] or not d5["files"][1]["error"] or not d5["files"][0]["stored"]:
            fails.append(f"échec de pièce mal reporté : {d5['files']}")
        if not all("/ged-shop/" in u for u, _ in portal5.calls if "downloadFile" in u):
            fails.append("consultation téléchargée par la passerelle A.O.")
        st.save_dossier(shop.uid, d5)
        portal6 = Portal()
        d6 = D.build(_row(st, shop.uid), root, D.DossierClient(client=portal6),
                     previous=st.get_dossier(shop.uid))
        if portal6.downloads() != [SHOP_FILES[1]["nodeRef"]] or not d6["ok"]:
            fails.append(f"rattrapage : retéléchargé {portal6.downloads()}, ok={d6['ok']}")
        st.save_dossier(shop.uid, d6)

        # --- pièce trop lourde : signalée, ne bloque pas, pas de nouvel essai
        old = D.MAX_FILE_BYTES
        D.MAX_FILE_BYTES = 100
        try:
            p7 = Portal()
            d7 = D.build(_row(st, ao.uid), Path(td) / "lourd", D.DossierClient(client=p7))
            if not (d7["files"][0]["too_large"] and d7["ok"]):
                fails.append(f"pièce trop lourde : {d7['files'][0]} ok={d7['ok']}")
            p8 = Portal()
            D.build(_row(st, ao.uid), Path(td) / "lourd", D.DossierClient(client=p8),
                    previous=d7)
            if p8.downloads():
                fails.append("pièce trop lourde retentée à chaque analyse")
        finally:
            D.MAX_FILE_BYTES = old

        # --- chemin d'une pièce : indice seulement, et confiné
        det = st.get_dossier(ao.uid)
        if D.file_path(root, det, 0) is None:
            fails.append("pièce valide introuvable")
        if D.file_path(root, det, 5) or D.file_path(root, det, -1):
            fails.append("indice hors liste accepté")
        evil = dict(det, files=[dict(det["files"][0], stored="../../t.db")])
        if D.file_path(root, evil, 0) is not None:
            fails.append("chemin sortant du dossier accepté")

        # --- liste + résumé
        flags = st.dossier_flags()
        if flags.get(ao.uid, {}).get("n_files") != 2 or flags[ao.uid]["budget_total"] != 450000.0:
            fails.append(f"résumé du dossier : {flags.get(ao.uid)}")

        # --- sélection après analyse
        now = dt.datetime(2026, 12, 5, 12, 0)
        fresh = (now - dt.timedelta(hours=1)).isoformat(timespec="seconds")
        stale = (now - D.REFRESH_AFTER).isoformat(timespec="seconds")
        st.db.execute("UPDATE dossiers SET fetched_at = ?", (fresh,))
        st.db.commit()
        pick = lambda: [r["uid"] for r in st.dossiers_to_fetch(  # noqa: E731
            now.strftime("%Y-%m-%d %H:%M:%S"), stale, 40)]
        if pick():
            fails.append(f"dossiers récents re-sélectionnés : {pick()}")
        st.db.execute("UPDATE dossiers SET fetched_at = '2026-12-01T08:00:00' WHERE uid = ?",
                      (ao.uid,))
        st.db.commit()
        if pick() != [ao.uid]:
            fails.append(f"dossier d'avis ouvert vieux d'un jour non rafraîchi : {pick()}")
        st.set_status(ao.uid, "deleted")
        if pick():
            fails.append("avis écarté re-sélectionné")
        st.set_status(ao.uid, "pending")
        st.db.execute("UPDATE notices SET deadline_at = '2026-12-04 10:00:00' WHERE uid = ?",
                      (ao.uid,))
        st.db.commit()
        if pick():
            fails.append("avis dont le délai est passé re-sélectionné")
        st.db.execute("UPDATE notices SET deadline_at = '2026-12-18 10:00:00' WHERE uid = ?",
                      (ao.uid,))
        st.db.commit()

        # --- purge : écarté, une semaine après l'échéance, l'avis reste
        st.set_status(shop.uid, "deleted")      # échéance 2026-12-12 10:00
        sfolder = root / D.dir_name(shop.uid)
        if D.purge(st, root, now=dt.datetime(2026, 12, 19, 9, 59)) != 0:
            fails.append("dossier purgé avant la semaine révolue")
        if D.purge(st, root, now=dt.datetime(2026, 12, 19, 10, 0)) != 1:
            fails.append("dossier non purgé une semaine après l'échéance")
        if sfolder.exists() or st.get_dossier(shop.uid) is not None:
            fails.append("purge incomplète : fichiers ou détail restants")
        if st.notice(shop.uid) is None or st.notice(shop.uid)["status"] != "deleted":
            fails.append("la purge a touché à l'avis lui-même")
        if not st.is_known(shop.uid):
            fails.append("avis purgé redevenu inconnu : il serait renotifié")
        # un avis EN COURS au délai largement dépassé garde son dossier
        if D.purge(st, root, now=dt.datetime(2027, 6, 1)) != 0 or not folder.exists():
            fails.append("dossier d'un avis non écarté purgé")

        # écarté sans échéance : une semaine après avoir été écarté
        st.db.execute("UPDATE notices SET deadline_at = '', status = 'deleted', "
                      "status_at = '2026-12-01T10:00:00' WHERE uid = ?", (ao.uid,))
        st.db.commit()
        if D.purge(st, root, now=dt.datetime(2026, 12, 8, 9, 0)) != 0:
            fails.append("sans échéance : purgé trop tôt")
        if D.purge(st, root, now=dt.datetime(2026, 12, 8, 11, 0)) != 1:
            fails.append("sans échéance : non purgé une semaine après l'écart")

        # --- prefetch : nouveaux d'abord, budget de temps respecté. Horloge
        # réelle ici : fetched_at est horodaté par la base au moment de l'écriture.
        st.db.execute("UPDATE notices SET status = 'pending', deadline_at = '2099-12-18 10:00:00'")
        st.db.execute("DELETE FROM dossiers")
        st.db.commit()
        got = D.prefetch(st, root, D.DossierClient(client=Portal()), budget_s=60)
        if got["fetched"] != 2 or got["remaining"] != 0:
            fails.append(f"prefetch : {got}")
        got = D.prefetch(st, root, D.DossierClient(client=Portal()), budget_s=60)
        if got["fetched"] != 0:
            fails.append(f"prefetch refait des dossiers à jour : {got}")
        st.db.execute("DELETE FROM dossiers")
        st.db.commit()
        got = D.prefetch(st, root, D.DossierClient(client=Portal()), budget_s=-1)
        if got["fetched"] != 0 or got["remaining"] != 2:
            fails.append(f"budget de temps ignoré : {got}")
        st.close()
    return fails


# --------------------------------------------------------------------------
def _serve(db: Path, portal_factory):
    from tuneps import webapp
    from tests.test_web import Cfg, _free_port
    webapp.Handler.cfg = Cfg(db)
    port = _free_port()
    httpd = ThreadingHTTPServer(("127.0.0.1", port), webapp.Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    time.sleep(0.2)
    real = webapp.dossier_mod.DossierClient
    webapp.dossier_mod.DossierClient = lambda **kw: real(client=portal_factory())

    def stop():
        webapp.dossier_mod.DossierClient = real
        httpd.shutdown()
        httpd.server_close()
    return f"http://127.0.0.1:{port}", stop


def _raw(url: str):
    try:
        with urllib.request.urlopen(url, timeout=10) as r:
            return r.status, dict(r.headers), r.read()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), e.read()


def _http() -> list[str]:
    from tests.test_web import _req
    fails: list[str] = []
    portals: list[Portal] = []

    def factory():
        portals.append(Portal())
        return portals[-1]

    with tempfile.TemporaryDirectory() as td:
        db = Path(td) / "t.db"
        st = Store(db)
        ao, shop = _from_bid(AO_ROW), _from_shop(SHOP_ROW)
        st.record(ao, "high", 3.0, ["x"])
        st.record(shop, "review", 1.0, ["y"])
        st.close()
        base, stop = _serve(db, factory)
        try:
            code, d = _req(base + "/api/notices")
            if any(n.get("dossier") is not None for n in d["notices"]):
                fails.append("résumé de dossier présent avant toute récupération")

            code, r = _req(base + "/api/dossier", "POST", {"uid": shop.uid})
            if code != 200 or r.get("cached") is not False or len(r.get("files", [])) != 2:
                fails.append(f"/api/dossier : code {code} {str(r)[:200]}")
            if not r.get("fetched_at"):
                fails.append("fetched_at absent de la réponse")
            code, r2 = _req(base + "/api/dossier", "POST", {"uid": shop.uid})
            if r2.get("cached") is not True or len(portals) != 1:
                fails.append("le dossier en base n'a pas servi de cache")
            code, _ = _req(base + "/api/dossier", "POST", {"uid": shop.uid, "force": True})
            if len(portals) != 2:
                fails.append("« force » n'a pas réinterrogé le portail")
            code, _ = _req(base + "/api/dossier", "POST", {"uid": "inconnu"})
            if code != 404:
                fails.append(f"uid inconnu : code {code}")
            code, _ = _req(base + "/api/dossier", "POST", {"uid": shop.uid}, headers={})
            if code != 403:
                fails.append(f"requête sans en-tête acceptée : code {code}")

            code, d = _req(base + "/api/notices")
            row = next(n for n in d["notices"] if n["uid"] == shop.uid)
            if (row.get("dossier") or {}).get("n_files") != 2:
                fails.append(f"résumé absent de /api/notices : {row.get('dossier')}")

            q = f"{base}/api/dossier/file?uid={urllib.request.quote(shop.uid)}"
            code, h, body = _raw(q + "&i=0")
            if code != 200 or body != PDF_BYTES:
                fails.append(f"téléchargement PDF : code {code}, {len(body)} octets")
            if not h.get("Content-Disposition", "").startswith("attachment"):
                fails.append(f"PDF non proposé en téléchargement : {h.get('Content-Disposition')}")
            if h.get("X-Frame-Options") != "DENY":
                fails.append("téléchargement encadrable")
            code, h, _ = _raw(q + "&i=0&inline=1")
            if (h.get("Content-Type"), h.get("X-Frame-Options")) != ("application/pdf", "SAMEORIGIN"):
                fails.append(f"aperçu PDF : {h.get('Content-Type')} / {h.get('X-Frame-Options')}")
            # inline demandé pour un .docx : refusé, reste un téléchargement neutre
            code, h, _ = _raw(q + "&i=1&inline=1")
            if h.get("Content-Type") != "application/octet-stream" or \
                    not h.get("Content-Disposition", "").startswith("attachment"):
                fails.append(f".docx servi pour affichage : {h.get('Content-Type')}")
            if "filename*=UTF-8''LETTRE.docx" not in h.get("Content-Disposition", ""):
                fails.append(f"nom d'origine absent : {h.get('Content-Disposition')}")
            for bad in ("&i=9", "&i=-1", "&i=x", ""):
                code, _, _ = _raw(q + bad)
                if code not in (400, 404):
                    fails.append(f"indice {bad!r} accepté : code {code}")
            code, _, _ = _raw(f"{base}/api/dossier/file?uid=..%2F..%2Fetc&i=0")
            if code != 404:
                fails.append(f"uid fantaisiste accepté : code {code}")

            code, h, body = _raw(f"{base}/api/dossier/text?uid={urllib.request.quote(shop.uid)}&i=1")
            t = json.loads(body or b"{}")
            if code != 200 or t.get("text") != "Lettre de consultation":
                fails.append(f"aperçu texte : code {code} {t}")
            code, _, _ = _raw(f"{base}/api/dossier/text?uid={urllib.request.quote(shop.uid)}&i=0")
            if code != 415:
                fails.append(f"aperçu texte d'un PDF : code {code}")
        finally:
            stop()
    return fails


# --------------------------------------------------------------------------
class FakeTuneps:
    """TunepsClient simulé : une analyse qui « trouve » l'A.O. et la consultation
    des fixtures, intitulés réécrits pour que le dictionnaire les retienne."""
    def __init__(self, **kw):
        self.portal = Portal()
        self.session, self.timeout = self.portal, 5

    def recent(self, months_back=1, today=None):  # noqa: ARG002
        ao = dict(AO_ROW, bidNmFr="Fourniture de drapeaux officiels",
                  bidNmAr="إقتناء أعلام وطنية", bdRecvEndDt="2099-12-18 10:00:00.0")
        shop = dict(SHOP_ROW, shopNmFr="Acquisition drapeaux et banderoles",
                    shopNmAr="اقتناء أعلام زينة و لافتات", spRecvEndDt="2099-12-12 10:00:00.0")
        return [_from_bid(ao), _from_shop(shop)]


def _after_scans() -> list[str]:
    """Les deux chemins d'analyse rapatrient les dossiers : ./veille run (après
    l'e-mail et après l'enregistrement de l'exécution) et « Actualiser »."""
    from tuneps import cli
    from tuneps import client as client_mod
    from tests.test_web import _req
    fails: list[str] = []

    real_cli, real_client, real_dc = cli.TunepsClient, client_mod.TunepsClient, D.DossierClient
    cli.TunepsClient = FakeTuneps
    client_mod.TunepsClient = FakeTuneps
    D.DossierClient = lambda client=None, **kw: real_dc(client=client or Portal())
    try:
        with tempfile.TemporaryDirectory() as td:
            cfgp = Path(td) / "config.yaml"
            cfgp.write_text(
                f"db_path: {td}/data/tuneps.db\nreport_dir: {td}/reports\n"
                f"log_path: {td}/data/tuneps.log\ndesktop_notification: false\n"
                "mail:\n  enabled: false\n", encoding="utf-8")
            db = Path(td) / "data" / "tuneps.db"

            rc = cli.main(["--config", str(cfgp), "run", "--no-email", "--no-dossiers"])
            st = Store(db)
            if rc != 0 or st.count() != 2:
                fails.append(f"./veille run : code {rc}, {st.count()} avis")
            if st.dossier_flags():
                fails.append("--no-dossiers ignoré")
            st.close()

            cli.main(["--config", str(cfgp), "run", "--no-email"])
            st = Store(db)
            flags = st.dossier_flags()
            if len(flags) != 2 or not all(f["ok"] for f in flags.values()):
                fails.append(f"./veille run n'a pas rapatrié les dossiers : {flags}")
            run = st.last_runs(1)[0]
            if not run["ok"] or not run["ended_at"]:
                fails.append("exécution non clôturée avant l'étape des dossiers")
            files = list((db.parent / "dossiers").rglob("*.*"))
            if len(files) != 4:
                fails.append(f"{len(files)} pièces sur disque, 4 attendues")

            # « Actualiser » depuis la page : même étape, bornée dans le temps
            st.db.execute("DELETE FROM dossiers")
            st.db.commit()
            st.close()
            base, stop = _serve(db, Portal)
            try:
                code, r = _req(base + "/api/refresh", "POST", {})
                if code != 200 or r.get("dossiers") != 2:
                    fails.append(f"/api/refresh : code {code}, {r}")
            finally:
                stop()
    finally:
        cli.TunepsClient, client_mod.TunepsClient, D.DossierClient = (
            real_cli, real_client, real_dc)
    return fails


# --------------------------------------------------------------------------
def _browser() -> list[str]:
    """La page réelle : bouton Dossier, panneau, aperçu .docx, purge annoncée.
    Sans Playwright (Raspberry Pi), on saute comme les autres tests de page."""
    try:
        from playwright.sync_api import sync_playwright
    except Exception:  # noqa: BLE001
        print("dossiers : moitié navigateur ignorée (playwright absent)")
        return []
    fails: list[str] = []
    import os
    # captures d'écran seulement sur demande : TEST_CAPTURES=/un/dossier
    shots = Path(os.environ["TEST_CAPTURES"]) if os.environ.get("TEST_CAPTURES") else None
    with tempfile.TemporaryDirectory() as td:
        db = Path(td) / "t.db"
        st = Store(db)
        ao, shop = _from_bid(AO_ROW), _from_shop(SHOP_ROW)
        st.record(ao, "high", 3.0, ["drapeau"])
        st.record(shop, "review", 1.0, ["banderole"])
        # échéances dans le futur, pour que la ligne ne soit pas grisée
        st.db.execute("UPDATE notices SET deadline_at = '2099-12-18 10:00:00' WHERE uid = ?",
                      (ao.uid,))
        st.db.commit()
        st.close()
        base, stop = _serve(db, Portal)
        try:
            with sync_playwright() as p:
                b = p.chromium.launch()
                for scheme in ("light", "dark"):
                    pg = b.new_page(viewport={"width": 1280, "height": 1300},
                                    color_scheme=scheme)
                    errs: list[str] = []
                    pg.on("pageerror", lambda e: errs.append(str(e)))
                    pg.goto(base + "/")
                    pg.wait_for_selector(f'button[data-dos="{ao.uid}"]', timeout=10000)
                    pg.click(f'button[data-dos="{ao.uid}"]')
                    pg.wait_for_selector("tr.dos-row dl.dos-info", timeout=10000)
                    txt = pg.inner_text("tr.dos-row")
                    for want in ("Appel d'offres ouvert", "PC de Bureau", "450 000 TND",
                                 "Ordinateurs personnels", "Télécharger"):
                        if want not in txt.replace(" ", " ").replace("\xa0", " "):
                            fails.append(f"[{scheme}] panneau : « {want} » absent")
                    # le résumé apparaît sous le titre une fois le dossier lu
                    summ = pg.inner_text("div.dos-sum").replace(" ", " ").replace("\xa0", " ")
                    if "450 000 TND" not in summ or "2 pièces" not in summ:
                        fails.append(f"[{scheme}] résumé de ligne : {summ!r}")
                    pg.click('button[data-prev][data-i="0"]')
                    pg.wait_for_selector("pre.dos-text", timeout=5000)
                    if "Drapeau national 150x225 | 200" not in pg.inner_text("pre.dos-text"):
                        fails.append(f"[{scheme}] aperçu .docx incorrect")
                    if shots:
                        shots.mkdir(parents=True, exist_ok=True)
                        pg.screenshot(path=str(shots / f"dossier-{scheme}.png"), full_page=True)
                    # écarter : le panneau annonce la date de purge
                    pg.click(f'button[data-uid="{ao.uid}"][data-to="deleted"]')
                    pg.click('.tab[data-status="deleted"]')
                    pg.wait_for_timeout(200)
                    if "dossier effacé le 25/12/2099" not in pg.inner_text("tr.dos-row"):
                        fails.append(f"[{scheme}] date de purge non annoncée")
                    # remettre en cours pour le passage suivant
                    pg.click(f'button[data-uid="{ao.uid}"][data-to="pending"]')
                    pg.wait_for_timeout(200)
                    if errs:
                        fails.append(f"[{scheme}] erreurs JavaScript : " + " | ".join(errs))
                    pg.close()
                b.close()
        finally:
            stop()
    return fails


if __name__ == "__main__":
    raise SystemExit(run())
