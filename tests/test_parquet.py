"""The Parquet twins of the all-cricket CSVs (L2.2): to_parquet.py and the check's Parquet comparison.

They need DuckDB (requirements.txt); without it these tests are skipped with the reason below. Tests that read a
Parquet file back use DuckDB too, but the pinned values below were read off the fixture JSON by hand.
"""
import datetime
import glob
import os
import sys

import pytest

import build_all_cricket
import check_built
import to_parquet
from conftest import FIXTURES, read_csv, run_script, write_csv

NEEDS_DUCKDB = "DuckDB is not installed (python3 -m pip install -r requirements.txt), so Parquet cannot be tested"


@pytest.fixture
def duckdb():
    return pytest.importorskip("duckdb", reason=NEEDS_DUCKDB)


@pytest.fixture
def built(tmp_path):
    out = tmp_path / "out" / "all"
    build_all_cricket.build(FIXTURES, str(out))
    return out


@pytest.fixture
def twinned(built, duckdb):
    """The built fixtures with a Parquet file beside every CSV."""
    to_parquet.main(str(built))
    return built


def parquet_rows(duckdb, path):
    cur = duckdb.connect().execute("SELECT * FROM read_parquet(?)", [str(path)])
    names = [d[0] for d in cur.description]
    return [dict(zip(names, row)) for row in cur.fetchall()]


def parquet_types(duckdb, path):
    rows = duckdb.connect().execute("DESCRIBE SELECT * FROM read_parquet(?)", [str(path)]).fetchall()
    return {r[0]: r[1] for r in rows}


def one(rows, **where):
    found = [r for r in rows if all(r[k] == v for k, v in where.items())]
    assert len(found) == 1, f"expected exactly one row for {where}, found {len(found)}"
    return found[0]


# The columns that are not text, typed by hand; every other column of the table must be text.
INFO_TYPES = {"date": "DATE", "end_date": "DATE", "winner_wickets": "INTEGER", "winner_runs": "INTEGER",
              "results": "INTEGER", "match_number": "INTEGER", "balls_per_over": "INTEGER",
              "scheduled_overs": "INTEGER"}
INNINGS_TYPES = {"innings": "INTEGER", "runs": "INTEGER", "wickets": "INTEGER", "balls": "INTEGER",
                 "legal_balls": "INTEGER", "target_runs": "INTEGER", "declared": "BOOLEAN", "forfeited": "BOOLEAN",
                 "super_over": "BOOLEAN", "penalty_runs_pre": "INTEGER", "penalty_runs_post": "INTEGER"}
BALL_TYPES = {"start_date": "DATE", "innings": "INTEGER", "runs_off_bat": "INTEGER", "extras": "INTEGER",
              "wides": "INTEGER", "noballs": "INTEGER", "byes": "INTEGER", "legbyes": "INTEGER",
              "penalty": "INTEGER", "over": "INTEGER", "ball_in_over": "INTEGER"}


def test_every_csv_has_a_parquet_twin_with_the_same_rows_and_columns(twinned, duckdb):
    """A table would be missing from the Parquet set, or lose rows or columns on the way."""
    csvs = sorted(glob.glob(str(twinned / "*.csv")))
    assert len(csvs) == 5  # match table, innings table, three ball files for the fixtures
    for path in csvs:
        twin = path[:-len(".csv")] + ".parquet"
        rows = read_csv(path)
        got = parquet_rows(duckdb, twin)
        assert len(got) == len(rows), os.path.basename(twin)
        assert list(got[0]) == list(rows[0]), os.path.basename(twin)


def test_column_types_are_the_declared_ones(twinned, duckdb):
    """Ids and names would turn into numbers, or counts into text, if types were guessed."""
    for name, table, numbers in (("all_match_info_data", "info", INFO_TYPES), ("all_innings_data", "innings", INNINGS_TYPES),
                                 ("all_t20_male_ball_by_ball_data", "ball", BALL_TYPES)):
        types = parquet_types(duckdb, twinned / f"{name}.parquet")
        assert types == {c: numbers.get(c, "VARCHAR") for c in to_parquet.declared_types(table)}, name
    # the two columns the L2.1 note warned about, and the ball number, are text
    assert parquet_types(duckdb, twinned / "all_innings_data.parquet")["target_overs"] == "VARCHAR"
    assert parquet_types(duckdb, twinned / "all_match_info_data.parquet")["event_group"] == "VARCHAR"
    assert parquet_types(duckdb, twinned / "all_t20_male_ball_by_ball_data.parquet")["ball"] == "VARCHAR"


def test_every_value_reads_back_as_the_csv_had_it(twinned, duckdb):
    """A value would change on the way into Parquet (a rounded number, a lost leading zero, a blank kept as text)."""
    def as_text(v):
        return "" if v is None else str(v)  # True/False, ints, dates (ISO) print as the CSV wrote them
    for path in sorted(glob.glob(str(twinned / "*.csv"))):
        got = parquet_rows(duckdb, path[:-len(".csv")] + ".parquet")
        for want, have in zip(read_csv(path), got, strict=True):
            assert want == {c: as_text(v) for c, v in have.items()}, os.path.basename(path)


def test_pinned_rows_read_back_typed_and_blanks_are_nulls(twinned, duckdb):
    """A blank would stay an empty text, a count would be text, or `ball` would be read as the number 1.6."""
    match = one(parquet_rows(duckdb, twinned / "all_match_info_data.parquet"), match_id="237242")
    assert match["season"] == "2005/06" and match["date"] == datetime.date(2006, 2, 16)
    assert match["winner"] is None and match["winner_runs"] == 0 and match["results"] == 0
    assert match["event"] is None and match["event_group"] is None and match["match_number"] is None
    assert match["date_1"] is None and match["balls_per_over"] == 6 and match["scheduled_overs"] == 20
    assert match["eliminator"] == "New Zealand" and match["method"] == "bowl out"

    inn = one(parquet_rows(duckdb, twinned / "all_innings_data.parquet"), match_id="1150538", innings=2)
    assert inn == {"match_id": "1150538", "innings": 2, "batting_team": "Australia", "bowling_team": "Ireland",
                   "runs": 94, "wickets": 1, "balls": 61, "legal_balls": 55, "target_runs": 94,
                   "target_overs": "20", "declared": False, "forfeited": False, "super_over": False,
                   "penalty_runs_pre": 5, "penalty_runs_post": 0}
    first = one(parquet_rows(duckdb, twinned / "all_innings_data.parquet"), match_id="1150538", innings=1)
    assert first["target_runs"] is None and first["target_overs"] is None

    ball = one(parquet_rows(duckdb, twinned / "all_t20_male_ball_by_ball_data.parquet"),
               match_id="1355616", innings=1, ball="1.6")
    assert ball == {
        "match_id": "1355616", "season": "2023", "start_date": datetime.date(2023, 8, 8), "venue": "Lord's",
        "innings": 1, "ball": "1.6", "batting_team": "Southern Brave", "bowling_team": "London Spirit",
        "striker": "FH Allen", "non_striker": "JM Vince", "bowler": "DJ Worrall", "runs_off_bat": 1, "extras": 0,
        "wides": None, "noballs": None, "byes": None, "legbyes": None, "penalty": None, "wicket_type": None,
        "player_dismissed": None, "other_wicket_type": None, "other_player_dismissed": None, "over": 1,
        "ball_in_over": 6, "fielder": None, "striker_id": "bf74b130", "non_striker_id": "a15618fe",
        "bowler_id": "208f22ea"}


def test_ball_19_10_and_the_text_only_columns_stay_text(built, duckdb):
    """`19.10` would become 19.1, a revised target `10.3` would be rounded, and a group `12` among `A`, `B` would
    break the column (L2.2: the L2.1 note's two warnings)."""
    balls = built / "all_t20_male_ball_by_ball_data.csv"
    rows = read_csv(balls)
    rows[0].update(over="19", ball_in_over="10", ball="19.10")
    write_csv(balls, list(rows[0]), rows)
    innings = built / "all_innings_data.csv"
    inn = read_csv(innings)
    one(inn, match_id="1150538", innings="2")["target_overs"] = "10.3"
    write_csv(innings, list(inn[0]), inn)
    info = built / "all_match_info_data.csv"
    matches = read_csv(info)
    one(matches, match_id="1150538")["event_group"] = "12"
    write_csv(info, list(matches[0]), matches)
    to_parquet.main(str(built))
    got = parquet_rows(duckdb, built / "all_t20_male_ball_by_ball_data.parquet")[0]
    assert (got["ball"], got["over"], got["ball_in_over"]) == ("19.10", 19, 10)
    assert one(parquet_rows(duckdb, built / "all_innings_data.parquet"), match_id="1150538", innings=2)[
        "target_overs"] == "10.3"
    groups = {r["event_group"] for r in parquet_rows(duckdb, built / "all_match_info_data.parquet")}
    assert {"12", "A", "B"} <= groups


@pytest.mark.parametrize("file, column, value", [
    ("all_innings_data", "runs", "10.3"),             # would be rounded to 10
    ("all_innings_data", "wickets", "ten"),
    ("all_innings_data", "declared", "t"),            # would be read as true
    ("all_match_info_data", "date", "2025/03/01"),    # not the ISO form
], ids=["rounded number", "word for a number", "boolean spelled t", "date with slashes"])
def test_a_value_that_does_not_fit_its_type_stops_the_run_and_leaves_no_file(built, duckdb, file, column, value):
    """A bad value would be rounded, guessed or dropped, and published."""
    path = built / f"{file}.csv"
    rows = read_csv(path)
    rows[3][column] = value
    write_csv(path, list(rows[0]), rows)
    with pytest.raises(SystemExit) as e:
        to_parquet.main(str(built))
    assert str(e.value).startswith(f"{file}.csv: could not write Parquet: ")
    assert f"column {column}: not a " in str(e.value) and value in str(e.value)
    assert not glob.glob(str(built / "*.tmp"))
    assert not os.path.exists(built / f"{file}.parquet")


def test_a_column_that_is_not_declared_stops_the_run(built, duckdb):
    """A new count column would silently ship as text instead of being declared (L2.4, finding 2)."""
    innings = built / "all_innings_data.csv"
    rows = read_csv(innings)
    write_csv(innings, list(rows[0]) + ["new_count"], [dict(r, new_count="1") for r in rows])
    with pytest.raises(SystemExit) as e:
        to_parquet.main(str(built))
    assert str(e.value) == "all_innings_data.csv: column new_count has no declared type in to_parquet.py (table innings)"
    assert not glob.glob(str(built / "*.parquet*"))


def test_a_declared_column_that_the_csv_lacks_stops_the_run(built, duckdb):
    """A column dropped from a CSV would quietly drop out of the Parquet file."""
    innings = built / "all_innings_data.csv"
    rows = read_csv(innings)
    write_csv(innings, [c for c in rows[0] if c != "wickets"], [{k: v for k, v in r.items() if k != "wickets"}
                                                                  for r in rows])
    with pytest.raises(SystemExit) as e:
        to_parquet.main(str(built))
    assert str(e.value) == ("all_innings_data.csv: column wickets is declared in to_parquet.py but the CSV has no "
                            "such column")


def test_every_column_of_every_table_is_declared_by_name():
    """The builder gaining a column must stop `make parquet` until the column is declared (L2.4, finding 2)."""
    import build_league
    assert list(to_parquet.TABLES["info"]) == build_all_cricket.ALL_INFO_COLS
    assert list(to_parquet.TABLES["innings"]) == build_all_cricket.INNINGS_COLS
    assert list(to_parquet.TABLES["ball"]) == build_league.BALL_COLS


def test_a_run_that_stops_partway_leaves_the_previous_set_whole(twinned, duckdb):
    """Some tables would be new and the others old, a mix that nothing would flag (L2.4, finding 4)."""
    before = {p: open(p, "rb").read() for p in sorted(glob.glob(str(twinned / "*.parquet")))}
    innings = twinned / "all_innings_data.csv"  # first in the run, written fine
    rows = read_csv(innings)
    write_csv(innings, list(rows[0]), [dict(r, runs=str(int(r["runs"]) + 1)) for r in rows])
    balls = twinned / "all_t20_male_ball_by_ball_data.csv"  # last in the run, fails
    rows = read_csv(balls)
    rows[5]["runs_off_bat"] = "x"
    write_csv(balls, list(rows[0]), rows)
    with pytest.raises(SystemExit) as e:
        to_parquet.main(str(twinned))
    assert str(e.value).startswith("all_t20_male_ball_by_ball_data.csv: could not write Parquet: ")
    assert {p: open(p, "rb").read() for p in sorted(glob.glob(str(twinned / "*.parquet")))} == before
    assert not glob.glob(str(twinned / "*.tmp"))


def test_leftover_tmp_files_are_removed_at_the_start_of_a_run(built, duckdb):
    """A killed run's half file would sit beside the dataset and be picked up by anything that globs the folder."""
    (built / "all_innings_data.parquet.tmp").write_bytes(b"half a file")
    to_parquet.main(str(built))
    assert not glob.glob(str(built / "*.tmp"))


def test_a_csv_with_no_declared_types_stops_the_run(tmp_path, duckdb):
    """A stray CSV would be written with guessed types."""
    (tmp_path / "other.csv").write_text("a,b\n1,2\n", encoding="utf-8")
    with pytest.raises(SystemExit) as e:
        to_parquet.main(str(tmp_path))
    assert str(e.value).startswith("other.csv: no declared column types")


def test_running_twice_leaves_the_same_files(built, duckdb):
    """A second `make parquet` would duplicate rows or fail on the files already there."""
    to_parquet.main(str(built))
    first = {p: parquet_rows(duckdb, p) for p in sorted(glob.glob(str(built / "*.parquet")))}
    to_parquet.main(str(built))
    assert {p: parquet_rows(duckdb, p) for p in sorted(glob.glob(str(built / "*.parquet")))} == first
    assert not glob.glob(str(built / "*.tmp"))


def test_command_writes_the_files_and_says_what_it_did(built, duckdb):
    """`make parquet` would stay silent, or exit zero on a folder with nothing to convert."""
    r = run_script("to_parquet.py", str(built))
    assert r.returncode == 0, r.stderr
    assert "all_match_info_data.parquet: rows=16 " in r.stdout and r.stdout.rstrip().endswith(
        f"parquet: files=5 bytes={sum(os.path.getsize(p) for p in glob.glob(str(built / '*.parquet')))}")
    empty = built.parent / "empty"
    empty.mkdir()
    r = run_script("to_parquet.py", str(empty))
    assert r.returncode != 0 and "no .csv files" in r.stderr


def test_without_duckdb_the_command_says_how_to_install_it(built, monkeypatch):
    """A missing dependency would end in a traceback."""
    monkeypatch.setitem(sys.modules, "duckdb", None)  # `import duckdb` now raises ImportError
    with pytest.raises(SystemExit) as e:
        to_parquet.main(str(built))
    assert "DuckDB is not installed" in str(e.value) and "requirements.txt" in str(e.value)


# --- the check on the Parquet files ---

def test_check_passes_with_and_without_parquet_files(built, duckdb):
    """A build without `make parquet` would fail the check, or the Parquet files would not be looked at."""
    problems, summary = check_built.check_all(str(built))
    assert problems == [] and summary[6] == 0
    to_parquet.main(str(built))
    problems, summary = check_built.check_all(str(built))
    assert problems == [] and summary[6] == 5
    good = run_script("check_built.py", str(built.parent), "all")
    assert good.returncode == 0 and "  all: parquet files=5\n" in good.stdout


def test_check_catches_a_missing_parquet_twin(twinned):
    """One table would be missing from the Parquet set and nobody would see it."""
    os.remove(twinned / "all_innings_data.parquet")
    problems, _ = check_built.check_all(str(twinned))
    assert problems == [f"file missing: {twinned / 'all_innings_data.parquet'}"]


def test_check_catches_a_parquet_file_with_no_csv(twinned):
    """A leftover Parquet file of a table that no longer exists would be published."""
    os.rename(twinned / "all_innings_data.parquet", twinned / "all_old_data.parquet")
    problems, _ = check_built.check_all(str(twinned))
    assert problems == [f"file missing: {twinned / 'all_innings_data.parquet'}",
                        "all_old_data.parquet: Parquet file has no CSV twin"]


def test_check_catches_a_parquet_file_with_other_rows(twinned, duckdb):
    """A Parquet file left over from an earlier build would hold other matches than its CSV."""
    path = str(twinned / "all_match_info_data.parquet")
    duckdb.connect().execute(f"COPY (SELECT * FROM read_parquet('{path}') LIMIT 15) TO '{path}.new' (FORMAT PARQUET)")
    os.replace(path + ".new", path)
    problems, _ = check_built.check_all(str(twinned))
    assert problems == ["all_match_info_data.parquet: 15 rows, but all_match_info_data.csv has 16"]


def test_check_catches_a_parquet_file_with_other_columns(twinned, duckdb):
    """A renamed or dropped column would reach the Parquet users only."""
    path = str(twinned / "all_innings_data.parquet")
    duckdb.connect().execute(f"COPY (SELECT * EXCLUDE (wickets) FROM read_parquet('{path}')) TO '{path}.new' "
                             "(FORMAT PARQUET)")
    os.replace(path + ".new", path)
    problems, _ = check_built.check_all(str(twinned))
    assert problems == ["all_innings_data.parquet: column names differ from all_innings_data.csv "
                        "(only in Parquet: []; only in CSV: ['wickets'])"]


def test_check_catches_columns_in_another_order(twinned, duckdb):
    """Positional readers would read the wrong column."""
    path = str(twinned / "all_innings_data.parquet")
    duckdb.connect().execute(f"COPY (SELECT wickets, * EXCLUDE (wickets) FROM read_parquet('{path}')) TO "
                             f"'{path}.new' (FORMAT PARQUET)")
    os.replace(path + ".new", path)
    problems, _ = check_built.check_all(str(twinned))
    assert problems == ["all_innings_data.parquet: columns are in another order than in all_innings_data.csv"]


@pytest.mark.parametrize("file, column, edit", [
    ("all_match_info_data", "venue", "Edited Ground"),
    ("all_innings_data", "batting_team", "Edited Team"),
    ("all_t20_male_ball_by_ball_data", "striker", "Edited Player"),
    ("all_match_info_data", "city", ""),            # a value that became blank
    ("all_innings_data", "runs", "999"),           # a number
], ids=["venue", "team", "player", "blanked", "number"])
def test_check_catches_a_csv_edited_after_its_parquet_was_written(twinned, file, column, edit):
    """A name Cricsheet corrected would be new in the CSV and old in the Parquet file, with a green check (L2.4,
    finding 1; L2.2 review, finding 1). The row count and the columns are the same, only a value differs."""
    path = twinned / f"{file}.csv"
    rows = read_csv(path)
    old = rows[3][column]
    assert old != edit
    rows[3][column] = edit
    write_csv(path, list(rows[0]), rows)
    problems, _ = check_built.check_all(str(twinned))
    assert f"{file}.parquet: column {column}: 1 values differ from {file}.csv" in problems
    assert all(p.startswith(f"{file}.parquet: column {column}: ") or p.startswith("innings (") or
               p.startswith("match ") for p in problems), problems


def test_check_catches_a_parquet_file_edited_after_its_csv(twinned, duckdb):
    """The other way round: a Parquet file with a changed value beside an unchanged CSV."""
    path = str(twinned / "all_match_info_data.parquet")
    duckdb.connect().execute(f"COPY (SELECT * REPLACE (CASE WHEN match_id = '237242' THEN 'Edited' ELSE venue END "
                             f"AS venue) FROM read_parquet('{path}')) TO '{path}.new' (FORMAT PARQUET)")
    os.replace(path + ".new", path)
    problems, _ = check_built.check_all(str(twinned))
    assert problems == ["all_match_info_data.parquet: column venue: 1 values differ from all_match_info_data.csv"]


def test_check_catches_a_parquet_file_that_is_not_parquet(twinned, duckdb):
    """A cut-off file would pass a check that only looks at its name."""
    (twinned / "all_innings_data.parquet").write_bytes(b"not a parquet file")
    problems, _ = check_built.check_all(str(twinned))
    assert len(problems) == 1 and problems[0].startswith("all_innings_data.parquet: cannot be read: ")


def test_check_says_so_when_parquet_files_are_there_but_duckdb_is_not(built, monkeypatch):
    """Parquet files would be passed unchecked on a machine without DuckDB."""
    (built / "all_innings_data.parquet").write_bytes(b"x")
    monkeypatch.setitem(sys.modules, "duckdb", None)
    problems, _ = check_built.check_all(str(built))
    assert problems == ["Parquet files are there but DuckDB is not installed, so they cannot be checked"]
