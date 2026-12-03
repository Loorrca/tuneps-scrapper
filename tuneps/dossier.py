"""
Dossier d'un avis : le détail publié par TUNEPS et les fichiers joints
(cahier des charges, annexes), rapatriés dans data/dossiers/.

TOUT EST PUBLIC — ni connexion, ni clé USB, ni « TUNEPS Local Server »
-----------------------------------------------------------------------
Vérifié sur le portail le 03/12/2026, sans cookie ni jeton. Le portail
lui-même télécharge ces fichiers par un simple lien <a href>, sans en-tête
d'authentification : le jeton n'est ajouté qu'aux appels Angular. On fait
donc exactement la requête que la page fait pour tout le monde.

La clé et le serveur local (127.0.0.1:18080 / :28080) ne servent qu'à ce qui
engage l'identité de la société : connexion, signature et chiffrement d'une
offre, questions à l'acheteur. Rien de cela ici.

Conséquence à connaître : un téléchargement anonyme n'apparaît pas dans
l'« état de téléchargement » que l'acheteur consulte. Le dépôt d'une offre,
lui, passe toujours par la connexion normale avec la clé.

APPELS D'OFFRES (source « ao », bidNo)
  GET /api2/portail/bid/master/{masterId}            fiche : dates, mode, prix…
  GET /api2/portail/vBidCls/lot?bidNo=                lots : budget, caution
  GET /api2/portail/bid/data/product/{bidNo}          produits : quantité, unité
  GET /api2/ged/vAttachFile/getByBidNo?bidNo=         fichiers (bidAttNodeRef)
  GET /api2/ged/document/downloadFile?noderef=&fileName=

CONSULTATIONS (source « consultation », shopNo)
  GET /api2/portail/vSpShopMaster/{masterId}          fiche
  GET /api2/portail/vShopCls/lotShop?shopNo=          lots : budget, caution
  GET /api2/ged/spShopAttachFile/getByShopNo?shopNo=  fichiers (nodeRef)
  GET /api2/ged-shop/document/downloadFile?noderef=&fileName=

Les fichiers restent téléchargeables après la date limite (vérifié sur une
consultation de septembre 2026).

CYCLE DE VIE
  - après chaque analyse, les avis encore ouverts et non écartés reçoivent
    leur dossier ; tant que le délai court, il est rafraîchi une fois par jour
    (un acheteur peut ajouter un additif), sans retélécharger les fichiers
    déjà présents ;
  - un avis ÉCARTÉ perd son dossier (fichiers et détail) une semaine après sa
    date limite — ou une semaine après avoir été écarté s'il n'en a pas.
    L'avis lui-même reste en base, dans l'onglet Écartés : le supprimer le
    ferait revenir comme une nouveauté à l'analyse suivante, e-mail compris.
"""

from __future__ import annotations

import datetime as dt
import logging
import os
import re
import shutil
import threading
import time
import unicodedata
import zipfile
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlencode
from xml.etree import ElementTree as ET

import requests

from .client import BASE, TunepsClient

log = logging.getLogger(__name__)

API = f"{BASE}/api2"

MAX_FILE_BYTES = 60 * 1024 * 1024       # au-delà : lien vers le portail
REFRESH_AFTER = dt.timedelta(hours=20)  # avis ouvert : un rafraîchissement par jour
PURGE_AFTER = dt.timedelta(days=7)      # écartés : une semaine après l'échéance
TEXT_LIMIT = 200_000                    # aperçu .docx : caractères au plus
DOCX_XML_LIMIT = 40 * 1024 * 1024       # document.xml décompressé : garde-fou

PREVIEWABLE = {"pdf", "docx"}


# ---------------------------------------------------------------------------
# petits outils
# ---------------------------------------------------------------------------
def _s(v: Any) -> str:
    t = "" if v is None else str(v).strip()
    return "" if t in ("-", "null") else t


def _f(v: Any) -> float | None:
    try:
        return float(str(v).replace(",", "."))
    except (TypeError, ValueError):
        return None


def _when(v: Any) -> str:
    """'2026-12-18 10:00:00.0' -> '2026-12-18 10:00'."""
    return _s(v)[:16]


def _ymd(v: Any) -> str:
    """'20270221' -> '2027-02-21'."""
    t = _s(v)
    return f"{t[:4]}-{t[4:6]}-{t[6:8]}" if re.fullmatch(r"\d{8}", t) else t


def dir_name(uid: str) -> str:
    """Nom de dossier sûr pour un uid ('ao:20261200007:00' -> 'ao_20261200007_00')."""
    return re.sub(r"[^A-Za-z0-9._-]", "_", uid)


def safe_filename(name: str, seq: int) -> str:
    """Nom de fichier disque : préfixé du numéro d'ordre (deux pièces d'un même
    avis portent parfois le même nom), sans séparateur de chemin ni caractère
    de contrôle, longueur bornée. L'arabe est conservé."""
    name = unicodedata.normalize("NFC", name or "")
    name = "".join(c for c in name if unicodedata.category(c)[0] != "C")
    name = re.sub(r'[\\/:*?"<>|]', "_", name).strip().strip(".")
    if not name:
        name = f"fichier{seq}"
    stem, dot, ext = name.rpartition(".")
    if not dot or len(ext) > 8:
        stem, ext = name, ""
    stem = stem[:120].rstrip()
    return f"{seq:02d}_{stem}" + (f".{ext}" if ext else "")


def ext_of(name: str) -> str:
    _, dot, ext = (name or "").rpartition(".")
    return ext.lower() if dot and len(ext) <= 8 else ""


def _parse_ts(v: str | None) -> dt.datetime | None:
    """Échéance ('2026-12-10 09:00:00') ou horodatage ('2026-12-03T15:47:12')."""
    v = (v or "").strip().replace("T", " ")
    for fmt, n in (("%Y-%m-%d %H:%M:%S", 19), ("%Y-%m-%d %H:%M", 16), ("%Y-%m-%d", 10)):
        try:
            return dt.datetime.strptime(v[:n], fmt)
        except ValueError:
            continue
    return None


# Un seul téléchargement à la fois par avis : l'analyse du bouton
# « Actualiser » et un clic sur « Dossier » peuvent viser le même.
_locks: dict[str, threading.Lock] = {}
_locks_guard = threading.Lock()


def _lock_for(uid: str) -> threading.Lock:
    with _locks_guard:
        return _locks.setdefault(uid, threading.Lock())


# ---------------------------------------------------------------------------
# lecture du portail
# ---------------------------------------------------------------------------
def _info_ao(m: dict) -> list[dict]:
    price = _f(m.get("biddingDocPrice"))
    pairs = [
        ("Référence", _s(m.get("refNo"))),
        ("Type", _s(m.get("internationalBidYnStrFr"))),
        ("Mode de passation", _s(m.get("procedureTypeStrFr"))),
        ("Type de commande", _s(m.get("bizKindStrFr")) or _s(m.get("pbkStrFr"))),
        ("Nature des prix", _s(m.get("priceTypeStrFr"))),
        ("Méthode d'évaluation", _s(m.get("evalMethodStrFr"))),
        ("Groupement possible", _s(m.get("consorYnStrFr"))),
        ("Financement", _s(m.get("financialMethodStrFr"))),
        ("Cautionnement", _s(m.get("guaranteeTypeStrFr"))),
        ("Prix du cahier des charges",
         "gratuit" if price == 0 else (f"{price:g} {_s(m.get('biddingDocPriceCurr'))}"
                                       if price else "")),
        ("Début de dépôt", _when(m.get("bdRecvStartDt"))),
        ("Date limite", _when(m.get("bdRecvEndDt"))),
        ("Ouverture des offres", _when(m.get("bdOpenDt"))),
        ("Validité de l'offre", f"{_s(m.get('bidExpiredDays'))} jours"
         if _s(m.get("bidExpiredDays")) else ""),
        ("Lieu d'exécution", _s(m.get("executionPlaceStrFr"))),
        ("Adresse de réception", _s(m.get("bdRecvAddrsFr"))),
        ("Département", _s(m.get("bdDepartFr"))),
        ("Responsable", _s(m.get("staffNm"))),
    ]
    return [{"k": k, "v": v} for k, v in pairs if v]


def _info_shop(m: dict) -> list[dict]:
    kind = ", ".join(x for x in (_s(m.get("pbkStrFr")), _s(m.get("bizKindStrFr"))) if x)
    pairs = [
        ("Référence", _s(m.get("refNo"))),
        ("Type", _s(m.get("msFr"))),
        ("Type de commande", kind),
        ("Début de dépôt", _when(m.get("spRecvStartDt"))),
        ("Date limite", _when(m.get("spRecvEndDt"))),
        ("Ouverture des offres", _when(m.get("spOpenDt"))),
        ("Validité de l'offre", f"{_s(m.get('shopExpiredDays'))} jours"
         if _s(m.get("shopExpiredDays")) else ""),
        ("Lieu d'exécution", _s(m.get("epFr"))),
    ]
    return [{"k": k, "v": v} for k, v in pairs if v]


def _lot(r: dict, cls_key: str, nm_key: str, desc_key: str) -> dict:
    name, desc = _s(r.get(nm_key)), _s(r.get(desc_key))
    return {
        "lot": _s(r.get(cls_key)),
        "name": name or desc,
        "desc": desc if desc and desc != name else "",
        "budget": _f(r.get("budgetAmt")),
        "currency": _s(r.get("budgetAmtCurr")) or "TND",
        "guarantee": _f(r.get("guaranteeAmount")),
        "guarantee_currency": _s(r.get("guaranteeAmountCurr")) or "TND",
    }


def _product(r: dict) -> dict:
    return {
        "lot": _s(r.get("bidCls")),
        "seq": _s(r.get("seqNo")),
        "name": _s(r.get("cateNm")),
        "qty": _f(r.get("qty")),
        "unit": _s(r.get("unit")),
        "delivery_days": _s(r.get("deliveryDays")),
        "delivery_end": _ymd(r.get("deliveryEndDtStr")),
    }


def _budget_total(lots: list[dict]) -> tuple[float | None, str]:
    vals = [x for x in lots if x["budget"] is not None]
    if not vals:
        return None, ""
    curs = {x["currency"] for x in vals}
    if len(curs) != 1:               # devises mélangées : pas de total trompeur
        return None, ""
    return round(sum(x["budget"] for x in vals), 3), curs.pop()


class DossierClient:
    """Lit le détail et télécharge les pièces d'un avis. Ne lève pas : les
    erreurs sont consignées dans le dossier, pour que l'écran les montre."""

    def __init__(self, client: TunepsClient | None = None, **kw):
        self.c = client or TunepsClient(**kw)

    # ------------------------------------------------------------------
    def _request(self, url: str, **kw):
        """GET avec la session du client (et son magasin TLS). Une erreur de
        certificat est déterministe : on répare la chaîne une fois, puis on
        réessaie — même règle que pour les analyses."""
        kw.setdefault("timeout", self.c.timeout)
        if isinstance(kw.get("params"), dict):
            # encodage identique à celui de la page (encodeURIComponent : espace
            # en %20, « ; » en %3B) plutôt que le « + » de requests
            kw["params"] = urlencode(kw["params"], quote_via=quote, safe="")
        try:
            return self.c.session.get(url, **kw)
        except requests.exceptions.SSLError:
            if getattr(self.c, "_repair_tls", None) and self.c._repair_tls():
                return self.c.session.get(url, **kw)
            raise

    def _json(self, url: str, params: dict | None = None) -> Any:
        r = self._request(url, params=params)
        try:
            r.raise_for_status()
            return (r.json() or {}).get("payload")
        finally:
            _close(r)

    # ------------------------------------------------------------------
    def details(self, source: str, number: str, master_id) -> dict:
        """Fiche, lots, produits et liste des pièces. Chaque partie est
        indépendante : l'échec de l'une n'empêche pas les autres."""
        out: dict[str, Any] = {"info": [], "lots": [], "products": [], "attachments": [],
                               "errors": [], "failed": set()}
        ao = source != "consultation"

        def part(label, key, fn):
            try:
                fn()
            except Exception as e:  # noqa: BLE001
                log.warning("Dossier %s : %s indisponible (%s)", number, label, e)
                out["errors"].append(f"{label} : {str(e)[:160]}")
                out["failed"].add(key)

        if master_id:
            def fiche():
                url = (f"{API}/portail/bid/master/{master_id}" if ao
                       else f"{API}/portail/vSpShopMaster/{master_id}")
                m = self._json(url) or {}
                out["info"] = _info_ao(m) if ao else _info_shop(m)
            part("fiche", "info", fiche)

        def lots():
            if ao:
                rows = self._json(f"{API}/portail/vBidCls/lot", {"bidNo": number}) or []
                out["lots"] = [_lot(r, "bidCls", "bidClsNm", "bidClsDtlDesc") for r in rows]
            else:
                rows = self._json(f"{API}/portail/vShopCls/lotShop", {"shopNo": number}) or []
                out["lots"] = [_lot(r, "shopCls", "shopClsNm", "shopClsDtlDesc") for r in rows]
            out["lots"].sort(key=lambda x: (len(x["lot"]), x["lot"]))
        part("lots", "lots", lots)

        if ao:
            def products():
                rows = self._json(f"{API}/portail/bid/data/product/{number}") or []
                out["products"] = sorted((_product(r) for r in rows),
                                         key=lambda p: (len(p["lot"]), p["lot"],
                                                        len(p["seq"]), p["seq"]))
            part("produits", "products", products)

        def attachments():
            if ao:
                rows = self._json(f"{API}/ged/vAttachFile/getByBidNo", {"bidNo": number}) or []
                node_key, seq_key = "bidAttNodeRef", "bidModSeq"
            else:
                rows = self._json(f"{API}/ged/spShopAttachFile/getByShopNo",
                                  {"shopNo": number}) or []
                node_key, seq_key = "nodeRef", "shopModSeq"
            files = []
            for i, r in enumerate(sorted(rows, key=lambda r: int(_f(r.get("seqNo")) or 0)), 1):
                files.append({
                    "seq": int(_f(r.get("seqNo")) or i),
                    "kind": _s(r.get("cdNmFr")) or _s(r.get("cdNm")),
                    "name": _s(r.get("fileNm")) or f"fichier{i}",
                    "node": _s(r.get(node_key)),
                    "mod_seq": _s(r.get(seq_key)) or "00",
                })
            out["attachments"] = files
        part("liste des pièces", "files", attachments)
        return out

    # ------------------------------------------------------------------
    def download(self, source: str, node: str, name: str, dest: Path) -> int:
        """Télécharge une pièce vers `dest` (écriture atomique). Renvoie la taille."""
        if not node:
            raise ValueError("référence de fichier absente")
        url = (f"{API}/ged-shop/document/downloadFile" if source == "consultation"
               else f"{API}/ged/document/downloadFile")
        r = self._request(url, params={"noderef": node, "fileName": name},
                          stream=True, headers={"Accept": "*/*"})
        part = dest.with_name(dest.name + ".part")
        try:
            r.raise_for_status()
            ctype = (r.headers.get("Content-Type") or "").lower()
            if "json" in ctype:            # le serveur répond en JSON quand il échoue
                raise RuntimeError("le portail a renvoyé une erreur au lieu du fichier")
            size = 0
            with open(part, "wb") as fh:
                for chunk in r.iter_content(chunk_size=256 * 1024):
                    if not chunk:
                        continue
                    size += len(chunk)
                    if size > MAX_FILE_BYTES:
                        raise TooLarge(
                            f"fichier trop volumineux (> {MAX_FILE_BYTES // 2**20} Mo) — "
                            "à ouvrir depuis TUNEPS")
                    fh.write(chunk)
            if size == 0:
                raise RuntimeError("fichier vide")
            os.replace(part, dest)
            return size
        finally:
            _close(r)
            if part.exists():
                part.unlink()


def _close(r) -> None:
    close = getattr(r, "close", None)
    if close:
        try:
            close()
        except Exception:  # noqa: BLE001
            pass


# ---------------------------------------------------------------------------
# assemblage et stockage
# ---------------------------------------------------------------------------
class TooLarge(RuntimeError):
    """Pièce au-delà de MAX_FILE_BYTES : définitif, inutile de réessayer."""


def build(row, root: Path, dc: DossierClient, previous: dict | None = None) -> dict:
    """Récupère le dossier d'un avis (`row` = ligne de la table notices) et le
    range sous root/<uid>/. Les pièces déjà présentes (même référence TUNEPS)
    ne sont pas retéléchargées ; celles que l'acheteur a retirées sont effacées.

    Si une partie du portail ne répond pas, on garde ce qu'on en avait : un
    incident réseau ne doit jamais effacer un cahier des charges déjà rapatrié.
    """
    uid = row["uid"]
    source, number = row["source"], row["number"]
    previous = previous or {}
    with _lock_for(uid):
        folder = Path(root) / dir_name(uid)
        folder.mkdir(parents=True, exist_ok=True)
        got = dc.details(source, number, row["master_id"])
        for key in ("info", "lots", "products"):
            if key in got["failed"] and previous.get(key):
                got[key] = previous[key]

        if "files" in got["failed"]:
            # liste des pièces indisponible : on conserve l'existant tel quel
            files = list(previous.get("files") or [])
        else:
            have = {f.get("node"): f for f in previous.get("files") or [] if f.get("node")}
            files = []
            for a in got["attachments"]:
                f = dict(a, stored="", size=None, ext=ext_of(a["name"]), error="",
                         too_large=False)
                old = have.get(a["node"])
                if old and old.get("stored") and (folder / old["stored"]).is_file():
                    f["stored"], f["size"] = old["stored"], old.get("size")
                elif old and old.get("too_large"):
                    f["too_large"], f["error"] = True, old.get("error", "")
                else:
                    stored = safe_filename(a["name"], a["seq"])
                    try:
                        f["size"] = dc.download(source, a["node"], a["name"],
                                                folder / stored)
                        f["stored"] = stored
                    except TooLarge as e:
                        f["too_large"], f["error"] = True, str(e)
                    except Exception as e:  # noqa: BLE001
                        log.warning("Dossier %s : pièce « %s » non téléchargée (%s)",
                                    number, a["name"], e)
                        f["error"] = str(e)[:200]
                files.append(f)

            keep = {f["stored"] for f in files if f.get("stored")}
            for p in folder.iterdir():
                if p.is_file() and p.name not in keep:
                    p.unlink()

        lots = got["lots"]
        total, cur = _budget_total(lots)
        # « trop volumineux » est signalé mais ne rend pas le dossier incomplet :
        # sinon chaque analyse retéléchargerait 60 Mo pour rien.
        errors = got["errors"] + [f"{f['name']} : {f['error']}" for f in files
                                  if f.get("error") and not f.get("too_large")]
        return {
            "uid": uid, "source": source, "number": number,
            "mod_seq": row["mod_seq"], "master_id": row["master_id"],
            "info": got["info"], "lots": lots, "products": got["products"],
            "files": files, "budget_total": total, "currency": cur,
            "errors": errors, "ok": not errors,
        }


def file_path(root: Path, detail: dict, index: int) -> tuple[Path, dict] | None:
    """Chemin d'une pièce, vérifié : il doit rester sous root/<uid>/.
    On ne reçoit qu'un indice de la liste, jamais un nom venu du navigateur."""
    files = detail.get("files") or []
    if not (0 <= index < len(files)):
        return None
    f = files[index]
    if not f.get("stored"):
        return None
    base = (Path(root) / dir_name(detail.get("uid", ""))).resolve()
    p = (base / f["stored"]).resolve()
    if not p.is_relative_to(base) or not p.is_file():
        return None
    return p, f


def remove(root: Path, uid: str) -> None:
    folder = Path(root) / dir_name(uid)
    if folder.is_dir():
        shutil.rmtree(folder, ignore_errors=True)


# ---------------------------------------------------------------------------
# aperçu .docx sans dépendance : un .docx est un zip, le texte est dans
# word/document.xml
# ---------------------------------------------------------------------------
_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def _para_text(p) -> str:
    out = []
    for el in p.iter():
        if el.tag == _W + "t" and el.text:
            out.append(el.text)
        elif el.tag == _W + "tab":
            out.append("\t")
        elif el.tag in (_W + "br", _W + "cr"):
            out.append("\n")
    return "".join(out)


def _blocks(el):
    for child in el:
        if child.tag == _W + "p":
            yield _para_text(child)
        elif child.tag == _W + "tbl":
            for tr in child.iter(_W + "tr"):
                cells = [" ".join(t for t in (_para_text(p).strip()
                                              for p in tc.iter(_W + "p")) if t)
                         for tc in tr.findall(_W + "tc")]
                if any(cells):
                    yield " | ".join(cells)
            yield ""
        else:                       # sdt, customXml… : on descend
            yield from _blocks(child)


def docx_text(path: Path, limit: int = TEXT_LIMIT) -> tuple[str, bool]:
    """Texte d'un .docx, paragraphes et tableaux dans l'ordre. (texte, tronqué)"""
    with zipfile.ZipFile(path) as z:
        info = z.getinfo("word/document.xml")
        if info.file_size > DOCX_XML_LIMIT:
            raise ValueError("document trop volumineux pour l'aperçu")
        root = ET.fromstring(z.read(info))
    body = root.find(_W + "body")
    lines: list[str] = []
    size = 0
    for line in _blocks(body if body is not None else root):
        if not line.strip() and lines and not lines[-1].strip():
            continue                # pas de pavés de lignes vides
        lines.append(line)
        size += len(line) + 1
        if size > limit:
            return "\n".join(lines)[:limit], True
    return "\n".join(lines).strip(), False


# ---------------------------------------------------------------------------
# après une analyse : récupération et purge
# ---------------------------------------------------------------------------
def purge(store, root: Path, now: dt.datetime | None = None) -> int:
    """Efface le dossier (fichiers + détail) des avis écartés une semaine après
    leur échéance. L'avis reste en base : voir l'en-tête du module."""
    now = now or dt.datetime.now()
    n = 0
    for r in store.dossier_purge_candidates():
        ref = _parse_ts(r["deadline_at"]) or _parse_ts(r["status_at"])
        if ref is None or now < ref + PURGE_AFTER:
            continue
        remove(root, r["uid"])
        store.delete_dossier(r["uid"])
        log.info("Dossier purgé (avis écarté, échéance %s) : %s",
                 (r["deadline_at"] or r["status_at"] or "")[:16], r["number"])
        n += 1
    return n


def prefetch(store, root: Path, dc: DossierClient, budget_s: float = 120,
             limit: int = 40, now: dt.datetime | None = None) -> dict:
    """Après une analyse : purge, puis dossiers des avis ouverts non écartés —
    les plus urgents d'abord, sans dépasser `budget_s` secondes."""
    now = now or dt.datetime.now()
    purged = purge(store, root, now)
    todo = store.dossiers_to_fetch(now.strftime("%Y-%m-%d %H:%M:%S"),
                                   (now - REFRESH_AFTER).isoformat(timespec="seconds"),
                                   limit)
    start = time.monotonic()
    saved = incomplete = errors = processed = 0
    for row in todo:
        if time.monotonic() - start > budget_s:
            log.info("Dossiers : temps imparti écoulé, %d reportés à la prochaine analyse",
                     len(todo) - processed)
            break
        processed += 1
        try:
            d = build(row, root, dc, previous=store.get_dossier(row["uid"]))
            store.save_dossier(row["uid"], d)
            saved += 1
            if not d["ok"]:
                incomplete += 1
        except Exception as e:  # noqa: BLE001
            log.warning("Dossier %s non récupéré : %s", row["number"], e)
            errors += 1
    if processed or purged:
        log.info("Dossiers : %d enregistrés (%d incomplets, %d en échec), %d purgés",
                 saved, incomplete, errors, purged)
    return {"fetched": saved, "incomplete": incomplete, "errors": errors,
            "purged": purged, "remaining": len(todo) - processed}
