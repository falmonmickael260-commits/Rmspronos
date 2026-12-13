"""Tests de veille sans réseau ni accès à la base de production."""

import json
import os
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
from xml.sax.saxutils import escape

import news


def rss(*items, language="fr"):
    body = "".join(
        f"<item><title>{escape(title)}</title><link>{escape(url)}</link>"
        "<pubDate>Sat, 12 Dec 2026 23:30:00 +0000</pubDate>"
        "<description>Ce texte tiers ne doit jamais être repris.</description></item>"
        for title, url in items
    )
    return f"<rss><channel><language>{language}</language>{body}</channel></rss>".encode()


class NewsTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.cache = self.root / "news.db"
        self.enterContext(patch.dict(os.environ, NEWS_AUTO="0", NEWS_DB=str(self.cache), NEWS_FEEDS=""))
        self.articles = json.loads(news.SEED.read_text("utf-8"))
        self.first = self.articles[0]
        self.sample = (self.first["title"], self.first["url"])
        self.seed = self.root / "selection.json"
        self.seed.write_text("[]", encoding="utf-8")
        self.enterContext(patch.object(news, "SEED", self.seed))
        self.download = self.enterContext(patch.object(news, "_download", return_value=rss(self.sample)))

    def test_seed_integrity_and_offline_fallback(self):
        self.seed.write_text(json.dumps(self.articles + self.articles + [None]), encoding="utf-8")
        self.cache.write_bytes(b"corrupt")
        with self.assertLogs("news", level="WARNING"):
            items = news.get_news()
        self.assertEqual(items, self.articles)
        self.assertEqual({i["sport"] for i in items}, set(news.SPORTS))
        self.assertEqual([i["date"] for i in items], sorted((i["date"] for i in items), reverse=True))
        self.download.assert_not_called()

    def test_deduplication_by_title_url_and_seed(self):
        title, url = self.sample
        self.download.return_value = rss(
            self.sample, (title + " !", url + "/b"), (title + " à Paris", url + "?utm_source=test#part"))
        self.assertEqual(news.refresh(), 1)
        self.assertEqual(news.refresh(), 0)
        self.download.assert_called_once_with(news.GAL)
        self.assertEqual(news.get_news(), [])
        draft, = news.get_drafts()
        self.assertEqual((draft["summary"], draft["date"]), ("", ""))
        self.seed.write_text(json.dumps([self.first]), encoding="utf-8")
        with self.assertRaises(ValueError):
            news.approve(draft["id"], title, self.first["summary"], self.first["date"])
        news.reject(draft["id"])
        self.assertEqual(news.get_drafts(), [])
        with patch.object(news, "INTERVAL", 0):
            self.assertEqual(news.refresh(), 0)

    def test_publication_requires_validation_and_survives_failure(self):
        news.refresh()
        draft, = news.get_drafts()
        title, summary, day = (self.first[k] for k in ("title", "summary", "date"))
        for values in [
            (title, "", day), (title, summary, ""), (title, summary, "2999-01-01"),
            (title, summary, "2024-02-31"), ("<script>test</script>", summary, day),
            (title, "This article should be written in French before publication.", day),
            (title, "Ce nouvel article sur le rugby concerne une autre discipline.", day),
        ]:
            with self.assertRaises(ValueError):
                news.approve(draft["id"], *values)
        self.assertEqual(news.get_news(), [])
        news.approve(draft["id"], title, summary, day)
        self.assertEqual(news.get_news(), [self.first])
        with self.assertRaises(ValueError):
            news.reject(draft["id"])
        self.download.side_effect = TimeoutError
        with patch.object(news, "INTERVAL", 0), self.assertLogs("news"), self.assertRaises(OSError):
            news.refresh()
        self.assertEqual(news.get_news(), [self.first])

    def test_only_admitted_hosts_sports_and_french_paths(self):
        valid = [(a["title"], a["url"]) for a in self.articles[:4]]
        invalid = [
            ("Le tennis de table", "https://www.lequipe.fr/tennis-de-table/1"),
            ("Les résultats du hockey sur gazon", "https://www.lequipe.fr/hockey/2"),
            ("La finale de football américain", "https://www.lequipe.fr/football/3"),
            ("Le tennis et le basket", "https://www.lequipe.fr/tennis/4"),
            ("The best of tennis", "https://www.fft.fr/actualites/5"),
            ("Les résultats en hockey", "https://www.nhl.com/en/news/6"),
        ]
        rows = list(news._parse(rss(*valid, *invalid), news.GAL))
        self.assertEqual({item[0] for item in rows}, set(news.SPORTS))
        self.assertEqual(len(rows), 4)
        for link in [
            "https://127.0.0.1/test", "https://www.fft.fr@localhost/test", "https://www.fft.fr:4430/a",
            "https://www.fft.fr.evil.example/a", "file:///etc/hosts", "http://www.fft.fr/a", "javascript:void(0)",
        ]:
            with self.assertRaises(ValueError):
                news._link(link)

    def test_additional_feed_requires_explicit_rights(self):
        feed = "https://www.fft.fr/flux"
        self.seed.write_text(json.dumps([{"url": feed, "authorized": False}]), encoding="utf-8")
        os.environ["NEWS_FEEDS"] = str(self.seed)
        self.assertEqual(list(news._feeds()), [news.GAL])
        self.seed.write_text(json.dumps([{"url": feed, "authorized": True}]), encoding="utf-8")
        self.assertEqual(list(news._feeds()), [news.GAL, feed])
        article = next(a for a in self.articles if a["source"] == "FFT")
        valid = (article["title"], article["url"])
        row, = news._parse(rss(valid, self.sample), feed)
        self.assertEqual(row[2], "2026-12-13")
        with self.assertRaises(ValueError):
            list(news._parse(rss(valid, language="en"), feed))
        with self.assertRaises(ValueError):
            list(news._parse(b"<!DOCTYPE rss><rss><channel/></rss>", feed))

    def test_background_takes_no_request_lock_and_launches_once(self):
        started, resume, done = threading.Event(), threading.Event(), threading.Event()

        def wait_for_feed(url):
            started.set()
            resume.wait(3)
            return rss(self.sample)

        def fetch():
            try:
                news.refresh()
            finally:
                done.set()

        self.download.side_effect = wait_for_feed
        os.environ["NEWS_AUTO"] = "1"
        with patch.object(news, "_next", 0), patch.object(news, "_background", fetch):
            try:
                self.assertEqual(news.get_news(), [])
                self.assertTrue(started.wait(2))
                self.assertFalse(done.is_set())
                self.assertEqual(news.get_drafts(), [])
                self.assertEqual(news.refresh(), 0)
            finally:
                resume.set()
                self.assertTrue(done.wait(2))
            self.assertEqual(len(news.get_drafts()), 1)
            self.download.assert_called_once_with(news.GAL)


if __name__ == "__main__":
    unittest.main()
