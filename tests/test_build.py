"""Tests for build_league.py. Each docstring says what a dataset user would see go wrong if it failed."""
import json
import os
import shutil

import pytest

import build_league
from conftest import FIXTURES, WPL, build, fixture_json, read_csv, run_script


def deliveries(d, innings_no):
    inn = d["innings"][innings_no - 1]
    return [(ov["over"], k, dl) for ov in inn.get("overs", []) for k, dl in enumerate(ov["deliveries"], 1)]


def test_columns_start_with_the_ipl_layout_then_the_added_ones(wpl):
    """Notebooks written for the IPL dataset would break if a name moved or went missing."""
    info, balls = wpl
    assert list(info[0]) == build_league.INFO_COLS
    assert list(balls[0]) == build_league.BALL_COLS
    assert list(info[0])[:27] == ["match_id", "season", "date", "city", "venue", "team1", "team2", "toss_winner",
                                  "toss_decision", "player_of_match", "winner", "winner_wickets", "winner_runs",
                                  "outcome", "result_type", "results", "gender", "event", "match_number",
                                  "umpire1", "umpire2", "reserve_umpire", "tv_umpire", "match_referee",
                                  "eliminator", "method", "date_1"]
    assert list(info[0])[27:] == ["match_type", "balls_per_over", "stage"]
    assert list(balls[0])[:22] == ["match_id", "season", "start_date", "venue", "innings", "ball", "batting_team",
                                   "bowling_team", "striker", "non_striker", "bowler", "runs_off_bat", "extras",
                                   "wides", "noballs", "byes", "legbyes", "penalty", "wicket_type",
                                   "player_dismissed", "other_wicket_type", "other_player_dismissed"]
    assert list(balls[0])[22:] == ["over", "ball_in_over", "fielder", "striker_id", "non_striker_id", "bowler_id"]


def test_normal_wpl_match_has_every_ball_and_the_right_facts(wpl):
    """A user would see wrong teams, dates or run totals for an ordinary WPL match."""
    info, balls = wpl
    d = fixture_json("1358937")
    row = next(r for r in info if r["match_id"] == "1358937")
    assert (row["team1"], row["team2"]) == tuple(d["info"]["teams"])
    assert row["date"] == d["info"]["dates"][0]
    assert row["event"] == WPL and row["match_number"] == "9"
    assert (row["match_type"], row["balls_per_over"]) == ("T20", "6")
    mine = [b for b in balls if b["match_id"] == "1358937"]
    expected = sum(len(ov["deliveries"]) for inn in d["innings"] for ov in inn["overs"])
    assert len(mine) == expected
    bat = sum(dl["runs"]["batter"] for inn in d["innings"] for ov in inn["overs"] for dl in ov["deliveries"])
    assert sum(int(b["runs_off_bat"]) for b in mine) == bat
    assert all(b["striker_id"] and b["bowler_id"] for b in mine)


def test_only_the_named_competition_is_built(wpl):
    """Another competition's matches would be mixed into the league's files."""
    info, _ = wpl
    assert {r["match_id"] for r in info} == {"1358937", "1469306"}
    assert {r["event"] for r in info} == {WPL}


def test_super_over_is_kept_as_innings_three_and_four(wpl):
    """A tied match's super over would vanish, or be mixed into the main innings."""
    _, balls = wpl
    d = fixture_json("1469306")
    assert len(d["innings"]) > 2
    for n in range(1, len(d["innings"]) + 1):
        got = [b for b in balls if b["match_id"] == "1469306" and b["innings"] == str(n)]
        assert len(got) == len(deliveries(d, n)), f"innings {n}"
    assert {b["innings"] for b in balls if b["match_id"] == "1469306"} == {str(n) for n in range(1, len(d["innings"]) + 1)}


def test_over_of_ten_or_more_deliveries_keeps_over_and_ball_apart(tmp_path):
    """Ball 3.10 would read the same as 3.1 as a number; over and ball_in_over must tell them apart."""
    _, balls = build(tmp_path, "wbbl", ["Women's Big Bash League"])
    long_balls = [b for b in balls if int(b["ball_in_over"]) >= 10]
    assert long_balls, "the fixture was chosen to have an over of ten or more deliveries"
    b = long_balls[0]
    assert b["ball"] == f"{b['over']}.{b['ball_in_over']}"
    same_over = [x for x in balls if (x["match_id"], x["innings"], x["over"]) == (b["match_id"], b["innings"], b["over"])]
    assert len({x["ball"] for x in same_over}) == len(same_over)
    assert len({float(x["ball"]) for x in same_over}) < len(same_over)  # as numbers they would collide


def test_two_fielders_are_joined_with_slash(tmp_path):
    """A run out by two fielders would show one name, or both glued together."""
    _, balls = build(tmp_path, "wbbl", ["Women's Big Bash League"])
    d = fixture_json("1543975")
    two = [(i, dl) for i in range(1, len(d["innings"]) + 1) for _, _, dl in deliveries(d, i)
           for w in dl.get("wickets", [])[:1] if len(w.get("fielders", [])) > 1]
    assert two
    inn, dl = two[0]
    names = [f["name"] for f in dl["wickets"][0]["fielders"]]
    row = next(b for b in balls if b["match_id"] == "1543975" and b["innings"] == str(inn)
               and b["striker"] == dl["batter"] and b["player_dismissed"] == dl["wickets"][0]["player_out"])
    assert row["fielder"] == " / ".join(names)


def test_two_dismissals_on_one_ball_keep_both_players(tmp_path):
    """The second batter out on one ball would be lost, and the wicket count would be short."""
    _, balls = build(tmp_path, "bbl", ["Big Bash League"])
    d = fixture_json("1386111")
    found = False
    for i in range(1, len(d["innings"]) + 1):
        for ov, k, dl in deliveries(d, i):
            w = dl.get("wickets", [])
            if len(w) > 1:
                found = True
                row = next(b for b in balls if b["match_id"] == "1386111" and b["innings"] == str(i)
                           and b["ball"] == f"{ov}.{k}")
                assert (row["player_dismissed"], row["other_player_dismissed"]) == (w[0]["player_out"], w[1]["player_out"])
                assert (row["wicket_type"], row["other_wicket_type"]) == (w[0]["kind"], w[1]["kind"])
    assert found


def test_substitute_fielder_is_marked_sub(tmp_path):
    """A substitute's catch would be counted as a real player's catch without the reader knowing."""
    _, balls = build(tmp_path, "bbl", ["Big Bash League"])
    d = fixture_json("654097")
    expected = {}
    for i in range(1, len(d["innings"]) + 1):
        for ov, k, dl in deliveries(d, i):
            w = dl.get("wickets", [])
            if w and w[0].get("fielders"):
                expected[(str(i), f"{ov}.{k}")] = " / ".join(
                    f["name"] + (" (sub)" if f.get("substitute") else "") for f in w[0]["fielders"])
    assert any("(sub)" in v for v in expected.values()), "the fixture was chosen to have a substitute fielder"
    got = {(b["innings"], b["ball"]): b["fielder"] for b in balls if b["match_id"] == "654097"
           and (b["innings"], b["ball"]) in expected}
    assert got == expected


def test_unknown_substitute_is_sub_not_blank(tmp_path):
    """A catch by an unnamed substitute would look like 'no fielder', the same as missing data."""
    _, balls = build(tmp_path, "blast", ["Vitality Blast"])
    d = fixture_json("1410416")
    nameless = [(i, ov, k) for i in range(1, len(d["innings"]) + 1) for ov, k, dl in deliveries(d, i)
                for w in dl.get("wickets", [])[:1] for f in w.get("fielders", []) if "name" not in f]
    assert nameless
    i, ov, k = nameless[0]
    row = next(b for b in balls if b["innings"] == str(i) and b["ball"] == f"{ov}.{k}")
    assert "(sub)" in row["fielder"].split(" / ")


def test_stage_is_carried_for_finals_and_blank_otherwise(tmp_path):
    """Nobody could pick out the final or a semi-final without looking up dates."""
    info, _ = build(tmp_path, "bbl", ["Big Bash League"])
    by_id = {r["match_id"]: r for r in info}
    assert by_id["1195633"]["stage"] == "Final" == fixture_json("1195633")["info"]["event"]["stage"]
    assert by_id["654097"]["stage"] == "Semi Final"
    assert by_id["1386111"]["stage"] == ""


def test_match_with_no_ball_bowled_still_has_its_match_row(tmp_path):
    """A washed-out match would vanish from the match file, or crash the build.
    No league file has such a match today, so a real file is copied with its overs emptied."""
    src = tmp_path / "raw"
    src.mkdir()
    d = fixture_json("1358937")
    for inn in d["innings"]:
        inn["overs"] = []
    with open(src / "1358937.json", "w", encoding="utf-8") as fh:
        json.dump(d, fh)
    shutil.copy(os.path.join(FIXTURES, "1469306.json"), src)
    info, balls = build(tmp_path, "wpl", [WPL], src=str(src))
    assert {r["match_id"] for r in info} == {"1358937", "1469306"}
    assert not [b for b in balls if b["match_id"] == "1358937"]
    assert [b for b in balls if b["match_id"] == "1469306"]


def test_non_ascii_names_survive_as_utf8(tmp_path):
    """A player name with an accent would come out garbled on a machine with another default encoding."""
    src = tmp_path / "raw"
    src.mkdir()
    d = fixture_json("1358937")
    d["info"]["venue"] = "Wankhede Stadium, Mumbai éü"
    with open(src / "1358937.json", "w", encoding="utf-8") as fh:
        json.dump(d, fh, ensure_ascii=False)
    info, _ = build(tmp_path, "wpl", [WPL], src=str(src))
    assert info[0]["venue"] == "Wankhede Stadium, Mumbai éü"


def test_unknown_competition_stops_with_an_error(tmp_path):
    """A mistyped league name would silently write empty files."""
    r = run_script("build_league.py", FIXTURES, str(tmp_path / "out"), "x", "No Such League")
    assert r.returncode != 0
    assert "no matches found for {'No Such League'}" in r.stderr
    assert not (tmp_path / "out").exists()


def test_missing_or_empty_raw_folder_has_its_own_message(tmp_path):
    """Forgetting `make fetch` would be reported as an unknown league, which sends you the wrong way."""
    missing = run_script("build_league.py", str(tmp_path / "nope"), str(tmp_path / "o"), "x", WPL)
    assert missing.returncode != 0 and "raw folder not found" in missing.stderr
    (tmp_path / "empty").mkdir()
    empty = run_script("build_league.py", str(tmp_path / "empty"), str(tmp_path / "o"), "x", WPL)
    assert empty.returncode != 0 and "no .json match files" in empty.stderr


def test_datasets_list_is_complete():
    """A league with a missing field, a repeated prefix or a year in its link could not be published."""
    leagues = build_league.load_datasets()
    assert {"wpl", "bbl", "wbbl", "psl", "ipl"} <= set(leagues)
    prefixes = [v["prefix"] for v in leagues.values()]
    assert len(prefixes) == len(set(prefixes))
    needed = {"prefix", "kaggle", "title", "competitions"}
    for key, v in leagues.items():
        # `notes`, `tags` and `changes`, the page extras, and `notebook` are the only optional fields (L5 card, L5.1 and
        # L5.4; L7 card, L7.1)
        assert needed <= set(v) <= needed | {"notes", "tags", "changes", "notebook"}, key
        assert v["competitions"] and all(isinstance(n, str) and n for n in v["competitions"]), key
        assert not any(ch.isdigit() for ch in v["title"]), f"{key}: no years in names"
        # the IPL's link was made on Kaggle before this repo, with years in it, and cannot change (L5 card, decisions)
        if key == "ipl":
            assert v["kaggle"] == "ipl-complete-dataset-2008-2022"
        else:
            assert not any(ch.isdigit() for ch in v["kaggle"]), f"{key}: no years in names"


def test_new_league_needs_only_a_new_entry(tmp_path):
    """Adding a league would need a code change instead of one entry in datasets.toml."""
    toml = tmp_path / "datasets.toml"
    toml.write_text('[blast]\nprefix = "blast"\nkaggle = "x"\ntitle = "X"\ncompetitions = ["Vitality Blast"]\n'
                    '[wpl]\nprefix = "wpl"\nkaggle = "y"\ntitle = "Y"\ncompetitions = ["Women\'s Premier League"]\n',
                    encoding="utf-8")
    build_league.build_all(FIXTURES, str(tmp_path / "out"), datasets_path=str(toml))
    assert os.path.isfile(tmp_path / "out" / "blast" / "blast_match_info_data.csv")
    assert os.path.isfile(tmp_path / "out" / "wpl" / "wpl_match_ball_by_ball_data.csv")
    only = tmp_path / "one"
    build_league.build_all(FIXTURES, str(only), only="blast", datasets_path=str(toml))
    assert os.listdir(only) == ["blast"]


def test_build_all_unknown_league_key_is_refused(tmp_path):
    """`make build LEAGUE=wlp` (a typo) would build nothing and still look fine."""
    with pytest.raises(SystemExit) as e:
        build_league.build_all(FIXTURES, str(tmp_path / "out"), only="wlp")
    assert "unknown league" in str(e.value)
    assert not (tmp_path / "out").exists()


def test_build_all_cli_builds_the_leagues_it_can_find(tmp_path):
    """`python3 build_league.py --all raw out wpl` would not produce the two files."""
    r = run_script("build_league.py", "--all", FIXTURES, str(tmp_path / "out"), "wpl")
    assert r.returncode == 0, r.stderr
    assert sorted(os.listdir(tmp_path / "out" / "wpl")) == ["wpl_match_ball_by_ball_data.csv", "wpl_match_info_data.csv"]
    assert r.stdout.startswith("wpl: matches=2 ")
