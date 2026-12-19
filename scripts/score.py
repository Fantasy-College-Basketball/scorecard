"""Scoring engine. Pure functions: data in, scores out. No network access."""
import datetime as dt
import difflib
import re
from collections import defaultdict
from fractions import Fraction

import rules


def key(s):
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


# --------------------------------------------------------------------------
# Teams
# --------------------------------------------------------------------------
class Teams:
    """raw = {team_id: {"name","short","location","abbr","conference"}}"""

    def __init__(self, raw):
        self.raw = raw
        self.index = defaultdict(set)
        for tid, t in raw.items():
            for f in ("name", "short", "location", "abbr"):
                if t.get(f):
                    self.index[key(t[f])].add(tid)

    def conf(self, tid):
        return rules.norm_conf(self.raw.get(tid, {}).get("conference", ""))

    def label(self, tid):
        t = self.raw.get(tid, {})
        return t.get("short") or t.get("name") or str(tid)

    def resolve(self, text):
        ids = self.index.get(key(text), set())
        if len(ids) == 1:
            return next(iter(ids))
        if len(ids) > 1:
            names = ", ".join(sorted(self.raw[i]["name"] for i in ids))
            raise ValueError(f'"{text}" matches several teams ({names}). Use the full name.')
        pool = {}
        for t in self.raw.values():
            for f in ("name", "short"):
                if t.get(f):
                    pool[key(t[f])] = t[f]
        close = difflib.get_close_matches(key(text), list(pool), n=3, cutoff=0.6)
        hint = " Did you mean: " + ", ".join(pool[c] for c in close) + "?" if close else ""
        raise ValueError(f'No team found named "{text}".{hint}')


# --------------------------------------------------------------------------
# Pick validation
# --------------------------------------------------------------------------
def _stints_raw(val):
    """A slot's value -> [(team_text, from_iso_or_None)].

    Either a plain team name (owned all season) or a list of
    {"team": ..., "from": "YYYY-MM-DD"} entries (add/drop and trades): each
    entry runs until the next entry's "from" date.
    """
    if isinstance(val, str):
        return [(val.strip(), None)] if val.strip() else []
    out = []
    for s in val or []:
        if str(s.get("team", "")).strip():
            out.append((str(s["team"]).strip(), s.get("from")))
    return out


def _overlap(a, b):
    (as_, ae), (bs, be) = a, b
    lo_a, hi_a = as_ or "0000-00-00", ae or "9999-99-99"
    lo_b, hi_b = bs or "0000-00-00", be or "9999-99-99"
    return lo_a < hi_b and lo_b < hi_a


def validate_picks(config, teams):
    """Return (problems, resolved) where
    resolved = {player: {slot: [(team_id, start_date|None, end_date|None), ...]}}.
    End dates are exclusive: the team belongs to this player on days start <= d < end."""
    problems, resolved = [], {}
    owned = defaultdict(list)           # team_id -> [(player, slot, (start, end))]
    names_seen = set()
    for p in config.get("players", []):
        name = p.get("name", "").strip()
        if not name:
            problems.append("A player has no name.")
            continue
        if name in names_seen:
            problems.append(f"Duplicate player name: {name}")
        names_seen.add(name)
        picks = p.get("picks", {})
        resolved[name] = {}
        for slot in rules.SLOTS:
            raw = _stints_raw(picks.get(slot))
            if not raw:
                problems.append(f"{name}: slot '{slot}' is empty.")
                continue
            if len(raw) > 1 and any(f is None for _, f in raw[1:]):
                problems.append(f"{name} / {slot}: every team after the first needs a \"from\" date.")
                continue
            dates = [f for _, f in raw if f]
            if dates != sorted(dates) or len(set(dates)) != len(dates):
                problems.append(f"{name} / {slot}: \"from\" dates must be in order and different.")
                continue
            stints = []
            for idx, (text, frm) in enumerate(raw):
                try:
                    tid = teams.resolve(text)
                except ValueError as e:
                    problems.append(f"{name} / {slot}: {e}")
                    continue
                if not rules.slot_ok(slot, teams.conf(tid)):
                    problems.append(
                        f"{name} / {slot}: {teams.label(tid)} plays in {teams.conf(tid) or 'an unknown conference'}, "
                        f"which isn't allowed in this slot.")
                end = raw[idx + 1][1] if idx + 1 < len(raw) else None
                stints.append((tid, frm, end))
                owned[tid].append((name, slot, (frm, end)))
            resolved[name][slot] = stints
        extra = set(picks) - set(rules.SLOTS)
        if extra:
            problems.append(f"{name}: unknown slot(s) {sorted(extra)}")
    for tid, owners in owned.items():
        for i in range(len(owners)):
            for j in range(i + 1, len(owners)):
                (pa, sa, wa), (pb, sb, wb) = owners[i], owners[j]
                if _overlap(wa, wb):
                    who = f"{pa} and {pb}" if pa != pb else f"{pa} (twice)"
                    problems.append(f"{teams.label(tid)} is picked twice: {who}.")
    return problems, resolved


# --------------------------------------------------------------------------
# Game classification
# --------------------------------------------------------------------------
NCAA_ROUND_KEYWORDS = [
    ("first four", "PI"),
    ("national championship", "CH"), ("national final", "CH"), ("title game", "CH"),
    ("national semifinal", "FF"), ("final four", "FF"),
    ("elite 8", "E8"), ("elite eight", "E8"), ("regional final", "E8"),
    ("sweet 16", "S16"), ("sweet sixteen", "S16"), ("regional semifinal", "S16"),
    ("2nd round", "R32"), ("second round", "R32"), ("round of 32", "R32"),
    ("1st round", "R64"), ("first round", "R64"), ("round of 64", "R64"),
]


def _is_final_stage(headline):
    stage = headline.lower().split(" - ")[-1].strip()
    if re.search(r"semi|quarter|round|1st|2nd|3rd|first|second|third", stage):
        return False
    return bool(re.search(r"final|championship|title", stage))


def classify(game, teams, season):
    """-> (kind, ncaa_round_or_None, is_conf_final)

    kind: 'reg' | 'conf_tourn' | 'ncaa' | 'other_post'
    """
    h = (game.get("headline") or "").lower()
    if "ncaa" in h:
        for word, rnd in NCAA_ROUND_KEYWORDS:
            if word in h:
                return "ncaa", rnd, False
        return "ncaa", None, False
    in_window = season["conf_tourney_start"] <= game["date"] <= season["conf_tourney_end"]
    same_conf = (teams.conf(game["home"]) and
                 teams.conf(game["home"]) == teams.conf(game["away"]))
    if in_window and same_conf and ("tournament" in h or "championship" in h):
        return "conf_tourn", None, _is_final_stage(game.get("headline") or "")
    if game.get("season_type") == 3:
        return "other_post", None, False
    return "reg", None, False


# --------------------------------------------------------------------------
# League-wide computations
# --------------------------------------------------------------------------
def _pct_better(a, b):
    """True if record a=(w,l) is strictly better than b=(w,l)."""
    (aw, al), (bw, bl) = a, b
    return Fraction(aw, aw + al) > Fraction(bw, bw + bl)


def conference_finish(games, classes, teams):
    """{team_id: rank} using conference win % with ties sharing a rank."""
    rec = defaultdict(lambda: [0, 0])
    for g in games:
        kind, _, _ = classes[g["id"]]
        if kind != "reg" or not g.get("conf") or not g.get("winner"):
            continue
        w = g["winner"]
        l = g["away"] if w == g["home"] else g["home"]
        rec[w][0] += 1
        rec[l][1] += 1
    by_conf = defaultdict(list)
    for tid, (w, l) in rec.items():
        if w + l:
            by_conf[teams.conf(tid)].append(tid)
    ranks = {}
    for conf, tids in by_conf.items():
        for t in tids:
            better = sum(1 for o in tids if _pct_better(tuple(rec[o]), tuple(rec[t])))
            ranks[t] = 1 + better
    return ranks


def conference_tourney_results(games, classes, teams):
    """{conference: (champion_id, runner_up_id, date)} from the latest flagged final."""
    finals = defaultdict(list)
    for g in games:
        kind, _, is_final = classes[g["id"]]
        if kind == "conf_tourn" and is_final and g.get("winner"):
            finals[teams.conf(g["home"])].append(g)
    out = {}
    for conf, gs in finals.items():
        g = max(gs, key=lambda x: x["date"])
        loser = g["away"] if g["winner"] == g["home"] else g["home"]
        out[conf] = (g["winner"], loser, g["date"])
    return out


CATEGORIES = [
    ("non_conf_wins", "Non-conference wins"),
    ("conf_wins", "Conference wins"),
    ("conf_tourn_wins", "Conf. tournament wins"),
    ("conf_tourn_finish", "Conf. tournament title / runner-up"),
    ("conf_finish", "Conference finish"),
    ("ncaa_seed", "NCAA seed"),
    ("ncaa_wins", "NCAA tournament wins"),
]
CAT_KEYS = [k for k, _ in CATEGORIES]
# Column order of each team's row in docs/ledger.json
LEDGER_COLS = CAT_KEYS + ["reg_wins", "reg_losses", "ncaa_win_count"]


def _blank():
    return {c: 0 for c in LEDGER_COLS}


def build_ledger(games, teams, seeds, season, today):
    """The core data: what every D1 team earned on every day.

    -> (days, meta) with days = {date: {team_id: {column: n}}}.
    One-time awards are dated: a conference tournament title on the day of the
    final, conference finish on `standings_final_date`, seeds on `selection_sunday`.
    The ledger contains no player information.
    """
    warnings = []
    last = max((g["date"] for g in games), default=None)
    if last:
        today = max(today, last)       # never evaluate "as of" a date before the newest game
    classes = {g["id"]: classify(g, teams, season) for g in games}
    ranks = conference_finish(games, classes, teams)
    finalized = today >= season["standings_final_date"]
    tourney = conference_tourney_results(games, classes, teams)
    days = defaultdict(lambda: defaultdict(_blank))

    unclassified = 0
    for g in games:
        w = g.get("winner")
        if not w:
            continue
        l = g["away"] if w == g["home"] else g["home"]
        kind, rnd, _ = classes[g["id"]]
        d = g["date"]
        if kind == "reg":
            days[d][w]["reg_wins"] += 1
            days[d][l]["reg_losses"] += 1
            if g.get("conf"):
                days[d][w]["conf_wins"] += rules.CONF_WIN
            else:
                days[d][w]["non_conf_wins"] += rules.NON_CONF_WIN
        elif kind == "conf_tourn":
            days[d][w]["conf_tourn_wins"] += rules.CONF_TOURN_WIN
        elif kind == "ncaa":
            if rnd is None:
                unclassified += 1
                continue
            days[d][w]["ncaa_wins"] += rules.NCAA_ROUND_POINTS[rnd]
            days[d][w]["ncaa_win_count"] += 1
    if unclassified:
        warnings.append(
            f"{unclassified} NCAA tournament game(s) could not be matched to a round, "
            "so their points are missing. Check the headline text in data/games.json.")

    notes = defaultdict(list)
    for conf, (champ, runner, d) in tourney.items():
        days[d][champ]["conf_tourn_finish"] += rules.CONF_TOURN_CHAMPION
        days[d][runner]["conf_tourn_finish"] += rules.CONF_TOURN_RUNNER_UP
        notes[champ].append(f"{conf} tournament champion")
        notes[runner].append(f"{conf} tournament runner-up")

    if finalized:
        for tid, rank in ranks.items():
            pts = rules.CONF_FINISH.get(rank, 0)
            if pts:
                days[season["standings_final_date"]][tid]["conf_finish"] += pts

    sel = season.get("selection_sunday", "2027-03-14")
    for tid, seed in seeds.items():
        days[sel][tid]["ncaa_seed"] += rules.seed_points(seed)

    return days, {"warnings": warnings, "finalized": finalized, "ranks": ranks,
                  "seeds": seeds, "notes": notes}


def compute_team_points(games, teams, seeds, season, today):
    """Season totals per team, summed from the ledger. -> (info, warnings, finalized)"""
    days, meta = build_ledger(games, teams, seeds, season, today)
    info = defaultdict(lambda: {
        "points": {c: 0 for c in CAT_KEYS}, "reg_wins": 0, "reg_losses": 0,
        "ncaa_wins": 0, "conf_rank": None, "seed": None, "notes": [],
    })
    for rows in days.values():
        for tid, r in rows.items():
            for c in CAT_KEYS:
                info[tid]["points"][c] += r[c]
            info[tid]["reg_wins"] += r["reg_wins"]
            info[tid]["reg_losses"] += r["reg_losses"]
            info[tid]["ncaa_wins"] += r["ncaa_win_count"]
    for tid, rank in meta["ranks"].items():
        info[tid]["conf_rank"] = rank
    for tid, seed in meta["seeds"].items():
        info[tid]["seed"] = seed
    for tid, n in meta["notes"].items():
        info[tid]["notes"] = n
    for v in info.values():
        v["total"] = sum(v["points"].values())
    return info, meta["warnings"], meta["finalized"]


def ledger_document(games, teams, seeds, season, today):
    """The compact JSON written to docs/ledger.json and read by the web app."""
    days, meta = build_ledger(games, teams, seeds, season, today)
    return {
        "season_label": season.get("label", ""),
        "standings_final": meta["finalized"],
        "warnings": meta["warnings"],
        "columns": LEDGER_COLS,
        "categories": [{"key": k, "label": l} for k, l in CATEGORIES],
        "teams": {tid: {"n": teams.raw[tid]["name"], "s": teams.label(tid), "c": teams.conf(tid)}
                  for tid in sorted(teams.raw, key=int)},
        "ranks": {tid: r for tid, r in meta["ranks"].items()},
        "days": {d: {tid: [row[c] for c in LEDGER_COLS] for tid, row in sorted(rows.items())
                     if any(row.values())}
                 for d, rows in sorted(days.items())},
    }


# --------------------------------------------------------------------------
# Players: a lookup into the ledger
# --------------------------------------------------------------------------
def _norm_stints(val):
    """resolved slot value -> [(team_id, start|None, end|None)]. A bare id means all season."""
    if isinstance(val, str):
        return [(val, None, None)]
    return [tuple(s) for s in val]


def owned_total(days, stints, through=None):
    """Points a slot earned for its owner: each team counts only on days it was owned."""
    total = {c: 0 for c in CAT_KEYS}
    rec = [0, 0, 0]
    for d, rows in days.items():
        if through and d > through:
            continue
        for tid, start, end in stints:
            if tid in rows and (start is None or d >= start) and (end is None or d < end):
                r = rows[tid]
                for c in CAT_KEYS:
                    total[c] += r[c]
                rec[0] += r["reg_wins"]
                rec[1] += r["reg_losses"]
                rec[2] += r["ncaa_win_count"]
    return total, rec


def _rank_players(players):
    players.sort(key=lambda p: (-p["total"], p["name"].lower()))
    prev, rank = None, 0
    for i, p in enumerate(players, 1):
        if p["total"] != prev:
            rank, prev = i, p["total"]
        p["rank"] = rank
        p["tied"] = sum(1 for q in players if q["total"] == p["total"]) > 1


def build_scores(config, teams, games, seeds, today, resolved):
    """Reference leaderboard for a continuous league (the web app does the same sum in
    the browser; tests check the two agree)."""
    season = config["season"]
    last_date = max((g["date"] for g in games), default=None)
    if last_date:
        today = max(today, last_date)
    days, meta = build_ledger(games, teams, seeds, season, today)
    as_of = max(days) if days else None
    info, _, _ = compute_team_points(games, teams, seeds, season, today)

    players = []
    for name, slots in resolved.items():
        rows, total, delta = [], 0, 0
        for slot in rules.SLOTS:
            if slot not in slots:
                continue
            stints = _norm_stints(slots[slot])
            pts, rec = owned_total(days, stints)
            day_pts = sum(owned_total({as_of: days[as_of]}, stints)[0].values()) if as_of else 0
            cur = stints[-1][0]                           # team on the roster right now
            t = info.get(cur, {})
            total += sum(pts.values())
            delta += day_pts
            rows.append({
                "slot": slot, "team": teams.label(cur), "conference": teams.conf(cur),
                "total": sum(pts.values()), "points": pts, "record": f"{rec[0]}-{rec[1]}",
                "conf_rank": t.get("conf_rank"), "seed": t.get("seed"), "ncaa_wins": rec[2],
                "notes": t.get("notes", []),
                "history": [teams.label(s[0]) for s in stints] if len(stints) > 1 else [],
            })
        players.append({"name": name, "total": total, "delta": delta, "teams": rows})
    _rank_players(players)
    return {
        "as_of": as_of, "standings_final": meta["finalized"],
        "categories": [{"key": k, "label": l} for k, l in CATEGORIES],
        "league": config.get("league_name", "Fantasy College Basketball"),
        "season_label": season.get("label", ""), "buy_in": config.get("buy_in"),
        "warnings": meta["warnings"], "players": players,
    }
