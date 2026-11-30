"""Build the all-cricket dataset from raw Cricsheet JSON match files: every match, every innings, every ball.

usage: python3 build_all_cricket.py <match_json_dir> <out_dir>
  e.g. python3 build_all_cricket.py raw out/all
Writes all_match_info_data.csv, all_innings_data.csv and one all_<match_type>_<gender>_ball_by_ball_data.csv per
format and gender found. Rows are streamed: one match file is in memory at a time.
"""
import csv
import glob
import json
import os
import sys

from build_league import BALL_COLS, INFO_COLS, ball_rows, bowling_team, info_row, match_order

# The league match columns unchanged and in order, then the flagship's own (L2 card, L2.1)
ALL_INFO_COLS = INFO_COLS + ["team_type", "event_group", "scheduled_overs", "end_date"]
INNINGS_COLS = ["match_id", "innings", "batting_team", "bowling_team", "runs", "wickets", "balls", "legal_balls",
                "target_runs", "target_overs", "declared", "forfeited", "super_over",
                "penalty_runs_pre", "penalty_runs_post"]
# Dismissal kinds that are not wickets: the batter is not out and may come back (Laws of Cricket, Law 25.4).
# Every other kind in raw/ counts, `retired out` included (README, Notes on the data).
NOT_WICKETS = {"retired hurt", "retired not out"}


def ball_file_name(match_type, gender):
    return f"all_{match_type.lower()}_{gender.lower()}_ball_by_ball_data.csv"


def all_info_row(mid, i):
    return {**info_row(mid, i), "team_type": i.get("team_type", ""),
            "event_group": i.get("event", {}).get("group", ""), "scheduled_overs": i.get("overs", ""),
            "end_date": i["dates"][-1]}


def innings_rows(mid, d):
    i = d["info"]
    for n, inn in enumerate(d.get("innings", []), start=1):
        dls = [dl for ov in inn.get("overs", []) for dl in ov["deliveries"]]
        pre, post = inn.get("penalty_runs", {}).get("pre", 0), inn.get("penalty_runs", {}).get("post", 0)
        target = inn.get("target", {})
        yield {
            "match_id": mid, "innings": n, "batting_team": inn["team"], "bowling_team": bowling_team(i, inn["team"]),
            # penalty runs given before or after the innings belong to its total (Cricsheet format: penalty_runs)
            "runs": sum(dl["runs"]["total"] for dl in dls) + pre + post,
            "wickets": sum(1 for dl in dls for w in dl.get("wickets", []) if w["kind"] not in NOT_WICKETS),
            "balls": len(dls),
            "legal_balls": sum(1 for dl in dls if not {"wides", "noballs"} & set(dl.get("extras", {}))),
            "target_runs": target.get("runs", ""), "target_overs": target.get("overs", ""),
            "declared": inn.get("declared", False), "forfeited": inn.get("forfeited", False),
            "super_over": inn.get("super_over", False),
            "penalty_runs_pre": pre, "penalty_runs_post": post,
        }


def load(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def build(src, out):
    if not os.path.isdir(src):
        sys.exit(f"raw folder not found: {src} (run `make fetch`)")
    files = glob.glob(os.path.join(src, "*.json"))
    if not files:
        sys.exit(f"no .json match files in {src} (run `make fetch`)")
    # Two passes instead of holding every match in memory, because 23,000 parsed files do not fit comfortably
    # (L2 card, L2.1: flat memory): the first only finds the order, the same as the league files'.
    order = []
    for f in files:
        mid = os.path.basename(f)[:-5]
        order.append((match_order(mid, load(f)["info"]), mid, f))
    order.sort()

    os.makedirs(out, exist_ok=True)
    ball_files, counts = {}, {}
    n_innings = 0
    try:
        with open(os.path.join(out, "all_match_info_data.csv"), "w", newline="", encoding="utf-8") as fi, \
             open(os.path.join(out, "all_innings_data.csv"), "w", newline="", encoding="utf-8") as fn:
            wi, wn = csv.DictWriter(fi, ALL_INFO_COLS), csv.DictWriter(fn, INNINGS_COLS)
            wi.writeheader(); wn.writeheader()
            for _, mid, f in order:
                d = load(f)
                i = d["info"]
                wi.writerow(all_info_row(mid, i))
                for r in innings_rows(mid, d):
                    wn.writerow(r); n_innings += 1
                name = ball_file_name(i["match_type"], i["gender"])
                if name not in ball_files:
                    fh = open(os.path.join(out, name), "w", newline="", encoding="utf-8")
                    ball_files[name] = (fh, csv.DictWriter(fh, BALL_COLS))
                    ball_files[name][1].writeheader()
                    counts[name] = 0
                wb = ball_files[name][1]
                for r in ball_rows(mid, d):
                    wb.writerow(r); counts[name] += 1
    finally:
        for fh, _ in ball_files.values():
            fh.close()
    print(f"all: matches={len(order)} innings={n_innings} balls={sum(counts.values())} "
          f"first={order[0][0][0]} last={order[-1][0][0]}")
    for name in sorted(counts):
        print(f"  {name}: balls={counts[name]}")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    build(sys.argv[1], sys.argv[2])
