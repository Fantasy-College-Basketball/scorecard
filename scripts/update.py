#!/usr/bin/env python3
"""Nightly job: fetch new results, rebuild the ledger and the league files.

  python scripts/update.py              fetch the last few days, rebuild
  python scripts/update.py --backfill   fetch every day since the season began
  python scripts/update.py --teams      refresh data/teams.json (conference lists)
  python scripts/update.py --offline    rebuild from saved data, no network
  python scripts/update.py --check      only validate the picks in config.json
  python scripts/update.py --print      also print each league's standings here

Outputs (read by the web app):
  docs/ledger.json   what every D1 team earned each day. No player info in it.
  docs/leagues.json  each league's players and rosters, as team ids + ownership dates.
"""
import argparse
import datetime as dt
import json
import os
import sys
from zoneinfo import ZoneInfo

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)

import score  # noqa: E402

CONFIG = os.path.join(ROOT, "config.json")
TEAMS = os.path.join(ROOT, "data", "teams.json")
GAMES = os.path.join(ROOT, "data", "games.json")
SEEDS = os.path.join(ROOT, "data", "seeds.json")
LEDGER = os.path.join(ROOT, "docs", "ledger.json")
LEAGUES = os.path.join(ROOT, "docs", "leagues.json")


def load(path, default):
    if not os.path.exists(path):
        return default
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def save(path, obj, compact=False):
    with open(path, "w", encoding="utf-8") as f:
        if compact:
            json.dump(obj, f, separators=(",", ":"), sort_keys=True, ensure_ascii=False)
        else:
            json.dump(obj, f, indent=1, sort_keys=True, ensure_ascii=False)
        f.write("\n")


def save_if_changed(path, doc, compact=False):
    """Rewrite only when the content changed, so the nightly job doesn't make empty commits."""
    old = load(path, {})
    old.pop("generated_at", None)
    if old == doc:
        return False
    out = dict(doc)
    out["generated_at"] = dt.datetime.now(ZoneInfo("America/New_York")).strftime("%Y-%m-%d %I:%M %p ET")
    save(path, out, compact)
    return True


def leagues_in(config):
    """config.json holds a list of leagues. (An old-style file with a top-level
    "players" list is treated as one continuous league.)"""
    if "leagues" in config:
        return config["leagues"]
    return [{"id": "main", "name": config.get("league_name", "Fantasy College Basketball"),
             "type": "continuous", "buy_in": config.get("buy_in"), "players": config.get("players", [])}]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--backfill", action="store_true")
    ap.add_argument("--teams", action="store_true")
    ap.add_argument("--offline", action="store_true")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--print", action="store_true", dest="show")
    ap.add_argument("--days", type=int, default=3, help="how many recent days to re-fetch")
    args = ap.parse_args()

    config = load(CONFIG, None)
    if config is None:
        sys.exit("config.json is missing.")
    season = config["season"]
    today = dt.datetime.now(ZoneInfo("America/New_York")).date()

    if args.teams or (not os.path.exists(TEAMS) and not args.offline):
        import fetch_espn
        year = int(season["label"].split("-")[0]) + 1     # ESPN names a season by its end year
        teams_raw = fetch_espn.fetch_teams(year)
        save(TEAMS, teams_raw)
        print(f"Saved {len(teams_raw)} teams to data/teams.json")
        if args.teams:
            return

    teams = score.Teams(load(TEAMS, {}))
    if not teams.raw:
        sys.exit("data/teams.json is empty. Run: python scripts/update.py --teams")

    # Validate every league. A player whose picks are all blank is an unfilled template row.
    league_docs, all_problems, resolved_by_league = [], [], {}
    for lg in leagues_in(config):
        lg = dict(lg)
        lg["players"] = [p for p in lg.get("players", [])
                         if any(str(v).strip() if isinstance(v, str) else v for v in p.get("picks", {}).values())]
        problems, resolved = score.validate_picks(lg, teams)
        all_problems += [f"[{lg.get('name', lg.get('id'))}] {p}" for p in problems]
        resolved_by_league[lg.get("id", lg.get("name"))] = (lg, resolved)
        league_docs.append({
            "id": lg.get("id") or lg["name"], "name": lg["name"],
            "type": lg.get("type", "continuous"), "buy_in": lg.get("buy_in"),
            "players": [{"name": n, "slots": {slot: [list(s) for s in stints]
                                              for slot, stints in slots.items()}}
                        for n, slots in resolved.items()],
        })
    if all_problems:
        print("Problems in config.json:")
        for p in all_problems:
            print("  -", p)
        sys.exit(1)
    if args.check:
        n = sum(len(d["players"]) for d in league_docs)
        print(f"OK: {len(league_docs)} league(s), {n} player(s), all picks valid.")
        return

    games = {g["id"]: g for g in load(GAMES, [])}
    if not args.offline:
        import fetch_espn
        start = dt.date.fromisoformat(season["season_start"]) if args.backfill \
            else today - dt.timedelta(days=args.days)
        end = min(today, dt.date.fromisoformat(season.get("season_end", "2027-04-15")))
        day = start
        fetched = 0
        while day <= end:
            for g in fetch_espn.fetch_day(day.isoformat()):
                games[g["id"]] = g
                fetched += 1
            day += dt.timedelta(days=1)
        print(f"Fetched {fetched} completed games ({start} to {end}); {len(games)} stored.")
        save(GAMES, sorted(games.values(), key=lambda g: (g["date"], g["id"])))

    seeds = {}
    for name, seed in load(SEEDS, {}).items():
        try:
            seeds[teams.resolve(name)] = int(seed)
        except ValueError as e:
            sys.exit(f"data/seeds.json: {e}")

    ledger = score.ledger_document(list(games.values()), teams, seeds, season, today.isoformat())
    changed = save_if_changed(LEDGER, ledger, compact=True)
    changed |= save_if_changed(LEAGUES, {"leagues": league_docs})
    print("Updated." if changed else "No change.")
    for w in ledger["warnings"]:
        print("WARNING:", w)

    if args.show:
        for lid, (lg, resolved) in resolved_by_league.items():
            doc = score.build_scores(lg | {"season": season}, teams, list(games.values()),
                                     seeds, today.isoformat(), resolved)
            print(f"\n{lg['name']}  (through {doc['as_of']})")
            for p in doc["players"]:
                print(f"  {p['rank']:>2}. {p['name']:<20} {p['total']:>5}   {p['delta']:+d}")


if __name__ == "__main__":
    main()
