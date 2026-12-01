"""Whole ball rows, every column, for real deliveries (L1.3, findings 2 and 11).

The expected values below were read off the fixture JSON by hand (the delivery, plus `info.registry.people` for the
ids), not computed by build_league. Each docstring says what a dataset user would see go wrong if it failed.
"""
import pytest

import build_league
from conftest import build

WPL = "Women's Premier League"
BBL = "Big Bash League"
AFRICA_C = "ICC Men's T20 World Cup Sub Regional Africa Qualifier Group C"

# 1358937, innings 1, over 1, 2nd delivery: {"batter": "H Deol", "bowler": "RP Yadav", "non_striker": "L Wolvaardt",
# "runs": {"batter": 4, "extras": 0, "total": 4}}; Gujarat Giants batting, Delhi Capitals bowling.
ORDINARY = {
    "match_id": "1358937", "season": "2022/23", "start_date": "2023-03-11",
    "venue": "Dr DY Patil Sports Academy, Navi Mumbai", "innings": "1", "ball": "1.2",
    "batting_team": "Gujarat Giants", "bowling_team": "Delhi Capitals",
    "striker": "H Deol", "non_striker": "L Wolvaardt", "bowler": "RP Yadav",
    "runs_off_bat": "4", "extras": "0", "wides": "", "noballs": "", "byes": "", "legbyes": "", "penalty": "",
    "wicket_type": "", "player_dismissed": "", "other_wicket_type": "", "other_player_dismissed": "",
    "over": "1", "ball_in_over": "2", "fielder": "",
    "striker_id": "3664712e", "non_striker_id": "e60f81c9", "bowler_id": "6c3aef71",
}

# 1358937, innings 2, over 4, 3rd delivery: {"batter": "MM Lanning", "bowler": "M Joshi", "extras": {"wides": 2},
# "non_striker": "Shafali Verma", "runs": {"batter": 0, "extras": 2, "total": 2}}; Delhi Capitals batting.
WIDE = {
    "match_id": "1358937", "season": "2022/23", "start_date": "2023-03-11",
    "venue": "Dr DY Patil Sports Academy, Navi Mumbai", "innings": "2", "ball": "4.3",
    "batting_team": "Delhi Capitals", "bowling_team": "Gujarat Giants",
    "striker": "MM Lanning", "non_striker": "Shafali Verma", "bowler": "M Joshi",
    "runs_off_bat": "0", "extras": "2", "wides": "2", "noballs": "", "byes": "", "legbyes": "", "penalty": "",
    "wicket_type": "", "player_dismissed": "", "other_wicket_type": "", "other_player_dismissed": "",
    "over": "4", "ball_in_over": "3", "fielder": "",
    "striker_id": "27e003ce", "non_striker_id": "d8f59089", "bowler_id": "47fb8d80",
}

# 1469306, innings 1, over 15, 5th delivery: {"batter": "KS Ahuja", "bowler": "CA Henry", "extras": {"noballs": 1},
# "non_striker": "EA Perry", "runs": {"batter": 4, "extras": 1, "total": 5}}; Royal Challengers Bengaluru batting.
NO_BALL = {
    "match_id": "1469306", "season": "2024/25", "start_date": "2025-02-24",
    "venue": "M Chinnaswamy Stadium, Bengaluru", "innings": "1", "ball": "15.5",
    "batting_team": "Royal Challengers Bengaluru", "bowling_team": "UP Warriorz",
    "striker": "KS Ahuja", "non_striker": "EA Perry", "bowler": "CA Henry",
    "runs_off_bat": "4", "extras": "1", "wides": "", "noballs": "1", "byes": "", "legbyes": "", "penalty": "",
    "wicket_type": "", "player_dismissed": "", "other_wicket_type": "", "other_player_dismissed": "",
    "over": "15", "ball_in_over": "5", "fielder": "",
    "striker_id": "58593620", "non_striker_id": "be150fc8", "bowler_id": "75820733",
}

# 1386111, innings 1, over 18, 3rd delivery: batter J Overton scored 1; the NON-striker JJ Bazley was run out, fielders
# Q de Kock, MW Harvey, PM Siddle. Adelaide Strikers batting.
RUN_OUT = {
    "match_id": "1386111", "season": "2023/24", "start_date": "2023-12-29",
    "venue": "Marvel Stadium, Melbourne", "innings": "1", "ball": "18.3",
    "batting_team": "Adelaide Strikers", "bowling_team": "Melbourne Renegades",
    "striker": "J Overton", "non_striker": "JJ Bazley", "bowler": "PM Siddle",
    "runs_off_bat": "1", "extras": "0", "wides": "", "noballs": "", "byes": "", "legbyes": "", "penalty": "",
    "wicket_type": "run out", "player_dismissed": "JJ Bazley", "other_wicket_type": "", "other_player_dismissed": "",
    "over": "18", "ball_in_over": "3", "fielder": "Q de Kock / MW Harvey / PM Siddle",
    "striker_id": "59559bc2", "non_striker_id": "003d49e6", "bowler_id": "bd93fea4",
}

# 1386111, innings 2, over 18, 2nd delivery: two wickets, [{"player_out": "SE Marsh", "kind": "bowled"},
# {"player_out": "JM Clarke", "kind": "retired hurt"}]; neither has fielders. Melbourne Renegades batting.
TWO_WICKETS_NO_FIELDERS = {
    "match_id": "1386111", "season": "2023/24", "start_date": "2023-12-29",
    "venue": "Marvel Stadium, Melbourne", "innings": "2", "ball": "18.2",
    "batting_team": "Melbourne Renegades", "bowling_team": "Adelaide Strikers",
    "striker": "SE Marsh", "non_striker": "JM Clarke", "bowler": "DA Payne",
    "runs_off_bat": "0", "extras": "0", "wides": "", "noballs": "", "byes": "", "legbyes": "", "penalty": "",
    "wicket_type": "bowled", "player_dismissed": "SE Marsh",
    "other_wicket_type": "retired hurt", "other_player_dismissed": "JM Clarke",
    "over": "18", "ball_in_over": "2", "fielder": "",
    "striker_id": "508a1ea7", "non_striker_id": "2eca67f5", "bowler_id": "6c79c098",
}

# 1459387, innings 1, over 13, 6th delivery: two wickets, [{"player_out": "I Danladi", "kind": "run out",
# "fielders": [PK Dimitri, M Ibrahim]}, {"player_out": "Selim Salau", "kind": "retired out"}]. The first dismissal
# has the fielders; the second has none. Nigeria batting.
TWO_WICKETS_FIRST_HAS_FIELDERS = {
    "match_id": "1459387", "season": "2024/25", "start_date": "2024-11-24",
    "venue": "Tafawa Balewa Square Cricket Oval, Lagos", "innings": "1", "ball": "13.6",
    "batting_team": "Nigeria", "bowling_team": "Ivory Coast",
    "striker": "Selim Salau", "non_striker": "I Danladi", "bowler": "LKW Ezechiel",
    "runs_off_bat": "1", "extras": "0", "wides": "", "noballs": "", "byes": "", "legbyes": "", "penalty": "",
    "wicket_type": "run out", "player_dismissed": "I Danladi",
    "other_wicket_type": "retired out", "other_player_dismissed": "Selim Salau",
    "over": "13", "ball_in_over": "6", "fielder": "PK Dimitri / M Ibrahim",
    "striker_id": "d18d3a0f", "non_striker_id": "c156cc1f", "bowler_id": "f80bd415",
}


def the_row(balls, expected):
    found = [b for b in balls if (b["match_id"], b["innings"], b["ball"]) ==
             (expected["match_id"], expected["innings"], expected["ball"])]
    assert len(found) == 1, f"expected exactly one row for {expected['match_id']} {expected['innings']} {expected['ball']}"
    return found[0]


def test_expected_rows_list_every_column_in_order():
    """A pinned row that skipped a column would let that column be wrong unnoticed."""
    for row in (ORDINARY, WIDE, NO_BALL, RUN_OUT, TWO_WICKETS_NO_FIELDERS, TWO_WICKETS_FIRST_HAS_FIELDERS):
        assert list(row) == build_league.BALL_COLS


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("rows")
    return {
        "wpl": build(tmp, "wpl", [WPL])[1],
        "bbl": build(tmp, "bbl", [BBL])[1],
        "africa": build(tmp, "africa", [AFRICA_C])[1],
    }


def test_ordinary_ball_row(built):
    """A batter would be credited with a ball he did not face, or with the wrong runs, team or id."""
    assert list(the_row(built["wpl"], ORDINARY).items()) == list(ORDINARY.items())


def test_wide_row_puts_the_runs_in_wides_not_noballs(built):
    """Wides and no-balls would swap, and every extras breakdown by type would be wrong."""
    assert list(the_row(built["wpl"], WIDE).items()) == list(WIDE.items())


def test_no_ball_row_puts_the_runs_in_noballs_not_wides(built):
    """A no-ball would be counted as a wide, and the bat runs on it would be lost or misplaced."""
    assert list(the_row(built["wpl"], NO_BALL).items()) == list(NO_BALL.items())


def test_dismissal_with_fielders_row(built):
    """A run out would credit the wrong player as out, or lose the fielders."""
    assert list(the_row(built["bbl"], RUN_OUT).items()) == list(RUN_OUT.items())


def test_two_dismissals_without_fielders_row(built):
    """The second batter out on one ball would be lost, or given a fielder he did not have."""
    assert list(the_row(built["bbl"], TWO_WICKETS_NO_FIELDERS).items()) == list(TWO_WICKETS_NO_FIELDERS.items())


def test_fielder_comes_from_the_first_dismissal_when_there_are_two(built):
    """A catch or run out on the first wicket would lose its fielder, or one wicket's fielder would be shown against the other
    (docs/DESIGN.md, Known gaps: only the first dismissal's fielders are kept)."""
    assert list(the_row(built["africa"], TWO_WICKETS_FIRST_HAS_FIELDERS).items()) == \
        list(TWO_WICKETS_FIRST_HAS_FIELDERS.items())
