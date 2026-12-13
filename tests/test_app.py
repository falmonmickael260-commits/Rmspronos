"""Tests Flask hors ligne, avec une base neuve par scénario."""

import gzip
import json
import os
import secrets
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch
from xml.etree import ElementTree


class ApplicationTests(unittest.TestCase):
    def setUp(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        database = str(folder / "comptes.db")
        self.enterContext(patch.dict(os.environ, dict(
            DATABASE=database, NEWS_DB=str(folder / "news.db"), NEWS_AUTO="0",
            SITE_URL="", HTTPS="0", SECRET_KEY=secrets.token_hex(32),
        )))
        import app

        self.site = app
        self.enterContext(patch.dict(app.app.config, DATABASE=database, TESTING=True))
        with app.app.app_context(), app.db():
            app.init_db()
            app.db().executemany("INSERT INTO users(id,email,admin,end) VALUES(?,?,?,?)", [
                (1, "admin@example.test", 1, 0), (2, "actif@example.test", 0, int(time.time()) + 3600),
                (3, "inactif@example.test", 0, 0),
            ])
        self.admin = self.client(1)
        self.member = self.client(2)
        self.guest = self.client()
        self.form = dict(sport="Tennis", cat="Paris fun", title="Titre du test",
                         kick="2026-03-29T04:30", body="Analyse réservée", odds="1,85")

    def client(self, uid=None):
        c = self.site.app.test_client()
        with c.session_transaction() as s:
            s.update(uid=uid, token=secrets.token_hex(24))
            s.permanent = bool(uid)
        return c

    def post(self, client, path, **form):
        with client.session_transaction() as s:
            form["token"] = s["token"]
        return client.post(path, data=form)

    def query(self, sql, *args):
        with self.site.app.app_context(), self.site.db():
            return self.site.q(sql, *args).fetchall()

    def test_migration(self):
        self.site.app.config["DATABASE"] = str(Path(os.environ["DATABASE"]).with_name("ancien.db"))
        with self.site.app.app_context(), self.site.db():
            self.site.q("CREATE TABLE posts(id INTEGER PRIMARY KEY, sport, cat, title, kick, body, author, result)")
            self.site.q("INSERT INTO posts(id,title) VALUES(1,'Archives')")
            self.site.db().commit()
            self.site.init_db()
            self.site.init_db()
            row = self.site.q("SELECT title,draft,version FROM posts").fetchone()
            self.assertEqual(tuple(row), ("Archives", 0, 0))

    def test_cache(self):
        path = self.site.asset("style.css")
        with patch.object(self.site, "db", side_effect=AssertionError("Accès SQL superflu")):
            plain = self.member.get(path)
            encoded = self.member.get(path, headers={"Accept-Encoding": "gzip"})
            self.assertEqual(gzip.decompress(encoded.data), plain.data)
            plain.close()
            self.assertIn("immutable", encoded.headers["Cache-Control"])
            self.assertNotIn("Set-Cookie", encoded.headers)
            conditional = self.member.get(path, headers={
                "Accept-Encoding": "gzip", "If-None-Match": encoded.headers["ETag"],
            })
            self.assertEqual(conditional.status_code, 304)
            self.assertIn("Accept-Encoding", conditional.vary)

    def test_indexation(self):
        base = "https://sport.example"
        with patch.dict(self.site.app.config, SITE_URL=base):
            page = self.member.get("/actualites?sport=Foot", headers={"Host": "autre.example"})
            self.assertIn('rel="canonical" href="' + base + '/actualites"', page.text)
            xml = self.member.get("/sitemap.xml")
            self.assertNotIn("Set-Cookie", xml.headers)
            locations = {e.text for e in ElementTree.fromstring(xml.data).iterfind(".//{*}loc")}
            self.assertEqual(locations, {base + p for p in ("/", "/actualites", "/abonnements", "/rubriques")})
            self.assertIn(base + "/sitemap.xml", self.guest.get("/robots.txt").text)
        self.assertIn("noindex", self.member.get("/compte").headers["X-Robots-Tag"])
        self.assertIn("no-store", page.headers["Cache-Control"])
        for value in ("https://user@site.test", "http://sport.example", "https://site.test/a"):
            with self.assertRaises(ValueError):
                self.site.validate_site_url(value)

    def test_actualites(self):
        articles = json.loads(self.site.news.SEED.read_text(encoding="utf-8"))
        with patch.object(self.site.news, "get_news", return_value=articles):
            for sport in self.site.sports:
                html = self.guest.get("/actualites?sport=" + sport).text
                for item in articles:
                    self.assertEqual(item["url"] in html, item["sport"] == sport)
        self.assertEqual(self.guest.get("/actualites?sport=Autre").status_code, 404)

    def test_moderation(self):
        path = "/admin/actualites/7"
        self.assertEqual(self.post(self.member, path, action="reject").status_code, 403)
        self.assertEqual(self.admin.post(path, data={"action": "approve"}).status_code, 403)
        with patch.object(self.site.news, "approve") as approve:
            args = ("Titre à vérifier", "Résumé original à relire avant la publication.", "2026-01-02")
            result = self.post(self.admin, path, action="approve", title=args[0], summary=args[1], date=args[2])
            self.assertEqual(result.location, "/admin?view=news")
            approve.assert_called_once_with(7, *args)
            approve.side_effect = ValueError("Titre à vérifier")
            self.assertEqual(self.post(self.admin, path, action="approve").status_code, 400)
        with patch.object(self.site.news, "reject") as reject:
            self.post(self.admin, path, action="reject")
            reject.assert_called_once_with(7)

    def test_session(self):
        form = dict(email="nouveau@example.test", pw=secrets.token_urlsafe(24))
        self.assertEqual(self.post(self.guest, "/inscription", **form).status_code, 400)
        self.assertEqual(self.post(self.guest, "/inscription", adult="on", **form).location, "/compte")
        previous = self.guest.get_cookie("session").value
        self.post(self.guest, "/compte")
        self.guest.set_cookie("session", previous)
        self.assertEqual(self.guest.get("/compte").location, "/connexion")
        self.assertEqual(self.post(self.guest, "/connexion", **form).location, "/compte")

    def test_errors(self):
        self.assertIn("Page introuvable", self.guest.get("/absente").text)
        self.assertIn("GET", self.guest.post("/rubriques").headers["Allow"])
        self.assertEqual(self.member.post("/bankroll", data={"token": "é"}).status_code, 403)
        self.assertEqual(self.post(self.member, "/bankroll", balance="0" * 33000).status_code, 413)
        for _ in range(15):
            self.query("INSERT INTO attempts VALUES(?,?)", "127.0.0.1", int(time.time()))
        limited = self.post(self.guest, "/connexion", email="test@example.test", pw="x")
        self.assertEqual(limited.status_code, 429)
        self.assertGreater(int(limited.headers["Retry-After"]), 0)

    def test_access(self):
        inactive = self.client(3)
        self.post(inactive, "/abonnements", plan="3")
        self.assertEqual(inactive.get("/pronostics").location, "/abonnements")
        self.post(self.admin, "/admin", member="3", months="3")
        self.assertEqual(inactive.get("/pronostics").status_code, 200)
        self.post(self.admin, "/admin", member="3", months="0")
        self.assertEqual(inactive.get("/pronostics").location, "/abonnements")
        self.assertEqual(self.post(inactive, "/suivi/1", action="remove").status_code, 403)

    def test_drafts_and_conflict(self):
        invalid = dict(self.form, kick="2026-03-29T02:30")
        self.assertEqual(self.post(self.admin, "/admin", **invalid).status_code, 400)
        self.post(self.admin, "/admin", action="draft", public="on", **self.form)
        self.assertNotIn(self.form["body"], self.member.get("/pronostics").text)
        self.post(self.admin, "/admin", edit="1", version="0", **self.form)
        conflict = self.post(self.admin, "/admin", edit="1", version="0", public="on", **self.form)
        self.assertEqual(conflict.location, "/admin?edit=1")
        self.assertIn(self.form["body"], self.member.get("/pronostics/fun?sport=Tennis").text)
        self.assertNotIn(self.form["body"], self.member.get("/pronostics/safe").text)
        self.assertEqual(self.query("SELECT count(*) FROM public_posts")[0][0], 0)

    def test_concurrent_reservations(self):
        self.post(self.member, "/bankroll", balance="100")
        for _ in range(2):
            self.post(self.admin, "/admin", **self.form)

        def reserve(pid):
            client = self.client(2)
            return self.post(client, f"/suivi/{pid}", stake="60", price="1,85").status_code

        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(list(pool.map(reserve, (1, 2))), [302, 302])
        rows = self.query("SELECT post FROM tracked")
        self.assertEqual(len(rows), 1)
        pid = rows[0][0]
        self.post(self.admin, "/admin", post=pid, version=0, result="Gagné")
        with self.site.app.app_context():
            self.assertEqual(self.site.ledger(2)["profit"], 5100)
        self.post(self.member, f"/suivi/{pid}", action="status", status="Perdu")
        with self.site.app.app_context():
            self.assertEqual(self.site.ledger(2)["profit"], -6000)
        self.post(self.member, "/bankroll", remove="1")
        self.assertFalse(self.query("SELECT * FROM tracked"))
