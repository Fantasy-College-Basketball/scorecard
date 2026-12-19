"""Hand-checked scenarios for every scoring rule.  Run:  python -m unittest discover -s tests"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))

import rules                      # noqa: E402
import score                      # noqa: E402

SEASON = {
    "label": "2026-27",
    "season_start": "2026-11-02",
    "conf_tourney_start": "2027-03-01",
    "conf_tourney_end": "2027-03-15",
    "standings_final_date": "2027-03-08",
}

T = {
    "1": {"name": "Duke Blue Devils", "short": "Duke", "conference": "ACC"},
    "2": {"name": "North Carolina Tar Heels", "short": "UNC", "conference": "Atlantic Coast Conference"},
    "3": {"name": "Wake Forest Demon Deacons", "short": "Wake Forest", "conference": "ACC"},
    "4": {"name": "NC State Wolfpack", "short": "NC State", "conference": "ACC"},
    "10": {"name": "Penn Quakers", "short": "Penn", "conference": "Ivy League"},
    "11": {"name": "Yale Bulldogs", "short": "Yale", "conference": "Ivy League"},
}
TEAMS = score.Teams(T)
_n = [0]


def game(date, home, away, winner, conf=False, headline="", season_type=2):
    _n[0] += 1
    return {"id": str(_n[0]), "date": date, "home": home, "away": away,
            "home_score": 70 if winner == home else 60,
            "away_score": 70 if winner == away else 60,
            "winner": winner, "conf": conf, "headline": headline,
            "season_type": season_type}


NCAA = "NCAA Men's Basketball Championship - East Region - "
GAMES = [
    # regular season
    game("2026-11-10", "1", "10", "1"),                          # Duke non-conf win
    game("2027-01-05", "1", "2", "1", conf=True),                # Duke over UNC
    game("2027-01-12", "1", "3", "1", conf=True),                # Duke over Wake
    game("2027-01-19", "2", "3", "2", conf=True),                # UNC over Wake
    game("2027-02-02", "4", "3", "4", conf=True),                # NC State over Wake
    game("2027-02-09", "2", "10", "10"),                         # UNC loses non-conf
    # conference tournament
    game("2027-03-03", "1", "2", "1", headline="ACC Men's Basketball Championship - 1st Round"),
    game("2027-03-04", "4", "3", "4", headline="ACC Tournament - Quarterfinal"),
    game("2027-03-05", "1", "2", "1", headline="ACC Tournament - Semifinal"),
    game("2027-03-06", "1", "4", "1", headline="ACC Tournament - Championship"),
    # NCAA tournament
    game("2027-03-16", "4", "11", "4", headline="NCAA Men's Basketball Championship - First Four"),
    game("2027-03-19", "1", "10", "1", headline=NCAA + "1st Round"),
    game("2027-03-21", "1", "2", "1", headline=NCAA + "2nd Round"),
    # NIT is worth nothing
    game("2027-03-20", "3", "11", "3", headline="NIT - Quarterfinal", season_type=3),
]
SEEDS = {"1": 1, "4": 11}


class Scenario(unittest.TestCase):
    def setUp(self):
        self.info, self.warn, self.final = score.compute_team_points(
            GAMES, TEAMS, SEEDS, SEASON, today="2027-03-25")

    def pts(self, tid):
        return self.info[tid]["points"]

    def test_duke_every_category(self):
        p = self.pts("1")
        self.assertEqual(p["non_conf_wins"], 1)       # 1 non-conference win
        self.assertEqual(p["conf_wins"], 6)           # 2 conference wins x 3 (no stacking with the 1 pt)
        self.assertEqual(p["conf_tourn_wins"], 9)     # 3 conf-tourney wins x 3
        self.assertEqual(p["conf_tourn_finish"], 20)  # champion
        self.assertEqual(p["conf_finish"], 40)        # tied for 1st
        self.assertEqual(p["ncaa_seed"], 9)           # 1 seed
        self.assertEqual(p["ncaa_wins"], 16)          # R64 6 + R32 10
        self.assertEqual(self.info["1"]["total"], 101)

    def test_tied_first_then_skip(self):
        # Duke 2-0 and NC State 1-0 are both 100%: both rank 1, next team is 3rd
        self.assertEqual(self.info["1"]["conf_rank"], 1)
        self.assertEqual(self.info["4"]["conf_rank"], 1)
        self.assertEqual(self.info["2"]["conf_rank"], 3)   # UNC 1-1
        self.assertEqual(self.info["3"]["conf_rank"], 4)   # Wake 0-3
        self.assertEqual(self.pts("4")["conf_finish"], 40)
        self.assertEqual(self.pts("2")["conf_finish"], 10)
        self.assertEqual(self.pts("3")["conf_finish"], 5)

    def test_nc_state(self):
        p = self.pts("4")
        self.assertEqual(p["conf_wins"], 3)           # one regular-season conference win
        self.assertEqual(p["conf_tourn_wins"], 3)     # quarterfinal win; lost the final
        self.assertEqual(self.info["4"]["total"], 3 + 3 + 5 + 40 + 3 + 2)   # = 56

    def test_unc_and_wake(self):
        self.assertEqual(self.info["2"]["total"], 3 + 0 + 10)   # one conf win + rank 3
        self.assertEqual(self.pts("3")["non_conf_wins"], 0)     # NIT win is worth nothing
        self.assertEqual(self.info["3"]["total"], 5)            # rank 4 only

    def test_runner_up(self):
        self.assertEqual(self.pts("4")["conf_tourn_finish"], 5)

    def test_first_four_and_seed(self):
        self.assertEqual(self.pts("4")["ncaa_wins"], 2)
        self.assertEqual(self.pts("4")["ncaa_seed"], 3)         # 11 seed

    def test_standings_not_awarded_early(self):
        played = [g for g in GAMES if g["date"] <= "2027-02-20"]      # a real feed never has future games
        info, _, final = score.compute_team_points(played, TEAMS, {}, SEASON, today="2027-02-20")
        self.assertFalse(final)
        self.assertEqual(info["1"]["points"]["conf_finish"], 0)
        self.assertEqual(info["1"]["conf_rank"], 1)             # shown, just not scored yet

    def test_no_warnings(self):
        self.assertEqual(self.warn, [])


class Classifier(unittest.TestCase):
    def c(self, headline, date="2027-03-20", home="1", away="3", st=2):
        g = {"id": "x", "date": date, "home": home, "away": away, "headline": headline,
             "season_type": st}
        return score.classify(g, TEAMS, SEASON)

    def test_ncaa_rounds(self):
        base = "NCAA Men's Basketball Championship - "
        cases = {
            "First Four": "PI", "South Region - 1st Round": "R64",
            "West Region - 2nd Round": "R32", "East Region - Sweet 16": "S16",
            "Midwest Region - Elite 8": "E8", "Final Four": "FF",
            "National Championship": "CH",
        }
        for tail, rnd in cases.items():
            self.assertEqual(self.c(base + tail)[:2], ("ncaa", rnd), tail)

    def test_conf_final_detection(self):
        self.assertTrue(self.c("ACC Tournament - Championship", "2027-03-06")[2])
        self.assertTrue(self.c("Big East Tournament - Final", "2027-03-06")[2])
        self.assertFalse(self.c("ACC Tournament - Semifinal", "2027-03-05")[2])
        self.assertFalse(self.c("ACC Men's Basketball Championship - 1st Round", "2027-03-03")[2])

    def test_preseason_event_is_regular(self):
        self.assertEqual(self.c("Maui Invitational - Championship", "2026-11-26")[0], "reg")

    def test_cross_conference_not_conf_tourney(self):
        self.assertEqual(self.c("Some Tournament - Final", "2027-03-06", "1", "10")[0], "reg")


def make_world():
    """A tiny league with 4 teams in every conference we need."""
    raw, i = {}, 0
    for conf in ["ACC", "Big Ten", "Big 12", "Big East", "SEC", "Ivy League", "Mountain West"]:
        for k in range(1, 5):
            i += 1
            raw[str(i)] = {"name": f"{conf} Team {k}", "short": f"{conf} {k}", "conference": conf}
    return score.Teams(raw)


def picks(w, offset=0):
    n = lambda c, k: f"{c} Team {k + offset}"
    return {
        "ACC": n("ACC", 1), "Big 10": n("Big Ten", 1), "Big 12": n("Big 12", 1),
        "Big East": n("Big East", 1), "SEC": n("SEC", 1),
        "Mid-Major 1": n("Ivy League", 1), "Mid-Major 2": n("Mountain West", 1),
        "At-Large 1": "Big Ten Team 4", "At-Large 2": "SEC Team 4",
    }


class Validation(unittest.TestCase):
    def setUp(self):
        self.w = make_world()

    def test_valid_two_players(self):
        cfg = {"players": [{"name": "A", "picks": picks(self.w, 0)},
                           {"name": "B", "picks": {**picks(self.w, 1), "At-Large 1": "ACC Team 4",
                                                   "At-Large 2": "Big 12 Team 4"}}]}
        problems, resolved = score.validate_picks(cfg, self.w)
        self.assertEqual(problems, [])
        self.assertEqual(len(resolved["A"]), 9)

    def test_duplicate_team(self):
        cfg = {"players": [{"name": "A", "picks": picks(self.w)},
                           {"name": "B", "picks": picks(self.w)}]}
        problems, _ = score.validate_picks(cfg, self.w)
        self.assertTrue(any("picked twice" in p for p in problems))

    def test_wrong_conference_in_slot(self):
        p = picks(self.w)
        p["SEC"] = "ACC Team 4"
        problems, _ = score.validate_picks({"players": [{"name": "A", "picks": p}]}, self.w)
        self.assertTrue(any("isn't allowed in this slot" in x for x in problems))

    def test_power_team_in_mid_major_slot(self):
        p = picks(self.w)
        p["Mid-Major 1"] = "SEC Team 3"
        problems, _ = score.validate_picks({"players": [{"name": "A", "picks": p}]}, self.w)
        self.assertTrue(any("Mid-Major 1" in x for x in problems))

    def test_missing_slot_and_typo(self):
        p = picks(self.w)
        del p["Big 12"]
        p["ACC"] = "ACC Tema 1"
        problems, _ = score.validate_picks({"players": [{"name": "A", "picks": p}]}, self.w)
        self.assertTrue(any("slot 'Big 12' is empty" in x for x in problems))
        self.assertTrue(any("Did you mean" in x for x in problems))


class Leaderboard(unittest.TestCase):
    def test_totals_ranks_and_movement(self):
        resolved = {"Ann": {"ACC": "1"}, "Bo": {"ACC": "2"}, "Cy": {"ACC": "3"}, "Di": {"ACC": "4"}}
        cfg = {"season": SEASON, "league_name": "Test"}
        doc = score.build_scores(cfg, TEAMS, GAMES, SEEDS, "2027-03-25", resolved)
        by = {p["name"]: p for p in doc["players"]}
        self.assertEqual(by["Ann"]["total"], 101)
        self.assertEqual(doc["players"][0]["name"], "Ann")
        self.assertEqual(by["Ann"]["rank"], 1)
        self.assertEqual(doc["as_of"], "2027-03-21")
        # last game day (2027-03-21): Duke's R32 win = 10 points
        self.assertEqual(by["Ann"]["delta"], 10)
        self.assertEqual(by["Bo"]["delta"], 0)

    def test_tied_players_share_rank(self):
        doc = score.build_scores({"season": SEASON}, TEAMS, [], {}, "2026-12-01",
                                 {"A": {"ACC": "1"}, "B": {"ACC": "2"}})
        self.assertEqual([p["rank"] for p in doc["players"]], [1, 1])
        self.assertTrue(all(p["tied"] for p in doc["players"]))


if __name__ == "__main__":
    unittest.main()


class MovementConsistency(unittest.TestCase):
    def test_delta_never_negative_when_clock_is_behind_data(self):
        # "today" earlier than the data (as in a replayed season): must not flip standings on/off
        doc = score.build_scores({"season": SEASON}, TEAMS, GAMES, SEEDS, "2026-10-01",
                                 {"Ann": {"ACC": "1"}})
        self.assertTrue(doc["standings_final"])
        self.assertEqual(doc["players"][0]["delta"], 10)


class AddDropTrades(unittest.TestCase):
    """Rosters change by date; points follow whoever owns the team on the day they're earned."""

    def cfg(self, slots_a, slots_b=None):
        base = {s: "" for s in rules.SLOTS}
        players = [{"name": "A", "picks": {**base, **slots_a}}]
        if slots_b is not None:
            players.append({"name": "B", "picks": {**base, **slots_b}})
        return {"players": players}

    def test_stints_resolve_with_dates(self):
        cfg = self.cfg({"ACC": [{"team": "Duke"}, {"team": "UNC", "from": "2027-01-15"}]})
        problems, resolved = score.validate_picks(cfg, TEAMS)
        self.assertFalse([p for p in problems if "ACC" in p])
        self.assertEqual(resolved["A"]["ACC"], [("1", None, "2027-01-15"), ("2", "2027-01-15", None)])

    def test_points_follow_the_owner_on_the_day(self):
        # A owns Duke until Jan 15, then UNC.  Duke's Jan 5 + Jan 12 conf wins (6) count, its later
        # points do not; UNC's Jan 19 conf win (3) and later points do, its earlier ones do not.
        days, _ = score.build_ledger(GAMES, TEAMS, SEEDS, SEASON, "2027-03-25")
        stints = [("1", None, "2027-01-15"), ("2", "2027-01-15", None)]
        pts, _ = score.owned_total(days, stints)
        self.assertEqual(pts["conf_wins"], 3 + 3 + 3)         # Duke Jan 5, Duke Jan 12, UNC Jan 19
        self.assertEqual(pts["non_conf_wins"], 1)             # Duke's Nov 10 win only (UNC lost its non-conf)
        self.assertEqual(pts["conf_tourn_finish"], 0)         # Duke's title came after the drop
        self.assertEqual(pts["ncaa_wins"], 0)

    def test_trade_swaps_future_points_only(self):
        days, _ = score.build_ledger(GAMES, TEAMS, SEEDS, SEASON, "2027-03-25")
        a = [("1", None, "2027-03-01"), ("4", "2027-03-01", None)]
        b = [("4", None, "2027-03-01"), ("1", "2027-03-01", None)]
        ta = sum(score.owned_total(days, a)[0].values())
        tb = sum(score.owned_total(days, b)[0].values())
        whole = lambda t: sum(score.owned_total(days, [(t, None, None)])[0].values())
        self.assertEqual(ta + tb, whole("1") + whole("4"))    # nothing created or lost
        self.assertNotEqual(ta, whole("1"))

    def test_overlap_and_order_errors(self):
        both = [{"team": "Duke"}]
        problems, _ = score.validate_picks(self.cfg({"ACC": both}, {"ACC": both}), TEAMS)
        self.assertTrue(any("picked twice" in p for p in problems))
        bad = [{"team": "Duke"}, {"team": "UNC"}]             # second entry missing its date
        problems, _ = score.validate_picks(self.cfg({"ACC": bad}), TEAMS)
        self.assertTrue(any('"from" date' in p for p in problems))
        # Duke dropped Jan 15, then picked up by B afterwards: allowed
        a = [{"team": "Duke"}, {"team": "UNC", "from": "2027-01-15"}]
        b = [{"team": "Wake Forest", "from": None}, {"team": "Duke", "from": "2027-01-15"}]
        problems, _ = score.validate_picks(self.cfg({"ACC": a}, {"ACC": b}), TEAMS)
        self.assertFalse([p for p in problems if "picked twice" in p])


class LedgerDocument(unittest.TestCase):
    def test_ledger_has_no_players_and_is_compact(self):
        doc = score.ledger_document(GAMES, TEAMS, SEEDS, SEASON, "2027-03-25")
        self.assertNotIn("players", doc)
        self.assertEqual(doc["columns"][0], "non_conf_wins")
        row = doc["days"]["2027-03-06"]["1"]
        self.assertEqual(len(row), len(doc["columns"]))
        self.assertEqual(row[doc["columns"].index("conf_tourn_finish")], 20)
