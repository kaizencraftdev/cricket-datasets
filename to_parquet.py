"""Write a Parquet file beside every CSV of the all-cricket dataset, with DuckDB (the one dependency; requirements.txt).

usage: python3 to_parquet.py <out_dir>
  e.g. python3 to_parquet.py out/all
Column types are declared below, not guessed from the data (every column, text ones too): ids, names, text codes
and `ball` are text (`19.10` stays `19.10`), runs and counts are whole numbers, dates are dates, `declared`, `forfeited` and `super_over` are booleans.
A blank becomes a null. A value that does not fit its declared type stops the run instead of being rounded or dropped.
A CSV column that is not declared here, or a declared column the CSV lacks, stops it too: a new column must be
declared here first. The files are renamed into place only when every table has been written.
"""
import csv
import glob
import os
import sys

# The type of every column of every table, text columns included, written out here and not taken from the builder's
# column lists: a column that is in a CSV but not named here, or named here but not in the CSV, stops the run,
# instead of defaulting to text, because a new count column would silently ship as text (L2 card, L2.4, finding 2).
# Text on purpose: `match_id` (some ids are not numbers), `season` ("2024/25"), `ball` ("19.10" is over 19, delivery
# 10), `target_overs` ("10.3" is ten overs and three balls), `event_group` (numbers and text), `date_1` (written
# 2025/03/01, as in the IPL layout) and the three player ids (L2.1 handoff note, Open issues). Whole-number columns
# were checked on 30 Nov 2026 to hold only digits (or be blank).
TEXT, INT, DATE, BOOL = "VARCHAR", "INTEGER", "DATE", "BOOLEAN"
TABLES = {
    "info": {
        "match_id": TEXT, "season": TEXT, "date": DATE, "city": TEXT, "venue": TEXT, "team1": TEXT, "team2": TEXT,
        "toss_winner": TEXT, "toss_decision": TEXT, "player_of_match": TEXT, "winner": TEXT,
        "winner_wickets": INT, "winner_runs": INT, "outcome": TEXT, "result_type": TEXT, "results": INT,
        "gender": TEXT, "event": TEXT, "match_number": INT, "umpire1": TEXT, "umpire2": TEXT,
        "reserve_umpire": TEXT, "tv_umpire": TEXT, "match_referee": TEXT, "eliminator": TEXT, "method": TEXT,
        "date_1": TEXT, "match_type": TEXT, "balls_per_over": INT, "stage": TEXT,
        "team_type": TEXT, "event_group": TEXT, "scheduled_overs": INT, "end_date": DATE,
    },
    "innings": {
        "match_id": TEXT, "innings": INT, "batting_team": TEXT, "bowling_team": TEXT, "runs": INT, "wickets": INT,
        "balls": INT, "legal_balls": INT, "target_runs": INT, "target_overs": TEXT,
        "declared": BOOL, "forfeited": BOOL, "super_over": BOOL, "penalty_runs_pre": INT, "penalty_runs_post": INT,
    },
    "ball": {
        "match_id": TEXT, "season": TEXT, "start_date": DATE, "venue": TEXT, "innings": INT, "ball": TEXT,
        "batting_team": TEXT, "bowling_team": TEXT, "striker": TEXT, "non_striker": TEXT, "bowler": TEXT,
        "runs_off_bat": INT, "extras": INT, "wides": INT, "noballs": INT, "byes": INT, "legbyes": INT,
        "penalty": INT, "wicket_type": TEXT, "player_dismissed": TEXT, "other_wicket_type": TEXT,
        "other_player_dismissed": TEXT, "over": INT, "ball_in_over": INT, "fielder": TEXT,
        "striker_id": TEXT, "non_striker_id": TEXT, "bowler_id": TEXT,
    },
}


def table_of(csv_name):
    """Which declared table a CSV file is, by its name."""
    if csv_name == "all_match_info_data.csv":
        return "info"
    if csv_name == "all_innings_data.csv":
        return "innings"
    if csv_name.startswith("all_") and csv_name.endswith("_ball_by_ball_data.csv"):
        return "ball"
    return None


def declared_types(table):
    """{column: DuckDB type} for a table."""
    return dict(TABLES[table])


def quoted(text):
    return "'" + text.replace("'", "''") + "'"


def select_item(column, type_):
    """The SQL that turns one text column of the CSV into its declared type, or stops the run on a value that does
    not fit. Spelled out instead of a plain CAST (or letting the CSV reader convert), because DuckDB rounds `10.3` to
    10 when it casts to a whole number and reads `t` or `1` as a boolean."""
    col = '"' + column.replace('"', '""') + '"'
    shapes = {"INTEGER": r"-?[0-9]+", "DATE": r"[0-9]{4}-[0-9]{2}-[0-9]{2}", "BOOLEAN": "True|False"}
    if type_ == "VARCHAR":
        return col
    value = f"({col} = 'True')" if type_ == "BOOLEAN" else f"CAST({col} AS {type_})"
    return (f"CASE WHEN {col} IS NULL THEN NULL WHEN regexp_full_match({col}, {quoted(shapes[type_])}) THEN {value} "
            f"ELSE error({quoted(f'column {column}: not a {type_.lower()}: ')} || {col}) END AS {col}")


def write_tmp(con, csv_path):
    """Write csv_path's Parquet twin under a `.tmp` name; return (tmp path, final path, rows)."""
    name = os.path.basename(csv_path)
    table = table_of(name)
    if table is None:
        raise SystemExit(f"{name}: no declared column types for this file (to_parquet.py knows the all-cricket files)")
    with open(csv_path, newline="", encoding="utf-8") as fh:
        header = next(csv.reader(fh), [])
    types = declared_types(table)
    for column in header:
        if column not in types:
            raise SystemExit(f"{name}: column {column} has no declared type in to_parquet.py (table {table})")
    for column in types:
        if column not in header:
            raise SystemExit(f"{name}: column {column} is declared in to_parquet.py but the CSV has no such column")
    items = ", ".join(select_item(c, types[c]) for c in header)
    # every column is read as text and converted above, instead of declaring types to the CSV reader
    source = (f"read_csv({quoted(csv_path)}, header=true, delim=',', quote='\"', escape='\"', nullstr='', "
              "all_varchar=true)")
    parquet_path = csv_path[:-len(".csv")] + ".parquet"
    tmp = parquet_path + ".tmp"
    try:
        con.execute(f"COPY (SELECT {items} FROM {source}) TO {quoted(tmp)} (FORMAT PARQUET, COMPRESSION ZSTD)")
        rows = con.execute(f"SELECT count(*) FROM read_parquet({quoted(tmp)})").fetchone()[0]
    except Exception as e:
        raise SystemExit(f"{name}: could not write Parquet: {e}")
    return tmp, parquet_path, rows


def main(out_dir):
    try:
        import duckdb
    except ImportError:
        sys.exit("DuckDB is not installed (python3 -m pip install -r requirements.txt)")
    paths = sorted(glob.glob(os.path.join(out_dir, "*.csv")))
    if not paths:
        sys.exit(f"no .csv files in {out_dir} (run `make build-all`)")
    # A run that was killed may have left `.tmp` files; they are never part of the set (L2 card, L2.4, finding 4).
    for leftover in glob.glob(os.path.join(out_dir, "*.parquet.tmp")):
        os.remove(leftover)
    con = duckdb.connect()
    con.execute("SET memory_limit = '1GB'")  # keeps the largest file (3.8 million rows) near 1 GB
    # Every table is written under a `.tmp` name first and the files are renamed only when all of them succeeded, so
    # a run that stops partway leaves the previous set whole (L2 card, L2.4, finding 4).
    written = []
    try:
        for path in paths:
            written.append((os.path.basename(path)[:-len(".csv")] + ".parquet",) + write_tmp(con, path))
    except BaseException:
        for tmp in glob.glob(os.path.join(out_dir, "*.parquet.tmp")):
            os.remove(tmp)
        raise
    total = 0
    for name, tmp, parquet_path, rows in written:
        os.replace(tmp, parquet_path)
        size = os.path.getsize(parquet_path)
        total += size
        print(f"{name}: rows={rows} bytes={size}")
    print(f"parquet: files={len(paths)} bytes={total}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
