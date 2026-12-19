#!/usr/bin/env python3
"""Builds docs/demo.json from a made-up league (fictional schools, random games)
by running the real update.py pipeline in a scratch folder. Dev tool only."""
import json
import os
import random
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
rnd = random.Random(7)

CONFS = ["ACC", "Big Ten", "Big 12", "Big East", "SEC", "Ivy League", "Mountain West", "Sun Belt"]
STEMS = ["Lakeview", "Ridgemont", "Cedar Falls", "Harbor", "Summit", "Prairie", "Redwood", "Granite",
         "Bayfront", "Highland", "Stonebridge", "Maple Hill"]
teams, by_conf, tid = {}, {}, 100
for conf in CONFS:
    by_conf[conf] = []
    for stem in rnd.sample(STEMS, 8):
        tid += 1
        teams[str(tid)] = {"name": f"{stem} {conf} Foxes", "short": f"{stem} {conf}",
                           "location": stem, "abbr": f"T{tid}", "conference": conf}
        by_conf[conf].append(str(tid))

strength = {t: rnd.random() for t in teams}
games, gid = [], 0


def play(date, a, b, conf=False, headline="", st=2):
    global gid
    gid += 1
    w = a if rnd.random() < 0.5 + (strength[a] - strength[b]) * 0.6 else b
    games.append({"id": str(gid), "date": date, "season_type": st, "headline": headline, "conf": conf,
                  "home": a, "away": b, "home_score": 75 if w == a else 66,
                  "away_score": 75 if w == b else 66, "winner": w})


allteams = list(teams)
for d in range(12):                                     # non-conference, Nov-Dec
    for _ in range(40):
        a, b = rnd.sample(allteams, 2)
        if teams[a]["conference"] != teams[b]["conference"]:
            play(f"2026-11-{3 + d:02d}", a, b)
for conf, ts in by_conf.items():                        # conference play, Jan-Feb
    for i, a in enumerate(ts):
        for b in ts[i + 1:]:
            play(f"2027-02-{rnd.randint(1, 25):02d}", a, b, conf=True)
for conf, ts in by_conf.items():                        # conference tournament, March
    top = sorted(ts, key=lambda t: -strength[t])[:4]
    play("2027-03-04", top[0], top[3], headline=f"{conf} Tournament - Semifinal")
    play("2027-03-04", top[1], top[2], headline=f"{conf} Tournament - Semifinal")
    f = [g for g in games[-2:]]
    a, b = f[0]["winner"], f[1]["winner"]
    play("2027-03-06", a, b, headline=f"{conf} Tournament - Championship")
field = sorted(allteams, key=lambda t: -strength[t])[:32]
seeds = {teams[t]["short"]: 1 + i // 2 for i, t in enumerate(field[:32])}
seeds = {k: min(v, 16) for k, v in seeds.items()}
rounds = ["1st Round", "2nd Round", "Sweet 16", "Elite 8", "Final Four", "National Championship"]
alive = field[:]
for r, name in enumerate(rounds):
    nxt = []
    for i in range(0, len(alive) - 1, 2):
        before = len(games)
        play(f"2027-03-{18 + r * 3:02d}", alive[i], alive[i + 1],
             headline=f"NCAA Men's Basketball Championship - {name}")
        nxt.append(games[before]["winner"])
    alive = nxt
    if len(alive) < 2:
        break


def pick(conf_list, used, n=1):
    out = []
    pool = sorted([t for c in conf_list for t in by_conf[c]], key=lambda t: -strength[t] + rnd.random() * 0.7)
    for t in pool:
        if t not in used:
            used.add(t)
            out.append(teams[t]["name"])
        if len(out) == n:
            break
    return out


used, players = set(), []
for nick in ["Big Mike", "Coach D", "Slim", "Prof", "Dubs"]:
    p = {}
    for slot, conf in [("ACC", "ACC"), ("Big 10", "Big Ten"), ("Big 12", "Big 12"),
                       ("Big East", "Big East"), ("SEC", "SEC")]:
        p[slot] = pick([conf], used)[0]
    p["Mid-Major 1"], p["Mid-Major 2"] = pick(["Ivy League", "Mountain West", "Sun Belt"], used, 2)
    p["At-Large 1"] = pick(CONFS, used)[0]
    p["At-Large 2"] = pick(CONFS, used)[0]
    players.append({"name": nick, "picks": p})

# One roster move so the demo shows add/drop: the first player swaps their ACC team in mid-January.
spare = pick(["ACC"], used)[0]
first = players[0]["picks"]
players[0]["picks"]["ACC"] = [{"team": first["ACC"]}, {"team": spare, "from": "2027-01-15"}]

config = json.load(open(os.path.join(ROOT, "config.json")))
config["leagues"] = [{"id": "demo", "name": "Demo League (made-up teams)", "type": "continuous",
                      "buy_in": "$20", "players": players}]

work = tempfile.mkdtemp()
try:
    shutil.copytree(HERE, os.path.join(work, "scripts"), ignore=shutil.ignore_patterns("__pycache__"))
    for sub in ("data", "docs"):
        os.makedirs(os.path.join(work, sub))
    json.dump(config, open(os.path.join(work, "config.json"), "w"))
    json.dump(teams, open(os.path.join(work, "data", "teams.json"), "w"))
    json.dump(games, open(os.path.join(work, "data", "games.json"), "w"))
    json.dump(seeds, open(os.path.join(work, "data", "seeds.json"), "w"))
    r = subprocess.run([sys.executable, "-I", os.path.join(work, "scripts", "update.py"), "--offline", "--print"],
                       cwd=work, capture_output=True, text=True)
    print(r.stdout, r.stderr)
    if r.returncode:
        sys.exit(r.returncode)
    out = os.path.join(ROOT, "docs", "demo")
    os.makedirs(out, exist_ok=True)
    for name in ("ledger.json", "leagues.json"):
        shutil.copy(os.path.join(work, "docs", name), os.path.join(out, name))
    print("wrote docs/demo/")
finally:
    shutil.rmtree(work, ignore_errors=True)
