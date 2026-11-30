"""Building several leagues at once (the `make build` path). Each docstring says what a dataset user would see go wrong."""
import os

import build_league
from conftest import FIXTURES, fixture_json, read_csv

# Which fixture belongs to which competition, read off each file's info.event.name.
EXPECTED = {
    "wpl": {"1358937", "1469306"},
    "bbl": {"1386111", "654097", "1195633"},
    "wbbl": {"1543975"},
}
TOML = """
[wpl]
prefix = "wpl"
kaggle = "a"
title = "A"
competitions = ["Women's Premier League"]
[bbl]
prefix = "bbl"
kaggle = "b"
title = "B"
competitions = ["Big Bash League"]
[wbbl]
prefix = "wbbl"
kaggle = "c"
title = "C"
competitions = ["Women's Big Bash League"]
"""


def test_each_league_holds_only_its_own_matches(tmp_path):
    """Big Bash matches would turn up inside the Women's Premier League files (and every league would be too big)."""
    toml = tmp_path / "datasets.toml"
    toml.write_text(TOML, encoding="utf-8")
    out = tmp_path / "out"
    build_league.build_all(FIXTURES, str(out), datasets_path=str(toml))
    assert sorted(os.listdir(out)) == sorted(EXPECTED)
    for key, ids in EXPECTED.items():
        info = read_csv(out / key / f"{key}_match_info_data.csv")
        balls = read_csv(out / key / f"{key}_match_ball_by_ball_data.csv")
        assert {r["match_id"] for r in info} == ids and len(info) == len(ids), key
        assert {b["match_id"] for b in balls} == ids, key
        expected_balls = sum(len(ov["deliveries"]) for m in ids for inn in fixture_json(m)["innings"]
                             for ov in inn["overs"])
        assert len(balls) == expected_balls, key
    # and no match is in two leagues
    all_ids = [r["match_id"] for key in EXPECTED for r in read_csv(out / key / f"{key}_match_info_data.csv")]
    assert len(all_ids) == len(set(all_ids))


ALL_ENTRY = '[all]\nkaggle = "cricket-complete-dataset"\ntitle = "Cricket Complete Dataset"\n'


def test_the_all_cricket_entry_is_not_built_as_a_league(tmp_path):
    """`make build` would stop on the all-cricket entry (it has no competitions) or write a league over out/all/."""
    toml = tmp_path / "datasets.toml"
    toml.write_text(TOML + ALL_ENTRY, encoding="utf-8")
    out = tmp_path / "out"
    build_league.build_all(FIXTURES, str(out), datasets_path=str(toml))
    assert sorted(os.listdir(out)) == sorted(EXPECTED)
