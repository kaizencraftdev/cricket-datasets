"""Build leagues' two Kaggle CSVs from raw Cricsheet JSON match files.

usage: python3 build_league.py <match_json_dir> <out_dir> <file_prefix> <event name> [<event name> ...]
  e.g. python3 build_league.py raw/ out/wpl wpl "Women's Premier League"
       python3 build_league.py --all <match_json_dir> <out_root> [<league key>]
  --all builds every league in datasets.toml (or just the one key given) into <out_root>/<key>/
"""
import csv
import glob
import json
import os
import sys
import tomllib

INFO_COLS = ["match_id", "season", "date", "city", "venue", "team1", "team2", "toss_winner",
             "toss_decision", "player_of_match", "winner", "winner_wickets", "winner_runs", "outcome",
             "result_type", "results", "gender", "event", "match_number", "umpire1", "umpire2",
             "reserve_umpire", "tv_umpire", "match_referee", "eliminator", "method", "date_1",
             "match_type", "balls_per_over", "stage"]
BALL_COLS = ["match_id", "season", "start_date", "venue", "innings", "ball", "batting_team",
             "bowling_team", "striker", "non_striker", "bowler", "runs_off_bat", "extras", "wides",
             "noballs", "byes", "legbyes", "penalty", "wicket_type", "player_dismissed",
             "other_wicket_type", "other_player_dismissed",
             "over", "ball_in_over", "fielder", "striker_id", "non_striker_id", "bowler_id"]


def first(lst, i=0):
    return lst[i] if lst and len(lst) > i else ""


def fielder_text(fielders):
    # Substitutes are marked "(sub)" instead of left bare, because a substitute must not be counted
    # as that player's catch without the reader knowing (L1 card, ruling on L1.1 review finding 1).
    # A nameless substitute is "(sub)" instead of blank, because a blank reads as "no fielder" (finding 2).
    names = []
    for f in fielders:
        if "name" in f:
            names.append(f["name"] + (" (sub)" if f.get("substitute") else ""))
        elif f.get("substitute"):
            names.append("(sub)")
    return " / ".join(names)


def bowling_team(i, bat):
    return i["teams"][1] if i["teams"][0] == bat else i["teams"][0]


def info_row(mid, i):
    o, off = i.get("outcome", {}), i.get("officials", {})
    ev = i.get("event", {})  # 89 matches have no competition at all: blank event (L2 card, L2.1)
    by = o.get("by", {})
    wk, rn = by.get("wickets", 0), by.get("runs", 0)
    # a win by an innings says so instead of `defended` (docs/DESIGN.md, flagship; L1.1 review finding 5)
    result_type = "innings" if by.get("innings") else "defended" if rn else "chased" if wk else o.get("result", "")
    dates = i["dates"]
    return {
        "match_id": mid, "season": i["season"], "date": dates[0], "city": i.get("city", ""),
        "venue": i.get("venue", ""), "team1": i["teams"][0], "team2": i["teams"][1],
        "toss_winner": i.get("toss", {}).get("winner", ""), "toss_decision": i.get("toss", {}).get("decision", ""),
        "player_of_match": first(i.get("player_of_match")), "winner": o.get("winner", ""),
        "winner_wickets": wk, "winner_runs": rn, "outcome": o.get("result", ""),
        "result_type": result_type, "results": rn or wk, "gender": i.get("gender", ""),
        "event": ev.get("name", ""), "match_number": ev.get("match_number", ""),
        "umpire1": first(off.get("umpires")), "umpire2": first(off.get("umpires"), 1),
        "reserve_umpire": first(off.get("reserve_umpires")), "tv_umpire": first(off.get("tv_umpires")),
        # a bowl-out winner goes where a super-over winner goes, the method saying which it was, instead of a
        # plain tie (L2 card, L2.1; docs/DESIGN.md, Known gaps). Cricsheet: outcome.bowl_out is the winner's name
        "match_referee": first(off.get("match_referees")), "eliminator": o.get("eliminator", o.get("bowl_out", "")),
        "method": "bowl out" if "bowl_out" in o else o.get("method", ""),
        "date_1": dates[1].replace("-", "/") if len(dates) > 1 else "",
        "match_type": i["match_type"], "balls_per_over": i["balls_per_over"],
        "stage": ev.get("stage", ""),
    }


def ball_rows(mid, d):
    i = d["info"]
    ids = i["registry"]["people"]
    for n, inn in enumerate(d.get("innings", []), start=1):
        bat = inn["team"]
        bowl = bowling_team(i, bat)
        for ov in inn.get("overs", []):
            for k, dl in enumerate(ov["deliveries"], start=1):
                ex, w = dl.get("extras", {}), dl.get("wickets", [])
                yield {
                    "match_id": mid, "season": i["season"], "start_date": i["dates"][0],
                    "venue": i.get("venue", ""), "innings": n, "ball": f"{ov['over']}.{k}",
                    "batting_team": bat, "bowling_team": bowl, "striker": dl["batter"],
                    "non_striker": dl["non_striker"], "bowler": dl["bowler"],
                    "runs_off_bat": dl["runs"]["batter"], "extras": dl["runs"]["extras"],
                    "wides": ex.get("wides", ""), "noballs": ex.get("noballs", ""),
                    "byes": ex.get("byes", ""), "legbyes": ex.get("legbyes", ""),
                    "penalty": ex.get("penalty", ""),
                    "wicket_type": w[0]["kind"] if w else "", "player_dismissed": w[0]["player_out"] if w else "",
                    "other_wicket_type": w[1]["kind"] if len(w) > 1 else "",
                    "other_player_dismissed": w[1]["player_out"] if len(w) > 1 else "",
                    "over": ov["over"], "ball_in_over": k,
                    # first dismissal only: a second dismissal's fielders are a known gap (docs/DESIGN.md, Known gaps)
                    "fielder": fielder_text(w[0].get("fielders", [])) if w else "",
                    "striker_id": ids.get(dl["batter"], ""), "non_striker_id": ids.get(dl["non_striker"], ""),
                    "bowler_id": ids.get(dl["bowler"], ""),
                }


def read_matches(src, events):
    if not os.path.isdir(src):
        sys.exit(f"raw folder not found: {src} (run `make fetch`)")
    files = glob.glob(os.path.join(src, "*.json"))
    if not files:
        sys.exit(f"no .json match files in {src} (run `make fetch`)")
    matches = []
    for f in files:
        with open(f, encoding="utf-8") as fh:
            d = json.load(fh)
        if d["info"].get("event", {}).get("name") in events:
            matches.append((os.path.basename(f)[:-5], d))
    if not matches:
        sys.exit(f"no matches found for {events}")
    matches.sort(key=lambda m: match_order(m[0], m[1]["info"]))
    return matches


def match_order(mid, i):
    return (i["dates"][0], int(mid) if mid.isdigit() else 0, mid)


def write_league(matches, out, prefix):
    os.makedirs(out, exist_ok=True)
    nb = 0
    with open(os.path.join(out, f"{prefix}_match_info_data.csv"), "w", newline="", encoding="utf-8") as fi, \
         open(os.path.join(out, f"{prefix}_match_ball_by_ball_data.csv"), "w", newline="", encoding="utf-8") as fb:
        wi, wb = csv.DictWriter(fi, INFO_COLS), csv.DictWriter(fb, BALL_COLS)
        wi.writeheader(); wb.writeheader()
        for mid, d in matches:
            wi.writerow(info_row(mid, d["info"]))
            for r in ball_rows(mid, d):
                wb.writerow(r); nb += 1
    print(f"matches={len(matches)} balls={nb} first={matches[0][1]['info']['dates'][0]} last={matches[-1][1]['info']['dates'][0]}")


def main(src, out, prefix, events):
    write_league(read_matches(src, events), out, prefix)


def load_datasets(path=os.path.join(os.path.dirname(os.path.abspath(__file__)), "datasets.toml")):
    # only the leagues: the all-cricket entry has no `competitions` and is read by kaggle_page.py alone
    # (L3 card, L3.1 Ruling, 30 Nov 2026)
    with open(path, "rb") as fh:
        return {k: v for k, v in tomllib.load(fh).items() if "competitions" in v}


def build_all(src, out_root, only=None, datasets_path=None):
    leagues = load_datasets(datasets_path) if datasets_path else load_datasets()
    if only is not None and only not in leagues:
        sys.exit(f"unknown league {only!r}; datasets.toml has: {', '.join(leagues)}")
    keys = [only] if only else list(leagues)
    every_name = {n for k in keys for n in leagues[k]["competitions"]}
    matches = read_matches(src, every_name)  # one pass over the raw files for all leagues
    for k in keys:
        names = set(leagues[k]["competitions"])
        mine = [m for m in matches if m[1]["info"]["event"]["name"] in names]
        if not mine:
            sys.exit(f"no matches found for {names} ({k})")
        print(f"{k}: ", end="")
        write_league(mine, os.path.join(out_root, k), leagues[k]["prefix"])


if __name__ == "__main__":
    if len(sys.argv) >= 4 and sys.argv[1] == "--all":
        build_all(sys.argv[2], sys.argv[3], sys.argv[4] if len(sys.argv) > 4 else None)
    elif len(sys.argv) < 5:
        sys.exit(__doc__)
    else:
        main(sys.argv[1], sys.argv[2], sys.argv[3], set(sys.argv[4:]))
