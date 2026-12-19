"""Pulls results and team/conference info from ESPN's free public JSON feeds.

These feeds are unofficial: ESPN can change them without notice. Everything
that depends on their shape is in this one file so it is easy to patch.
"""
import json
import time
import urllib.error
import urllib.parse
import urllib.request

SITE = "https://site.api.espn.com/apis/site/v2/sports/basketball/mens-college-basketball"
STANDINGS_URLS = [
    "https://site.web.api.espn.com/apis/v2/sports/basketball/mens-college-basketball/standings",
    "https://site.api.espn.com/apis/v2/sports/basketball/mens-college-basketball/standings",
]
UA = {"User-Agent": "fantasy-cbb-scorecard/1.0"}


def get_json(url, params=None, tries=4):
    if params:
        url += "?" + urllib.parse.urlencode(params)
    last = None
    for attempt in range(tries):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.load(r)
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as e:
            last = e
            time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"ESPN request failed after {tries} tries: {url} ({last})")


# --------------------------------------------------------------------------
# Games
# --------------------------------------------------------------------------
def fetch_day(date_iso):
    """All COMPLETED Division I games on one date (ET). -> list of dicts."""
    ymd = date_iso.replace("-", "")
    data = get_json(f"{SITE}/scoreboard", {"dates": ymd, "groups": 50, "limit": 400})
    games = []
    for ev in data.get("events", []):
        comp = (ev.get("competitions") or [None])[0]
        if not comp:
            continue
        if not comp.get("status", {}).get("type", {}).get("completed"):
            continue
        sides = comp.get("competitors", [])
        if len(sides) != 2:
            continue
        home = next((c for c in sides if c.get("homeAway") == "home"), sides[0])
        away = next((c for c in sides if c is not home), sides[1])
        winner = next((str(c["team"]["id"]) for c in sides if c.get("winner")), None)
        notes = " | ".join(n.get("headline", "") for n in comp.get("notes", []) if n.get("headline"))
        games.append({
            "id": str(ev["id"]),
            "date": date_iso,
            "season_type": (ev.get("season") or {}).get("type"),
            "headline": notes,
            "conf": bool(comp.get("conferenceCompetition")),
            "home": str(home["team"]["id"]),
            "away": str(away["team"]["id"]),
            "home_score": _int(home.get("score")),
            "away_score": _int(away.get("score")),
            "winner": winner,
        })
    return games


def _int(v):
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return None


# --------------------------------------------------------------------------
# Teams + conferences
# --------------------------------------------------------------------------
def fetch_teams(season_year):
    """-> {team_id: {name, short, location, abbr, conference}} from the standings feed."""
    errors = []
    for url in STANDINGS_URLS:
        for params in ({"level": 3, "season": season_year}, {"level": 2, "season": season_year},
                       {"group": 50, "season": season_year}):
            try:
                data = get_json(url, params, tries=2)
            except RuntimeError as e:
                errors.append(str(e))
                continue
            teams = {}
            _walk(data, teams)
            if len(teams) > 200:           # sanity: D1 has ~360 teams
                return teams
            errors.append(f"{url} {params}: only {len(teams)} teams parsed")
    raise RuntimeError("Could not load conference lists from ESPN:\n  " + "\n  ".join(errors))


def _walk(node, teams, conf=None):
    if isinstance(node, dict):
        name = node.get("name") or node.get("shortName")
        is_group = "standings" in node and isinstance(node["standings"], dict)
        if is_group and name and "division" not in name.lower() and not name.upper().startswith("NCAA"):
            for entry in node["standings"].get("entries", []):
                t = entry.get("team") or {}
                if t.get("id") and str(t["id"]) not in teams:
                    teams[str(t["id"])] = {
                        "name": t.get("displayName") or t.get("name") or "",
                        "short": t.get("shortDisplayName") or t.get("name") or "",
                        "location": t.get("location") or "",
                        "abbr": t.get("abbreviation") or "",
                        "conference": name,
                    }
        for v in node.values():
            _walk(v, teams, conf)
    elif isinstance(node, list):
        for v in node:
            _walk(v, teams, conf)
