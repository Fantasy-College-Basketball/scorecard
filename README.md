# Fantasy College Basketball scorecard

A free web app that runs on phones. Each night a GitHub Action pulls the day's results from
ESPN's public feeds and scores **every Division I team**. The app then looks up each player's
9 teams and adds them up. No server, database, logins or paid services.

```
config.json            seasons dates + your leagues, players and picks (the file you edit)
data/seeds.json        NCAA seeds, entered once on Selection Sunday
data/teams.json        every D1 team and its conference (fetched automatically)
data/games.json        every result so far (fetched automatically)
docs/index.html        the app (GitHub Pages serves this folder)
docs/ledger.json       what every D1 team earned on every day. Contains no player info.
docs/leagues.json      each league's rosters, rewritten nightly from config.json
docs/demo/             made-up league; open the app with ?demo to see it
scripts/rules.py       every point value in one place
tests/                 hand-checked scenarios for each rule
.github/workflows/     the nightly job
```

Because the ledger is per team and per day, the same data can power any league format:
a **continuous** league adds a team's days from the start; a **weekly** league (planned) would add
only the days inside each week.

## One-time setup

1. **Put the files in the repo.** On github.com, open the repo → **Add file → Upload files**, and drag in
   everything from this folder *except* the hidden `.github` folder (Mac Finder and Windows hide it, so it
   usually won't drag). Commit. Then add that one file by hand: **Add file → Create new file**, type
   `.github/workflows/nightly.yml` as the name (typing the slashes makes the folders), paste in the contents
   of `nightly.yml` from this folder, and commit. If you use git on your computer instead, `git add -A` picks up
   `.github` automatically.
2. **Repo → Settings → Actions → General → Workflow permissions →** "Read and write permissions" → Save.
3. **First run.** Actions → "Nightly update" → Run workflow, tick **Refresh conference lists** and **Backfill** → Run.
   Afterwards `data/teams.json` lists every team and its conference.
4. **Publish.** Settings → Pages → Deploy from a branch → `main` → folder `/docs`. (On a free organization
   this needs a public repo: Settings → General → Change visibility.)
   App address: `https://fantasy-college-basketball.github.io/scorecard/`
5. **Put it on a phone's home screen:** Share → Add to Home Screen (iPhone), or menu → Add to Home screen (Android).

## Adding players

Edit `config.json`. Each player has 9 slots. Type each team's name as it appears in `data/teams.json`
(short names like `Duke` usually work). Use nicknames if the repo will be public.

```json
{ "name": "Big Mike",
  "picks": { "ACC": "Duke", "Big 10": "Purdue", "Big 12": "Kansas", "Big East": "UConn", "SEC": "Kentucky",
             "Mid-Major 1": "Gonzaga", "Mid-Major 2": "Saint Mary's",
             "At-Large 1": "Houston", "At-Large 2": "Arizona" } }
```

Mid-major means any conference other than the five named slots. The nightly job checks every pick and fails with
a plain-English message if a team is picked twice, sits in the wrong slot, or is misspelled.
To check before committing: `python scripts/update.py --check`

## Add / drop and trades

A slot can hold a list of teams with start dates instead of one name. Each team counts from its
`from` date until the next one starts:

```json
"ACC": [ { "team": "Duke" }, { "team": "North Carolina", "from": "2027-01-15" } ]
```

Points follow the **owner on the day they were earned**: the dropped team's earlier points stay with
the player, and the new team's points count only from the add date. A trade is the same edit for two
players on the same date, with each taking the other's team. The checker rejects a team owned by two
players at once, a replacement in the wrong conference for the slot, and dates out of order.

One thing to decide as a group: one-time awards (conference tournament title, conference finish, NCAA seed) go
to whoever owns the team on the day they're dated (the final, `standings_final_date`, Selection Sunday),
so a pickup just before one of those dates collects it. Consider an add/drop deadline.

## During the season

- Nothing. The job runs at about 4–5 a.m. Eastern. To force an update: Actions → Nightly update → Run workflow.
- **Selection Sunday:** add the seeds to `data/seeds.json`, e.g. `{"Duke": 1, "Gonzaga": 3}`. Everything else
  in the NCAA tournament is automatic.
- Individual awards (conference POY, All-American, National POY) are not scored by the app.

## Dates to confirm (config.json → season)

| Setting | Current value | Meaning |
|---|---|---|
| `season_start` | 2026-11-02 | first day fetched when backfilling |
| `conf_tourney_start` / `_end` | 2027-03-02 / 03-15 | window in which same-conference "Tournament" games count as conference tournament games |
| `standings_final_date` | 2027-03-08 | conference-finish points are added from this date |
| `selection_sunday` | 2027-03-14 | date NCAA seed points are credited |

These are estimates from the usual calendar. Adjust them once the real schedule is published.

## Verify in the first week of real games

The scoring is covered by tests (`python -m unittest discover -s tests`). The ESPN fetching code could
not be tested live before the season, so check:

1. `data/teams.json` has about 360 teams and the conferences look right.
2. After a few nights, team records in the **All teams** tab match ESPN's.
3. A conference game scores 3 and a non-conference game 1 (ESPN's conference-game flag decides).
4. Early March: conference tournament champions appear. Late March: NCAA rounds are recognized. Any NCAA
   game that can't be placed in a round shows a warning banner; fix the keywords in `scripts/score.py`
   (`NCAA_ROUND_KEYWORDS`).

## How the rules are applied

- Points do not stack: conference win 3, non-conference win 1, NCAA win = the round value only.
- NIT, CBI and other non-NCAA postseason games score nothing.
- Conference finish is ranked by conference win percentage; ties share the points and the next place is skipped.
- Conference standings count only games ESPN flags as conference games, so early-season tournaments never count.
