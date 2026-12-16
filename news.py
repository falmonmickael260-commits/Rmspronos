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

import sports_results

LOG = logging.getLogger(__name__)
PARIS = ZoneInfo("Europe/Paris")
SEED = Path(__file__).with_name("news_seed.json")
GAL = "https://data.gdeltproject.org/gdeltv3/gal/feed.rss"
INTERVAL = 15 * 60
MAX_BYTES = 5 * 1024 * 1024

# Seuls ces domaines exacts (avec ou sans www) sont admis. Le nom de la
# source est choisi localement, jamais fourni par le XML d'un tiers.
OUTLETS = {
    "espn.com": "ESPN", "footmercato.net": "Foot Mercato",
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
    "footmercato.net": "Foot", "fff.fr": "Foot", "foot-national.com": "Foot", "sofoot.com": "Foot",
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
                """SELECT * FROM news WHERE state IN ('public','wire','result') AND sport=?
                   ORDER BY date DESC,found DESC,id DESC LIMIT 12""",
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
    for row in sorted(_cached("public"), key=lambda r: r["found"] or 0, reverse=True):
        try:
            item = _checked(row, draft=row["state"] == "wire")
            if row["state"] != "public":
                item.update(kind=row["state"], id=row["id"])
            articles.append(item)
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


def digest(articles):
    """L’accueil réserve une place à la dernière nouvelle de chaque sport."""
    first = {}
    for article in articles:
        first.setdefault(article["sport"], article)
    return list(first.values())


def get_automatic():
    return [item for item in get_news() if item.get("kind")]


def last_check():
    try:
        path = _path()
        if path.is_file():
            with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=0.1)) as db:
                row = db.execute("SELECT stamp FROM poll WHERE id=2").fetchone()
                if row:
                    return datetime.fromtimestamp(row[0], PARIS).strftime("%d/%m à %Hh%M")
    except (OSError, sqlite3.Error, ValueError, OverflowError):
        pass
    return ""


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
            row = db.execute("SELECT * FROM news WHERE id=? AND state IN ('draft','wire','result')", (draft_id,)).fetchone()
            if not row:
                raise ValueError("Ce sujet a déjà été traité ou a expiré.")
            if article is None:
                db.execute("UPDATE news SET state='rejected',title='',summary='' WHERE id=?", (draft_id,))
                return
            title, summary, date = article
            host, url = _link(row["url"])
            text = " ".join((row["title"], title, summary))
            if _sport(host, urlsplit(url).path, text, row["sport"]) != row["sport"]:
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


def _parse(payload, feed, *, stamps=False):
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
            if host == "espn.com":
                continue
            title = _plain(item.findtext("title"), 5, 280)
            if not FRENCH.search(_words(title)):
                continue
            sport = _sport(host, urlsplit(url).path, title)
            if not sport:
                continue
            # GAL peut indiquer sa première observation, jamais une preuve de parution.
            date = ""
            observed = 0
            if (publisher or stamps) and item.findtext("pubDate"):
                stamp = parsedate_to_datetime(item.findtext("pubDate"))
                if stamp.tzinfo:
                    observed = int(stamp.timestamp())
                    if publisher:
                        date = _date(stamp.astimezone(PARIS).date().isoformat())
            entry = (sport, title, date, OUTLETS[host], url, _words(title))
            yield (*entry, observed) if stamps else entry
        except (ValueError, TypeError, OverflowError):
            continue


def _eligible(title, url, observed, now):
    if not 0 <= now - observed < 48 * 3600 or not 15 <= len(title) <= 165:
        return False
    host, _ = _link(url)
    words = _words(unquote(urlsplit(url).path) + " " + title)
    if re.search(r"\b(cotes?|bonus|casino|bookmaker|pariez|gagnez|betting|sponsorise|partenaire|publi reportage|"
                 r"shopping|chaussures?|sneakers?|mode|billetterie|quiz|code reduction|en direct|live)\b", words):
        return False
    return host in SPECIALISTS or bool(re.search(
        r"\b(football|foot|soccer|ligue [12]|psg|tennis|atp|wta|basket ?ball|w?nba|euroleague|"
        r"nhl|lnh|hockey sur glace|ligue magnus|sports? (?:basket|hockey))\b", words))


def _collect_press(feed, now, seen, titles):
    rows = []
    for sport, title, date, source, url, key, observed in _parse(_download(feed), feed, stamps=True):
        if url in seen or key in titles:
            continue
        automatic = _eligible(title, url, observed, now)
        if automatic:
            date = datetime.fromtimestamp(observed, PARIS).date().isoformat()
        rows.append((sport, title, date, source, url, key, observed if automatic else now,
                     "wire" if automatic else "draft"))
    return _store_press(rows)


def _store_press(rows):
    if not rows:
        return 0
    with _writer() as db:
        return db.executemany("""
            INSERT OR IGNORE INTO news(sport,title,date,source,url,fingerprint,found,state)
            VALUES (?,?,?,?,?,?,?,?)
        """, rows).rowcount


def _collect_scores(key, now, seen, titles):
    data = _download(sports_results.API + key + "/scoreboard?lang=en&region=us")
    rows = []
    for row in sports_results.parse(data, key, now):
        try:
            item = _checked(row)
        except (ValueError, KeyError, TypeError):
            continue
        if item["url"] in seen or _words(item["title"]) in titles:
            continue
        # URL stable, même si le fournisseur corrige le score.
        rows.append((item["sport"], item["title"], item["summary"], item["date"],
                     item["source"], item["url"], "score:" + item["url"], row["found"]))
    if not rows:
        return 0
    with _writer() as db:
        return db.executemany("""
            INSERT INTO news(sport,title,summary,date,source,url,fingerprint,found,state)
            VALUES (?,?,?,?,?,?,?,?,'result')
            ON CONFLICT(url) DO UPDATE SET title=excluded.title,summary=excluded.summary,
                date=excluded.date,found=excluded.found
            WHERE news.state='result' AND excluded.found>=news.found AND
                (news.title!=excluded.title OR news.summary!=excluded.summary OR news.found!=excluded.found)
        """, rows).rowcount


def _archive_rows(payload, now):
    # Fichiers GAL en JSON par ligne. Ne jamais extraire les photos ou descriptifs.
    if payload.startswith(b"\x1f\x8b"):
        with gzip.GzipFile(fileobj=io.BytesIO(payload)) as stream:
            payload = stream.read(4 * MAX_BYTES + 1)
    if len(payload) > 4 * MAX_BYTES:
        raise ValueError
    for line in payload.splitlines():
        if len(line) > 50000:
            continue
        try:
            item = json.loads(line)
            if str(item.get("lang","")).lower().split("-")[0] != "fr":
                continue
            host, url = _link(item["url"])
            title = _plain(item["title"], 15, 165)
            when = datetime.fromisoformat(item["date"])
            if host == "espn.com" or not when.tzinfo or not FRENCH.search(_words(title)):
                continue
            observed = int(when.timestamp())
            sport = _sport(host, urlsplit(url).path, title)
            if sport and _eligible(title, url, observed, now):
                yield (sport, title, when.astimezone(PARIS).date().isoformat(),
                       OUTLETS[host], url, _words(title), observed, "wire")
        except (ValueError, KeyError, TypeError, AttributeError, OverflowError, RecursionError):
            continue


def _catch_up(now, since, seen, titles):
    # Rattrapage limité à deux heures en cas de première installation ou de coupure.
    block = 900
    for at in range(now // block * block - block + 120, max(now-8*block, since), -block):
        part = time.strftime("%Y%m%d%H%M00", time.gmtime(at))
        try:
            data = _download(f"https://data.gdeltproject.org/gdeltv3/gal/{part}.gal.json.gz")
            rows = [r for r in _archive_rows(data, now) if r[4] not in seen and r[5] not in titles]
            _store_press(rows)
        except (OSError, EOFError, HTTPException, zlib.error, ValueError, sqlite3.Error):
            # GDELT ne produit pas de fichier pour chaque minute.
            continue


def refresh():
    """Un sondage maximum par quart d’heure, même avec plusieurs processus."""
    now = int(time.time())
    with _writer() as db:
        last = db.execute("SELECT stamp FROM poll WHERE id=4").fetchone()
        if last and 0 <= now - last["stamp"] < INTERVAL:
            return 0
        db.execute("INSERT OR REPLACE INTO poll VALUES (4,?)", (now,))
        db.execute("""DELETE FROM news WHERE (state='draft' AND found<?)
            OR (state='rejected' AND found<?) OR (state IN ('wire','result') AND found<?)""",
            (now - 7 * 86400, now - 60 * 86400, now - 14 * 86400))
    seeds = _seed()
    seen = {a["url"] for a in seeds}
    titles = {_words(a["title"]) for a in seeds}
    success = count = 0
    sources = [(_collect_press, url) for url in dict.fromkeys(_feeds())]
    sources += [(_collect_scores, key) for key in sports_results.LEAGUES]
    for collect, key in sources:
        try:
            count += collect(key, now, seen, titles)
            success += 1
        except (OSError, HTTPException, ValueError, EOFError, zlib.error, ElementTree.ParseError,
                TypeError, KeyError, OverflowError, sqlite3.Error) as exc:
            LOG.warning("Flux %s indisponible (%s %s).", urlsplit(key).hostname or key,
                        type(exc).__name__, getattr(exc, "code", ""))
    if not success:
        raise OSError("Aucun flux accessible. Les publications sont conservées.")
    with _writer() as db:
        db.execute("INSERT OR REPLACE INTO poll VALUES (2,?)", (int(time.time()),))
    LOG.info("Actualités : %d sources disponibles sur %d, %d changements.", success, len(sources), count)
    if _worker is not None and (not last or now - last["stamp"] > 2 * INTERVAL):
        _catch_up(now, last["stamp"] if last else 0, seen, titles)
    return count


_lock = threading.Lock()
_next = 0
_worker = None


def _background():
    try:
        refresh()
    except Exception:
        LOG.exception("Veille interrompue. Les publications restent disponibles.")


def _loop():
    while True:
        _background()
        # Après redémarrage, respecter la prochaine échéance de la base persistante.
        delay = INTERVAL
        try:
            with closing(sqlite3.connect(_path(), timeout=1)) as db:
                row = db.execute("SELECT stamp FROM poll WHERE id=4").fetchone()
                if row:
                    delay = min(INTERVAL, max(5, row[0] + INTERVAL - time.time() + 1))
        except (OSError, sqlite3.Error):
            pass
        time.sleep(delay)


def start():
    global _worker
    if os.getenv("NEWS_AUTO") == "0":
        return
    with _lock:
        if _worker is None or not _worker.is_alive():
            _worker = threading.Thread(target=_loop, name="journal-sportif", daemon=True)
            _worker.start()


def _schedule():
    """Repli pour un serveur WSGI qui importe app sans lancer run()."""
    global _next
    if os.getenv("NEWS_AUTO") == "0" or (_worker and _worker.is_alive()):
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
        print(f"Actualités ajoutées ou mises à jour : {refresh()}")
    except (sqlite3.Error, OSError) as exc:
        raise SystemExit("Veille indisponible. Vérifier les flux et le stockage.") from exc
