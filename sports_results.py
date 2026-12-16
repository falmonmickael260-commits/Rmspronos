"""Brèves en français construites à partir des seuls résultats terminés."""

import json
import re
from datetime import datetime
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

PARIS = ZoneInfo("Europe/Paris")
API = "https://site.web.api.espn.com/apis/site/v2/sports/"
LEAGUES = {
    "soccer/fra.1": ("Foot", "Ligue 1"),
    "soccer/eng.1": ("Foot", "Premier League"),
    "soccer/uefa.champions": ("Foot", "Ligue des champions"),
    "basketball/nba": ("Basket", "NBA"),
    "hockey/nhl": ("Hockey", "NHL"),
    "tennis/atp": ("Tennis", "ATP"),
    "tennis/wta": ("Tennis", "WTA"),
}


def _number(value):
    if isinstance(value, str) and value.isdigit():
        value = int(value)
    if type(value) not in (float, int) or not 0 <= value <= 300 or int(value) != value:
        raise ValueError
    return int(value)


def _brief(game, event, sport, league):
    a, b = game["competitors"]
    if sport == "Tennis":
        if a["winner"] is False:
            a, b = b, a
        if a["winner"] is not True or b["winner"] is not False:
            raise ValueError
        first, second = a["athlete"]["displayName"], b["athlete"]["displayName"]
        sets = [(_number(x["value"]), _number(y["value"]))
                for x, y in zip(a["linescores"], b["linescores"], strict=True)]
        if (len(sets) not in range(2, 6) or any(x == y for x, y in sets)
                or sum(x > y for x, y in sets) <= len(sets) / 2):
            raise ValueError
        scores = ", ".join(f"{x}–{y}" for x, y in sets)
        return (f"{first} bat {second} en {len(sets)} sets",
                f"{league} · {event['name']}. {first} remporte le match sur le score de {scores}.")
    if a["homeAway"] == "away":
        a, b = b, a
    if (a["homeAway"], b["homeAway"]) != ("home", "away"):
        raise ValueError
    home, away = a["team"]["displayName"], b["team"]["displayName"]
    x, y = _number(a["score"]), _number(b["score"])
    if x == y:
        if sport != "Foot":
            raise ValueError
        return (f"{home} et {away} se neutralisent ({x}–{y})",
                f"{league} · Les deux équipes se quittent sur un match nul sur le terrain de {home}.")
    if a.get("winner") is not (x > y) or b.get("winner") is not (y > x):
        raise ValueError
    winner, loser = (home, away) if x > y else (away, home)
    place = "à domicile" if x > y else "en déplacement"
    margin = abs(x - y)
    unit = "point" if sport == "Basket" else "but"
    return (f"{league} · {winner} bat {loser} {max(x,y)}–{min(x,y)}",
            f"Victoire {place} pour {winner}, avec {margin} {unit}{'s' if margin > 1 else ''} d’écart.")


def parse(payload, key, now):
    sport, league = LEAGUES[key]
    events = json.loads(payload)["events"]
    if not isinstance(events, list):
        raise ValueError
    results = []
    for event in events[:100]:
        try:
            link = event["links"][0]["href"]
            url = urlsplit(link)
            if url.scheme != "https" or url.netloc != "www.espn.com":
                continue
            if sport == "Tennis":
                if not re.fullmatch(r"/tennis/scoreboard/tournament/_/eventId/[0-9-]+/competitionType/[12]", url.path):
                    continue
                singles = "mens-singles" if league == "ATP" else "womens-singles"
                games = [g for group in event["groupings"] if group["grouping"]["slug"] == singles
                         for g in group["competitions"]]
            else:
                section = {"Foot":"soccer/match", "Basket":"nba/game", "Hockey":"nhl/game"}[sport]
                if not re.fullmatch(r"/" + section + r"/_/gameId/[0-9]+(?:/[\w-]+)?", url.path):
                    continue
                games = event["competitions"]
        except (KeyError, AttributeError, IndexError, TypeError, ValueError):
            continue
        for game in games:
            try:
                status = game["status"]["type"]
                if status["completed"] is not True or status["name"] not in ("STATUS_FINAL", "STATUS_FULL_TIME"):
                    continue
                when = datetime.fromisoformat(game["date"])
                if not when.tzinfo or not 0 <= now - when.timestamp() < 5 * 86400:
                    continue
                title, summary = _brief(game, event, sport, league)
                results.append(dict(sport=sport, title=title, summary=summary, source="ESPN",
                                    url=link, date=when.astimezone(PARIS).date().isoformat(),
                                    found=int(when.timestamp())))
            except (KeyError, AttributeError, IndexError, TypeError, OverflowError, ValueError):
                continue
    # Une seule brève par page source, notamment pour le tableau d’un tournoi.
    latest = {}
    for item in sorted(results, key=lambda a: a["found"], reverse=True):
        latest.setdefault(item["url"], item)
    return list(latest.values())[:3]
