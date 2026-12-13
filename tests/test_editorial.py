import os
import re
import tempfile
import time
import unittest
from datetime import date

_test_dir = tempfile.TemporaryDirectory()
os.environ["DATABASE"] = os.path.join(_test_dir.name, "test.sqlite")
from app import app, db, q
from editorial import feature_stories, get_stories


class EditorialTest(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()
        self.editorial_day = date(2026, 12, 13)

    def test_collection(self):
        stories = get_stories(date.max)
        self.assertGreaterEqual(len(stories), 4)
        self.assertEqual(len({s["url"] for s in stories}), len(stories))
        self.assertEqual({s["sport"] for s in feature_stories(self.editorial_day)},
                         {"Basket", "Foot", "Hockey", "Tennis"})
        self.assertEqual([s["date"] for s in stories],
                         sorted((s["date"] for s in stories), reverse=True))
        self.assertFalse(get_stories(date(2026, 12, 1)))
        self.assertTrue(all(s["sport"] == "Tennis"
                            for s in get_stories(self.editorial_day, "Tennis")))

    def test_public_views(self):
        for path in ("/", "/actualites", "/rubriques", "/abonnements",
                     "/connexion", "/inscription"):
            with self.subTest(path=path):
                res = self.client.get(path)
                self.assertEqual(res.status_code, 200)
                self.assertIn(b'aria-label="Navigation principale"', res.data)
                self.assertIn(b"default-src 'self'", res.headers["Content-Security-Policy"].encode())
        self.assertEqual(self.client.get("/actualites?sport=inconnu").status_code, 404)
        self.assertNotIn(b"noindex", self.client.get("/actualites").data)
        res = self.client.get("/actualites?sport=Hockey")
        self.assertNotIn(b'data-discipline="Tennis"', res.data)
        self.assertIn(b'aria-current="page">Hockey', res.data)

    def test_guest_and_vip_permissions(self):
        with app.app_context():
            public_id = q("insert into posts(sport,cat,title,kick,body,author) "
                          "values(0,0,'Exemple public','2026-12-14T20:45','Analyse publique',0)").lastrowid
            q("insert into public_posts(post) values(?)", public_id)
            q("insert into posts(sport,cat,title,kick,body,author) "
              "values(0,0,'Exemple réservé','2026-12-14T20:45','Analyse privée',0)")
            member_id = q("insert into users(email,pw,admin,end) values(?,?,0,?)",
                          "vip-editorial@example.invalid", "", int(time.time()) + 3600).lastrowid
            db().commit()
        content = self.client.get("/").get_data(as_text=True)
        self.assertIn("Analyse publique", content)
        self.assertNotIn("Analyse privée", content)
        self.assertIn("/abonnements", self.client.get("/pronostics").location)
        self.assertEqual(self.client.get("/admin").status_code, 403)
        with self.client.session_transaction() as sess:
            sess["uid"] = member_id
        self.assertIn("Analyse privée", self.client.get("/pronostics").get_data(as_text=True))
        self.assertIn("noindex", self.client.get("/compte").get_data(as_text=True))

    def test_account_and_subscription_request(self):
        page = self.client.get("/inscription").get_data(as_text=True)
        token = re.search(r'name=token value="([^"]+)"', page)[1]
        r = self.client.post("/inscription", data={
            "email": "new-editorial@example.invalid", "pw": "Test-local-2026-password",
            "adult": "on", "token": token,
        })
        self.assertEqual(r.location, "/compte")
        page = self.client.get("/abonnements").get_data(as_text=True)
        token = re.search(r'name=token value="([^"]+)"', page)[1]
        r = self.client.post("/abonnements", data={"plan": "1", "token": token})
        self.assertEqual(r.location, "/compte")
        self.assertIn("Demande de 1 mois", self.client.get("/compte").get_data(as_text=True))
        self.assertIn("/abonnements", self.client.get("/pronostics").location)


if __name__ == "__main__":
    unittest.main()
