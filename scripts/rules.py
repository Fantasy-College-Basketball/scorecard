"""Scoring constants for Fantasy College Basketball 2026-27.

Every number below comes straight from the league rules sheet. Change them
here and nothing else needs to be touched.
"""
import re

# ---- Regular season (points do NOT stack) ---------------------------------
NON_CONF_WIN = 1          # any regular-season win (incl. early-season tournaments)
CONF_WIN = 3              # a win that counts toward the conference record

# ---- Conference tournament ------------------------------------------------
CONF_TOURN_WIN = 3        # conference tournament games count as conference wins
CONF_TOURN_CHAMPION = 20
CONF_TOURN_RUNNER_UP = 5

# ---- Conference finish (competition ranking: ties share points, next rank skipped)
CONF_FINISH = {1: 40, 2: 15, 3: 10, 4: 5, 5: 3}

# ---- NCAA tournament ------------------------------------------------------
def seed_points(seed):
    if 1 <= seed <= 4:
        return 9
    if 5 <= seed <= 9:
        return 6
    if 10 <= seed <= 16:
        return 3
    return 0

# Points per WIN, by the round the game was played in.
NCAA_ROUND_POINTS = {
    "PI": 2,    # First Four / play-in (includes same-seed games)
    "R64": 6,
    "R32": 10,
    "S16": 16,
    "E8": 20,
    "FF": 26,
    "CH": 32,
}

# ---- Roster slots ---------------------------------------------------------
POWER_CONFERENCES = ["ACC", "Big 10", "Big 12", "Big East", "SEC"]
SLOTS = [
    "ACC", "Big 10", "Big 12", "Big East", "SEC",
    "Mid-Major 1", "Mid-Major 2",
    "At-Large 1", "At-Large 2",
]

_CONF_ALIASES = {
    "acc": "ACC", "atlanticcoast": "ACC", "atlanticcoastconference": "ACC",
    "bigten": "Big 10", "big10": "Big 10", "bigtenconference": "Big 10",
    "big12": "Big 12", "big12conference": "Big 12",
    "bigeast": "Big East", "bigeastconference": "Big East",
    "sec": "SEC", "southeastern": "SEC", "southeasternconference": "SEC",
}


def norm_conf(name):
    """Map ESPN's conference names onto the five names used in the rules."""
    k = re.sub(r"[^a-z0-9]", "", (name or "").lower())
    return _CONF_ALIASES.get(k, (name or "").strip())


def slot_ok(slot, conference):
    """Is a team from `conference` allowed in `slot`?"""
    conf = norm_conf(conference)
    if slot in POWER_CONFERENCES:
        return conf == slot
    if slot.startswith("Mid-Major"):
        return bool(conf) and conf not in POWER_CONFERENCES
    if slot.startswith("At-Large"):
        return True
    return False
