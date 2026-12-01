"""The all-cricket dataset (L2.1): build_all_cricket.py and its checks in check_built.py.

Pinned rows below were read off the fixture JSON by hand (info, the innings, its deliveries), not computed by the
builder. Each docstring says what a dataset user would see go wrong if it failed.
"""
import glob
import os

import pytest

import build_all_cricket
import build_league
import check_built
from conftest import FIXTURES, fixture_json, read_csv, run_script, write_csv

# 1465859, Major League Tournament (Sri Lanka, first-class): Bloomfield won by an innings and 47 runs; three days.
INNINGS_WIN_MATCH = {
    "match_id": "1465859", "season": "2024/25", "date": "2025-02-28", "city": "Colombo",
    "venue": "Bloomfield Cricket and Athletic Club Ground, Colombo",
    "team1": "Badureliya Sports Club", "team2": "Bloomfield Cricket and Athletic Club",
    "toss_winner": "Badureliya Sports Club", "toss_decision": "bat", "player_of_match": "",
    "winner": "Bloomfield Cricket and Athletic Club", "winner_wickets": "0", "winner_runs": "47", "outcome": "",
    "result_type": "innings", "results": "47", "gender": "male", "event": "Major League Tournament",
    "match_number": "", "umpire1": "RMPJ Rambukwella", "umpire2": "NASM de Silva", "reserve_umpire": "",
    "tv_umpire": "", "match_referee": "PS Jayaprakashdaran", "eliminator": "", "method": "", "date_1": "2025/03/01",
    "match_type": "MDM", "balls_per_over": "6", "stage": "",
    "team_type": "club", "event_group": "A", "scheduled_overs": "", "end_date": "2025-03-02",
}

# 237242, New Zealand v West Indies, Auckland 2006: no event in the file; a tie, New Zealand won the bowl-out.
BOWL_OUT_NO_EVENT_MATCH = {
    "match_id": "237242", "season": "2005/06", "date": "2006-02-16", "city": "Auckland",
    "venue": "Eden Park, Auckland", "team1": "New Zealand", "team2": "West Indies",
    "toss_winner": "New Zealand", "toss_decision": "field", "player_of_match": "DR Smith",
    "winner": "", "winner_wickets": "0", "winner_runs": "0", "outcome": "tie",
    "result_type": "tie", "results": "0", "gender": "male", "event": "",
    "match_number": "", "umpire1": "BF Bowden", "umpire2": "AL Hill", "reserve_umpire": "",
    "tv_umpire": "BG Frost", "match_referee": "MJ Procter", "eliminator": "New Zealand", "method": "bowl out",
    "date_1": "", "match_type": "T20", "balls_per_over": "6", "stage": "",
    "team_type": "international", "event_group": "", "scheduled_overs": "20", "end_date": "2006-02-16",
}

# 1355616, The Hundred (men), Lord's 2023: 5 balls per over, no result after 27 deliveries.
FIVE_BALL_MATCH = {
    "match_id": "1355616", "season": "2023", "date": "2023-08-08", "city": "London",
    "venue": "Lord's", "team1": "Southern Brave", "team2": "London Spirit",
    "toss_winner": "London Spirit", "toss_decision": "field", "player_of_match": "",
    "winner": "", "winner_wickets": "0", "winner_runs": "0", "outcome": "no result",
    "result_type": "no result", "results": "0", "gender": "male", "event": "The Hundred Men's Competition",
    "match_number": "11", "umpire1": "LB Gcuma", "umpire2": "PR Pollard", "reserve_umpire": "JC Tredwell",
    "tv_umpire": "NL Bainton", "match_referee": "Phil Whitticase", "eliminator": "", "method": "",
    "date_1": "", "match_type": "T20", "balls_per_over": "5", "stage": "",
    "team_type": "club", "event_group": "", "scheduled_overs": "20", "end_date": "2023-08-08",
}


def innings(mid, n, bat, bowl, runs, wickets, balls, legal, target_runs="", target_overs="", declared="False",
            forfeited="False", super_over="False", pre="0", post="0"):
    return {"match_id": mid, "innings": n, "batting_team": bat, "bowling_team": bowl, "runs": runs,
            "wickets": wickets, "balls": balls, "legal_balls": legal, "target_runs": target_runs,
            "target_overs": target_overs, "declared": declared, "forfeited": forfeited, "super_over": super_over,
            "penalty_runs_pre": pre, "penalty_runs_post": post}


# innings 2: {"team": "Bloomfield ...", "declared": true}; 372 deliveries, none wide or no-ball, 365 runs, 3 caught.
DECLARED = innings("1465859", "2", "Bloomfield Cricket and Athletic Club", "Badureliya Sports Club",
                   "365", "3", "372", "372", declared="True")
# 1513432, County Championship 2026: innings 2 {"team": "Middlesex", "forfeited": true}, no overs at all.
FORFEITED = innings("1513432", "2", "Middlesex", "Derbyshire", "0", "0", "0", "0", forfeited="True")
# 1150538, Women's T20 World Cup 2018: innings 2 {"team": "Australia", "penalty_runs": {"pre": 5},
# "target": {"overs": 20, "runs": 94}}; 61 deliveries (6 wides or no-balls), 89 runs off them, 1 caught.
PENALTY_PRE = innings("1150538", "2", "Australia", "Ireland", "94", "1", "61", "55", target_runs="94",
                      target_overs="20", pre="5")
# 1535541, Major Clubs T20 2026: innings 1 {"team": "Sinhalese Sports Club", "penalty_runs": {"post": 5}};
# 123 deliveries (3 wides or no-balls), 191 runs off them, 4 wickets. Innings 2's target is 197 = 196 + 1.
PENALTY_POST = innings("1535541", "1", "Sinhalese Sports Club", "Nondescripts Cricket Club", "196", "4", "123",
                       "120", post="5")
# 1483765, Women's T20 World Cup Asia qualifier 2024: innings 1, UAE 192 off 101 deliveries (5 wides or no-balls),
# ten batters `retired out` on one delivery (over 15). The ball file keeps two of them.
TEN_RETIRED_OUT = innings("1483765", "1", "United Arab Emirates", "Qatar", "192", "10", "101", "96")
# 1283034, Men's T20 World Cup Africa sub-regional qualifier 2021: innings 2 {"team": "Ghana", "target": {"overs": 20,
# "runs": 75}}; 72 deliveries (8 wides or no-balls), 75 runs off them; four dismissals (bowled, caught, retired not
# out, bowled): the retired-not-out batter is not out, so 3 wickets.
RETIRED_NOT_OUT = innings("1283034", "2", "Ghana", "Swaziland", "75", "3", "72", "64", target_runs="75",
                          target_overs="20")
# 1386111, BBL 2023: innings 2 {"team": "Melbourne Renegades", "target": {"overs": 20, "runs": 178}}; 115 deliveries
# (3 wides or no-balls), 178 runs off them; seven dismissals, one of them retired hurt, so 6 wickets. One delivery
# holds two dismissals.
RETIRED_HURT = innings("1386111", "2", "Melbourne Renegades", "Adelaide Strikers", "178", "6", "115", "112",
                       target_runs="178", target_overs="20")
# 1469306, WPL 2025: innings 3 {"team": "UP Warriorz", "super_over": true}; 8 deliveries (2 wides), 8 runs, 1 caught.
SUPER_OVER = innings("1469306", "3", "UP Warriorz", "Royal Challengers Bengaluru", "8", "1", "8", "6",
                     super_over="True")
# 1355616: innings 1, Southern Brave 34 off 27 deliveries (1 wide), 3 wickets (caught and bowled, caught, caught).
FIVE_BALL_INNINGS = innings("1355616", "1", "Southern Brave", "London Spirit", "34", "3", "27", "26")

# 1355616, innings 1, over 1 (the second), 6th delivery: the over had a wide, so a 5-ball over has a 6th delivery.
# {"batter": "FH Allen", "bowler": "DJ Worrall", "non_striker": "JM Vince", "runs": {"batter": 1, "extras": 0}}
FIVE_BALL_SIXTH_DELIVERY = {
    "match_id": "1355616", "season": "2023", "start_date": "2023-08-08", "venue": "Lord's", "innings": "1",
    "ball": "1.6", "batting_team": "Southern Brave", "bowling_team": "London Spirit",
    "striker": "FH Allen", "non_striker": "JM Vince", "bowler": "DJ Worrall",
    "runs_off_bat": "1", "extras": "0", "wides": "", "noballs": "", "byes": "", "legbyes": "", "penalty": "",
    "wicket_type": "", "player_dismissed": "", "other_wicket_type": "", "other_player_dismissed": "",
    "over": "1", "ball_in_over": "6", "fielder": "",
    "striker_id": "bf74b130", "non_striker_id": "a15618fe", "bowler_id": "208f22ea",
}

PINNED_MATCHES = (INNINGS_WIN_MATCH, BOWL_OUT_NO_EVENT_MATCH, FIVE_BALL_MATCH)
PINNED_INNINGS = (DECLARED, FORFEITED, PENALTY_PRE, PENALTY_POST, TEN_RETIRED_OUT, SUPER_OVER, FIVE_BALL_INNINGS,
                  RETIRED_NOT_OUT, RETIRED_HURT)


def fixture_ids():
    return sorted(os.path.basename(p)[:-5] for p in glob.glob(os.path.join(FIXTURES, "*.json")))


@pytest.fixture(scope="module")
def flagship(tmp_path_factory):
    out = tmp_path_factory.mktemp("flagship") / "all"
    build_all_cricket.build(FIXTURES, str(out))
    return out


def ball_files(out):
    return {os.path.basename(p): read_csv(p) for p in glob.glob(os.path.join(out, "all_*_ball_by_ball_data.csv"))}


def one(rows, **where):
    found = [r for r in rows if all(r[k] == v for k, v in where.items())]
    assert len(found) == 1, f"expected exactly one row for {where}, found {len(found)}"
    return found[0]


def test_columns_are_the_league_ones_then_the_flagship_ones():
    """A notebook written for a league file would break on the flagship, or miss a promised column."""
    assert build_all_cricket.ALL_INFO_COLS == build_league.INFO_COLS + [
        "team_type", "event_group", "scheduled_overs", "end_date"]
    assert build_all_cricket.INNINGS_COLS == [
        "match_id", "innings", "batting_team", "bowling_team", "runs", "wickets", "balls", "legal_balls",
        "target_runs", "target_overs", "declared", "forfeited", "super_over", "penalty_runs_pre", "penalty_runs_post"]
    for row in PINNED_MATCHES:
        assert list(row) == build_all_cricket.ALL_INFO_COLS
    for row in PINNED_INNINGS:
        assert list(row) == build_all_cricket.INNINGS_COLS
    assert list(FIVE_BALL_SIXTH_DELIVERY) == build_league.BALL_COLS


def test_every_match_and_every_delivery_is_built_once(flagship):
    """A match or a ball would go missing from the flagship, or turn up twice."""
    info = read_csv(flagship / "all_match_info_data.csv")
    assert sorted(r["match_id"] for r in info) == fixture_ids()
    expected_files = {}
    for mid in fixture_ids():
        i = fixture_json(mid)["info"]
        name = f"all_{i['match_type'].lower()}_{i['gender'].lower()}_ball_by_ball_data.csv"
        expected_files[name] = expected_files.get(name, 0) + sum(
            len(ov["deliveries"]) for inn in fixture_json(mid)["innings"] for ov in inn.get("overs", []))
    files = ball_files(flagship)
    assert {n: len(rows) for n, rows in files.items()} == expected_files
    for rows in files.values():
        assert list(rows[0]) == build_league.BALL_COLS
    innings_rows = read_csv(flagship / "all_innings_data.csv")
    assert len(innings_rows) == sum(len(fixture_json(m)["innings"]) for m in fixture_ids())


@pytest.mark.parametrize("expected", PINNED_MATCHES, ids=["innings win", "bowl-out, no event", "5-ball overs"])
def test_match_rows(flagship, expected):
    """An innings win would read as a runs defence, a bowl-out winner would vanish into a tie, a match with no
    competition would crash the build, or The Hundred would look like 6-ball overs."""
    got = one(read_csv(flagship / "all_match_info_data.csv"), match_id=expected["match_id"])
    assert list(got.items()) == list(expected.items())


@pytest.mark.parametrize("expected", PINNED_INNINGS, ids=["declared", "forfeited", "penalty pre", "penalty post",
                                                          "ten retired out", "super over", "5-ball overs",
                                                          "retired not out", "retired hurt"])
def test_innings_rows(flagship, expected):
    """A score would be wrong by the penalty runs, a forfeited or declared innings would be lost or unmarked, a
    super over would look like a main innings, or retired-out batters would not count as wickets."""
    got = one(read_csv(flagship / "all_innings_data.csv"), match_id=expected["match_id"], innings=expected["innings"])
    assert list(got.items()) == list(expected.items())


def test_five_ball_over_with_a_wide_has_a_sixth_delivery(flagship):
    """In The Hundred a 6th delivery would be dropped or numbered wrong."""
    rows = ball_files(flagship)["all_t20_male_ball_by_ball_data.csv"]
    got = one(rows, match_id="1355616", innings="1", ball="1.6")
    assert list(got.items()) == list(FIVE_BALL_SIXTH_DELIVERY.items())


def test_league_rows_inside_the_flagship_equal_the_league_files(flagship, tmp_path):
    """Someone who uses both datasets would find the same match told two ways (L2.1, Done-when 3)."""
    toml = tmp_path / "datasets.toml"
    toml.write_text('[wpl]\nprefix = "wpl"\nkaggle = "a"\ntitle = "A"\ncompetitions = ["Women\'s Premier League"]\n'
                    '[bbl]\nprefix = "bbl"\nkaggle = "b"\ntitle = "B"\ncompetitions = ["Big Bash League"]\n',
                    encoding="utf-8")
    build_league.build_all(FIXTURES, str(tmp_path / "out"), datasets_path=str(toml))
    flag_info = read_csv(flagship / "all_match_info_data.csv")
    flag_balls = [b for rows in ball_files(flagship).values() for b in rows]
    for key, event in (("wpl", "Women's Premier League"), ("bbl", "Big Bash League")):
        own_info = read_csv(tmp_path / "out" / key / f"{key}_match_info_data.csv")
        own_balls = read_csv(tmp_path / "out" / key / f"{key}_match_ball_by_ball_data.csv")
        mine = [{c: r[c] for c in build_league.INFO_COLS} for r in flag_info if r["event"] == event]
        assert mine == own_info, key
        ids = [r["match_id"] for r in own_info]
        mine_balls = sorted((b for b in flag_balls if b["match_id"] in ids), key=lambda b: ids.index(b["match_id"]))
        assert mine_balls == own_balls, key


def test_missing_raw_folder_has_its_own_message(tmp_path):
    """Forgetting `make fetch` would end in a traceback instead of saying what to do."""
    r = run_script("build_all_cricket.py", str(tmp_path / "nope"), str(tmp_path / "all"))
    assert r.returncode != 0 and "raw folder not found" in r.stderr
    (tmp_path / "empty").mkdir()
    r = run_script("build_all_cricket.py", str(tmp_path / "empty"), str(tmp_path / "all"))
    assert r.returncode != 0 and "no .json match files" in r.stderr


def test_no_league_is_keyed_all():
    """A league keyed `all` would be built over the all-cricket folder."""
    assert "all" not in build_league.load_datasets()


# --- the checks on out/all/ ---

@pytest.fixture
def built(tmp_path):
    out = tmp_path / "out" / "all"
    build_all_cricket.build(FIXTURES, str(out))
    return out


def rewrite(path, change):
    rows = read_csv(path)
    header = list(rows[0])
    write_csv(path, header, change(rows))


def test_good_flagship_passes_and_reports_counts(built):
    """A good build would be reported as broken, or its counts would be wrong."""
    problems, summary = check_built.check_all(str(built))
    assert problems == []
    n_balls = sum(len(ov["deliveries"]) for m in fixture_ids() for inn in fixture_json(m)["innings"]
                  for ov in inn.get("overs", []))
    assert summary[:3] == (len(fixture_ids()), sum(len(fixture_json(m)["innings"]) for m in fixture_ids()), n_balls)


def test_broken_innings_runs_are_caught(built):
    """An innings total that does not add up from its balls would be published (L2.1, Done-when 2)."""
    rewrite(built / "all_innings_data.csv", lambda rows: [
        dict(r, runs=str(int(r["runs"]) + 1)) if (r["match_id"], r["innings"]) == ("1358937", "1") else r
        for r in rows])
    problems, _ = check_built.check_all(str(built))
    assert len(problems) == 1 and problems[0].startswith("innings ('1358937', '1'): runs less penalty runs")


def test_penalty_runs_must_be_in_their_columns(built):
    """Penalty runs moved into the total without their column would make the total wrong by them."""
    rewrite(built / "all_innings_data.csv", lambda rows: [
        dict(r, penalty_runs_post="0") if (r["match_id"], r["innings"]) == ("1535541", "1") else r for r in rows])
    problems, _ = check_built.check_all(str(built))
    assert problems == ["innings ('1535541', '1'): runs less penalty runs are 196, but its balls add up to 191"]


def test_broken_innings_wickets_are_caught(built):
    """A team shown 9 down when 10 fell would be published."""
    rewrite(built / "all_innings_data.csv", lambda rows: [
        dict(r, wickets=str(int(r["wickets"]) - 1)) if (r["match_id"], r["innings"]) == ("1465859", "1") else r
        for r in rows])
    problems, _ = check_built.check_all(str(built))
    assert problems == ["innings ('1465859', '1'): wickets are 9, but its balls show 10"]


def test_retired_hurt_is_not_a_wicket(built):
    """A batter who retired hurt (and may come back) would be counted as a wicket."""
    d = fixture_json("1386111")
    kinds = [w["kind"] for ov in d["innings"][1]["overs"] for dl in ov["deliveries"] for w in dl.get("wickets", [])]
    assert "retired hurt" in kinds
    row = one(read_csv(built / "all_innings_data.csv"), match_id="1386111", innings="2")
    assert row["wickets"] == "6"  # seven dismissals on the scorecard, one of them retired hurt


def test_retired_not_out_is_not_a_wicket_even_if_the_builder_says_so(built, tmp_path, monkeypatch):
    """A batter who retired not out would be counted as a wicket, and the check, sharing the builder's list, would
    agree (L2.3, finding 1)."""
    row = one(read_csv(built / "all_innings_data.csv"), match_id="1283034", innings="2")
    assert row["wickets"] == "3"
    monkeypatch.setattr(build_all_cricket, "NOT_WICKETS", {"retired hurt"})
    wrong = tmp_path / "wrong" / "all"
    build_all_cricket.build(FIXTURES, str(wrong))
    assert one(read_csv(wrong / "all_innings_data.csv"), match_id="1283034", innings="2")["wickets"] == "4"
    problems, _ = check_built.check_all(str(wrong))
    assert problems == ["innings ('1283034', '2'): wickets are 4, but its balls show 3"]


def test_only_the_listed_innings_may_hold_more_wickets_than_its_balls_show():
    """The one innings with ten retired out on one ball is allowed; the list must not grow quietly."""
    assert check_built.MORE_WICKETS_THAN_BALLS == {("1483765", "1"): 10}


@pytest.mark.parametrize("match_id, innings_no, shown", [
    ("1465859", "1", 10),  # an ordinary innings
    ("1386111", "2", 6),   # an innings with a two-dismissal ball, not on the list
], ids=["ordinary", "two-dismissal ball not on the list"])
def test_too_high_wickets_are_caught(built, match_id, innings_no, shown):
    """A team shown one wicket further down than its scorecard would be published with a green check (L2.3,
    finding 2)."""
    rewrite(built / "all_innings_data.csv", lambda rows: [
        dict(r, wickets=str(shown + 1)) if (r["match_id"], r["innings"]) == (match_id, innings_no) else r
        for r in rows])
    problems, _ = check_built.check_all(str(built))
    assert problems == [f"innings ('{match_id}', '{innings_no}'): wickets are {shown + 1}, but its balls show {shown}"]


def test_listed_innings_must_hold_exactly_its_listed_wickets(built):
    """Ten retired out on one ball are allowed to be missing from the ball file, but not to become eleven."""
    rewrite(built / "all_innings_data.csv", lambda rows: [
        dict(r, wickets="11") if (r["match_id"], r["innings"]) == ("1483765", "1") else r for r in rows])
    problems, _ = check_built.check_all(str(built))
    assert problems == ["innings ('1483765', '1'): wickets are 11, but the check's list says 10 (its balls show 2)"]


@pytest.mark.parametrize("column, message", [
    ("balls", "innings ('1358937', '1'): balls are {bad}, but the ball file has {good}"),
    ("legal_balls", "innings ('1358937', '1'): legal balls are {bad}, but the ball file has {good}"),
], ids=["balls", "legal balls"])
def test_broken_ball_counts_are_caught(built, column, message):
    """An innings row that counts no-balls as legal, or misses a delivery, would be published (L2.3, finding 7)."""
    good = int(one(read_csv(built / "all_innings_data.csv"), match_id="1358937", innings="1")[column])
    rewrite(built / "all_innings_data.csv", lambda rows: [
        dict(r, **{column: str(good + 1)}) if (r["match_id"], r["innings"]) == ("1358937", "1") else r for r in rows])
    problems, _ = check_built.check_all(str(built))
    assert problems == [message.format(bad=good + 1, good=good)]


def test_forfeited_innings_with_balls_is_caught(built):
    """A forfeited innings (no balls) given a ball count would pass the ball-count check unnoticed."""
    rewrite(built / "all_innings_data.csv", lambda rows: [
        dict(r, balls="6", legal_balls="6") if (r["match_id"], r["innings"]) == ("1513432", "2") else r for r in rows])
    problems, _ = check_built.check_all(str(built))
    assert problems == ["innings ('1513432', '2'): balls are 6, but the ball file has 0",
                        "innings ('1513432', '2'): legal balls are 6, but the ball file has 0"]


def test_the_known_dismissal_kinds_are_the_fourteen_in_the_raw_files():
    """The list the check fails on must be the kinds Cricsheet has (a scan of all raw files, 30 Nov 2026)."""
    assert check_built.KNOWN_DISMISSALS == {
        "bowled", "caught", "caught and bowled", "handled the ball", "hit the ball twice", "hit wicket", "lbw",
        "obstructing the field", "retired hurt", "retired not out", "retired out", "run out", "stumped", "timed out"}


@pytest.mark.parametrize("column", ["wicket_type", "other_wicket_type"])
def test_an_unknown_dismissal_kind_is_caught_and_named(built, column):
    """A kind Cricsheet adds in future would be counted as a wicket without a word (L2.4, finding 7)."""
    path = built / "all_t20_male_ball_by_ball_data.csv"
    rows = read_csv(path)
    i = next(n for n, r in enumerate(rows) if r["wicket_type"] == "caught")
    rows[i][column] = "mystery"
    write_csv(path, list(rows[0]), rows)
    key = (rows[i]["match_id"], rows[i]["innings"], rows[i]["ball"])
    problems, _ = check_built.check_all(str(built))
    assert f"all_t20_male_ball_by_ball_data.csv: unknown dismissal kind 'mystery' (first at ball {key}); decide " \
           "whether it is a wicket and add it to KNOWN_DISMISSALS in check_built.py" in problems
    assert sum("unknown dismissal kind" in p for p in problems) == 1


def test_innings_without_a_match_and_balls_without_an_innings_are_caught(built):
    """Innings that join to no match, or balls whose innings is missing, would drop out of every join."""
    rewrite(built / "all_innings_data.csv", lambda rows: [
        dict(r, match_id="999") if (r["match_id"], r["innings"]) == ("1358937", "2") else r for r in rows])
    problems, _ = check_built.check_all(str(built))
    assert "innings ('999', '2') has no match in the match file" in problems
    assert "balls of innings ('1358937', '2') have no innings row" in problems


def test_duplicate_innings_is_caught(built):
    """The same innings twice would double a team's runs in every total."""
    first = read_csv(built / "all_innings_data.csv")[0]
    rewrite(built / "all_innings_data.csv", lambda rows: rows + [rows[0]])
    problems, _ = check_built.check_all(str(built))
    assert problems == [f"duplicate innings {(first['match_id'], first['innings'])}"]


def test_missing_ball_file_is_caught(built):
    """A whole format would be missing from the flagship and the check would not notice."""
    os.remove(built / "all_mdm_male_ball_by_ball_data.csv")
    problems, _ = check_built.check_all(str(built))
    assert problems[0] == f"file missing: {built / 'all_mdm_male_ball_by_ball_data.csv'}"


def test_duplicate_ball_in_another_block_is_caught(built):
    """A delivery written twice, far apart in the file, would add its runs twice."""
    path = built / "all_t20_female_ball_by_ball_data.csv"
    rows = read_csv(path)
    assert rows[0]["match_id"] != rows[-1]["match_id"]
    write_csv(path, list(rows[0]), rows + [rows[0]])
    problems, _ = check_built.check_all(str(built))
    key = (rows[0]["match_id"], rows[0]["innings"], rows[0]["ball"])
    assert f"all_t20_female_ball_by_ball_data.csv: duplicate ball {key}" in problems


def test_command_checks_the_flagship_and_exits_non_zero_when_broken(built):
    """`make check` would pass a broken flagship, or skip it."""
    out = built.parent
    good = run_script("check_built.py", str(out), "all")
    assert good.returncode == 0, good.stdout
    assert good.stdout.startswith(f"all: matches={len(fixture_ids())} ") and " ok\n" in good.stdout
    rewrite(built / "all_innings_data.csv", lambda rows: [
        dict(r, wickets="0") if (r["match_id"], r["innings"]) == ("1358937", "1") else r for r in rows])
    bad = run_script("check_built.py", str(out), "all")
    assert bad.returncode != 0 and "FAIL" in bad.stdout


def test_checking_a_flagship_that_was_never_built_fails(tmp_path):
    """`make check LEAGUE=all` would crash, or pass, before `make build-all` has run."""
    r = run_script("check_built.py", str(tmp_path), "all")
    assert r.returncode != 0 and "all: FAIL" in r.stdout and "file missing" in r.stdout
