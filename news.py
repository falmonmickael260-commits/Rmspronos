"""Veille RSS et cache éditorial de RmsPronos, sans dépendance à Flask."""

import gzip
import io
import json
import logging
import os
import re
import sqlite3
import threading
import time
import unicodedata
import zlib
from collections import Counter
from contextlib import closing, contextmanager
from datetime import datetime
from email.utils import parsedate_to_datetime
from http.client import HTTPException
from pathlib import Path
from urllib.parse import parse_qsl, unquote, urlencode, urlsplit, urlunsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from xml.etree import ElementTree
from zoneinfo import ZoneInfo

LOG = logging.getLogger(__name__)
PARIS = ZoneInfo("Europe/Paris")
SEED = Path(__file__).with_name("news_seed.json")
GAL = "https://data.gdeltproject.org/gdeltv3/gal/feed.rss"
INTERVAL = 15 * 60
MAX_BYTES = 5 * 1024 * 1024

# Seuls ces domaines exacts (avec ou sans www) sont admis. Le nom de la
# source est choisi localement, jamais fourni par le XML d'un tiers.
OUTLETS = {
    "lequipe.fr": "L’Équipe", "rmcsport.bfmtv.com": "RMC Sport",
    "eurosport.fr": "Eurosport", "franceinfo.fr": "franceinfo",
    "radiofrance.fr": "Radio France", "francsjeux.com": "Francs Jeux",
    "fff.fr": "FFF", "fft.fr": "FFT", "ffbb.com": "FFBB",
    "hockeyfrance.com": "FFHG", "lnb.fr": "LNB", "nhl.com": "LNH.com",
    "rolandgarros.com": "Roland-Garros", "tennismajors.com": "Tennis Majors",
    "lemonde.fr": "Le Monde", "leparisien.fr": "Le Parisien",
    "sudouest.fr": "Sud Ouest", "ouest-france.fr": "Ouest-France",
    "larepubliquedespyrenees.fr": "La République des Pyrénées",
    "lapresse.ca": "La Presse", "rds.ca": "RDS", "ici.radio-canada.ca": "Radio-Canada",
    "rts.ch": "RTS", "rtbf.be": "RTBF", "20minutes.fr": "20 Minutes",
    "foot-national.com": "Foot National", "basketusa.com": "Basket USA",
    "basketeurope.com": "Basket Europe", "sofoot.com": "So Foot",
}
FRENCH_PATH = {"nhl.com", "rolandgarros.com", "tennismajors.com"}
SPECIALISTS = {
    "fff.fr": "Foot", "foot-national.com": "Foot", "sofoot.com": "Foot",
    "fft.fr": "Tennis", "rolandgarros.com": "Tennis", "tennismajors.com": "Tennis",
    "ffbb.com": "Basket", "lnb.fr": "Basket", "basketusa.com": "Basket",
    "basketeurope.com": "Basket", "nhl.com": "Hockey", "hockeyfrance.com": "Hockey",
}
SPORTS = {
    "Foot": r"foot(?:ball(?:eurs?|euses?)?)?|soccer|ligue [12]|psg|premier league|serie a|liga",
    "Tennis": r"tennis|atp|wta|roland garros|wimbledon|coupe davis",
    "Basket": r"basket(?: ?ball)?|w?nba|euroleague|betclic elite|lnb|ffbb",
    "Hockey": r"hockey(?: sur glace)?|nhl|lnh|ligue magnus|ffhg",
}
OTHER = re.compile(
    r"\b(rugby|handball|volley(?:ball)?|cricket|football (?:americain|canadien|australien)|"
    r"nfl|futsal|padel|tennis de table|ping pong|hockey (?:sur gazon|en salle|sur roulettes)|"
    r"rink hockey|roller|baseball|badminton|golf|cyclisme|athletisme|formule 1|"
    r"e ?sports?|paris sportifs?|pronostics?|code promo)\b"
)
FRENCH = re.compile(
    r"\b(avec|aux|apres|avant|au|cette|ces|cet|ce|contre|dans|de|des|du|elle|en|est|"
    r"ils?|la|le|les|leur|leurs|lors|ont|par|pas|pour|que|qui|sa|ses|sans|se|son|"
    r"sont|sur|un|une|vient|ete)\b"
)


def _words(text):
    plain = unicodedata.normalize("NFKD", text.casefold())
    return " ".join(re.findall(r"[a-z0-9]+", "".join(c for c in plain if not unicodedata.combining(c))))


def _sport(host, path, title, claimed=None):
    words = _words(unquote(path) + " " + title)
    if OTHER.search(words):
        return None
    hits = {name for name, pattern in SPORTS.items() if re.search(rf"\b({pattern})\b", words)}
    if host in SPECIALISTS:
        hits.add(SPECIALISTS[host])
    if claimed:
        hits.add(claimed)
    return hits.pop() if len(hits) == 1 else None


def _link(raw):
    if not isinstance(raw, str) or len(raw) > 1800 or re.search(r'[\s\x00-\x1f\\<>"\x7f]', raw):
        raise ValueError
    url = urlsplit(raw)
    host = (url.hostname or "").removeprefix("www.")
    if (url.scheme != "https" or host not in OUTLETS or url.port not in (None, 443)
            or url.username is not None or not url.path.strip("/")
            or (host in FRENCH_PATH and not url.path.startswith("/fr/"))):
        raise ValueError
    query = [(key, value) for key, value in parse_qsl(url.query, keep_blank_values=True, max_num_fields=40)
             if not key.lower().startswith(("utm_", "fbclid", "gclid", "mc_"))]
    return host, urlunsplit(("https", url.hostname, url.path, urlencode(query), ""))


def _plain(value, minimum, maximum):
    if not isinstance(value, str) or re.search(r"[<>\x00-\x08\x0b\x0c\x0e-\x1f\x7f\u202a-\u202e\u2066-\u2069]", value):
        raise ValueError
    value = " ".join(value.split())
    if not minimum <= len(value) <= maximum or not _words(value):
        raise ValueError
    return value


def _date(value):
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        raise ValueError
    day = datetime.strptime(value, "%Y-%m-%d").date()
    if day.year < 2000 or day > datetime.now(PARIS).date():
        raise ValueError
    return value


def _seed():
    try:
        data = json.loads(SEED.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        LOG.warning("Sélection d’actualités initiale inaccessible.")
        return []
    articles = []
    if isinstance(data, list):
        for row in data:
            try:
                articles.append(_checked(row))
            except (KeyError, TypeError, ValueError):
                continue
    return articles


def _path():
    main = Path(os.getenv("DATABASE") or "rms.db")
    cache = Path(os.getenv("NEWS_DB") or main.with_name("news.db"))
    if cache.resolve() == main.resolve():
        raise OSError("Bases des actualités et des comptes identiques.")
    return cache.resolve()


@contextmanager
def _writer():
    with closing(sqlite3.connect(_path(), timeout=2)) as db:
        db.row_factory = sqlite3.Row
        db.executescript("""
            CREATE TABLE IF NOT EXISTS news (
                id INTEGER PRIMARY KEY AUTOINCREMENT, sport TEXT, title TEXT,
                summary TEXT, date TEXT, source TEXT, url TEXT UNIQUE,
                fingerprint TEXT UNIQUE, state TEXT, found INTEGER
            );
            CREATE INDEX IF NOT EXISTS news_state ON news(state, sport, date);
            CREATE TABLE IF NOT EXISTS poll (id INTEGER PRIMARY KEY, stamp INTEGER);
        """)
        # Aucune requête HTTP dans une transaction. Une seule décision par sujet.
        with db:
            db.execute("BEGIN IMMEDIATE")
            yield db


def _cached(state):
    try:
        path = _path()
        if not path.is_file():
            return []
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=0.05)) as db:
            db.row_factory = sqlite3.Row
            if state == "draft":
                return [dict(row) for row in db.execute(
                    "SELECT * FROM news WHERE state='draft' ORDER BY found DESC,id LIMIT 40")]
            return [dict(row) for sport in SPORTS for row in db.execute(
                "SELECT * FROM news WHERE state='public' AND sport=? ORDER BY date DESC,id DESC LIMIT 12",
                (sport,))]
    except (OSError, ValueError, sqlite3.Error):
        LOG.warning("Cache des actualités indisponible.")
        return []


def _checked(row, draft=False):
    host, url = _link(row["url"])
    sport = row["sport"]
    source = _plain(row["source"], 2, 70)
    if sport not in SPORTS or source.split(" / ")[0] != OUTLETS[host]:
        raise ValueError
    title = _plain(row["title"], 5, 280)
    summary = "" if draft else _plain(row["summary"], 40, 400)
    if _sport(host, urlsplit(url).path, title + " " + summary, sport) != sport:
        raise ValueError
    return dict(sport=sport, title=title, url=url, source=source, summary=summary,
                date="" if draft and not row["date"] else _date(row["date"]))


def get_news():
    """Articles publics par date décroissante. La veille ne bloque jamais la lecture."""
    _schedule()
    articles = []
    for row in _cached("public"):
        try:
            articles.append(_checked(row))
        except (KeyError, TypeError, ValueError):
            continue
    seen_urls, seen_titles, counts = set(), set(), Counter()
    result = []
    for article in sorted(articles + _seed(), key=lambda a: a["date"], reverse=True):
        sport, url, title = article["sport"], article["url"], _words(article["title"])
        if url in seen_urls or title in seen_titles or counts[sport] >= 12:
            continue
        result.append(article)
        seen_urls.add(url)
        seen_titles.add(title)
        counts[sport] += 1
    return result


def get_drafts():
    """Titres de veille réservés aux administrateurs."""
    _schedule()
    result = []
    for row in _cached("draft"):
        try:
            result.append(dict(_checked(row, draft=True), id=row["id"]))
        except (KeyError, TypeError, ValueError):
            continue
    return result


def _decide(draft_id, article):
    if not isinstance(draft_id, int) or not 0 < draft_id < 2**63:
        raise ValueError("Sujet inconnu.")
    try:
        with _writer() as db:
            row = db.execute("SELECT * FROM news WHERE id=? AND state='draft'", (draft_id,)).fetchone()
            if not row:
                raise ValueError("Ce sujet a déjà été traité ou a expiré.")
            if article is None:
                db.execute("UPDATE news SET state='rejected',title='' WHERE id=?", (draft_id,))
                return
            title, summary, date = article
            host, url = _link(row["url"])
            text = " ".join((row["title"], title, summary))
            if _sport(host, urlsplit(url).path, text) != row["sport"]:
                raise ValueError("Le sujet doit concerner uniquement le sport indiqué.")
            if len(FRENCH.findall(_words(summary))) < 2:
                raise ValueError("Rédige un résumé en français.")
            if _words(summary) in {_words(row["title"]), _words(title)}:
                raise ValueError("Rédige un résumé distinct du titre.")
            db.create_function("news_key", 1, _words)
            if (db.execute("SELECT 1 FROM news WHERE state='public' AND news_key(title)=?", (_words(title),)).fetchone()
                    or any(a["url"] == url or _words(a["title"]) == _words(title) for a in _seed())):
                raise ValueError("Cette actualité a déjà été publiée.")
            db.execute("UPDATE news SET state='public',title=?,summary=?,date=? WHERE id=?",
                       (title, summary, date, draft_id))
    except (OSError, sqlite3.Error) as exc:
        raise ValueError("Enregistrement indisponible. Réessaie dans un instant.") from exc


def approve(draft_id: int, title: str, summary: str, date: str):
    try:
        copy = (_plain(title, 10, 150), _plain(summary, 40, 400), _date(date))
    except ValueError as exc:
        raise ValueError("Vérifie la date de publication, le titre (10 à 150 caractères) "
                         "et le résumé (40 à 400 caractères).") from exc
    _decide(draft_id, copy)


def reject(draft_id: int):
    _decide(draft_id, None)


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def _download(url):
    request = Request(url, headers={"User-Agent": "RmsPronos-News/1.0", "Accept-Encoding": "gzip"})
    with build_opener(_NoRedirect()).open(request, timeout=6) as response:
        data = response.read(MAX_BYTES + 1)
        if response.status != 200 or len(data) > MAX_BYTES:
            raise ValueError
        if response.headers.get("Content-Encoding", "").lower() == "gzip":
            with gzip.GzipFile(fileobj=io.BytesIO(data)) as stream:
                data = stream.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValueError
    return data


def _feeds():
    yield GAL
    path = os.getenv("NEWS_FEEDS")
    if not path:
        return
    try:
        config = json.loads(Path(path).read_text(encoding="utf-8"))
        if not isinstance(config, list) or len(config) > 10:
            raise ValueError
    except (OSError, ValueError):
        LOG.warning("Configuration RSS ignorée.")
        return
    for entry in config:
        if isinstance(entry, dict) and entry.get("authorized") is True:
            try:
                yield _link(entry.get("url"))[1]
            except ValueError:
                LOG.warning("Adresse de flux refusée.")


def _parse(payload, feed):
    xml = payload.decode("utf-8-sig")
    if "\0" in xml or "<!DOCTYPE" in xml or "<!ENTITY" in xml:
        raise ValueError
    channel = ElementTree.fromstring(xml).find("channel")
    if channel is None:
        raise ValueError
    publisher = None if feed == GAL else _link(feed)[0]
    if publisher and not re.fullmatch(r"fr(?:[-_][a-z]{2})?", channel.findtext("language", "").lower().strip()):
        raise ValueError
    for item in channel.iterfind("item"):
        try:
            host, url = _link(item.findtext("link", "").strip())
            if publisher and host != publisher:
                continue
            title = _plain(item.findtext("title"), 5, 280)
            if not FRENCH.search(_words(title)):
                continue
            sport = _sport(host, urlsplit(url).path, title)
            if not sport:
                continue
            # GAL peut indiquer sa première observation, jamais une preuve de parution.
            date = ""
            if publisher and item.findtext("pubDate"):
                stamp = parsedate_to_datetime(item.findtext("pubDate"))
                if stamp.tzinfo:
                    date = _date(stamp.astimezone(PARIS).date().isoformat())
            yield (sport, title, date, OUTLETS[host], url, _words(title))
        except (ValueError, TypeError, OverflowError):
            continue


def refresh():
    """Un sondage maximum par quart d’heure, même avec plusieurs processus."""
    now = int(time.time())
    with _writer() as db:
        last = db.execute("SELECT stamp FROM poll WHERE id=1").fetchone()
        if last and 0 <= now - last["stamp"] < INTERVAL:
            return 0
        db.execute("INSERT OR REPLACE INTO poll VALUES (1,?)", (now,))
        db.execute("DELETE FROM news WHERE (state='draft' AND found<?) OR (state='rejected' AND found<?)",
                   (now - 7 * 86400, now - 60 * 86400))
    seeds = _seed()
    seen = {a["url"] for a in seeds}
    titles = {_words(a["title"]) for a in seeds}
    success = count = 0
    for feed in dict.fromkeys(_feeds()):
        try:
            rows = [(*entry, now) for entry in _parse(_download(feed), feed)
                    if entry[4] not in seen and entry[5] not in titles]
            success += 1
        except (OSError, HTTPException, ValueError, EOFError, zlib.error, ElementTree.ParseError) as exc:
            LOG.warning("Flux %s indisponible (%s).", urlsplit(feed).hostname, type(exc).__name__)
            continue
        if rows:
            with _writer() as db:
                count += db.executemany("""
                    INSERT OR IGNORE INTO news(sport,title,date,source,url,fingerprint,found,state)
                    VALUES (?,?,?,?,?,?,?,'draft')
                """, rows).rowcount
    if not success:
        raise OSError("Aucun flux accessible. Les publications vérifiées sont conservées.")
    return count


_lock = threading.Lock()
_next = 0


def _background():
    try:
        refresh()
    except (sqlite3.Error, OSError):
        LOG.warning("Veille interrompue. Les publications restent disponibles.")


def _schedule():
    global _next
    if os.getenv("NEWS_AUTO") == "0":
        return
    with _lock:
        now = time.monotonic()
        if now < _next:
            return
        _next = now + INTERVAL
        try:
            threading.Thread(target=_background, name="veille-rss", daemon=True).start()
        except (RuntimeError, OSError):
            LOG.warning("Impossible de démarrer la veille.")


if __name__ == "__main__":
    os.umask(0o077)
    try:
        print(f"Nouveaux sujets à vérifier : {refresh()}")
    except (sqlite3.Error, OSError) as exc:
        raise SystemExit("Veille indisponible. Vérifier les flux et le stockage.") from exc
