"""Tests for check_built.py. Each docstring says what a dataset user would see go wrong if it failed."""
import csv
import os

import pytest

import check_built
from conftest import WPL, build, read_csv, run_script, write_csv

WBBL = "Women's Big Bash League"


@pytest.fixture
def league(tmp_path):
    """A good wbbl build (it has an over of ten or more deliveries) in tmp_path/wbbl."""
    info, balls = build(tmp_path, "wbbl", [WBBL])
    return tmp_path / "wbbl", info, balls


def paths(d):
    return d / "wbbl_match_info_data.csv", d / "wbbl_match_ball_by_ball_data.csv"


def test_good_build_passes_and_reports_counts(league):
    """A good build would be reported as broken, or its counts would be wrong."""
    d, info, balls = league
    problems, summary = check_built.check_league(str(d), "wbbl")
    assert problems == []
    assert summary == (len(info), len(balls), min(r["date"] for r in info), max(r["date"] for r in info))
    assert summary[0] == 1 and summary[1] > 100


def test_over_ten_is_not_reported_as_a_duplicate_ball(league):
    """Ball 3.10 beside 3.1 would be reported as a duplicate when it is a real, different delivery."""
    d, _, balls = league
    assert any(int(b["ball_in_over"]) >= 10 for b in balls)
    assert check_built.check_league(str(d), "wbbl")[0] == []


def test_match_with_no_balls_is_allowed(league):
    """A washed-out match would make the whole build fail.
    L1.3: a league whose ball file is wholly empty now fails (see below), so the washed-out match (no balls, no
    winner) sits beside a match that has its balls."""
    d, info, balls = league
    info_path, _ = paths(d)
    washed_out = dict(info[0], match_id="999", winner="")
    write_csv(info_path, list(info[0]), info + [washed_out])
    problems, summary = check_built.check_league(str(d), "wbbl")
    assert problems == [] and summary[0] == 2 and summary[1] == len(balls)


def test_duplicate_match_is_caught(league):
    """The same match twice would double its runs and wickets in every total."""
    d, info, _ = league
    info_path, _ = paths(d)
    write_csv(info_path, list(info[0]), info + [info[0]])
    problems, _ = check_built.check_league(str(d), "wbbl")
    assert problems == [f"duplicate match {info[0]['match_id']}"]


def test_duplicate_ball_is_caught(league):
    """A delivery counted twice would add its runs twice."""
    d, _, balls = league
    _, ball_path = paths(d)
    write_csv(ball_path, list(balls[0]), balls + [balls[5]])
    problems, _ = check_built.check_league(str(d), "wbbl")
    assert len(problems) == 1 and problems[0].startswith("duplicate ball")


def test_ball_without_a_match_is_caught(league):
    """Balls that join to no match would silently drop out of every query that joins the two files."""
    d, _, balls = league
    _, ball_path = paths(d)
    orphan = dict(balls[0], match_id="999")
    write_csv(ball_path, list(balls[0]), balls + [orphan])
    problems, _ = check_built.check_league(str(d), "wbbl")
    assert any("has no match in the match file" in p and "999" in p for p in problems)


def test_ball_that_disagrees_with_over_and_ball_in_over_is_caught(league):
    """The `ball` column and the whole-number columns would tell different stories."""
    d, _, balls = league
    _, ball_path = paths(d)
    bad = [dict(b) for b in balls]
    bad[3]["ball"] = "7.1"
    write_csv(ball_path, list(balls[0]), bad)
    problems, _ = check_built.check_league(str(d), "wbbl")
    assert any("is not over.ball_in_over" in p for p in problems)


def test_header_that_loses_the_ipl_layout_is_caught(league):
    """Notebooks written for the IPL layout would read the wrong column."""
    d, info, balls = league
    info_path, ball_path = paths(d)
    swapped = list(info[0])
    swapped[1], swapped[2] = swapped[2], swapped[1]
    write_csv(info_path, swapped, info)
    write_csv(ball_path, list(balls[0])[1:], [{k: v for k, v in b.items() if k != "match_id"} for b in balls])
    problems, _ = check_built.check_league(str(d), "wbbl")
    assert "match file header does not start with the IPL layout" in problems
    assert "ball file header does not start with the IPL layout" in problems
    assert "ball file has no match_id, innings, ball, over or ball_in_over column" in problems


def test_missing_file_is_caught(tmp_path):
    """A league whose build never ran would be reported as fine."""
    problems, summary = check_built.check_league(str(tmp_path / "nothing"), "wbbl")
    assert summary is None and problems and problems[0].startswith("file missing")


def test_command_exits_zero_when_good_and_non_zero_when_broken(tmp_path):
    """`make check` would pass on a broken file, or fail on a good one."""
    build(tmp_path, "wpl", [WPL])
    (tmp_path / "out").mkdir()
    os.rename(tmp_path / "wpl", tmp_path / "out" / "wpl")
    good = run_script("check_built.py", str(tmp_path / "out"), "wpl")
    assert good.returncode == 0, good.stdout
    assert good.stdout.startswith("wpl: matches=2 balls=") and good.stdout.rstrip().endswith("ok")

    ball_path = tmp_path / "out" / "wpl" / "wpl_match_ball_by_ball_data.csv"
    rows = read_csv(ball_path)
    write_csv(ball_path, list(rows[0]), rows + [rows[0]])
    bad = run_script("check_built.py", str(tmp_path / "out"), "wpl")
    assert bad.returncode != 0
    assert "FAIL" in bad.stdout and "duplicate ball" in bad.stdout


def test_command_refuses_an_unknown_league_key(tmp_path):
    """A typo in LEAGUE= would check nothing and exit zero."""
    r = run_script("check_built.py", str(tmp_path), "wlp")
    assert r.returncode != 0 and "unknown league" in r.stderr


# --- L1.3, finding 3: the check must fail on a wrong dataset, not only on a wrong row ---

@pytest.fixture
def wpl_league(tmp_path):
    """A good wpl build: match 1358937 has a winner, match 1469306 ended in a tie with no winner."""
    info, balls = build(tmp_path, "wpl", [WPL])
    return tmp_path / "wpl", info, balls


def wpl_paths(d):
    return d / "wpl_match_info_data.csv", d / "wpl_match_ball_by_ball_data.csv"


def test_match_file_with_no_matches_is_caught(league):
    """A published match file with only a header would leave every ball without a match."""
    d, info, _ = league
    info_path, _ = paths(d)
    write_csv(info_path, list(info[0]), [])
    problems, _ = check_built.check_league(str(d), "wbbl")
    assert "match file has no matches" in problems


def test_ball_file_with_no_balls_is_caught(league):
    """A league with its matches but no deliveries would pass as 'ok' and be useless to everyone."""
    d, _, balls = league
    _, ball_path = paths(d)
    write_csv(ball_path, list(balls[0]), [])
    problems, _ = check_built.check_league(str(d), "wbbl")
    assert "ball file has no balls" in problems


@pytest.mark.parametrize("which", [0, 1])
def test_zero_byte_file_is_caught(league, which):
    """A file that was created but never written would be read as an empty league."""
    d, _, _ = league
    target = paths(d)[which]
    target.write_text("")
    problems, summary = check_built.check_league(str(d), "wbbl")
    assert summary is None and problems == [f"file is empty: {target}"]


def test_both_files_empty_is_caught(league):
    """Two header-only files (0 matches, 0 balls) used to print 'ok' with blank dates."""
    d, info, balls = league
    info_path, ball_path = paths(d)
    write_csv(info_path, list(info[0]), [])
    write_csv(ball_path, list(balls[0]), [])
    problems, _ = check_built.check_league(str(d), "wbbl")
    assert "match file has no matches" in problems and "ball file has no balls" in problems


@pytest.mark.parametrize("dropped", ["match_type", "balls_per_over", "stage"])
def test_match_file_missing_an_added_column_is_caught(league, dropped):
    """A notebook that uses a column added after the IPL layout would break on a build without it."""
    d, info, _ = league
    info_path, _ = paths(d)
    header = [c for c in info[0] if c != dropped]
    write_csv(info_path, header, [{k: v for k, v in r.items() if k != dropped} for r in info])
    problems, _ = check_built.check_league(str(d), "wbbl")
    assert problems == ["match file header is not the full expected column list"]


@pytest.mark.parametrize("dropped", ["over", "ball_in_over", "fielder", "striker_id", "non_striker_id", "bowler_id"])
def test_ball_file_missing_an_added_column_is_caught(league, dropped):
    """A notebook that uses `fielder` or a player id would break on a build without it."""
    d, _, balls = league
    _, ball_path = paths(d)
    header = [c for c in balls[0] if c != dropped]
    write_csv(ball_path, header, [{k: v for k, v in b.items() if k != dropped} for b in balls])
    problems, _ = check_built.check_league(str(d), "wbbl")
    assert any(p in problems for p in ("ball file header is not the full expected column list",
                                       "ball file has no match_id, innings, ball, over or ball_in_over column"))


def test_header_with_an_extra_or_reordered_added_column_is_caught(league):
    """Columns that are not the agreed list (an extra one, or the added ones in another order) are a different layout."""
    d, info, balls = league
    info_path, ball_path = paths(d)
    write_csv(info_path, list(info[0]) + ["extra"], [dict(r, extra="") for r in info])
    reordered = list(balls[0])
    reordered[-2], reordered[-1] = reordered[-1], reordered[-2]
    write_csv(ball_path, reordered, balls)
    problems, _ = check_built.check_league(str(d), "wbbl")
    assert problems == ["match file header is not the full expected column list",
                        "ball file header is not the full expected column list"]


def test_match_with_a_winner_but_no_balls_is_caught(wpl_league):
    """A match that was won but has no deliveries is a dropped match: its runs and wickets would be missing."""
    d, _, balls = wpl_league
    _, ball_path = wpl_paths(d)
    write_csv(ball_path, list(balls[0]), [b for b in balls if b["match_id"] != "1358937"])
    problems, _ = check_built.check_league(str(d), "wpl")
    assert problems == ["match 1358937 has a winner but no balls"]


def test_match_with_no_balls_and_no_winner_is_still_allowed(wpl_league):
    """A washed-out match (no balls, no winner) must not fail the league."""
    d, info, balls = wpl_league
    assert next(r for r in info if r["match_id"] == "1469306")["winner"] == ""
    _, ball_path = wpl_paths(d)
    write_csv(ball_path, list(balls[0]), [b for b in balls if b["match_id"] != "1469306"])
    problems, summary = check_built.check_league(str(d), "wpl")
    assert problems == [] and summary[0] == 2


def _empty_match_file(d, info, balls):
    write_csv(wpl_paths(d)[0], list(info[0]), [])


def _empty_ball_file(d, info, balls):
    write_csv(wpl_paths(d)[1], list(balls[0]), [])


def _short_match_header(d, info, balls):
    header = [c for c in info[0] if c != "stage"]
    write_csv(wpl_paths(d)[0], header, [{k: v for k, v in r.items() if k != "stage"} for r in info])


def _short_ball_header(d, info, balls):
    header = [c for c in balls[0] if c != "fielder"]
    write_csv(wpl_paths(d)[1], header, [{k: v for k, v in b.items() if k != "fielder"} for b in balls])


def _winner_without_balls(d, info, balls):
    write_csv(wpl_paths(d)[1], list(balls[0]), [b for b in balls if b["match_id"] != "1358937"])


@pytest.mark.parametrize("break_it", [_empty_match_file, _empty_ball_file, _short_match_header,
                                      _short_ball_header, _winner_without_balls])
def test_command_exits_non_zero_on_each_broken_case(wpl_league, tmp_path, break_it):
    """`make check` would print FAIL but exit zero, so a script waiting on it would publish a broken dataset."""
    d, info, balls = wpl_league
    (tmp_path / "out").mkdir()
    os.rename(d, tmp_path / "out" / "wpl")
    assert run_script("check_built.py", str(tmp_path / "out"), "wpl").returncode == 0
    break_it(tmp_path / "out" / "wpl", info, balls)
    r = run_script("check_built.py", str(tmp_path / "out"), "wpl")
    assert r.returncode != 0 and "FAIL" in r.stdout


def test_the_all_cricket_entry_is_not_checked_as_a_league(tmp_path, monkeypatch, capsys):
    """`make check` would fail on the all-cricket entry, looking for league files in out/all/."""
    import build_league
    from conftest import FIXTURES
    toml = tmp_path / "datasets.toml"
    toml.write_text('[wpl]\nprefix = "wpl"\nkaggle = "a"\ntitle = "A"\ncompetitions = ["Women\'s Premier League"]\n'
                    '[all]\nkaggle = "cricket-complete-dataset"\ntitle = "Cricket Complete Dataset"\n',
                    encoding="utf-8")
    out = tmp_path / "out"
    build_league.build_all(FIXTURES, str(out), datasets_path=str(toml))
    monkeypatch.setattr(check_built, "load_datasets", lambda: build_league.load_datasets(str(toml)))
    capsys.readouterr()  # drop the build's own lines
    with pytest.raises(SystemExit) as e:
        check_built.main(str(out))
    printed = capsys.readouterr().out
    assert e.value.code == 0, printed
    assert printed.splitlines()[0].startswith("wpl: matches=2 ") and printed.splitlines()[0].endswith(" ok")
    assert "all: not built" in printed and "all: FAIL" not in printed
