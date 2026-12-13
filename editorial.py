"""A small, versioned collection of independently verified sports news."""

from datetime import date
import json
from pathlib import Path
from urllib.parse import urlsplit

_DESK = Path(__file__).with_name("data") / "actualites.json"
_ALLOWED_HOSTS = frozenset({
    "ligue1.com", "www.fft.fr", "www2.fft.fr",
    "www.hockeyfrance.com", "www.cholet-basket.com",
})
_LABELS = {"Foot": "Football", "Tennis": "Tennis", "Basket": "Basket", "Hockey": "Hockey"}
_MONTHS = (
    "janvier", "février", "mars", "avril", "mai", "juin",
    "juillet", "août", "septembre", "octobre", "novembre", "décembre",
)


def _load():
    seen = set()
    stories = []
    for row in json.loads(_DESK.read_text(encoding="utf-8")):
        link = urlsplit(row["url"])
        if link.scheme != "https" or link.netloc not in _ALLOWED_HOSTS:
            raise ValueError(f"Source éditoriale non autorisée : {link.netloc}")
        key = (link.netloc, link.path.rstrip("/"))
        if key in seen:
            continue
        seen.add(key)
        published = date.fromisoformat(row["date"])
        stories.append(dict(
            row, label=_LABELS[row["sport"]],
            displayed_date=f"{published.day} {_MONTHS[published.month - 1]} {published.year}",
        ))
    return tuple(sorted(stories, key=lambda row: row["date"], reverse=True))


_STORIES = _load()


def get_stories(today, sport=None):
    """Use only dated, published stories; optionally keep one of the four desks."""
    return [
        row for row in _STORIES if row["date"] <= today.isoformat()
        and (not sport or sport == row["sport"])
    ]


def feature_stories(today):
    result = []
    seen = set()
    for row in get_stories(today):
        if row["sport"] not in seen:
            result.append(row)
            seen.add(row["sport"])
    return result
