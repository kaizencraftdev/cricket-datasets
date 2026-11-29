"""Quality checks on built league files. One line per league; non-zero exit if any check fails.

usage: python3 check_built.py <out_root> [<league key>]
  e.g. python3 check_built.py out
"""
import csv
import os
import sys

from build_league import BALL_COLS, INFO_COLS, load_datasets

# Done-when 1 of L1.1: a league file's first columns are the owner's IPL layout, in order.
IPL_INFO_COLS = INFO_COLS[:27]
IPL_BALL_COLS = BALL_COLS[:22]


def check_league(out_dir, prefix):
    """Return (problems, summary) for one league's two files."""
    problems = []
    info_path = os.path.join(out_dir, f"{prefix}_match_info_data.csv")
    ball_path = os.path.join(out_dir, f"{prefix}_match_ball_by_ball_data.csv")
    for p in (info_path, ball_path):
        if not os.path.isfile(p):
            return [f"file missing: {p}"], None
        if os.path.getsize(p) == 0:
            return [f"file is empty: {p}"], None

    with open(info_path, newline="", encoding="utf-8") as fh:
        rd = csv.DictReader(fh)
        if (rd.fieldnames or [])[:len(IPL_INFO_COLS)] != IPL_INFO_COLS:
            problems.append("match file header does not start with the IPL layout")
        elif rd.fieldnames != INFO_COLS:
            # whole list, instead of only the IPL start, because columns are only ever added, never removed
            # (docs/DESIGN.md, check 4); the list comes from build_league so it cannot drift
            problems.append("match file header is not the full expected column list")
        match_ids, dates, winners = set(), [], set()
        if not {"match_id", "date"} <= set(rd.fieldnames or []):
            return problems + ["match file has no match_id or date column"], None
        for row in rd:
            if row["match_id"] in match_ids:
                problems.append(f"duplicate match {row['match_id']}")
            match_ids.add(row["match_id"])
            dates.append(row["date"])
            if row.get("winner"):
                winners.add(row["match_id"])
        if not match_ids:
            problems.append("match file has no matches")

    balls, seen, ball_matches = 0, set(), set()
    with open(ball_path, newline="", encoding="utf-8") as fh:
        rd = csv.DictReader(fh)
        if (rd.fieldnames or [])[:len(IPL_BALL_COLS)] != IPL_BALL_COLS:
            problems.append("ball file header does not start with the IPL layout")
        elif rd.fieldnames != BALL_COLS:
            problems.append("ball file header is not the full expected column list")
        if not {"match_id", "innings", "ball", "over", "ball_in_over"} <= set(rd.fieldnames or []):
            return problems + ["ball file has no match_id, innings, ball, over or ball_in_over column"], None
        for row in rd:
            balls += 1
            ball_matches.add(row["match_id"])
            if row["match_id"] not in match_ids:
                problems.append(f"ball of match {row['match_id']} has no match in the match file")
            # `ball` is compared as text: as a number 3.1 and 3.10 are the same
            key = (row["match_id"], row["innings"], row["ball"])
            if key in seen:
                problems.append(f"duplicate ball {key}")
            seen.add(key)
            if row["ball"] != f"{row['over']}.{row['ball_in_over']}":
                problems.append(f"ball {row['ball']!r} is not over.ball_in_over "
                                f"({row['over']}.{row['ball_in_over']}) in match {row['match_id']}")
    if balls == 0:
        problems.append("ball file has no balls")
    # A match with no balls is allowed only when it has no winner (washed out). A match that has a winner but
    # no balls is a dropped match (docs/DESIGN.md, check 2; L1 card, L1.3 finding 3). As of 29 Nov 2026 no raw
    # file has a winner and no deliveries, so there is no awarded or forfeited game to allow.
    for mid in sorted(winners - ball_matches):
        problems.append(f"match {mid} has a winner but no balls")
    first, last = (min(dates), max(dates)) if dates else ("", "")
    return problems, (len(match_ids), balls, first, last)


def main(out_root, only=None):
    leagues = load_datasets()
    if only is not None and only not in leagues:
        sys.exit(f"unknown league {only!r}; datasets.toml has: {', '.join(leagues)}")
    failed = False
    for key in [only] if only else list(leagues):
        problems, summary = check_league(os.path.join(out_root, key), leagues[key]["prefix"])
        if summary:
            print(f"{key}: matches={summary[0]} balls={summary[1]} first={summary[2]} last={summary[3]}"
                  f" {'FAIL' if problems else 'ok'}")
        else:
            print(f"{key}: FAIL")
        for p in problems[:10]:
            print(f"  {key}: {p}")
        if len(problems) > 10:
            print(f"  {key}: ... and {len(problems) - 10} more")
        failed = failed or bool(problems)
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    main(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else None)
