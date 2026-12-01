"""Quality checks on built league files and the all-cricket dataset. One line per dataset; non-zero exit if any
check fails.

usage: python3 check_built.py <out_root> [<league key> | all]
  e.g. python3 check_built.py out
  With no key: every league, then <out_root>/all/ if it has been built. `all`: only <out_root>/all/.
"""
import csv
import glob
import os
import sys

from build_all_cricket import ALL_INFO_COLS, INNINGS_COLS, ball_file_name
from build_league import BALL_COLS, INFO_COLS, load_datasets

# Done-when 1 of L1.1: a league file's first columns are the owner's IPL layout, in order.
IPL_INFO_COLS = INFO_COLS[:27]
IPL_BALL_COLS = BALL_COLS[:22]

# Dismissal kinds that are not wickets (the batter may come back, Laws of Cricket, Law 25.4). Written out here
# instead of imported from the builder, because a check that shares the builder's list cannot catch the builder's
# mistake (L2 card, L2.3, finding 1).
NOT_WICKETS = {"retired hurt", "retired not out"}
# Every dismissal kind in raw/ (14, confirmed by a scan of all match files on 30 Nov 2026), written out so that a
# kind never seen before fails the check with its name, instead of being counted as a wicket without a word
# (L2 card, L2.4, finding 7; L2.1 second look, finding 2). A new kind is added here after someone has decided
# whether it is a wicket.
KNOWN_DISMISSALS = {
    "bowled", "caught", "caught and bowled", "lbw", "stumped", "run out", "hit wicket", "retired out",
    "obstructing the field", "handled the ball", "hit the ball twice", "timed out",
} | NOT_WICKETS
# Innings whose row holds more wickets than the ball file shows, with the wickets the row must hold. The ball file
# keeps only two dismissals per ball (docs/DESIGN.md, Known gaps). Only these innings are allowed, instead of every
# innings with a two-dismissal ball, because that let a too-high value pass in 17 innings (L2 card, L2.3, finding 2).
MORE_WICKETS_THAN_BALLS = {
    # Women's T20 World Cup Asia qualifier 2024: United Arab Emirates, ten batters `retired out` on one delivery.
    # It is the only innings in raw/ with more than two dismissals on one ball (checked 30 Nov 2026).
    ("1483765", "1"): 10,
}


def present(path):
    """A problem if the file is missing or empty, else None."""
    if not os.path.isfile(path):
        return f"file missing: {path}"
    if os.path.getsize(path) == 0:
        return f"file is empty: {path}"
    return None


def read_match_file(path, cols, problems):
    """Check a match file; return ({match_id: (match_type, gender)}, dates, winners), or None if it is unusable."""
    with open(path, newline="", encoding="utf-8") as fh:
        rd = csv.DictReader(fh)
        if (rd.fieldnames or [])[:len(IPL_INFO_COLS)] != IPL_INFO_COLS:
            problems.append("match file header does not start with the IPL layout")
        elif rd.fieldnames != cols:
            # whole list, instead of only the IPL start, because columns are only ever added, never removed
            # (docs/DESIGN.md, check 4); the list comes from the builder so it cannot drift
            problems.append("match file header is not the full expected column list")
        matches, dates, winners = {}, [], set()
        if not {"match_id", "date"} <= set(rd.fieldnames or []):
            problems.append("match file has no match_id or date column")
            return None
        for row in rd:
            if row["match_id"] in matches:
                problems.append(f"duplicate match {row['match_id']}")
            matches[row["match_id"]] = (row.get("match_type", ""), row.get("gender", ""))
            dates.append(row["date"])
            if row.get("winner"):
                winners.add(row["match_id"])
        if not matches:
            problems.append("match file has no matches")
    return matches, dates, winners


def check_ball_file(path, match_ids, problems, label="", totals=None):
    """Check a ball file against the match ids; return (balls, match ids with balls), or None if it is unusable.
    With `totals`, also add up each (match, innings)'s runs, wickets, deliveries and legal deliveries."""
    def problem(text):
        problems.append(label + text)

    balls, ball_matches = 0, set()
    # Duplicates are looked for one match at a time instead of in one set of every ball, because that set takes
    # about 900 MB for the largest flagship file (L2 card, L2.1: no 11.8 million rows in memory). A match whose
    # balls are not in one block is looked at again below, so no duplicate is missed.
    seen, current, done, split = set(), None, set(), set()
    unknown = set()
    with open(path, newline="", encoding="utf-8") as fh:
        rd = csv.DictReader(fh)
        if (rd.fieldnames or [])[:len(IPL_BALL_COLS)] != IPL_BALL_COLS:
            problem("ball file header does not start with the IPL layout")
        elif rd.fieldnames != BALL_COLS:
            problem("ball file header is not the full expected column list")
        if not {"match_id", "innings", "ball", "over", "ball_in_over"} <= set(rd.fieldnames or []):
            problem("ball file has no match_id, innings, ball, over or ball_in_over column")
            return None
        for row in rd:
            balls += 1
            mid = row["match_id"]
            if mid != current:
                done.add(current)
                if mid in done:
                    split.add(mid)
                current, seen = mid, set()
            ball_matches.add(mid)
            if mid not in match_ids:
                problem(f"ball of match {mid} has no match in the match file")
            # `ball` is compared as text: as a number 3.1 and 3.10 are the same
            key = (mid, row["innings"], row["ball"])
            if key[1:] in seen:
                problem(f"duplicate ball {key}")
            seen.add(key[1:])
            if row["ball"] != f"{row['over']}.{row['ball_in_over']}":
                problem(f"ball {row['ball']!r} is not over.ball_in_over "
                        f"({row['over']}.{row['ball_in_over']}) in match {mid}")
            for kind in (row["wicket_type"], row["other_wicket_type"]):
                if kind and kind not in KNOWN_DISMISSALS and kind not in unknown:
                    unknown.add(kind)
                    problem(f"unknown dismissal kind {kind!r} (first at ball {key}); decide whether it is a wicket "
                            f"and add it to KNOWN_DISMISSALS in check_built.py")
            if totals is not None:
                t = totals.setdefault(key[:2], [0, 0, 0, 0])
                try:
                    t[0] += int(row["runs_off_bat"]) + int(row["extras"])
                except ValueError:
                    problem(f"ball {key} has runs that are not whole numbers")
                kinds = [k for k in (row["wicket_type"], row["other_wicket_type"]) if k]
                t[1] += sum(1 for k in kinds if k not in NOT_WICKETS)
                t[2] += 1
                t[3] += not (row["wides"] or row["noballs"])
    if split:
        first_block, block, current = {}, 0, None
        with open(path, newline="", encoding="utf-8") as fh:
            for row in csv.DictReader(fh):
                if row["match_id"] != current:
                    block, current = block + 1, row["match_id"]
                if current in split:
                    key = (current, row["innings"], row["ball"])
                    if first_block.setdefault(key, block) != block:
                        problem(f"duplicate ball {key}")
    if balls == 0:
        problem("ball file has no balls")
    return balls, ball_matches


def csv_header(path):
    with open(path, newline="", encoding="utf-8") as fh:
        return next(csv.reader(fh), [])


def csv_row_count(path):
    with open(path, newline="", encoding="utf-8") as fh:
        return sum(1 for _ in csv.reader(fh)) - 1


def parquet_value_differences(con, csv_path, parquet_path, cols):
    """Problems for every column whose values differ, row by row, between a CSV and its Parquet twin. The CSV is
    read as text (blank = null) and the Parquet values are cast back to the CSV's spelling (whole numbers, ISO
    dates, `True`/`False`). Compared value by value instead of by a recorded hash or file time, because comparing
    the values proves the thing itself and needs no state (L2 card, L2.4, finding 1). The two row counts and the
    columns must already be equal."""
    def q(c):
        return '"' + c.replace('"', '""') + '"'
    types = {r[0]: r[1] for r in con.execute("DESCRIBE SELECT * FROM read_parquet(?)", [parquet_path]).fetchall()}
    spelled = ", ".join(
        (f"CASE WHEN {q(c)} THEN 'True' WHEN NOT {q(c)} THEN 'False' END" if types[c] == "BOOLEAN" else
         q(c) if types[c] == "VARCHAR" else f"CAST({q(c)} AS VARCHAR)") + f" AS {q(c)}" for c in cols)
    counts = ", ".join(f"count(*) FILTER (WHERE c.{q(c)} IS DISTINCT FROM p.{q(c)})" for c in cols)
    csv_source = "'" + csv_path.replace("'", "''") + "'"
    try:
        row = con.execute(
            f"SELECT {counts} FROM read_csv({csv_source}, header=true, delim=',', quote='\"', escape='\"', "
            f"nullstr='', all_varchar=true) c POSITIONAL JOIN (SELECT {spelled} FROM read_parquet(?)) p",
            [parquet_path]).fetchone()
    except Exception as e:
        return [f"{os.path.basename(parquet_path)}: values cannot be compared with the CSV: {e}"]
    return [f"{os.path.basename(parquet_path)}: column {c}: {n} values differ from {os.path.basename(csv_path)}"
            for c, n in zip(cols, row) if n]


def check_parquet(out_dir, csv_rows, problems):
    """Compare each Parquet file with its CSV twin: row count, column names, and every value (L2.2, L2.4). `csv_rows`
    is {CSV file name: rows}. Nothing is checked when no .parquet file is there, so a build without `make parquet` still passes.
    Return the number of Parquet files checked."""
    paths = sorted(glob.glob(os.path.join(out_dir, "*.parquet")))
    if not paths:
        return 0
    try:
        import duckdb
    except ImportError:
        problems.append("Parquet files are there but DuckDB is not installed, so they cannot be checked")
        return 0
    con = duckdb.connect()
    con.execute("SET memory_limit = '1GB'")
    twins = {name[:-len(".csv")] + ".parquet": name for name in csv_rows}
    for name in sorted(set(twins) | {os.path.basename(p) for p in paths}):
        path = os.path.join(out_dir, name)
        if name not in twins:
            problems.append(f"{name}: Parquet file has no CSV twin")
            continue
        if present(path):
            problems.append(present(path))
            continue
        try:
            rows = con.execute("SELECT count(*) FROM read_parquet(?)", [path]).fetchone()[0]
            cols = [r[0] for r in con.execute("DESCRIBE SELECT * FROM read_parquet(?)", [path]).fetchall()]
        except duckdb.Error as e:
            problems.append(f"{name}: cannot be read: {e}")
            continue
        csv_cols = csv_header(os.path.join(out_dir, twins[name]))
        if rows != csv_rows[twins[name]]:
            problems.append(f"{name}: {rows} rows, but {twins[name]} has {csv_rows[twins[name]]}")
        elif cols == csv_cols:
            problems += parquet_value_differences(con, os.path.join(out_dir, twins[name]), path, cols)
        if cols != csv_cols:
            problems.append(f"{name}: column names differ from {twins[name]} (only in Parquet: "
                            f"{[c for c in cols if c not in csv_cols]}; only in CSV: "
                            f"{[c for c in csv_cols if c not in cols]})" if set(cols) != set(csv_cols) else
                            f"{name}: columns are in another order than in {twins[name]}")
    return len(paths)


def check_league(out_dir, prefix):
    """Return (problems, summary) for one league's two files."""
    problems = []
    info_path = os.path.join(out_dir, f"{prefix}_match_info_data.csv")
    ball_path = os.path.join(out_dir, f"{prefix}_match_ball_by_ball_data.csv")
    for p in (info_path, ball_path):
        if present(p):
            return [present(p)], None

    m = read_match_file(info_path, INFO_COLS, problems)
    if m is None:
        return problems, None
    match_ids, dates, winners = m
    b = check_ball_file(ball_path, match_ids, problems)
    if b is None:
        return problems, None
    balls, ball_matches = b
    # A match with no balls is allowed only when it has no winner (washed out). A match that has a winner but
    # no balls is a dropped match (docs/DESIGN.md, check 2; L1 card, L1.3 finding 3). As of 29 Nov 2026 no raw
    # file has a winner and no deliveries, so there is no awarded or forfeited game to allow.
    for mid in sorted(winners - ball_matches):
        problems.append(f"match {mid} has a winner but no balls")
    first, last = (min(dates), max(dates)) if dates else ("", "")
    return problems, (len(match_ids), balls, first, last)


def check_all(out_dir):
    """Return (problems, summary) for the all-cricket dataset: the match, innings and ball files."""
    problems = []
    info_path = os.path.join(out_dir, "all_match_info_data.csv")
    innings_path = os.path.join(out_dir, "all_innings_data.csv")
    for p in (info_path, innings_path):
        if present(p):
            return [present(p)], None

    m = read_match_file(info_path, ALL_INFO_COLS, problems)
    if m is None:
        return problems, None
    matches, dates, winners = m

    innings = {}  # (match_id, innings) -> (runs less the penalty runs, wickets, balls, legal balls)
    with open(innings_path, newline="", encoding="utf-8") as fh:
        rd = csv.DictReader(fh)
        if rd.fieldnames != INNINGS_COLS:
            return problems + ["innings file header is not the full expected column list"], None
        for row in rd:
            key = (row["match_id"], row["innings"])
            if key in innings:
                problems.append(f"duplicate innings {key}")
            if row["match_id"] not in matches:
                problems.append(f"innings {key} has no match in the match file")
            try:
                innings[key] = (int(row["runs"]) - int(row["penalty_runs_pre"]) - int(row["penalty_runs_post"]),
                                int(row["wickets"]), int(row["balls"]), int(row["legal_balls"]))
            except ValueError:
                problems.append(f"innings {key} has runs, wickets, balls or penalty runs that are not whole numbers")
    if not innings:
        problems.append("innings file has no innings")

    # one ball file per format and gender in the match file, and any other one on disk (a stale file is checked too)
    expected = {ball_file_name(mt, g) for mt, g in matches.values()}
    on_disk = {os.path.basename(p) for p in glob.glob(os.path.join(out_dir, "all_*_ball_by_ball_data.csv"))}
    totals, per_file, ball_matches = {}, {}, set()
    for name in sorted(expected | on_disk):
        path = os.path.join(out_dir, name)
        if present(path):
            problems.append(present(path))
            continue
        b = check_ball_file(path, matches, problems, label=f"{name}: ", totals=totals)
        if b:
            per_file[name] = b[0]
            ball_matches |= b[1]

    for key in sorted(totals.keys() - innings.keys()):
        problems.append(f"balls of innings {key} have no innings row")
    for key, (runs, wickets, n_balls, n_legal) in innings.items():
        got_runs, got_wickets, got_balls, got_legal = totals.get(key, (0, 0, 0, 0))  # a forfeited innings has none
        if got_runs != runs:
            problems.append(f"innings {key}: runs less penalty runs are {runs}, but its balls add up to {got_runs}")
        if key in MORE_WICKETS_THAN_BALLS:
            if wickets != MORE_WICKETS_THAN_BALLS[key]:
                problems.append(f"innings {key}: wickets are {wickets}, but the check's list says "
                                f"{MORE_WICKETS_THAN_BALLS[key]} (its balls show {got_wickets})")
        elif wickets != got_wickets:
            problems.append(f"innings {key}: wickets are {wickets}, but its balls show {got_wickets}")
        if n_balls != got_balls:
            problems.append(f"innings {key}: balls are {n_balls}, but the ball file has {got_balls}")
        if n_legal != got_legal:
            problems.append(f"innings {key}: legal balls are {n_legal}, but the ball file has {got_legal}")
    # the same rule as a league's (check_league): a match with a winner must have balls
    for mid in sorted(winners - ball_matches):
        problems.append(f"match {mid} has a winner but no balls")
    first, last = (min(dates), max(dates)) if dates else ("", "")
    # the Parquet twins (L2.2): the same rows and columns as their CSVs
    csv_rows = {"all_match_info_data.csv": csv_row_count(info_path),
                "all_innings_data.csv": csv_row_count(innings_path), **per_file}
    n_parquet = check_parquet(out_dir, csv_rows, problems)
    return problems, (len(matches), len(innings), sum(per_file.values()), first, last, per_file, n_parquet)


def report(key, problems, summary_text):
    print(f"{key}: {summary_text} {'FAIL' if problems else 'ok'}" if summary_text else f"{key}: FAIL")
    for p in problems[:10]:
        print(f"  {key}: {p}")
    if len(problems) > 10:
        print(f"  {key}: ... and {len(problems) - 10} more")
    return bool(problems)


def main(out_root, only=None):
    leagues = load_datasets()
    if only is not None and only != "all" and only not in leagues:
        sys.exit(f"unknown league {only!r}; datasets.toml has: {', '.join(leagues)} (or all)")
    failed = False
    for key in [] if only == "all" else [only] if only else list(leagues):
        problems, summary = check_league(os.path.join(out_root, key), leagues[key]["prefix"])
        text = summary and f"matches={summary[0]} balls={summary[1]} first={summary[2]} last={summary[3]}"
        failed = report(key, problems, text) or failed
    all_dir = os.path.join(out_root, "all")
    if only is None and not os.path.isdir(all_dir):
        # `make build && make check` stays green before the flagship is built (AGENTS.md, Try it)
        print("all: not built (run `make build-all`)")
    elif only in (None, "all"):
        problems, summary = check_all(all_dir)
        text = summary and (f"matches={summary[0]} innings={summary[1]} balls={summary[2]} "
                            f"first={summary[3]} last={summary[4]}")
        failed = report("all", problems, text) or failed
        for name, n in sorted(summary[5].items()) if summary else []:
            print(f"  all: {name} balls={n}")
        if summary and summary[6]:
            print(f"  all: parquet files={summary[6]}")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    main(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else None)
