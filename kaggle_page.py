"""Write every built dataset's Kaggle page and its counts file, from the built files. No network.

usage: KAGGLE_USERNAME=<Kaggle name> python3 kaggle_page.py <out_root>
  e.g. KAGGLE_USERNAME=someone python3 kaggle_page.py out
For every entry in datasets.toml whose folder <out_root>/<key>/ has been built, writes
  <out_root>/<key>/dataset-metadata.json  the page: title, subtitle, description, file and column descriptions,
                                          licence, tags, and the id <owner>/<Kaggle link>
  <out_root>/manifests/<key>.json         the counts: matches, deliveries, first and last date, fingerprints
The counts file is written outside the dataset's folder, because Kaggle uploads every file in that folder as data.
Every counts file is written first, then every page, because each page has a table of the whole family (the other
datasets' years of play), made from their counts files; a dataset not built in this run has the name and link only.
The Kaggle owner name is read from KAGGLE_USERNAME and is written only into the page's `id`, never into a repo file.
The same built files always give the same two files, byte for byte.
"""
import csv
import glob
import hashlib
import json
import os
import re
import sys
import tomllib
from collections import Counter

from build_all_cricket import ALL_INFO_COLS, INNINGS_COLS, ball_file_name
from build_league import BALL_COLS, INFO_COLS
from to_parquet import TABLES  # to_parquet imports DuckDB only inside main(), so this stays standard library

DATASETS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "datasets.toml")
ALL = "all"  # the all-cricket entry's key, and its folder, which `make build-all` writes
# The tags every dataset has; an entry may add its own (`tags`, below). Only tags Kaggle already has (L3 card, Kaggle
# facts: `keywords`).
TAGS = ["cricket", "sports", "tabular"]
# A dataset's own page extras, optional fields of its entry: `notes` go after the generated Good-to-know notes and
# `tags` after TAGS, instead of a second hand-kept page, whose counts would go stale with every update (L5 card);
# `changes`, dated lines oldest first, are shown newest first under What changed (L5 card, L5.4)
EXTRAS = ("notes", "tags", "changes")
LICENCE = "ODC-BY-1.0"  # the name create accepts; a page update sends Kaggle's own spelling instead (publish.py)
# The page's Sources line and update frequency, which a page update sends (create ignores them); both are on the page,
# so in its fingerprint (L3 card, L3.7)
SOURCES = ("Cricsheet (https://cricsheet.org): ball-by-ball match data, released under the Open Data Commons "
           "Attribution License (ODC-By) v1.0")
FREQUENCY = "weekly"
# Kaggle's limits on dataset-metadata.json (L3 card, Kaggle facts)
LIMITS = {"title": (6, 50), "subtitle": (20, 80), "slug": (3, 50)}
KAGGLE_TYPE = {"VARCHAR": "string", "INTEGER": "integer", "DATE": "datetime", "BOOLEAN": "boolean"}
MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
          "November", "December"]

# Why a past season has no final, checked against the built files on 30 Nov 2026. A note is shown only while that
# season still has no match with `stage` `Final`; any other past season without one gets a plain sentence.
NO_FINAL = {
    ("psl", "2019/20"): "PSL 2020's play-offs were played in November 2020, after the break. Cricsheet files them in "
                        "season `2020/21`, with the first part of PSL 2021; the rest of PSL 2021, played in June "
                        "2021, is season `2021`. So season `2019/20` has no final.",
    ("wbbl", "2015/16"): "Cricsheet has only part of the first WBBL season (`2015/16`), and not its final.",
}

INFO_MEANING = {
    "match_id": "Cricsheet match id (text). Joins the files",
    "season": "Season label as Cricsheet writes it; it does not always match the year of play",
    "date": "First day of the match",
    "city": "City (blank when Cricsheet gives none)",
    "venue": "Ground",
    "team1": "First team, as Cricsheet lists them",
    "team2": "Second team",
    "toss_winner": "Team that won the toss",
    "toss_decision": "`bat` or `field`",
    "player_of_match": "Player of the match (the first, when several are named)",
    "winner": "Winning team (blank for a tie, a draw or no result)",
    "winner_wickets": "Margin in wickets when the chasing side won; 0 otherwise",
    "winner_runs": "Margin in runs when the winner won by runs (or by an innings and runs); 0 otherwise",
    "outcome": "Why there is no winner",
    "result_type": "How the match was won",
    "results": "The winning margin as one number (runs or wickets)",
    "gender": "`male` or `female`",
    "event": "Competition name as Cricsheet writes it",
    "match_number": "Match number in the league stage (blank for knockouts and some other matches: use `stage`)",
    "umpire1": "First on-field umpire",
    "umpire2": "Second on-field umpire",
    "reserve_umpire": "Reserve umpire",
    "tv_umpire": "TV umpire",
    "match_referee": "Match referee",
    "eliminator": "Winner of the super over (or the bowl-out) when a tie went to one",
    "method": "How the result was decided when it was not a plain win",
    "date_1": "The match's second date, when it has one (a multi-day match or a reserve day), written YYYY/MM/DD as "
              "in the IPL layout; blank otherwise",
    "match_type": "Cricsheet's format code",
    "balls_per_over": "Balls in an over",
    "stage": "The round, as Cricsheet names it",
    "team_type": "`international` or `club`",
    "event_group": "Group within the tournament (blank when none)",
    "scheduled_overs": "Overs per side the match was scheduled for (blank for Tests and other multi-day matches)",
    "end_date": "Last day of the match",
}
BALL_MEANING = {
    "match_id": "Cricsheet match id (text). Joins to the match file",
    "season": "Season label (as in the match file)",
    "start_date": "First day of the match (`date` in the match file)",
    "venue": "Ground (as in the match file)",
    "innings": "Innings number in the match",
    "ball": "`over.delivery` as text, over counted from 0 (`19.10` is over 19, delivery 10). Every delivery is "
            "counted, wides and no-balls too. Read it as text, or use `over` and `ball_in_over`",
    "batting_team": "Batting team",
    "bowling_team": "Bowling team",
    "striker": "Batter on strike",
    "non_striker": "Batter at the other end",
    "bowler": "Bowler",
    "runs_off_bat": "Runs scored by the batter",
    "extras": "Total extras on this delivery",
    "wides": "Wide runs (blank when none)",
    "noballs": "No-ball runs (blank when none)",
    "byes": "Byes (blank when none)",
    "legbyes": "Leg byes (blank when none)",
    "penalty": "Penalty runs given on this delivery (blank when none)",
    "wicket_type": "How the batter was out on this delivery (blank when no one was)",
    "player_dismissed": "Batter who was out",
    "other_wicket_type": "A second dismissal on the same delivery (rare)",
    "other_player_dismissed": "Batter out in the second dismissal",
    "over": "Over number, counted from 0 (whole number)",
    "ball_in_over": "Delivery in the over, counted from 1, wides and no-balls included (whole number)",
    "fielder": "Fielder(s) of the first dismissal on this delivery, joined with ` / `; a substitute is marked `(sub)`",
    "striker_id": "Cricsheet's permanent id of the striker (names change and collide; ids do not)",
    "non_striker_id": "Cricsheet's permanent id of the non-striker",
    "bowler_id": "Cricsheet's permanent id of the bowler",
}
INNINGS_MEANING = {
    "match_id": "Cricsheet match id (text). Joins to the match file",
    "innings": "Innings number in the match (as in the ball files)",
    "batting_team": "Batting team",
    "bowling_team": "Bowling team",
    "runs": "Innings total: the runs off every delivery plus `penalty_runs_pre` and `penalty_runs_post`",
    "wickets": "Wickets: every dismissal except `retired hurt` and `retired not out`",
    "balls": "Deliveries bowled, wides and no-balls included",
    "legal_balls": "Deliveries that were not a wide or a no-ball",
    "target_runs": "Target set for the chasing side (blank otherwise)",
    "target_overs": "Overs given to reach it, as overs.balls when revised (`10.3` is ten overs and three balls)",
    "declared": "`True` if the innings was declared",
    "forfeited": "`True` if the innings was forfeited (it has no deliveries)",
    "super_over": "`True` for a super over",
    "penalty_runs_pre": "Penalty runs given to the batting side before the innings",
    "penalty_runs_post": "Penalty runs given to the batting side after the innings",
}
RESULT_TYPES = {"chased": "won by wickets", "defended": "won by runs", "innings": "won by an innings",
                "": "a winner with no margin: awarded, or decided another way"}
# Cricsheet's format codes (https://cricsheet.org/format/json/, `match_type`). Only the codes in a dataset are shown,
# and a code whose matches are both international and club says so, counted (L3 card, L3.4, rulings 3 and 5).
FORMATS = {"T20": "Twenty20", "IT20": "international Twenty20 that Cricsheet files apart from `T20`",
           "ODI": "One Day International", "ODM": "one-day, not an ODI", "Test": "Test match",
           "MDM": "multi-day, not a Test"}
# Every `method` value Cricsheet uses, with its meaning; a value not listed here stops the run, instead of being shown
# unexplained or left out of the rain-rule count (L3 card, L3.4, ruling 9). Only the values in a dataset are shown.
METHODS = {"D/L": "Duckworth-Lewis(-Stern) rain rule", "VJD": "VJD rain rule", "Awarded": "match awarded",
           "1st innings score": "decided on first-innings score", "Lost fewer wickets": "tie broken on wickets lost",
           "bowl out": "tie broken by a bowl-out"}
RAIN_RULES = {"D/L", "VJD"}
STAGES_SHOWN = 8  # the all-cricket set has over 50 round names; the most common are listed (L3.4, ruling 3)


def sha256_of(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def read_rows(path, cols):
    """Every row of a match or innings file as a dict; stop if its header is not exactly the builder's columns."""
    with open(path, newline="", encoding="utf-8") as fh:
        rd = csv.DictReader(fh)
        if rd.fieldnames != cols:
            sys.exit(f"{path}: the header is not the builder's column list (rebuild it)")
        return list(rd)


def ball_stats(path):
    """Stream a ball file. Return (deliveries, dismissals with a substitute fielder, deliveries that are the 10th or
    later of their over, ids of matches with an innings 3 or above)."""
    n = sub = tenth = 0
    high = set()
    with open(path, newline="", encoding="utf-8") as fh:
        rd = csv.reader(fh)
        if next(rd, None) != BALL_COLS:
            sys.exit(f"{path}: the header is not the builder's column list (rebuild it)")
        mid, inn, bio, fld = (BALL_COLS.index(c) for c in ("match_id", "innings", "ball_in_over", "fielder"))
        for r in rd:
            n += 1
            sub += "(sub)" in r[fld]
            tenth += len(r[bio]) > 1  # a whole number of two digits or more
            if r[inn] not in ("1", "2"):
                high.add(r[mid])
    return n, sub, tenth, high


def many(n, one, more):
    return f"{n:,} {one if n == 1 else more}"


def day(iso):
    y, m, d = iso.split("-")
    return f"{int(d)} {MONTHS[int(m) - 1]} {y}"


def listed(counts, meanings=None):
    """`value` (meaning), ... for every value in a Counter, most common first; a blank value is written `blank`."""
    meanings = meanings or {}
    parts = []
    for v, _ in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0])):
        text = f"`{v}`" if v else "blank"
        parts.append(f"{text} ({meanings[v]})" if v in meanings else text)
    return ", ".join(parts)


def table(header, rows):
    return ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)] + \
           ["| " + " | ".join(str(c) for c in r) + " |" for r in rows]


def checked(name, text):
    lo, hi = LIMITS[name]
    if not lo <= len(text) <= hi:
        sys.exit(f"{name} {text!r} is {len(text)} characters; Kaggle allows {lo} to {hi}")
    return text


def title_of(stem, first, last):
    return checked("title", f"{stem} ({first[:4]} - {last[:4]})")


def subtitle_of(key, stem, first, last, matches, deliveries):
    span = (f"{first[:4]} to {last[:4]}: {many(matches, 'match', 'matches')}, "
            f"{many(deliveries, 'delivery', 'deliveries')}")
    if key == ALL:
        return checked("subtitle", f"All formats, men and women, {span}")
    # no "Every": Cricsheet lacks some matches, and a subtitle must be true on its own (L3 card, L3.4, ruling 2)
    return checked("subtitle", f"{stem.removesuffix(' Complete Dataset')}, ball by ball, {span}")


def column_meanings(key, info):
    """The meaning of every match and ball column for this dataset; the value lists are read from its match file."""
    def count(col):
        return Counter(r[col] for r in info)

    def filled(col):
        return Counter({v: n for v, n in count(col).items() if v})

    m = dict(INFO_MEANING)
    outcomes, methods, stages = filled("outcome"), filled("method"), filled("stage")
    unknown = sorted(set(methods) - set(METHODS))
    if unknown:
        sys.exit(f"{key}: `method` {', '.join(map(repr, unknown))} has no meaning in METHODS in kaggle_page.py "
                 f"(add it there first)")
    m["outcome"] = (f"{listed(outcomes)} when there was no outright winner; blank otherwise" if outcomes else
                    "Blank: every match had a winner")
    m["result_type"] = listed(count("result_type"), RESULT_TYPES)
    m["method"] = INFO_MEANING["method"] + (f": {listed(methods, METHODS)}" if methods else "") + "; blank otherwise"
    formats = dict(FORMATS)
    for t in count("match_type") if key == ALL else []:  # a league's match file has no `team_type`
        sides = Counter(r["team_type"] for r in info if r["match_type"] == t)
        if len(sides) > 1:
            formats[t] = "; ".join(filter(None, [FORMATS.get(t), ", ".join(
                f"{n:,} {v}" for v, n in sorted(sides.items(), key=lambda kv: (-kv[1], kv[0])))])) + \
                ", told apart by `team_type`"
    m["match_type"] = INFO_MEANING["match_type"] + ": " + listed(count("match_type"), formats)
    shown = Counter(dict(sorted(stages.items(), key=lambda kv: (-kv[1], kv[0]))[:STAGES_SHOWN]))
    others = len(stages) - len(shown)
    m["stage"] = (f"{INFO_MEANING['stage']}: {listed(shown)}" + (f", and {others:,} other names" if others else "") +
                  "; blank when Cricsheet gives none" if stages else "Blank: Cricsheet names no round")
    m["balls_per_over"] = INFO_MEANING["balls_per_over"] + ": " + listed(count("balls_per_over"))
    b = dict(BALL_MEANING)
    if key == ALL:
        m["event"] += " (blank when the match has none)"
        m["season"] += " (use `date`)"
        b["innings"] += ". Tests and multi-day matches have up to 4; in a limited-overs match 3 and above are super " \
                        "overs (the innings file's `super_over` says which)"
    else:
        for col in ("gender", "event"):
            values = count(col)
            m[col] = f"Always `{next(iter(values))}`" if len(values) == 1 else listed(values)
        m["season"] += " (see Played in Matches per season)"
        b["innings"] = "1 and 2 are the main innings; 3 and above are super overs"
    return m, b


def good_to_know(key, info, innings, balls):
    """The notes that apply to this dataset, with their counts read from its files."""
    n_balls, sub, tenth, high = balls
    notes = [f"`ball` is text such as `19.10` (over 19, delivery 10), which breaks if it is read as a number: use the "
             f"whole-number columns `over` and `ball_in_over`." +
             (f" {many(tenth, 'delivery is', 'deliveries are')} the 10th or later in an over." if tenth else "")]
    # what a label means differs by league, so the note shows one, with the years its matches were played, instead of
    # explaining labels (L3 card, L3.4, ruling 1)
    slashed = [s for s in dict.fromkeys(r["season"] for r in info) if "/" in s]
    if slashed and key == ALL:
        notes.append("Season labels are each competition's own, as Cricsheet writes them, and do not always match "
                     "the year of play: use `date`.")
    elif slashed:
        years = sorted({r["date"][:4] for r in info if r["season"] == slashed[0]})
        played = f"in {years[0]}" if len(years) == 1 else f"from {years[0]} to {years[-1]}"
        notes.append(f"Season labels are Cricsheet's and do not always match the year of play: `{slashed[0]}` here "
                     f"was played {played} (see Played in Matches per season).")
    defended = [r for r in info if r["result_type"] == "defended"]
    if defended:
        rain = Counter(r["method"] for r in defended if r["method"] in RAIN_RULES)
        notes.append("`result_type` `defended` means the winner won by runs" +
                     (f", including {many(sum(rain.values()), 'result', 'results')} set by a rain rule "
                      f"(`method` {listed(rain)})." if rain else "."))
    if key == ALL:
        so = [r for r in innings if r["super_over"] == "True"]
        if so:
            notes.append(f"Super overs are innings 3 and above in a limited-overs match: {len(so):,} innings in "
                         f"{many(len({r['match_id'] for r in so}), 'match', 'matches')}, marked `True` in the "
                         f"innings file's `super_over`. Tests and multi-day matches have up to 4 ordinary innings.")
        pen = [r for r in innings if r["penalty_runs_pre"] != "0" or r["penalty_runs_post"] != "0"]
        notes.append("Penalty runs awarded between deliveries (not on a ball) are not in the ball files" +
                     (f": {many(len(pen), 'innings has', 'innings have')} them, in the innings file's "
                      f"`penalty_runs_pre` and `penalty_runs_post`, and they are part of its `runs`." if pen else "."))
    else:
        if high:
            notes.append(f"Super overs are innings 3 and above: {many(len(high), 'match', 'matches')} went to one.")
        # counted from the all-cricket innings file when it is built (`innings` is then this league's innings), as
        # a league's own files cannot show them (L3 card, L3.4, ruling 14)
        pen = [r for r in innings or [] if r["penalty_runs_pre"] != "0" or r["penalty_runs_post"] != "0"]
        runs = sum(int(r["penalty_runs_pre"]) + int(r["penalty_runs_post"]) for r in pen)
        if innings is None:
            notes.append("Penalty runs awarded between deliveries (not on a ball) are not in the ball file, so a "
                         "total added up from it can be short in a match where that happened. Penalty runs given on "
                         "a delivery are in `penalty`. The all-cricket dataset's innings file has the others.")
        elif pen:
            notes.append(f"Penalty runs awarded between deliveries (not on a ball) are not in the ball file: "
                         f"{many(len(pen), 'innings has', 'innings have')} them ({many(runs, 'run', 'runs')} in "
                         f"all), so a total added up from the ball file is that much short there. Penalty runs given "
                         f"on a delivery are in `penalty`; the all-cricket dataset's innings file has the others.")
        else:
            notes.append("Penalty runs awarded between deliveries (not on a ball) are not in the ball file, and no "
                         "innings here has any (counted from the all-cricket dataset's innings file). Penalty runs "
                         "given on a delivery are in `penalty`.")
    notes.append("`fielder` names the fielder(s) of the first dismissal on a delivery only." +
                 (f" A substitute is marked `(sub)` ({many(sub, 'dismissal', 'dismissals')})." if sub else ""))
    if key == ALL:
        odd = [r for r in info if r["balls_per_over"] != "6"]
        if odd:
            events = ", ".join(f"{e or 'no event'} {n:,}" for e, n in sorted(Counter(r["event"] for r in odd).items()))
            notes.append(f"Not every over has 6 balls: {many(len(odd), 'match has', 'matches have')} `balls_per_over` "
                         f"{listed(Counter(r['balls_per_over'] for r in odd))} ({events}), filed under `match_type` "
                         f"{listed(Counter(r['match_type'] for r in odd))}.")
        no_event = sum(1 for r in info if not r["event"])
        if no_event:
            notes.append(f"{many(no_event, 'match has', 'matches have')} no competition name: `event` is blank.")
        notes.append("Every CSV file has a Parquet twin with the same rows and columns, with typed columns (whole "
                     "numbers, dates, `True`/`False`); it is smaller and loads much faster.")
        notes.append(f"Matches are included up to {day(max(r['date'] for r in info))}; a season still being played is "
                     f"included as far as it has been played.")
    else:
        seasons = {}
        for r in info:
            s = seasons.setdefault(r["season"], {"n": 0, "final": False, "last": r["date"]})
            s["n"], s["final"], s["last"] = s["n"] + 1, s["final"] or r["stage"] == "Final", max(s["last"], r["date"])
        names = list(seasons)
        for name in names[:-1]:
            if not seasons[name]["final"]:
                notes.append(NO_FINAL.get((key, name), f"No match in season `{name}` is marked `Final`."))
        last = seasons[names[-1]]
        if not last["final"]:
            # a fact about the data, instead of "in progress", which the data cannot show (L3 card, L3.4, ruling 10)
            notes.append(f"The `{names[-1]}` season has no final in the data yet: "
                         f"{many(last['n'], 'match', 'matches')}, up to {day(last['last'])}.")
        numbers = {}
        for r in info:
            if r["match_number"]:
                numbers.setdefault(r["season"], set()).add(int(r["match_number"]))
        gaps = [f"`{s}` misses {max(n) - len(n):,} of 1 to {max(n):,}" for s, n in numbers.items() if max(n) > len(n)]
        if gaps:
            # "Every" is gone from the subtitle; this says where matches are missing (L3 card, L3.4, ruling 2)
            notes.append(f"Some seasons do not hold every league-stage match number from 1 to the highest: "
                         f"{', '.join(gaps)}. Those matches are not in this dataset under that season.")
    return notes


def season_table(key, info):
    if key == ALL:
        # by calendar year instead of season, because every competition writes its seasons differently
        types = Counter(r["match_type"] for r in info)
        cols = [t for t, _ in sorted(types.items(), key=lambda kv: (-kv[1], kv[0]))]
        by_year = {}
        for r in info:
            by_year.setdefault(r["date"][:4], Counter())[r["match_type"]] += 1
        rows = [[y] + [f"{by_year[y][t]:,}" for t in cols] + [f"{sum(by_year[y].values()):,}"] for y in sorted(by_year)]
        return (["### Matches per year", "Counted by the year of each match's first day, by `match_type`.", ""] +
                table(["Year"] + cols + ["All"], rows))
    seasons = {}
    for r in info:
        seasons.setdefault(r["season"], []).append(r["date"])
    # "Played" says when a season's matches were, because its label does not always say (L3 card, L3.4, ruling 1)
    rows = [[f"`{s}`", f"{len(d):,}", min(d) if min(d) == max(d) else f"{min(d)} to {max(d)}"]
            for s, d in seasons.items()]
    return ["### Matches per season"] + table(["Season", "Matches", "Played"], rows)


def column_table(heading, cols, meanings):
    return [heading] + table(["Column", "Meaning"], [[f"`{c}`", meanings[c]] for c in cols])


def extras(key, entry):
    """[notes, tags, changes] of an entry, each [] when it has none; stop when one is not a list of text (L5 card,
    L5.1), or a line has a line break or starts with `#`, which would break the page's list or add a heading to it
    (L5 card, L5.4, ruling 6)."""
    found = []
    for field in EXTRAS:
        value = entry.get(field, [])
        if not isinstance(value, list) or not all(isinstance(x, str) and x.strip() for x in value):
            sys.exit(f"datasets.toml: [{key}] `{field}` must be a list of text, such as [\"...\", \"...\"]")
        if any(x.splitlines() != [x] or x.lstrip().startswith("#") for x in value):
            sys.exit(f"datasets.toml: [{key}] `{field}` has a line with a line break or starting with `#`")
        found.append(value)
    return found


def counts_of(key, slug, info, deliveries, files, page_sha256=None, innings=None, changes=None):
    """The counts file: `info` the match rows (only `match_id` and `date` are read), `files` [(name, rows, sha256)] in
    the page's order. Without `page_sha256` it has none (a dataset adopted from Kaggle, adopt.py). `changes`, the
    number of change lines on the page, only when the entry has some, so the next version note can carry the new ones
    (L5 card, L5.4)."""
    ids = sorted({r["match_id"] for r in info})
    counts = {"dataset": key, "slug": slug, "matches": len(info), "deliveries": deliveries}
    if innings is not None:
        counts["innings"] = innings
    counts.update({
        "first_date": min(r["date"] for r in info), "last_date": max(r["date"] for r in info),
        "match_ids_sha256": hashlib.sha256("\n".join(ids).encode()).hexdigest(),
        "files_sha256": hashlib.sha256("".join(f"{n} {s}\n" for n, _, s in files).encode()).hexdigest(),
        "files": [{"path": n, "rows": rows, "sha256": s} for n, rows, s in files],
    })
    if page_sha256 is not None:
        counts["page_sha256"] = page_sha256
    if changes:
        counts["changes"] = changes
    # every match id, sorted, one per line, so the publish step can refuse a build that lost any published match
    # (L3 card, L3.5, ruling 3)
    counts["match_ids"] = ids
    return counts


def read_built(key, entry, folder):
    """Read one built dataset's files: everything its counts and its page are made from. Nothing is written."""
    if key == ALL:
        info_name, info_cols = "all_match_info_data.csv", ALL_INFO_COLS
    else:
        info_name, info_cols = f"{entry['prefix']}_match_info_data.csv", INFO_COLS
    for name in [info_name] + ([] if key == ALL else [f"{entry['prefix']}_match_ball_by_ball_data.csv"]):
        if not os.path.isfile(os.path.join(folder, name)):
            sys.exit(f"{key}: {name} is missing from {folder} (rebuild it)")
    info = read_rows(os.path.join(folder, info_name), info_cols)
    if not info:
        sys.exit(f"{key}: {info_name} has no matches")
    innings, ball_kinds = [], {}
    files = [(info_name, info_cols, "info")]
    if key == ALL:
        innings = read_rows(os.path.join(folder, "all_innings_data.csv"), INNINGS_COLS)
        files.append(("all_innings_data.csv", INNINGS_COLS, "innings"))
        ball_kinds = {ball_file_name(r["match_type"], r["gender"]): (r["match_type"], r["gender"]) for r in info}
        on_disk = {os.path.basename(p) for p in glob.glob(os.path.join(folder, "all_*_ball_by_ball_data.csv"))}
        if on_disk != set(ball_kinds):
            sys.exit(f"{key}: the ball files on disk are not the ones the match file needs (rebuild it): "
                     f"missing {sorted(set(ball_kinds) - on_disk)}, extra {sorted(on_disk - set(ball_kinds))}")
        files += [(n, BALL_COLS, "ball") for n in sorted(ball_kinds)]
        # The Parquet files are listed on the page but not read here: `make check` proves they hold the CSVs' values
        missing = [n for n, _, _ in files if not os.path.isfile(os.path.join(folder, n[:-4] + ".parquet"))]
        if missing:
            sys.exit(f"{key}: no Parquet twin for {', '.join(missing)} (run `make parquet`)")
    else:
        files.append((f"{entry['prefix']}_match_ball_by_ball_data.csv", BALL_COLS, "ball"))
    # a league's innings, from the all-cricket innings file when it is built, only for the penalty-run note; None
    # when it is not built (L3 card, L3.4, ruling 14)
    league_innings = None
    all_innings = os.path.join(os.path.dirname(folder), ALL, "all_innings_data.csv")
    if key != ALL and os.path.isfile(all_innings):
        ids = {r["match_id"] for r in info}
        league_innings = [r for r in read_rows(all_innings, INNINGS_COLS) if r["match_id"] in ids]

    rows, shas, n_balls, sub, tenth, high = {}, {}, 0, 0, 0, set()
    for name, cols, kind in files:
        path = os.path.join(folder, name)
        # the fingerprint covers the CSVs only, instead of the Parquet files too, because DuckDB lays the same
        # values out differently from run to run (L2.4 handoff); `make check` proves the twins hold the same values
        shas[name] = sha256_of(path)
        if kind == "ball":
            n, s, t, h = ball_stats(path)
            rows[name], n_balls, sub, tenth, high = n, n_balls + n, sub + s, tenth + t, high | h
        else:
            rows[name] = len(info) if kind == "info" else len(innings)

    return {"info": info, "innings": innings, "files": files, "ball_kinds": ball_kinds, "info_name": info_name,
            "info_cols": info_cols, "league_innings": league_innings, "rows": rows, "shas": shas,
            "balls": (n_balls, sub, tenth, high)}


def facts_counts(key, entry, facts, page_sha256=None):
    """The counts file of a dataset read by `read_built`; with `page_sha256` once its page is made."""
    files = [(n, facts["rows"][n], facts["shas"][n]) for n, _, _ in facts["files"]]
    return counts_of(key, checked("slug", entry["kaggle"]), facts["info"], facts["balls"][0], files, page_sha256,
                     len(facts["innings"]) if key == ALL else None, len(extras(key, entry)[2]))


def family_counts(manifests, key):
    """(first date, last date) from <manifests>/<key>.json, None when that counts file is not there."""
    path = os.path.join(manifests, f"{key}.json")
    if not os.path.isfile(path):
        return None
    try:
        with open(path, encoding="utf-8") as fh:
            found = json.load(fh)
        return found["first_date"], found["last_date"]
    except (ValueError, KeyError, TypeError):
        sys.exit(f"{path}: has no first and last date (run `make pages` again)")


def family_section(key, entry, cfg, owner, own, manifests):
    """The page's table of every dataset of the family, the all-cricket one first and the rest in datasets.toml's
    order. This dataset's own row is bold and not a link; every other row links to its dataset. What a row holds is
    made from that dataset's counts file, the page's own from `own` (first date, last date): the years of play, never
    a match count, which would change every page each week; a row without a counts file has the name and link only
    (L6 card, L6.1, ruling 1)."""
    rows = []
    for k in [ALL] + [k for k in cfg if k != ALL]:
        e = entry if k == key else cfg[k]
        counts = own if k == key else family_counts(manifests, k)
        name = f"**{e['title']}** (this dataset)" if k == key else \
            f"[{e['title']}](https://www.kaggle.com/datasets/{owner}/{e['kaggle']})"
        held = ""
        if counts:
            years = counts[0][:4] if counts[0][:4] == counts[1][:4] else f"{counts[0][:4]} to {counts[1][:4]}"
            held = (f"Every match Cricsheet has, all formats, men and women, {years}" if k == ALL else
                    f"{' / '.join(e['competitions'])}, {years}")
        rows.append([name, held])
    return ["### All datasets in this family"] + table(["Dataset", "What it holds"], rows)


def page(key, entry, cfg, owner, folder, facts=None):
    """Return (dataset-metadata.json, counts) for one built dataset; `facts` is what `read_built` returned for it
    (read here when not given). The other datasets' rows come from the counts files beside this dataset's folder."""
    facts = facts or read_built(key, entry, folder)
    info, innings, files, ball_kinds = facts["info"], facts["innings"], facts["files"], facts["ball_kinds"]
    info_name, info_cols, league_innings = facts["info_name"], facts["info_cols"], facts["league_innings"]
    rows, shas = facts["rows"], facts["shas"]
    n_balls, sub, tenth, high = facts["balls"]
    first, last = min(r["date"] for r in info), max(r["date"] for r in info)
    stem, slug = entry["title"], checked("slug", entry["kaggle"])
    title, subtitle = title_of(stem, first, last), subtitle_of(key, stem, first, last, len(info), n_balls)
    info_m, ball_m = column_meanings(key, info)
    meanings = {"info": info_m, "ball": ball_m, "innings": INNINGS_MEANING}
    per_row = {"info": "a match", "innings": "one team's innings", "ball": "a delivery"}

    if key == ALL:
        intro = [f"Every match Cricsheet has, all formats, men and women, from the first ({day(first)}) to the latest "
                 f"({day(last)}): one file of matches, one of innings, and the deliveries in one file per format and "
                 f"gender. Every file comes as CSV and as Parquet. Join the files on `match_id`, and the innings and "
                 f"ball files on `match_id` and `innings`.", ""]
    else:
        events = " / ".join(sorted({r["event"] for r in info}))
        all_entry = cfg[ALL]
        intro = [f"Every {events} match in Cricsheet, from the first ({day(first)}) to the latest ({day(last)}), in "
                 f"two files. Join the two on `match_id`. "
                 f"[{all_entry['title']}](https://www.kaggle.com/datasets/{owner}/{all_entry['kaggle']}) holds every "
                 f"match of every competition Cricsheet has, this league's included, all formats, men and women.", ""]
    lines = ["### What is in it"] + intro + \
        table(["File", "Rows", "One row is"], [[f"`{n}`", f"{rows[n]:,}", per_row[k]] for n, _, k in files]) + \
        [""] + season_table(key, info) + [""]
    if key == ALL:
        lines += column_table(f"### {info_name} — one row per match", info_cols, info_m) + [""]
        lines += column_table("### all_innings_data.csv — one row per innings", INNINGS_COLS, INNINGS_MEANING) + [""]
        lines += column_table(f"### The {len(ball_kinds)} ball-by-ball files — one row per delivery", BALL_COLS,
                              ball_m) + [""]
    else:
        for name, cols, kind in files:
            lines += column_table(f"### {name} — one row per {'match' if kind == 'info' else 'delivery'}", cols,
                                  meanings[kind]) + [""]
    own_notes, own_tags, changes = extras(key, entry)
    notes = good_to_know(key, info, innings if key == ALL else league_innings, (n_balls, sub, tenth, high))
    lines += ["### Good to know"] + [f"* {n}" for n in notes + own_notes]
    # just before What changed, or before Source and licence when the page has no such section (L6 card, L6.1)
    lines += [""] + family_section(key, entry, cfg, owner, (first, last),
                                   os.path.join(os.path.dirname(folder), "manifests"))
    if changes:
        # where a reader sees what may break their code, newest first (L5 card, L5.4)
        lines += ["", "### What changed"] + [f"* {c}" for c in reversed(changes)]
    lines += ["", "### Source and licence",
              "Built from [Cricsheet](https://cricsheet.org) ball-by-ball data, released under the "
              "[Open Data Commons Attribution License (ODC-By) v1.0](https://opendatacommons.org/licenses/by/1-0/). "
              "Credit Cricsheet when you use it."]

    def resource(name, cols, kind, path):
        if kind == "info":
            text = "One row per match: teams, ground, dates, toss, result and officials. Joins on `match_id`."
        elif kind == "innings":
            text = ("One row per innings: runs, wickets, deliveries, the target, declarations, forfeits, super "
                    "overs and penalty runs. Joins on `match_id` and `innings`.")
        elif key == ALL:
            match_type, gender = ball_kinds[name]
            text = (f"One row per delivery of every `{match_type}` match ({gender}): batters, bowler, runs, extras, "
                    f"dismissals and fielders. Joins on `match_id` and `innings`.")
        else:
            text = "One row per delivery: batters, bowler, runs, extras, dismissals and fielders. Joins on `match_id`."
        if path != name:
            text = f"`{name}` as Parquet: the same rows and columns, with typed columns. " + text
        return {"path": path, "description": text,
                "schema": {"fields": [{"name": c, "description": meanings[kind][c],
                                       "type": KAGGLE_TYPE[TABLES[kind][c]]} for c in cols]}}

    resources = [resource(n, c, k, n) for n, c, k in files]
    if key == ALL:
        resources += [resource(n, c, k, n[:-4] + ".parquet") for n, c, k in files]
    # each tag once, whatever its capitals: the first spelling is kept (L5 card, L5.4, ruling 6)
    tags = []
    for t in TAGS + own_tags:
        if t.lower() not in {x.lower() for x in tags}:
            tags.append(t)
    meta = {"title": title, "subtitle": subtitle, "id": f"{owner}/{slug}", "licenses": [{"name": LICENCE}],
            "keywords": tags, "userSpecifiedSources": SOURCES, "expectedUpdateFrequency": FREQUENCY,
            "description": "\n".join(lines) + "\n", "resources": resources}
    # a fingerprint of everything on the page but its id, with the owner taken out of the league link, so a change
    # to the page text alone reaches Kaggle (L3.1 review, finding 14) and the counts file never depends on the owner
    # name (L3 card, L3.2)
    shown = {k: v for k, v in meta.items() if k != "id"}
    shown["description"] = shown["description"].replace(f"/datasets/{owner}/", "/datasets/<owner>/")
    page_sha256 = hashlib.sha256(json.dumps(shown, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    return meta, facts_counts(key, entry, facts, page_sha256)


def write_json(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(obj, indent=2, ensure_ascii=False) + "\n")


def main(out_root, datasets_path=DATASETS):
    owner = os.environ.get("KAGGLE_USERNAME", "").strip()
    if not owner:
        # the owner's name comes from the environment and is never written in a repo file (L3 card, L3.1)
        sys.exit("KAGGLE_USERNAME is not set: run `KAGGLE_USERNAME=<your Kaggle name> make pages`")
    if not re.fullmatch(r"[A-Za-z0-9-]+", owner):
        # it goes into the page's id and links, so a slash or a space would break both (L3 card, L3.4, ruling 12)
        sys.exit(f"KAGGLE_USERNAME {owner!r} is not a Kaggle name (letters, digits and hyphens only)")
    with open(datasets_path, "rb") as fh:
        cfg = tomllib.load(fh)  # the whole file, the all-cricket entry included (L3 card, L3.1 Ruling)
    if ALL not in cfg:
        sys.exit(f"{datasets_path} has no [{ALL}] entry for the all-cricket dataset")
    for key, entry in cfg.items():
        if key != ALL and "competitions" not in entry:
            sys.exit(f"{datasets_path}: [{key}] has no `competitions`, and only [{ALL}] may go without")
        extras(key, entry)  # before any page is written, so a wrong one writes nothing
    links = Counter(entry["kaggle"] for entry in cfg.values())
    if max(links.values()) > 1:
        # two pages for one Kaggle dataset would overwrite each other there (L3 card, L3.4, ruling 13)
        sys.exit(f"{datasets_path}: Kaggle link(s) used twice: {', '.join(k for k, n in links.items() if n > 1)}")
    # every counts file first, then every page, because a page's family table is made from the other datasets' counts
    # files, so a page never depends on the order the datasets are built in (L6 card, L6.1)
    built = {}
    for key, entry in cfg.items():
        folder = os.path.join(out_root, key)
        if not os.path.isdir(folder):
            print(f"{key}: not built (run `make {'build-all' if key == ALL else 'build'}`)")
            continue
        built[key] = read_built(key, entry, folder)
        write_json(os.path.join(out_root, "manifests", f"{key}.json"), facts_counts(key, entry, built[key]))
    for key, facts in built.items():
        meta, counts = page(key, cfg[key], cfg, owner, os.path.join(out_root, key), facts)
        write_json(os.path.join(out_root, key, "dataset-metadata.json"), meta)
        write_json(os.path.join(out_root, "manifests", f"{key}.json"), counts)
        print(f"{key}: slug={cfg[key]['kaggle']} matches={counts['matches']} deliveries={counts['deliveries']}")
        print(f"  title:    {meta['title']}")
        print(f"  subtitle: {meta['subtitle']}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
