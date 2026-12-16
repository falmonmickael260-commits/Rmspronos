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
        self.enterContext(patch.dict(os.environ, BREVO_API_KEY="test-only", MAIL_FROM="rms@example.test"))
        self._send_real = app.verification.send
        self.sender = self.enterContext(patch.object(app.verification, "send", return_value=True))
        self.enterContext(patch.dict(app.app.config, DATABASE=database, TESTING=True, SITE_URL="https://rms.example.test"))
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
            s.update(uid=uid, token=secrets.token_hex(24), admin_at_login=uid == 1)
            s.permanent = bool(uid)
        return c

    def post(self, client, path, **form):
        with client.session_transaction() as s:
            form["token"] = s["token"]
        return client.post(path, data=form)

    def query(self, sql, *args):
        with self.site.app.app_context(), self.site.db():
            return self.site.q(sql, *args).fetchall()

    def photo(self, client=None, **extra):
        from io import BytesIO
        from PIL import Image
        data = BytesIO()
        Image.new("RGB",(300,450),"white").save(data,"JPEG",comment=b"SECRET")
        data.seek(0)
        form = dict(photo=(data,"test.jpg"), sport="Tennis", result="Gagné", odds="1,57")
        form.update(extra)
        return self.post(client or self.member, "/tickets", **form)

    def test_ticket_private_and_delete(self):
        from io import BytesIO
        from PIL import Image
        self.assertEqual(self.photo(masks="[[0,0,0.5,0.5]]").status_code,302)
        key = self.query("SELECT id FROM tickets")[0][0]
        path = "/tickets/"+key
        self.assertNotIn(key,self.guest.get("/").text)
        self.assertNotIn(key,self.admin.get("/admin?view=tickets").text)
        for size in ("/photo","/thumb"):
            for outsider in (self.guest,self.admin,self.client(3)):
                self.assertEqual(outsider.get(path+size).status_code,404)
            photo = self.member.get(path+size)
            self.assertEqual(photo.mimetype,"image/webp")
            self.assertIn("no-store",photo.headers["Cache-Control"])
            self.assertNotIn(b"SECRET",photo.data)
            self.assertLess(max(Image.open(BytesIO(photo.data)).getpixel((20,20))),30)
        self.assertEqual(self.post(self.client(3),path,action="delete",version="0").status_code,404)
        self.query("UPDATE users SET end=0 WHERE id=2")
        self.assertEqual(self.photo().status_code,403)
        self.post(self.member,path,version=0,action="delete")
        self.assertEqual(self.member.get(path+"/photo").status_code,404)

    def test_ticket_consent_moderation_and_retraction(self):
        self.post(self.admin,"/admin",**self.form)
        self.photo(share="yes",checked="on",post="1")
        key = self.query("SELECT id FROM tickets")[0][0]
        path = "/tickets/"+key
        self.assertEqual(self.guest.get(path+"/photo").status_code,404)
        self.assertEqual(self.admin.get(path+"/photo").status_code,200)
        self.assertEqual(self.post(self.member,path,action="approve",version=0,checked=1).status_code,403)
        self.assertEqual(self.admin.post(path,data=dict(action="approve")).status_code,403)
        self.assertEqual(self.post(self.admin,path,action="approve",version=0).status_code,400)
        self.post(self.admin,path,action="approve",version=0,checked=1,featured=1,masks="[[0,0,0.4,0.4]]")
        home = self.guest.get("/").text
        self.assertIn(key,home)
        self.assertNotIn(self.form["title"],home)
        self.assertNotIn("actif@example.test",home)
        self.assertEqual(self.guest.get(path+"/thumb").status_code,200)
        self.assertEqual(self.query("SELECT featured FROM tickets")[0][0],1)
        self.post(self.admin,path,action="feature",version=1)
        self.post(self.member,path,action="withdraw",version=0)  # profil ouvert avant la validation
        self.post(self.admin,path,action="approve",version=0,checked=1)
        self.assertEqual(self.guest.get(path+"/photo").status_code,404)
        self.assertEqual(self.admin.get(path+"/thumb").status_code,404)
        self.post(self.member,path,action="share",version=3,checked=1)
        self.post(self.admin,path,action="reject",version=4)
        self.assertEqual(self.query("SELECT state FROM tickets")[0][0],"rejected")
        self.assertEqual(self.guest.get(path+"/photo").status_code,404)
        self.assertEqual(self.member.get(path+"/photo").status_code,200)

    def test_ticket_upload_limits(self):
        from io import BytesIO
        self.assertEqual(self.photo(self.guest).status_code,403)
        self.assertEqual(self.photo(share="yes").status_code,400)
        self.assertEqual(self.photo(share="yes",checked=1,result="Perdu").status_code,400)
        self.assertEqual(self.photo(masks="[[0,0,3,1]]").status_code,400)
        oversize = self.photo(photo=(BytesIO(b"X"*8500000),"photo.jpg"))
        self.assertEqual(oversize.status_code,413)
        oversize.request.environ["wsgi.input"].close()
        self.photo(photo=(BytesIO(b"<svg></svg>"),"photo.jpg"))
        self.photo(post="29")
        self.assertFalse(self.query("SELECT id FROM tickets"))
        self.photo(self.admin,share="yes",checked=1)
        key=self.query("SELECT id FROM tickets")[0][0]
        self.assertEqual(self.guest.get("/tickets/"+key+"/thumb").status_code,200)

    def test_snapshot_existing_site(self):
        import sqlite3
        from contextlib import closing
        path = Path(os.environ["DATABASE"]).with_name("v5.db")
        with closing(sqlite3.connect(path)) as old, old:
            old.execute("CREATE TABLE users(id INTEGER PRIMARY KEY,email TEXT,admin INTEGER,end INTEGER,plan INTEGER)")
            old.execute("INSERT INTO users VALUES (7,'test@example.test',0,0,0)")
        with patch.dict(os.environ, RAILWAY_PROJECT_ID="test"), patch.dict(self.site.app.config,DATABASE=str(path)):
            with self.site.app.app_context():
                self.site.init_db()
                self.site.init_db()
                self.assertEqual(self.site.q("SELECT id FROM users").fetchone()[0],7)
        with closing(sqlite3.connect(path.with_suffix(".db.before-tickets"))) as copy:
            self.assertEqual(copy.execute("SELECT id FROM users").fetchone()[0],7)
            self.assertIsNone(copy.execute("SELECT name FROM sqlite_master WHERE name='tickets'").fetchone())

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

    def test_public_news_fragment(self):
        for suffix in ("", "?accueil=1", "?sport=Basket"):
            path="/actualites/fil" + suffix
            res=self.guest.get(path)
            self.assertEqual(res.status_code,200)
            self.assertIn("data-news-list",res.text)
            self.assertNotIn('name="token"',res.text)
            self.assertNotIn("Set-Cookie",res.headers)
            self.assertEqual(self.guest.get(path,headers={"If-None-Match":res.headers["ETag"]}).status_code,304)
            if "accueil" in suffix:
                self.assertEqual(res.text.count('class="story '),4)
                for sport in self.site.sports:
                    self.assertEqual(res.text.count(f"<b>{sport}</b>"),1)
            if "Basket" in suffix:
                self.assertNotIn("<b>Foot</b>",res.text)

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

    def signup_link(self, email):
        self.sender.reset_mock()
        response = self.post(self.guest, "/inscription", adult="on", email=email)
        self.assertEqual(response.location, "/inscription/demande")
        self.assertFalse(self.query("SELECT id FROM users WHERE email=?", email))
        recipient, link = self.sender.call_args.args
        self.assertEqual(recipient, email)
        self.assertTrue(link.startswith("https://rms.example.test/verification#"))
        self.assertNotIn(link.split("#")[1], self.query("SELECT digest FROM registrations WHERE email=?", email)[0][0])
        return link

    def open_link(self, client, link):
        self.assertEqual(self.post(client, "/verification", key=link).location, "/inscription/profil")
        return client.get("/inscription/profil")

    def test_invitation(self):
        email = "testeur@example.test"
        code = secrets.token_hex(12).upper()
        digest = self.site.verification.fingerprint(email + "\0" + code)
        now = int(time.time())
        form = dict(email=email, invite=code.lower(), adult="on", pw=secrets.token_hex(4)[:7], admin="1")
        self.assertIn('minlength="7"', self.guest.get("/invitation").text)
        with patch.dict(os.environ, RMS_TEAM_INVITES=f"{now-1}:{digest}"):
            self.assertEqual(self.post(self.guest, "/invitation", **form).status_code,403)
        with patch.dict(os.environ, RMS_TEAM_INVITES=f"{now+60}:{digest}"):
            for key, value, status in [("email","other@example.test",403), ("invite","invalid",403),
                                       ("adult","",400),("pw","123456",400)]:
                self.assertEqual(self.post(self.guest,"/invitation",**{**form,key:value}).status_code,status)
            self.assertEqual(self.post(self.guest,"/invitation",**form).location,"/admin")
            self.assertEqual(self.guest.get("/pronostics").status_code,200)
            self.assertEqual(self.guest.get("/admin").status_code,200)
            user = self.query("SELECT * FROM users WHERE email=?",email)[0]
            self.assertEqual(user["admin"],1)
            self.assertFalse(self.query("SELECT * FROM verified_emails"))
            self.assertEqual(self.post(self.client(),"/invitation",**form).location,"/connexion")
            self.assertEqual(self.query("SELECT end FROM users WHERE email=?",email)[0][0],user["end"])
            self.assertEqual(self.query("SELECT count(*) FROM team_invitations")[0][0],1)
            self.query("UPDATE team_invitations SET activated=1")
            self.assertEqual(self.guest.get("/admin").status_code,200)
            self.assertEqual(self.guest.get("/pronostics").status_code,200)
            self.assertEqual(self.guest.get("/compte").status_code,200)
            self.sender.assert_not_called()

    def test_invitation_existing_profile(self):
        email = "testeur@example.test"
        code = secrets.token_hex(12).upper()
        password = secrets.token_hex(5)[:7]
        self.open_link(self.guest, self.signup_link(email))
        self.assertEqual(self.post(self.guest, "/inscription/profil",adult="on",pw=password).location,"/compte")
        self.assertEqual(self.guest.get("/admin").status_code,403)
        digest = self.site.verification.fingerprint(email + "\0" + code)
        form = dict(email=email, invite=code, adult="on", pw=secrets.token_hex(10))
        with patch.dict(os.environ, RMS_TEAM_INVITES=f"{int(time.time())+60}:{digest}"):
            self.assertEqual(self.post(self.client(), "/invitation", **form).status_code,403)
            self.assertEqual(self.query("SELECT end FROM users WHERE email=?",email)[0][0],0)
            form["pw"] = password
            invited = self.client()
            self.assertEqual(self.post(invited, "/invitation", **form).location,"/admin")
            self.assertEqual(self.guest.get("/admin").status_code,403)
            self.assertEqual(invited.get("/admin").status_code,200)
            self.assertEqual(self.query("SELECT count(*) FROM team_invitations")[0][0],1)

    def test_admin_minimum(self):
        email = "new-admin@example.test"
        password = secrets.token_hex(5)[:7]
        with self.site.app.app_context(), patch("builtins.input",return_value=email), patch("builtins.print"), \
                patch("getpass.getpass",side_effect=[password[:6],password]):
            with self.assertRaises(SystemExit):
                self.site.create_admin()
            self.site.create_admin()
        self.assertEqual(self.post(self.guest,"/connexion",email=email,pw=password).location,"/admin")

    def test_email_required(self):
        email = "profil@example.test"
        link = self.signup_link(email)
        self.assertEqual(self.post(self.guest, "/inscription/profil", pw=secrets.token_urlsafe(24)).location, "/inscription")
        self.assertEqual(self.open_link(self.guest, "a"*43).location, "/inscription")
        self.assertEqual(self.open_link(self.guest, link).status_code, 200)
        other = self.client()
        self.assertIn(email, self.open_link(other, link).text)
        self.assertEqual(self.post(other, "/inscription/profil", pw="short", adult="on").status_code, 400)
        form = dict(pw=secrets.token_urlsafe(24), adult="on", admin="1",email="other@example.test")
        self.assertEqual(self.post(other, "/inscription/profil", **form).location, "/compte")
        self.assertEqual(self.post(self.guest, "/inscription/profil", **form).location, "/inscription")
        self.assertEqual(self.open_link(self.guest, link).location, "/inscription")
        self.assertEqual(tuple(self.query("SELECT email,admin FROM users JOIN verified_emails ON users.id=uid")[0]), (email,0))
        self.assertEqual(self.guest.get("/compte").location, "/connexion")

    def test_email_resend(self):
        email = "autre@example.test"
        link = self.signup_link(email)
        self.post(self.guest, "/inscription", adult="on", email=email)
        self.sender.assert_called_once()
        self.query("UPDATE registrations SET last_try=last_try-61")
        new_link = self.signup_link(email)
        self.assertNotEqual(new_link, link)
        self.assertEqual(self.open_link(self.guest, link).location, "/inscription")
        self.query("UPDATE registrations SET sent=sent-3601")
        self.assertEqual(self.open_link(self.guest, new_link).location, "/inscription")
        self.post(self.guest, "/inscription", adult="on", email="actif@example.test")
        self.sender.assert_called_once()

    def test_unavailable_email_queue(self):
        with patch.dict(os.environ, BREVO_API_KEY=""):
            self.assertIn("Préinscriptions", self.guest.get("/inscription").text)
            self.post(self.guest, "/inscription", adult="on", email="attente@example.test")
            self.post(self.guest, "/inscription", adult="on", email="expire@example.test")
            self.assertIn("48 heures", self.guest.get("/inscription/demande").text)
            self.sender.assert_not_called()
        self.query("UPDATE registrations SET created=created-172805 WHERE email='expire@example.test'")
        self.query("UPDATE registrations SET created=created-20")
        with self.site.app.app_context():
            self.site.verification.process_queue(self.site.db())
            self.site.verification.process_queue(self.site.db())
        self.sender.assert_called_once()
        self.assertEqual(self.sender.call_args.args[0], "attente@example.test")
        self.assertEqual(len(self.query("SELECT * FROM registrations")), 1)
        self.assertEqual(len(self.query("SELECT * FROM users")), 3)

    def test_failed_email(self):
        self.sender.return_value = False
        for address in ("a@b", "a@b.com,c@d.com", "a@b.com\nBcc:x@y.fr"):
            self.assertEqual(self.post(self.guest, "/inscription", adult="on",email=address).status_code,400)
        self.sender.assert_not_called()
        self.post(self.guest, "/inscription", adult="on", email="absent@example.test")
        self.assertIn("retardé",self.guest.get("/inscription/demande").text)
        self.assertIsNone(self.query("SELECT digest FROM registrations")[0][0])
        self.assertEqual(len(self.query("SELECT * FROM users")), 3)

    def test_brevo(self):
        with patch("http.client.HTTPSConnection") as https:
            connection = https.return_value
            connection.getresponse.return_value.status = 201
            with self.site.app.app_context():
                self.assertTrue(self._send_real("test@example.test", "https://rms.example.test/verification#example"))
            https.assert_called_once_with("api.brevo.com", timeout=8)
            data = json.loads(connection.request.call_args.args[2])
            self.assertIn("verification#example",data["htmlContent"])
            self.assertEqual(data["to"],[dict(email="test@example.test")])
            self.assertNotIn("test-only",str(data))

    def test_session(self):
        form = dict(email="nouveau@example.test", pw=secrets.token_urlsafe(24))
        self.assertEqual(self.post(self.guest, "/inscription", **form).status_code, 400)
        self.open_link(self.guest,self.signup_link(form["email"]))
        self.assertEqual(self.post(self.guest, "/inscription/profil", adult="on", **form).location, "/compte")
        previous = self.guest.get_cookie("session").value
        self.post(self.guest, "/compte")
        self.guest.set_cookie("session", previous)
        self.assertEqual(self.guest.get("/compte").location, "/connexion")
        self.assertEqual(self.post(self.guest, "/connexion", **form).location, "/compte")

    def test_free_profile(self):
        form = dict(email="nouvelle@example.test", pw=secrets.token_urlsafe(24), adult="on")
        self.assertEqual(self.post(self.guest, "/compte/profil", nickname="Test").status_code,403)
        self.open_link(self.guest,self.signup_link(form["email"]))
        self.assertEqual(self.post(self.guest, "/inscription/profil", nickname="a"*25, **form).status_code,400)
        self.assertEqual(self.post(self.guest, "/inscription/profil", nickname="Alex", **form).location,"/compte")
        self.assertIn("Alex", self.guest.get("/compte").text)
        self.assertEqual(tuple(self.query("SELECT admin,plan,end FROM users WHERE email=?",form["email"])[0]),(0,0,0))
        self.assertEqual(self.guest.get("/pronostics").location, "/abonnements")
        self.assertEqual(self.guest.get("/admin").status_code,403)
        self.post(self.guest,"/compte/profil",nickname="Test <b>Profil</b>",admin="1",end="9999999999")
        self.assertIn("Test &lt;b&gt;Profil&lt;/b&gt;",self.guest.get("/compte").text)
        self.assertEqual(self.guest.get("/admin").status_code,403)
        self.assertNotIn("Test &lt;b&gt;Profil", self.member.get("/compte").text)
        self.post(self.guest,"/compte")
        self.guest.get("/connexion")
        self.assertEqual(self.post(self.guest,"/connexion",**form).location,"/compte")
        self.assertIn("Test &lt;b&gt;Profil&lt;/b&gt;",self.guest.get("/compte").text)
        self.post(self.guest,"/compte/profil",nickname="")
        self.assertNotIn("Test &lt;b&gt;Profil", self.guest.get("/compte").text)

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
