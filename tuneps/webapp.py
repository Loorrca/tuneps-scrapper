"""
Interface web locale : tableau des avis avec suivi « en cours / soumis / écarté ».

Serveur HTTP de la bibliothèque standard — aucune dépendance supplémentaire,
pas de framework. Par défaut il n'écoute que sur la boucle locale (127.0.0.1) ;
`--host 0.0.0.0`, ou `web.host` dans config.yaml, l'ouvre au réseau local.
Dans ce cas un mot de passe partagé (WEB_PASSWORD) est vivement conseillé.

Points d'entrée :
  GET  /                  la page
  GET  /api/notices       tous les avis + compteurs
  POST /api/status        {"uid": …, "status": "pending|done|deleted"}
  POST /api/refresh       relance une analyse TUNEPS et renvoie le bilan
  POST /api/result        {"uid": …} interroge TUNEPS pour le résultat d'un avis
  POST /api/dossier       {"uid": …, "force": bool} détail + pièces de l'avis
  GET  /api/dossier/file  ?uid=&i=[&inline=1] une pièce (inline : PDF seulement)
  GET  /api/dossier/text  ?uid=&i= texte d'une pièce .docx, pour l'aperçu
"""

from __future__ import annotations

import base64
import hmac
import json
import logging
import shutil
import socket
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, urlparse

from . import dossier as dossier_mod

log = logging.getLogger(__name__)

# scipy n'est requis que par le module « Prix marché » : la veille et le suivi
# doivent continuer à fonctionner sur une machine où il n'est pas installé.
from .pricing import SolverUnavailable as SolverMissing  # noqa: E402

PAGE = Path(__file__).with_name("webui.html")
MAX_BODY = 64 * 1024


def _row_to_dict(r) -> dict:
    try:
        terms = json.loads(r["terms"] or "[]")
    except Exception:  # noqa: BLE001
        terms = []
    return {
        "uid": r["uid"], "source": r["source"], "number": r["number"],
        "title_fr": r["title_fr"] or "", "title_ar": r["title_ar"] or "",
        "title_en": r["title_en"] or "", "buyer": r["buyer"] or "",
        "published_at": r["published_at"] or "", "deadline_at": r["deadline_at"] or "",
        "url": r["url"] or "", "confidence": r["confidence"] or "review",
        "terms": terms, "status": r["status"] or "pending",
        "mod_seq": r["mod_seq"] or "00",
    }


class Handler(BaseHTTPRequestHandler):
    server_version = "VeilleTUNEPS"
    cfg = None                 # injectés par serve()
    scan_lock = threading.Lock()
    _responded = False         # une réponse a-t-elle déjà commencé à partir ?

    # ------------------------------------------------------------- outils
    def _send(self, code: int, body: bytes, ctype: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        # Le service peut être publié sur un domaine (tunnel Cloudflare) : on
        # interdit l'encadrement dans une iframe tierce et on évite de fuiter
        # l'URL interne dans le Referer des liens sortants vers tuneps.tn.
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)
        self._responded = True

    def _json(self, code: int, payload: dict) -> None:
        self._send(code, json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                   "application/json; charset=utf-8")

    def _store(self):
        from .store import Store
        return Store(self.cfg.db_path)

    def _dossier_root(self) -> Path:
        return Path(self.cfg.db_path).parent / "dossiers"

    def _dossier_client(self):
        return dossier_mod.DossierClient(
            timeout=self.cfg.request_timeout, verify_ssl=self.cfg.verify_ssl,
            ca_cache=Path(self.cfg.db_path).parent / "tuneps-ca.pem")

    def _send_file(self, path: Path, ctype: str, disposition: str, framable: bool) -> None:
        """Envoie une pièce du disque par blocs (un cahier des charges peut
        peser des dizaines de Mo). `framable` autorise l'affichage dans un cadre
        de NOTRE page seulement — c'est l'aperçu PDF ; tout le reste garde DENY."""
        size = path.stat().st_size
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(size))
        self.send_header("Content-Disposition", disposition)
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        if framable:
            self.send_header("X-Frame-Options", "SAMEORIGIN")
            self.send_header("Content-Security-Policy", "frame-ancestors 'self'")
        else:
            self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.end_headers()
        self._responded = True
        with open(path, "rb") as fh:
            shutil.copyfileobj(fh, self.wfile, 256 * 1024)

    def _guard(self) -> bool:
        """
        Empêche un site web ouvert dans le même navigateur d'appeler cette API
        à votre insu.

        Deux verrous :
          - un en-tête maison que seule notre page envoie. Une page tierce ne
            peut pas le poser sans déclencher une requête préalable CORS, à
            laquelle ce serveur ne répond pas : le navigateur bloque.
          - si le navigateur annonce une Origin, elle doit correspondre à
            l'adresse par laquelle la page a été servie.

        La comparaison est faite avec l'en-tête Host, et non avec une liste
        d'adresses locales : sinon, dès qu'on ouvre le service au réseau, la
        page chargée depuis 192.168.x.y verrait tous ses envois refusés.

        Derrière un tunnel Cloudflare, `cloudflared` transmet l'en-tête Host
        d'origine et la règle ci-dessus suffit. Mais si un jour un proxy
        réécrit Host (nginx, `httpHostHeader` dans le tunnel), la page servie
        par le domaine public serait refusée à tort : le nom de domaine
        configuré (web.public_hostname) est donc accepté explicitement.
        """
        if self.headers.get("X-Veille") != "1":
            return False
        origin = self.headers.get("Origin")
        if not origin:
            return True                     # requête hors navigateur (curl, tests)
        o = urlparse(origin)
        name = (o.hostname or "").lower()
        public = (getattr(self.cfg, "web_public_host", "") or "").lower()
        if public and name == public:
            return True
        host_hdr = (self.headers.get("Host") or "").strip()
        served = f"{name}:{o.port}" if o.port else name
        # Host peut arriver avec ou sans port explicite
        return host_hdr in (served, name)

    # ------------------------------------------------------------------
    def _authorized(self) -> bool:
        """
        Mot de passe partagé, facultatif (WEB_PASSWORD dans .env).
        Vide = pas d'authentification, comportement d'origine.
        """
        pw = getattr(self.cfg, "web_password", "") or ""
        if not pw:
            return True
        header = self.headers.get("Authorization", "")
        if not header.startswith("Basic "):
            return False
        try:
            raw = base64.b64decode(header[6:], validate=True).decode("utf-8")
        except Exception:  # noqa: BLE001
            return False
        _user, _, given = raw.partition(":")
        # comparaison à temps constant : ne renseigne pas sur le préfixe correct.
        #
        # Sur des `str`, compare_digest EXIGE de l'ASCII pur et lève un
        # TypeError sinon. Le mot de passe comme la valeur envoyée par le
        # client peuvent contenir un accent : on compare donc les octets.
        # Sans cela, une seule lettre accentuée — dans .env ou dans ce que
        # tape n'importe quel visiteur — fait planter la requête avant tout
        # envoi, et le tunnel ne voit qu'une connexion fermée : 502 côté
        # navigateur, sans la moindre explication.
        return hmac.compare_digest(given.encode("utf-8"), pw.encode("utf-8"))

    def _ask_password(self) -> None:
        body = b"Authentification requise."
        self.send_response(401)
        self.send_header("WWW-Authenticate", 'Basic realm="Veille TUNEPS", charset="UTF-8"')
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
        self._responded = True

    def _body(self) -> dict:
        n = int(self.headers.get("Content-Length") or 0)
        if n > MAX_BODY:
            raise ValueError("corps de requête trop volumineux")
        raw = self.rfile.read(n) if n else b"{}"
        return json.loads(raw or b"{}")

    def log_message(self, fmt, *args):     # journal HTTP dans le fichier, pas la console
        log.debug("%s %s", self.address_string(), fmt % args)

    # ---------------------------------------------------------- répartition
    def _dispatch(self, route) -> None:
        """
        Filet de sécurité : une exception non rattrapée dans une route ne doit
        jamais fermer la connexion sans rien écrire. Vu du navigateur, une
        réponse vide derrière un tunnel devient un « 502 Bad Gateway » sans
        cause visible, et la trace reste enterrée dans le journal systemd.
        Mieux vaut un 500 franc : le client sait que le serveur a échoué, et
        le journal garde la trace complète.
        """
        self._responded = False
        try:
            route()
        except (BrokenPipeError, ConnectionResetError):
            # Le client est parti en cours de route : rien à signaler.
            self.close_connection = True
        except Exception:  # noqa: BLE001
            log.exception("Erreur non rattrapée : %s %s", self.command, self.path)
            if not self._responded:
                try:
                    self._json(500, {"error": "erreur interne du serveur"})
                except Exception:  # noqa: BLE001
                    pass
            self.close_connection = True

    def do_GET(self):  # noqa: N802
        self._dispatch(self._get)

    def do_POST(self):  # noqa: N802
        self._dispatch(self._post)

    # -------------------------------------------------------------- routes
    def _get(self):
        if not self._authorized():
            return self._ask_password()
        path = urlparse(self.path).path
        if path in ("/", "/index.html"):
            return self._send(200, PAGE.read_bytes(), "text/html; charset=utf-8")
        if path == "/api/notices":
            st = self._store()
            try:
                runs = st.last_runs(1)
                flags = st.result_flags()
                dflags = st.dossier_flags()
                notices = []
                for r in st.list_notices():
                    d = _row_to_dict(r)
                    d["result"] = flags.get(d["uid"])   # None = jamais vérifié
                    d["dossier"] = dflags.get(d["uid"])  # None = pas encore récupéré
                    notices.append(d)
                return self._json(200, {
                    "notices": notices,
                    "counts": st.status_counts(),
                    "last_run": (runs[0]["started_at"] or "").replace("T", " ")[:16] if runs else None,
                })
            finally:
                st.close()

        if path == "/api/market":
            st = self._store()
            try:
                return self._json(200, {
                    "articles": [dict(a) for a in st.articles()],
                    "competitors": st.competitors(),
                    "tenders": st.market_tenders(),
                    "our_prices": {str(k): v for k, v in st.our_prices().items()},
                    "imported_uids": sorted(st.market_uids()),
                })
            finally:
                st.close()

        if path in ("/api/dossier/file", "/api/dossier/text"):
            return self._dossier_get(path)
        return self._json(404, {"error": "introuvable"})

    # ------------------------------------------------------------------
    def _dossier_get(self, path: str) -> None:
        """Une pièce d'un dossier, ou son texte. Désignée par son RANG dans la
        liste enregistrée, jamais par un nom : rien de ce que le navigateur
        envoie ne devient un chemin sur le disque."""
        q = parse_qs(urlparse(self.path).query)
        uid = (q.get("uid") or [""])[0]
        try:
            index = int((q.get("i") or ["-1"])[0])
        except ValueError:
            return self._json(400, {"error": "indice invalide"})
        st = self._store()
        try:
            detail = st.get_dossier(uid)
        finally:
            st.close()
        found = dossier_mod.file_path(self._dossier_root(), detail, index) if detail else None
        if not found:
            return self._json(404, {"error": "pièce introuvable"})
        p, f = found

        if path == "/api/dossier/text":
            if f.get("ext") != "docx":
                return self._json(415, {"error": "aperçu texte disponible pour les .docx seulement"})
            try:
                text, truncated = dossier_mod.docx_text(p)
            except Exception as e:  # noqa: BLE001
                log.warning("Aperçu impossible (%s) : %s", f.get("name"), e)
                return self._json(422, {"error": f"document illisible : {e}"})
            return self._json(200, {"text": text, "truncated": truncated})

        name = f.get("name") or p.name
        ascii_name = (name.encode("ascii", "replace").decode("ascii")
                      .replace('"', "").replace("\\", "").replace("?", "_"))
        inline = (q.get("inline") or [""])[0] == "1" and f.get("ext") == "pdf"
        disposition = (f'{"inline" if inline else "attachment"}; filename="{ascii_name}"; '
                       f"filename*=UTF-8''{quote(name)}")
        # Seul le PDF est servi pour affichage, et sous son vrai type : tout le
        # reste part en téléchargement, jamais interprété par le navigateur.
        ctype = "application/pdf" if inline else "application/octet-stream"
        return self._send_file(p, ctype, disposition, framable=inline)

    # ------------------------------------------------------------------
    def _observations(self, st, competitor_id: int) -> list:
        from .pricing import Observation
        return [Observation(o["tender_id"], o["label"], o["qty"], o["amount"],
                            o.get("tdate", ""))
                for o in st.observations(competitor_id)]

    def _estimate(self, st, competitor_id: int, dispersion=None,
                  halflife=None, robust: bool = True) -> dict:
        """Intervalles de prix d'un concurrent. Isolé pour être testable."""
        from .pricing import solve, HALFLIFE_MONTHS
        arts = [a["id"] for a in st.articles()]
        return solve(self._observations(st, competitor_id), arts,
                     competitor_id=competitor_id, dispersion=dispersion,
                     halflife=HALFLIFE_MONTHS if halflife is None else halflife,
                     robust=robust).as_dict()

    def _market(self, action: str, body: dict, st) -> None:
        """Routes /api/market/<action>. `st` est fermé par l'appelant."""
        if action == "tender":
            items = {int(k): float(v) for k, v in (body.get("items") or {}).items()
                     if float(v or 0) > 0}
            if not items:
                return self._json(400, {"error": "aucune quantité saisie"})
            bids = [b for b in (body.get("bids") or [])
                    if float(b.get("amount") or 0) > 0
                    and (b.get("name") or b.get("competitor_id"))]
            if not bids:
                return self._json(400, {"error": "aucun montant saisi"})
            res = st.save_market_tender(
                ref=str(body.get("ref") or "").strip(),
                buyer=str(body.get("buyer") or "").strip(),
                tdate=str(body.get("tdate") or "").strip(),
                items=items, bids=bids,
                note=str(body.get("note") or "").strip(),
                uid=(body.get("uid") or None),
                tender_id=body.get("tender_id"))
            log.info("Prix marché : marché %s enregistré (%d article(s), %d montant(s))",
                     res["tender_id"], len(items), len(res["bids"]))
            return self._json(200, res)

        if action == "tender/delete":
            ok = st.delete_market_tender(int(body.get("tender_id") or 0))
            return self._json(200 if ok else 404,
                              {"ok": ok} if ok else {"error": "marché inconnu"})

        if action == "article":
            st.set_article(int(body.get("id") or 0), str(body.get("label") or ""),
                           str(body.get("unit") or ""))
            return self._json(200, {"ok": True})

        if action == "article/add":
            return self._json(200, st.add_article(str(body.get("label") or ""),
                                                  str(body.get("unit") or "")))

        if action == "article/delete":
            r = st.delete_article(int(body.get("id") or 0))
            if not r["ok"]:
                return self._json(409, {"error": r.get("error") or
                                        f"article utilisé dans {r['used']} marché(s) — "
                                        "le supprimer viderait ces observations"})
            return self._json(200, r)

        if action == "our-price":
            p = body.get("price")
            st.set_our_price(int(body.get("article_id") or 0),
                             None if p in (None, "") else float(p))
            return self._json(200, {"ok": True, "our_prices":
                                    {str(k): v for k, v in st.our_prices().items()}})

        if action == "competitor":
            cid = int(body.get("id") or 0)
            if "name" in body and not st.rename_competitor(cid, str(body["name"])):
                return self._json(400, {"error": "ce nom est déjà celui d'un autre "
                                                 "concurrent — utilisez la fusion"})
            if "is_us" in body:
                st.set_us(cid, bool(body["is_us"]))
            return self._json(200, {"ok": True, "competitors": st.competitors()})

        if action == "competitor/merge":
            m = st.merge_competitors(int(body.get("src") or 0),
                                     int(body.get("dst") or 0))
            if not m["ok"]:
                return self._json(400, {"error": "fusion impossible : " + m["error"]})
            return self._json(200, {"ok": True, "dropped": m["dropped"],
                                    "competitors": st.competitors()})

        if action == "import/preview" or action == "import/commit":
            from .client import TunepsClient
            from .matcher import default_matcher
            from .results import ResultsClient
            from . import market_import
            cfg = self.cfg
            if action == "import/commit":
                cands = body.get("candidates") or []
                if not cands:
                    return self._json(400, {"error": "aucun lot sélectionné"})
                return self._json(200, market_import.commit(st, cands))
            ca = cfg.db_path.parent / "tuneps-ca.pem"

            def neuf():
                """Une session HTTP par fil : requests.Session n'est pas sûre entre fils."""
                return ResultsClient(client=TunepsClient(
                    timeout=cfg.request_timeout, verify_ssl=cfg.verify_ssl, ca_cache=ca))

            since = str(body.get("since") or "2026-05")
            # « approfondi » = rebalayer le portail mois par mois. Coûteux : des
            # milliers d'avis téléchargés par mois. Par défaut on part des avis
            # que la veille a déjà retenus, ce qui ne coûte aucune requête.
            deep = bool(body.get("deep"))
            notices = None
            client = matcher = None
            if not deep:
                from .client import Notice
                notices = [Notice(
                    source=r["source"], number=r["number"], mod_seq=r["mod_seq"] or "00",
                    master_id=r["master_id"], title_fr=r["title_fr"] or "",
                    title_ar=r["title_ar"] or "", title_en=r["title_en"] or "",
                    buyer=r["buyer"] or "", published_at=r["published_at"] or "",
                    deadline_at=r["deadline_at"] or "", url=r["url"] or "")
                    for r in st.list_notices()]
            else:
                client = TunepsClient(timeout=cfg.request_timeout,
                                      verify_ssl=cfg.verify_ssl, ca_cache=ca)
                matcher = default_matcher({
                    "fuzzy": cfg.fuzzy, "fuzzy_threshold": cfg.fuzzy_threshold,
                    "extra_keywords": cfg.extra_keywords,
                    "extra_exclusions": cfg.extra_exclusions,
                })
            limit = body.get("limit")
            out = market_import.scan(
                client, matcher, neuf(), st.market_keys(), since=since,
                limit=int(limit) if limit else None,
                notices=notices, make_client=neuf)
            return self._json(200, out)

        if action == "estimate":
            disp = body.get("dispersion")
            disp = None if disp in (None, "") else float(disp)
            hl = body.get("halflife")
            hl = None if hl in (None, "") else float(hl)
            # passe 0 active sauf demande explicite contraire
            robust = body.get("robust") is not False
            cid = body.get("competitor_id")
            targets = ([int(cid)] if cid
                       else [c["id"] for c in st.competitors() if c["n_obs"]])
            return self._json(200, {"estimates":
                                    [self._estimate(st, c, disp, hl, robust)
                                     for c in targets]})

        if action == "predict":
            from .pricing import predict, HALFLIFE_MONTHS
            qty = {int(k): float(v) for k, v in (body.get("items") or {}).items()
                   if float(v or 0) > 0}
            if not qty:
                return self._json(400, {"error": "aucune quantité saisie"})
            disp = body.get("dispersion")
            disp = None if disp in (None, "") else float(disp)
            hl = body.get("halflife")
            hl = HALFLIFE_MONTHS if hl in (None, "") else float(hl)
            robust = body.get("robust") is not False
            arts = [a["id"] for a in st.articles()]
            out = []
            for c in st.competitors():
                if not c["n_obs"]:
                    continue
                r = predict(self._observations(st, c["id"]), arts, qty,
                            dispersion=disp, halflife=hl, robust=robust)
                r.update({"competitor_id": c["id"], "name": c["name"],
                          "is_us": c["is_us"]})
                out.append(r)
            out.sort(key=lambda r: (r["low"] is None, r["low"] or 0))
            return self._json(200, {"predictions": out})

        return self._json(404, {"error": "action inconnue"})

    def _post(self):
        if not self._authorized():
            return self._ask_password()
        path = urlparse(self.path).path
        if not self._guard():
            return self._json(403, {"error": "requête refusée"})
        try:
            body = self._body()
        except Exception as e:  # noqa: BLE001
            return self._json(400, {"error": f"corps illisible : {e}"})

        if path == "/api/status":
            uid, status = body.get("uid"), body.get("status")
            st = self._store()
            try:
                if status not in st.STATUSES:
                    return self._json(400, {"error": f"statut inconnu : {status}"})
                if not st.set_status(str(uid), status):
                    return self._json(404, {"error": "avis inconnu"})
                log.info("Suivi : %s -> %s", uid, status)
                return self._json(200, {"ok": True, "counts": st.status_counts()})
            finally:
                st.close()

        if path == "/api/result":
            uid = str(body.get("uid") or "")
            force = bool(body.get("force"))
            st = self._store()
            try:
                row = next((r for r in st.list_notices() if r["uid"] == uid), None)
                if row is None:
                    return self._json(404, {"error": "avis inconnu"})
                cached = None if force else st.get_result(uid)
                if cached is not None:
                    cached["cached"] = True
                    return self._json(200, cached)
                from .results import ResultsClient
                rc = ResultsClient(timeout=self.cfg.request_timeout,
                                   verify_ssl=self.cfg.verify_ssl,
                                   ca_cache=self.cfg.db_path.parent / "tuneps-ca.pem")
                res = rc.for_notice(row["source"], row["number"],
                                    row["mod_seq"] or "00", uid).as_dict()
                st.save_result(uid, res)
                # relecture : c'est elle qui porte checked_at, affiché dans la page
                res = st.get_result(uid) or res
                log.info("Résultat %s : publié=%s attributaire=%s (%d soumissionnaire(s))",
                         row["number"], res["published"], res["winner_declared"],
                         len(res["bidders"]))
                res["cached"] = False
                return self._json(200, res)
            except Exception as e:  # noqa: BLE001
                log.exception("Consultation du résultat")
                return self._json(500, {"error": str(e)})
            finally:
                st.close()

        if path == "/api/dossier":
            uid = str(body.get("uid") or "")
            force = bool(body.get("force"))
            st = self._store()
            try:
                row = st.notice(uid)
                if row is None:
                    return self._json(404, {"error": "avis inconnu"})
                previous = st.get_dossier(uid)
                if previous is not None and not force:
                    previous["cached"] = True
                    return self._json(200, previous)
                d = dossier_mod.build(row, self._dossier_root(), self._dossier_client(),
                                      previous=previous)
                st.save_dossier(uid, d)
                d = st.get_dossier(uid) or d          # porte fetched_at
                log.info("Dossier %s : %d pièce(s), %s", row["number"],
                         sum(1 for f in d.get("files", []) if f.get("stored")),
                         "complet" if d.get("ok") else "incomplet")
                d["cached"] = False
                return self._json(200, d)
            except Exception as e:  # noqa: BLE001
                log.exception("Récupération du dossier")
                return self._json(500, {"error": str(e)})
            finally:
                st.close()

        # --- Prix marché ------------------------------------------------
        if path.startswith("/api/market/"):
            st = self._store()
            try:
                return self._market(path[len("/api/market/"):], body, st)
            except SolverMissing as e:
                return self._json(503, {"error": str(e)})
            except Exception as e:  # noqa: BLE001
                log.exception("Prix marché : %s", path)
                return self._json(500, {"error": str(e)})
            finally:
                st.close()

        if path == "/api/refresh":
            if not self.scan_lock.acquire(blocking=False):
                return self._json(409, {"error": "une analyse est déjà en cours"})
            try:
                return self._json(200, self._scan())
            except Exception as e:  # noqa: BLE001
                log.exception("Analyse depuis l'interface web")
                return self._json(500, {"error": str(e)})
            finally:
                self.scan_lock.release()

        return self._json(404, {"error": "introuvable"})

    # ------------------------------------------------------------- analyse
    def _scan(self) -> dict:
        from .client import TunepsClient
        from .matcher import default_matcher

        cfg = self.cfg
        client = TunepsClient(timeout=cfg.request_timeout, verify_ssl=cfg.verify_ssl,
                              ca_cache=cfg.db_path.parent / "tuneps-ca.pem")
        matcher = default_matcher({
            "fuzzy": cfg.fuzzy, "fuzzy_threshold": cfg.fuzzy_threshold,
            "extra_keywords": cfg.extra_keywords, "extra_exclusions": cfg.extra_exclusions,
        })
        st = self._store()
        run_id = st.start_run("web")
        try:
            notices = client.recent(months_back=cfg.months_back)
            matched = new_hits = 0
            for n in notices:
                res = matcher.match(*n.titles)
                if not res.matched:
                    continue
                matched += 1
                if st.record(n, res.confidence, res.score, res.terms):
                    new_hits += 1
            st.end_run(run_id, len(notices), matched, new_hits, ok=True, detail="interface web")
            log.info("Analyse web : %d avis, %d correspondances, %d nouveautés",
                     len(notices), matched, new_hits)
        except Exception as e:
            st.end_run(run_id, 0, 0, 0, ok=False, detail=str(e))
            st.close()
            raise
        # Dossiers des avis ouverts : borné dans le temps, et jamais une cause
        # d'échec de l'analyse elle-même, déjà enregistrée ci-dessus.
        got = {"fetched": 0}
        try:
            got = dossier_mod.prefetch(st, self._dossier_root(),
                                       dossier_mod.DossierClient(client=client), budget_s=60)
        except Exception:  # noqa: BLE001
            log.exception("Dossiers après l'analyse web")
        finally:
            st.close()
        return {"scanned": len(notices), "matched": matched, "new_hits": new_hits,
                "dossiers": got.get("fetched", 0)}


def lan_addresses() -> list[str]:
    """Adresses IPv4 de cette machine sur le réseau local, la principale d'abord."""
    found: list[str] = []
    # L'adresse par laquelle on sortirait vers Internet : c'est celle du bon
    # réseau quand la machine a plusieurs interfaces. Aucun paquet n'est émis,
    # connect() sur UDP ne fait que choisir une route.
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("192.0.2.1", 9))          # TEST-NET-1, jamais routé
        found.append(s.getsockname()[0])
    except OSError:
        pass
    finally:
        s.close()
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            if ip not in found and not ip.startswith("127."):
                found.append(ip)
    except OSError:
        pass
    return found


def serve(cfg, host: str = "127.0.0.1", port: int = 8765, open_browser: bool = True) -> None:
    public = (getattr(cfg, "web_public_host", "") or "").strip()
    password = getattr(cfg, "web_password", "") or ""

    # Publier sur un domaine sans mot de passe n'est jamais un choix délibéré :
    # c'est un oubli. On refuse avant toute autre chose — avant de toucher à
    # l'état global, avant d'ouvrir le port.
    if public and not password:
        raise SystemExit(
            f"Refus de démarrer : web.public_hostname vaut « {public} » mais aucun\n"
            "mot de passe n'est défini. Ajoutez WEB_PASSWORD=... dans .env,\n"
            "ou retirez public_hostname si le service n'est plus publié."
        )

    Handler.cfg = cfg
    if not PAGE.exists():
        raise FileNotFoundError(f"Page introuvable : {PAGE}")

    httpd = ThreadingHTTPServer((host, port), Handler)
    bound_port = httpd.server_address[1]
    exposed = host not in ("127.0.0.1", "localhost", "::1")
    local_url = f"http://127.0.0.1:{bound_port}/"

    if public:
        print(f"Interface publiée : https://{public}/")
        print(f"                    (tunnel Cloudflare -> 127.0.0.1:{bound_port})")
        print("Mot de passe demandé à l'ouverture (WEB_PASSWORD).")
    if exposed:
        if not public:
            print(f"Interface : {local_url}   (cette machine)")
        for ip in lan_addresses():
            print(f"            http://{ip}:{bound_port}/   (depuis les autres postes)")
        if password:
            if not public:
                print("Mot de passe demandé à l'ouverture (WEB_PASSWORD).")
        else:
            print()
            print("  /!\\  Ouvert à tout le réseau local, SANS mot de passe :")
            print("       n'importe quel appareil connecté au même Wi-Fi peut lire")
            print("       la liste et cocher « soumis » ou « écarté ».")
            print("       Pour exiger un mot de passe : WEB_PASSWORD=... dans .env")
        print()
        print("  Ne redirigez jamais ce port depuis votre box. Pour un accès")
        print("  depuis l'extérieur, passez par un tunnel Cloudflare : le port")
        print("  reste fermé et le chiffrement est assuré de bout en bout.")
    elif not public:
        print(f"Interface locale : {local_url}")
    print("Ctrl-C pour arrêter.")
    if open_browser:
        threading.Timer(0.6, lambda: webbrowser.open(local_url)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nArrêt.")
    finally:
        httpd.server_close()
