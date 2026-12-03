"""The Kaggle page and counts file of every dataset (L3.1): kaggle_page.py. Built from the fixtures in temp dirs.
Each docstring says what a dataset user (or the publish step) would see go wrong if it failed."""
import glob
import hashlib
import json
import os
import re
import socket
import subprocess
import sys
import tomllib

import pytest

import build_all_cricket
import build_league
import kaggle_page
from build_all_cricket import ALL_INFO_COLS, INNINGS_COLS
from build_league import BALL_COLS, INFO_COLS
from conftest import FIXTURES, ROOT, fixture_json, read_csv, write_csv
from to_parquet import TABLES

OWNER = "test-owner"  # a stand-in; the real name only ever comes from the environment
KEYS = ["wpl", "bbl", "wbbl", "all"]  # the fixtures have no PSL match


def real_datasets():
    with open(os.path.join(ROOT, "datasets.toml"), "rb") as fh:
        return tomllib.load(fh)


def write_toml(path, entries):
    """A datasets.toml with these entries; the strings are written as JSON strings, which TOML reads the same."""
    lines = []
    for key, entry in entries.items():
        lines.append(f"[{key}]")
        lines += [f"{k} = {json.dumps(v)}" for k, v in entry.items()]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


@pytest.fixture
def built(tmp_path, monkeypatch):
    """Leagues and the all-cricket set built from the fixtures, with the real names from datasets.toml; return
    (out root, the temp datasets.toml)."""
    toml = tmp_path / "datasets.toml"
    write_toml(toml, {k: v for k, v in real_datasets().items() if k in KEYS})
    out = tmp_path / "out"
    build_league.build_all(FIXTURES, str(out), datasets_path=str(toml))
    build_all_cricket.build(FIXTURES, str(out / "all"))
    # kaggle_page lists the Parquet files but never reads them (`make check` compares them with the CSVs), so an
    # empty stand-in is enough here and the tests need no DuckDB
    for path in glob.glob(str(out / "all" / "*.csv")):
        open(path[:-4] + ".parquet", "wb").close()
    monkeypatch.setenv("KAGGLE_USERNAME", OWNER)
    return out, toml


@pytest.fixture
def pages(built):
    out, toml = built
    kaggle_page.main(str(out), datasets_path=str(toml))
    return out


def meta(out, key):
    with open(out / key / "dataset-metadata.json", encoding="utf-8") as fh:
        return json.load(fh)


def counts(out, key):
    with open(out / "manifests" / f"{key}.json", encoding="utf-8") as fh:
        return json.load(fh)


def columns_of(path):
    """The builder's column list for a built file, by its name (imported from the builders, not copied)."""
    name = os.path.basename(path).rsplit(".", 1)[0]
    if name == "all_match_info_data":
        return ALL_INFO_COLS
    if name == "all_innings_data":
        return INNINGS_COLS
    return BALL_COLS if name.endswith("_ball_by_ball_data") else INFO_COLS


def test_every_column_of_every_file_is_described_in_file_order(pages):
    """A column on Kaggle would have no explanation, or the page would describe columns the file does not have."""
    for key in KEYS:
        m = meta(pages, key)
        on_disk = sorted(n for n in os.listdir(pages / key) if n != "dataset-metadata.json")
        assert sorted(r["path"] for r in m["resources"]) == on_disk, key
        for r in m["resources"]:
            assert r["description"].strip(), r["path"]
            assert [f["name"] for f in r["schema"]["fields"]] == columns_of(r["path"]), r["path"]
            for f in r["schema"]["fields"]:
                assert f["description"].strip() and f["type"] in {"string", "integer", "datetime", "boolean"}, f
            if r["path"].endswith(".csv"):
                # and the file itself has exactly those columns
                assert list(read_csv(pages / key / r["path"])[0]) == columns_of(r["path"]), r["path"]
        for c in columns_of("all_match_info_data.csv" if key == "all" else "x_match_info_data.csv"):
            assert f"| `{c}` |" in m["description"], (key, c)


def test_all_cricket_lists_every_csv_and_its_parquet_twin(pages):
    """Kaggle would get no description for the Parquet files, so they would show as unexplained tables."""
    paths = [r["path"] for r in meta(pages, "all")["resources"]]
    csvs = [p for p in paths if p.endswith(".csv")]
    assert paths == csvs + [p[:-4] + ".parquet" for p in csvs]
    assert csvs[:2] == ["all_match_info_data.csv", "all_innings_data.csv"]
    assert len(csvs) == 2 + len({os.path.basename(p) for p in glob.glob(str(pages / "all" / "*_ball_by_ball_data.csv"))})


def test_titles_subtitles_and_slugs_fit_kaggles_limits(pages):
    """Kaggle would refuse the upload (title 6-50, subtitle 20-80, link 3-50 characters)."""
    for key in KEYS:
        m = meta(pages, key)
        assert 6 <= len(m["title"]) <= 50 and 20 <= len(m["subtitle"]) <= 80, m["title"]
        owner, slug = m["id"].split("/")
        assert owner == OWNER and 3 <= len(slug) <= 50
    assert meta(pages, "all")["title"] == "Cricket Complete Dataset (2006 - 2026)"  # fixtures: 2006 to 2026
    # every real entry still fits with the widest years and counts far above today's (23,477 matches, 11.8 million
    # deliveries; the largest league 662 matches, 153,250 deliveries)
    for key, entry in real_datasets().items():
        big = (99_999, 99_999_999) if key == "all" else (9_999, 999_999)
        title = kaggle_page.title_of(entry["title"], "2001-12-19", "2099-12-31")
        subtitle = kaggle_page.subtitle_of(key, entry["title"], "2001-12-19", "2099-12-31", *big)
        assert len(title) <= 50 and len(subtitle) <= 80 and 3 <= len(entry["kaggle"]) <= 50, key
    assert kaggle_page.title_of("Cricket Complete Dataset", "2001-12-19", "2026-11-25") == \
        "Cricket Complete Dataset (2001 - 2026)"


def test_a_title_or_subtitle_over_the_limit_stops_the_run():
    """A page Kaggle refuses would only be found out at upload time."""
    with pytest.raises(SystemExit) as e:
        kaggle_page.title_of("A Very Long League Name Complete Dataset", "2001-01-01", "2026-01-01")
    assert "title" in str(e.value) and "6 to 50" in str(e.value)
    with pytest.raises(SystemExit) as e:
        kaggle_page.subtitle_of("all", "X", "2001-01-01", "2026-01-01", 999_999, 999_999_999)
    assert "subtitle" in str(e.value) and "20 to 80" in str(e.value)


def test_counts_on_the_page_and_in_the_counts_file_come_from_the_built_files(pages):
    """The subtitle, the file table or the counts the publish step compares would be wrong."""
    for key in KEYS:
        folder = pages / key
        csvs = [r["path"] for r in meta(pages, key)["resources"] if r["path"].endswith(".csv")]
        info = read_csv(folder / csvs[0])
        balls = sum(len(read_csv(folder / n)) for n in csvs if n.endswith("_ball_by_ball_data.csv"))
        c = counts(pages, key)
        assert (c["matches"], c["deliveries"]) == (len(info), balls), key
        assert (c["first_date"], c["last_date"]) == (min(r["date"] for r in info), max(r["date"] for r in info))
        ids = sorted(r["match_id"] for r in info)
        assert c["match_ids_sha256"] == hashlib.sha256("\n".join(ids).encode()).hexdigest()
        shas = [hashlib.sha256((folder / n).read_bytes()).hexdigest() for n in csvs]
        assert [(f["path"], f["sha256"]) for f in c["files"]] == list(zip(csvs, shas))
        assert [f["rows"] for f in c["files"]] == [len(read_csv(folder / n)) for n in csvs]
        assert c["files_sha256"] == hashlib.sha256("".join(f"{n} {s}\n" for n, s in zip(csvs, shas)).encode()).hexdigest()
        m = meta(pages, key)
        assert f"{len(info):,} match" in m["subtitle"] and f"{balls:,} deliver" in m["subtitle"], m["subtitle"]
        assert f"| `{csvs[0]}` | {len(info):,} | a match |" in m["description"]
    assert counts(pages, "all")["innings"] == len(read_csv(pages / "all" / "all_innings_data.csv"))


def test_the_counts_file_changes_when_a_csv_changes(pages, built):
    """A corrected match would look unchanged to the publish step and never be uploaded."""
    out, toml = built
    before = counts(out, "wpl")
    path = out / "wpl" / "wpl_match_info_data.csv"
    path.write_text(path.read_text(encoding="utf-8").replace("Delhi Capitals", "Delhi Capitals XI"), encoding="utf-8")
    kaggle_page.main(str(out), datasets_path=str(toml))
    after = counts(out, "wpl")
    assert after["files_sha256"] != before["files_sha256"] and after["match_ids_sha256"] == before["match_ids_sha256"]


def test_season_table_is_computed_from_the_match_file(pages):
    """The matches-per-season table would not match the data."""
    wpl = meta(pages, "wpl")["description"]
    for row in read_csv(pages / "wpl" / "wpl_match_info_data.csv"):
        assert f"| `{row['season']}` | 1 | {row['date']} |" in wpl  # one match: Played is its date
    years = meta(pages, "all")["description"]
    assert "### Matches per year" in years and "| 2006 |" in years and "| 2026 |" in years


def test_every_table_is_followed_by_a_heading(pages):
    """Kaggle's editor would merge a table with the paragraph after it."""
    for key in KEYS:
        lines = meta(pages, key)["description"].splitlines()
        for i, line in enumerate(lines):
            if line.startswith("|") and (i + 1 == len(lines) or not lines[i + 1].startswith("|")):
                after = next((x for x in lines[i + 1:] if x.strip()), "")
                assert after.startswith("#"), (key, line, after)


def test_page_wording_sections_licence_and_tags(pages):
    """The page would miss a section of the IPL layout, the licence, or the credit to Cricsheet."""
    for key in KEYS:
        m = meta(pages, key)
        d = m["description"]
        heads = ["### What is in it", "### Matches per", "### Good to know", "### Source and licence"]
        assert [d.index(h) for h in heads] == sorted(d.index(h) for h in heads), key
        assert "https://cricsheet.org" in d and "ODC-By" in d
        assert m["licenses"] == [{"name": "ODC-BY-1.0"}] and m["keywords"] == kaggle_page.TAGS
    # a league page links to the all-cricket dataset, under the owner from the environment
    link = f"https://www.kaggle.com/datasets/{OWNER}/{real_datasets()['all']['kaggle']}"
    assert all(link in meta(pages, k)["description"] for k in ("wpl", "bbl", "wbbl"))


def test_good_to_know_notes_are_counted_from_the_data(pages):
    """A note would state something the data does not show, or a count typed by hand that has gone stale."""
    a = meta(pages, "all")["description"]
    # 1355616 (The Hundred) is the one fixture with 5 balls an over; 237242 the one with no event
    assert "1 match has `balls_per_over` `5` (The Hundred Men's Competition 1), filed under `match_type` `T20`" in a
    assert "1 match has no competition name" in a
    assert "Every CSV file has a Parquet twin" in a
    innings = read_csv(pages / "all" / "all_innings_data.csv")
    so = [r for r in innings if r["super_over"] == "True"]
    assert so and f"{len(so):,} innings in" in a
    w = meta(pages, "wbbl")["description"]
    # 1543975, WBBL 2026/27, no final yet
    assert "The `2026/27` season has no final in the data yet: 1 match, up to 22 November 2026." in w
    wpl = meta(pages, "wpl")["description"]
    assert "Super overs are innings 3 and above: 1 match went to one." in wpl  # 1469306, a tie and a super over
    assert "PSL 2020" not in w + wpl + a


def test_a_past_season_with_no_final_is_explained(pages):
    """A season with no final would look like a gap in the data, with no word why."""
    row = read_csv(pages / "wbbl" / "wbbl_match_info_data.csv")[0]
    first = {**row, "season": "2015/16", "date": "2015-12-18", "stage": ""}
    notes = kaggle_page.good_to_know("wbbl", [first, row], [], (0, 0, 0, set()))
    assert kaggle_page.NO_FINAL[("wbbl", "2015/16")] in notes
    other = kaggle_page.good_to_know("bbl", [first, row], [], (0, 0, 0, set()))
    assert "No match in season `2015/16` is marked `Final`." in other
    with_final = kaggle_page.good_to_know("wbbl", [{**first, "stage": "Final"}, row], [], (0, 0, 0, set()))
    assert kaggle_page.NO_FINAL[("wbbl", "2015/16")] not in with_final


def test_pages_are_repeatable_byte_for_byte(pages, built):
    """Running `make pages` twice would make every dataset look changed."""
    out, toml = built
    paths = sorted(glob.glob(str(out / "*" / "dataset-metadata.json")) + glob.glob(str(out / "manifests" / "*.json")))
    assert len(paths) == 2 * len(KEYS)
    first = {p: open(p, "rb").read() for p in paths}
    kaggle_page.main(str(out), datasets_path=str(toml))
    assert {p: open(p, "rb").read() for p in paths} == first


def test_owner_name_comes_from_the_environment_and_only_into_the_page_id(pages):
    """The owner's name would end up in a counts file that is committed to this public repo."""
    for key in KEYS:
        assert meta(pages, key)["id"] == f"{OWNER}/{real_datasets()[key]['kaggle']}"
        assert OWNER not in (pages / "manifests" / f"{key}.json").read_text(encoding="utf-8")
    # the counts files are outside the dataset folders, so Kaggle does not upload them as data
    assert not glob.glob(str(pages / "*" / "manifest*"))


def test_without_kaggle_username_the_command_stops_and_says_so(built):
    """`make pages` would write pages with no owner, or fail with a traceback."""
    out, _ = built
    env = {k: v for k, v in os.environ.items() if k != "KAGGLE_USERNAME"}
    r = subprocess.run([sys.executable, os.path.join(ROOT, "kaggle_page.py"), str(out)],
                       capture_output=True, text=True, cwd=ROOT, env=env)
    assert r.returncode != 0 and "KAGGLE_USERNAME is not set" in r.stderr
    assert not glob.glob(str(out / "*" / "dataset-metadata.json")) and not (out / "manifests").exists()


def test_no_network_is_used(built, monkeypatch):
    """Writing the pages would talk to Kaggle or anything else."""
    def refuse(*a, **k):
        raise AssertionError("network used")
    monkeypatch.setattr(socket, "socket", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)
    out, toml = built
    kaggle_page.main(str(out), datasets_path=str(toml))
    assert (out / "all" / "dataset-metadata.json").is_file()


def test_unbuilt_dataset_is_named_and_a_missing_parquet_twin_stops_the_run(built, capsys):
    """A page would be written for files that are not there, or the all-cricket page would list absent files."""
    out, toml = built
    os.remove(out / "all" / "all_innings_data.parquet")
    with pytest.raises(SystemExit) as e:
        kaggle_page.main(str(out), datasets_path=str(toml))
    assert "all_innings_data.csv" in str(e.value) and "make parquet" in str(e.value)
    for p in glob.glob(str(out / "all" / "*")):
        os.remove(p)
    os.rmdir(out / "all")
    kaggle_page.main(str(out), datasets_path=str(toml))
    assert "all: not built (run `make build-all`)" in capsys.readouterr().out
    assert (out / "wpl" / "dataset-metadata.json").is_file()


def test_the_real_datasets_list_has_the_all_cricket_entry():
    """The all-cricket dataset would have no Kaggle link or title, or a league build would try to build it."""
    entries = real_datasets()
    assert entries["all"] == {"kaggle": "cricket-complete-dataset", "title": "Cricket Complete Dataset"}
    assert "all" not in build_league.load_datasets()
    assert [k for k in entries if k != "all"] == list(build_league.load_datasets())


# --- L3.4: the page says only what is true for that dataset (review of L3.1) ---

# Kaggle's names for the declared types, written out here instead of taken from kaggle_page, so a wrong mapping there
# is caught
KAGGLE_TYPES = {"VARCHAR": "string", "INTEGER": "integer", "DATE": "datetime", "BOOLEAN": "boolean"}
FIXTURE_IDS = sorted(os.path.basename(p)[:-5] for p in glob.glob(os.path.join(FIXTURES, "*.json")))


def kind_of(path):
    cols = columns_of(path)
    return "ball" if cols is BALL_COLS else "innings" if cols is INNINGS_COLS else "info"


def fields(m, path):
    return {f["name"]: f for r in m["resources"] if r["path"] == path for f in r["schema"]["fields"]}


def notes_of(m):
    """The Good-to-know notes, up to the next heading (What changed, or Source and licence)."""
    d = m["description"]
    return [line[2:] for line in d[d.index("### Good to know"):].split("\n### ")[0].splitlines()
            if line.startswith("* ")]


def deliveries(mid):
    """Every delivery of a fixture match as (its number in the over, the delivery), read off the JSON."""
    return [(k, dl) for inn in fixture_json(mid).get("innings", []) for ov in inn.get("overs", [])
            for k, dl in enumerate(ov["deliveries"], start=1)]


def event_ids(name):
    return [m for m in FIXTURE_IDS if fixture_json(m)["info"].get("event", {}).get("name") == name]


def hand_counts(ids):
    """(dismissals with a substitute fielder, deliveries 10th or later in their over), counted off the fixture JSON."""
    dls = [x for m in ids for x in deliveries(m)]
    sub = sum(1 for _, dl in dls if dl.get("wickets") and any(f.get("substitute")
                                                               for f in dl["wickets"][0].get("fielders", [])))
    return sub, sum(1 for k, _ in dls if k >= 10)


def test_every_field_type_is_the_declared_one(pages):
    """A whole-number column would be typed as text on Kaggle (review mutation 23)."""
    for key in KEYS:
        m = meta(pages, key)
        for r in m["resources"]:
            kind = kind_of(r["path"])
            for f in r["schema"]["fields"]:
                assert f["type"] == KAGGLE_TYPES[TABLES[kind][f["name"]]], (r["path"], f)
    f = fields(meta(pages, "wpl"), "wpl_match_ball_by_ball_data.csv")
    assert (f["ball"]["type"], f["over"]["type"], f["start_date"]["type"]) == ("string", "integer", "datetime")
    f = fields(meta(pages, "all"), "all_innings_data.parquet")
    assert (f["declared"]["type"], f["runs"]["type"], f["match_id"]["type"]) == ("boolean", "integer", "string")


def test_paired_columns_say_which_is_which(pages):
    """The page would say the striker is the batter at the other end, or swap runs and wickets (mutations 1, 2)."""
    pins = {"striker": "on strike", "non_striker": "other end", "wides": "Wide runs", "noballs": "No-ball runs",
            "byes": "Byes (", "legbyes": "Leg byes", "winner_wickets": "in wickets", "winner_runs": "in runs"}
    for key in KEYS:
        m = meta(pages, key)
        described = {}
        for r in m["resources"]:
            described.update({c: f["description"] for c, f in fields(m, r["path"]).items()})
        for col, words in pins.items():
            assert words in described[col], (key, col)
            assert all(words not in described[other] for other in pins if other != col), (key, col)
            assert f"| `{col}` | {described[col]} |" in m["description"], (key, col)


def test_league_subtitle_does_not_claim_every_match(pages):
    """A subtitle would promise every match when Cricsheet lacks some (review finding 2)."""
    ids = event_ids("Women's Premier League")
    assert meta(pages, "wpl")["subtitle"] == \
        f"WPL, ball by ball, 2023 to 2025: {len(ids)} matches, {sum(len(deliveries(m)) for m in ids)} deliveries"
    assert all(not meta(pages, k)["subtitle"].startswith("Every") for k in KEYS)


def test_intro_dates_and_the_link_sentence(pages):
    """The intro would give the first and last dates the wrong way round, or read as if this league were not in the
    all-cricket dataset (mutation 26, finding 8)."""
    wpl = meta(pages, "wpl")["description"]
    # 1358937 is 11 Mar 2023, 1469306 is 24 Feb 2025
    assert "from the first (11 March 2023) to the latest (24 February 2025), in two files." in wpl
    assert "holds every match of every competition Cricsheet has, this league's included" in wpl
    assert "from the first (16 February 2006) to the latest (22 November 2026)" in meta(pages, "all")["description"]


def test_season_labels_point_to_when_they_were_played(pages):
    """`2022/23` would be read as a season over two years, when the WPL played it in 2023 (finding 1, mutation 24)."""
    m = meta(pages, "wpl")
    assert "Season labels are Cricsheet's and do not always match the year of play: `2022/23` here was played in " \
           "2023 (see Played in Matches per season)." in notes_of(m)
    assert "| `season` | Season label as Cricsheet writes it; it does not always match the year of play (see Played " \
           "in Matches per season) |" in m["description"]
    assert "| Season | Matches | Played |" in m["description"]
    row = read_csv(pages / "bbl" / "bbl_match_info_data.csv")[0]
    later = {**row, "match_id": "x", "date": "2014-02-20"}
    assert "| `2013/14` | 2 | 2014-02-05 to 2014-02-20 |" in kaggle_page.season_table("bbl", [row, later])
    split = {**row, "date": "2013-12-20"}
    note = [n for n in kaggle_page.good_to_know("bbl", [split, later], [], (0, 0, 0, set())) if "Season labels" in n]
    assert note and "`2013/14` here was played from 2013 to 2014" in note[0]


def test_every_computed_note_is_counted_from_the_fixtures(pages):
    """A Good-to-know count would be read from the wrong column or counted wrong (mutations 13, 18, 19)."""
    bbl_ids, wbbl_ids = event_ids("Big Bash League"), event_ids("Women's Big Bash League")
    sub, tenth = hand_counts(bbl_ids)
    assert (sub, tenth) == (1, 0)  # 654097: a substitute's catch
    bbl = notes_of(meta(pages, "bbl"))
    assert "`fielder` names the fielder(s) of the first dismissal on a delivery only. A substitute is marked `(sub)` " \
           "(1 dismissal)." in bbl
    # 654097: BBL semi-final, won by 5 runs on D/L
    assert "`result_type` `defended` means the winner won by runs, including 1 result set by a rain rule (`method` " \
           "`D/L`)." in bbl
    assert "No match in season `2013/14` is marked `Final`." in bbl  # 654097 is a semi-final, the only 2013/14 one
    # 1386111 is BBL 2023/24 match 18, the only 2023/24 match here
    assert "Some seasons do not hold every league-stage match number from 1 to the highest: `2023/24` misses 17 of 1 " \
           "to 18. Those matches are not in this dataset under that season." in bbl
    sub, tenth = hand_counts(wbbl_ids)
    assert (sub, tenth) == (0, 1)  # 1543975 has an over of ten deliveries
    wbbl = notes_of(meta(pages, "wbbl"))
    assert wbbl[0].endswith(" 1 delivery is the 10th or later in an over.")
    assert "`fielder` names the fielder(s) of the first dismissal on a delivery only." in wbbl
    sub, tenth = hand_counts(FIXTURE_IDS)
    a = notes_of(meta(pages, "all"))
    assert a[0].endswith(f" {tenth} deliveries are the 10th or later in an over.") and tenth == 3
    assert f"A substitute is marked `(sub)` ({sub} dismissals)." in a[5] and sub == 2
    # 1150538 has 5 penalty runs before an innings, 1535541 5 after one: the `pre` and `post` columns each count
    pen = [m for m in FIXTURE_IDS for inn in fixture_json(m).get("innings", []) if inn.get("penalty_runs")]
    assert sorted(pen) == ["1150538", "1535541"]
    assert "Penalty runs awarded between deliveries (not on a ball) are not in the ball files: 2 innings have them, " \
           "in the innings file's `penalty_runs_pre` and `penalty_runs_post`, and they are part of its `runs`." in a
    rain = [m for m in FIXTURE_IDS if fixture_json(m)["info"]["outcome"].get("method") == "D/L"
            and fixture_json(m)["info"]["outcome"].get("by", {}).get("runs")]
    assert f"`result_type` `defended` means the winner won by runs, including {len(rain)} results set by a rain " \
           f"rule (`method` `D/L`)." in a and len(rain) == 2
    so = [m for m in FIXTURE_IDS for inn in fixture_json(m).get("innings", []) if inn.get("super_over")]
    assert f"Super overs are innings 3 and above in a limited-overs match: {len(so)} innings in 1 match, marked " \
           f"`True` in the innings file's `super_over`." in a[3] and so == ["1469306", "1469306"]
    assert "Matches are included up to 22 November 2026; a season still being played is included as far as it has " \
           "been played." in a


def test_the_league_penalty_note_counts_that_leagues_innings(pages):
    """The league page would not say whether its totals are short of penalty runs given between balls (finding 14)."""
    assert "and no innings here has any (counted from the all-cricket dataset's innings file)" in \
        meta(pages, "bbl")["description"]
    # 1150538, ICC Women's T20 World Cup: 5 penalty runs before innings 2, so a league of it has one such innings
    entry = {"prefix": "wt20", "kaggle": "wt20-complete-dataset", "title": "WT20 Complete Dataset",
             "competitions": ["ICC Women's T20 World Cup"]}
    build_league.main(FIXTURES, str(pages / "wt20"), "wt20", set(entry["competitions"]))
    m, _ = kaggle_page.page("wt20", entry, real_datasets(), OWNER, str(pages / "wt20"))
    assert "Penalty runs awarded between deliveries (not on a ball) are not in the ball file: 1 innings has them " \
           "(5 runs in all), so a total added up from the ball file is that much short there." in m["description"]
    info = read_csv(pages / "wpl" / "wpl_match_info_data.csv")
    plain = kaggle_page.good_to_know("wpl", info, None, (0, 0, 0, set()))  # all-cricket not built
    assert any(n.startswith("Penalty runs awarded between deliveries") and "can be short" in n for n in plain)


def test_rain_rule_count_leaves_out_other_methods(pages):
    """Every `method` would be counted as a rain rule, an award or a tie-break included (mutation 12)."""
    info = read_csv(pages / "bbl" / "bbl_match_info_data.csv")
    rain = next(r for r in info if r["method"] == "D/L")  # 654097
    awarded = {**rain, "match_id": "x", "method": "Awarded"}
    notes = kaggle_page.good_to_know("bbl", info + [awarded], [], (0, 0, 0, set()))
    assert "`result_type` `defended` means the winner won by runs, including 1 result set by a rain rule (`method` " \
           "`D/L`)." in notes


def test_the_no_final_yet_note_is_shown_only_when_the_last_season_has_no_final(pages):
    """A finished season would be shown as having no final (mutation 17)."""
    row = read_csv(pages / "wbbl" / "wbbl_match_info_data.csv")[0]
    notes = kaggle_page.good_to_know("wbbl", [row], [], (0, 0, 0, set()))
    assert any("has no final in the data yet" in n for n in notes)
    final = {**row, "stage": "Final"}
    assert not any("has no final" in n for n in kaggle_page.good_to_know("wbbl", [final], [], (0, 0, 0, set())))


def test_match_number_gaps_are_named_only_when_there_are_any(pages):
    """A season missing matches would not say so, or a full season would be said to miss some (finding 2)."""
    row = read_csv(pages / "wbbl" / "wbbl_match_info_data.csv")[0]
    full = [{**row, "match_id": str(n), "match_number": str(n)} for n in (1, 2, 3)]
    assert not any("match number" in n for n in kaggle_page.good_to_know("wbbl", full, [], (0, 0, 0, set())))
    gap = [r for r in full if r["match_number"] != "2"]
    notes = kaggle_page.good_to_know("wbbl", gap, [], (0, 0, 0, set()))
    assert "Some seasons do not hold every league-stage match number from 1 to the highest: `2026/27` misses 1 of 1 " \
           "to 3. Those matches are not in this dataset under that season." in notes


def test_year_table_counts_a_match_in_the_year_it_started(pages):
    """A match over New Year would be counted in the year it ended (mutation 15)."""
    row = next(r for r in read_csv(pages / "all" / "all_match_info_data.csv") if r["match_id"] == "1465859")
    new_year = {**row, "date": "2025-12-30", "end_date": "2026-01-01"}
    lines = kaggle_page.season_table("all", [new_year])
    assert "| 2025 | 1 | 1 |" in lines and not any(line.startswith("| 2026") for line in lines)


def test_stage_method_match_type_and_date_1_list_what_the_data_holds(pages):
    """A column would be explained with values the dataset does not have, or with a wrong meaning (findings 3-5, 7)."""
    bbl = meta(pages, "bbl")["description"]
    # 1195633 is a final and 654097 a semi-final
    assert "| `stage` | The round, as Cricsheet names it: `Final`, `Semi Final`; blank when Cricsheet gives " \
           "none |" in bbl
    assert "| `method` | How the result was decided when it was not a plain win: `D/L` (Duckworth-Lewis(-Stern) rain " \
           "rule); blank otherwise |" in bbl
    wpl = meta(pages, "wpl")["description"]
    assert "| `stage` | Blank: Cricsheet names no round |" in wpl
    assert "| `method` | How the result was decided when it was not a plain win; blank otherwise |" in wpl
    a = meta(pages, "all")["description"]
    # 237242 went to a bowl-out
    assert "`D/L` (Duckworth-Lewis(-Stern) rain rule), `bowl out` (tie broken by a bowl-out); blank otherwise |" in a
    t20 = [fixture_json(m)["info"] for m in FIXTURE_IDS if fixture_json(m)["info"]["match_type"] == "T20"]
    club = sum(1 for i in t20 if i["team_type"] == "club")
    assert f"`T20` (Twenty20; {club} club, {len(t20) - club} international, told apart by `team_type`), `MDM` " \
           f"(multi-day, not a Test) |" in a and (club, len(t20) - club) == (9, 5)
    for d in (bbl, a):
        assert "| `date_1` | The match's second date, when it has one (a multi-day match or a reserve day), written " \
               "YYYY/MM/DD as in the IPL layout; blank otherwise |" in d
    # the all-cricket set has over 50 round names: the most common are listed, and the rest counted
    info = read_csv(pages / "all" / "all_match_info_data.csv")
    many_rounds = [{**info[0], "match_id": str(n), "stage": f"Round {n}"} for n in range(10)]
    stage = kaggle_page.column_meanings("all", many_rounds)[0]["stage"]
    assert stage.count("`Round ") == kaggle_page.STAGES_SHOWN and stage.endswith(", and 2 other names; blank when "
                                                                                 "Cricsheet gives none")


def test_an_unknown_method_stops_the_run(built):
    """A new `method` from Cricsheet would be shown unexplained and left out of the rain-rule count (finding 9)."""
    out, toml = built
    path = out / "bbl" / "bbl_match_info_data.csv"
    path.write_text(path.read_text(encoding="utf-8").replace(",D/L,", ",Coin toss,"), encoding="utf-8")
    with pytest.raises(SystemExit) as e:
        kaggle_page.main(str(out), datasets_path=str(toml))
    assert "'Coin toss'" in str(e.value) and "METHODS" in str(e.value)


@pytest.mark.parametrize("name", ["a/b", "a b", "a.b", "näme"])
def test_a_kaggle_username_that_is_not_a_kaggle_name_stops_the_run(built, monkeypatch, name):
    """A name with a slash or a space would make a broken id and broken links (finding 12)."""
    out, toml = built
    monkeypatch.setenv("KAGGLE_USERNAME", name)
    with pytest.raises(SystemExit) as e:
        kaggle_page.main(str(out), datasets_path=str(toml))
    assert "not a Kaggle name" in str(e.value)
    assert not glob.glob(str(out / "*" / "dataset-metadata.json"))


def test_two_entries_with_one_kaggle_link_stop_the_run(built):
    """Two pages would be written for one Kaggle dataset, the second overwriting the first there (finding 13)."""
    out, toml = built
    entries = {k: v for k, v in real_datasets().items() if k in KEYS}
    entries["bbl"] = {**entries["bbl"], "kaggle": entries["wpl"]["kaggle"]}
    write_toml(toml, entries)
    with pytest.raises(SystemExit) as e:
        kaggle_page.main(str(out), datasets_path=str(toml))
    assert "used twice: wpl-complete-dataset" in str(e.value)
    links = [v["kaggle"] for v in real_datasets().values()]
    assert len(links) == len(set(links))


# --- L3.2: a fingerprint of the page text in the counts file (L3.1 review, finding 14) ---

def test_the_page_fingerprint_does_not_depend_on_the_owner_name(pages, built, monkeypatch):
    """The counts file committed to this public repo would change with the owner's name, or a page change would look
    like nothing to the publish step."""
    out, toml = built
    first = {k: counts(out, k)["page_sha256"] for k in KEYS}
    assert all(len(v) == 64 for v in first.values()) and len(set(first.values())) == len(KEYS)
    monkeypatch.setenv("KAGGLE_USERNAME", "someone-else")
    kaggle_page.main(str(out), datasets_path=str(toml))
    assert meta(out, "wpl")["id"] == f"someone-else/{real_datasets()['wpl']['kaggle']}"
    assert "https://www.kaggle.com/datasets/someone-else/" in meta(out, "wpl")["description"]
    assert {k: counts(out, k)["page_sha256"] for k in KEYS} == first


def test_the_page_fingerprint_changes_with_the_page_text_alone(pages, built, monkeypatch):
    """A wording fix would look unchanged to the publish step and never reach Kaggle."""
    out, toml = built
    before = {k: counts(out, k) for k in KEYS}
    monkeypatch.setitem(kaggle_page.BALL_MEANING, "bowler", "The bowler")  # a column description only
    kaggle_page.main(str(out), datasets_path=str(toml))
    for key in KEYS:
        after = counts(out, key)
        assert after["page_sha256"] != before[key]["page_sha256"], key
        assert {k: v for k, v in after.items() if k != "page_sha256"} == \
            {k: v for k, v in before[key].items() if k != "page_sha256"}, key
    monkeypatch.setattr(kaggle_page, "TAGS", ["cricket"])  # the tags are on the page too
    kaggle_page.main(str(out), datasets_path=str(toml))
    tags_only = counts(out, "wpl")["page_sha256"]
    monkeypatch.setattr(kaggle_page, "TAGS", list(kaggle_page.TAGS) + ["sports"])
    kaggle_page.main(str(out), datasets_path=str(toml))
    assert counts(out, "wpl")["page_sha256"] != tags_only


def test_a_title_change_alone_changes_the_page_fingerprint(pages, built, monkeypatch):
    """A new title (a new year in it) with nothing else changed would never reach Kaggle (L3.2 review, mutation 13)."""
    out, toml = built
    before = {k: counts(out, k) for k in KEYS}
    subtitles = {k: meta(out, k)["subtitle"] for k in KEYS}
    real = kaggle_page.title_of
    monkeypatch.setattr(kaggle_page, "title_of", lambda stem, first, last: real(stem, first, last) + " v2")
    kaggle_page.main(str(out), datasets_path=str(toml))
    for key in KEYS:
        assert meta(out, key)["title"].endswith(" v2") and meta(out, key)["subtitle"] == subtitles[key]
        after = counts(out, key)
        assert after["page_sha256"] != before[key]["page_sha256"], key
        assert {k: v for k, v in after.items() if k != "page_sha256"} == \
            {k: v for k, v in before[key].items() if k != "page_sha256"}, key


# --- L3.5: the counts file lists every match id (ruling 3) ---

def test_the_counts_file_lists_every_match_id_sorted_one_per_line(pages):
    """The publish step could not tell that a published match went missing when another one arrived."""
    for key in KEYS:
        ids = sorted(r["match_id"] for r in read_csv(pages / key / ("all_match_info_data.csv" if key == "all" else
                                                                     f"{key}_match_info_data.csv")))
        c = counts(pages, key)
        assert c["match_ids"] == ids and len(ids) == c["matches"], key
        assert c["match_ids_sha256"] == hashlib.sha256("\n".join(ids).encode()).hexdigest()  # kept beside the list
        text = (pages / "manifests" / f"{key}.json").read_text(encoding="utf-8")
        assert all(f'\n    "{i}"' in text for i in ids), key  # one id per line, so a diff shows each match
    assert counts(pages, "all")["match_ids"] == FIXTURE_IDS  # every fixture, in text order


# --- L3.7: the Sources line and the update frequency are on the page, in its fingerprint ---

def test_the_page_carries_the_sources_line_and_a_weekly_update(pages, built, monkeypatch):
    """Kaggle's Sources box would stay empty and the page would say "not specified" for updates (L3 card, L3.7)."""
    out, toml = built
    for key in KEYS:
        m = meta(out, key)
        assert m["userSpecifiedSources"].startswith("Cricsheet (https://cricsheet.org)"), key
        assert "ODC-By" in m["userSpecifiedSources"] and m["expectedUpdateFrequency"] == "weekly", key
    before = {k: counts(out, k)["page_sha256"] for k in KEYS}
    monkeypatch.setattr(kaggle_page, "SOURCES", kaggle_page.SOURCES + ".")
    kaggle_page.main(str(out), datasets_path=str(toml))
    after_sources = {k: counts(out, k)["page_sha256"] for k in KEYS}
    assert all(after_sources[k] != before[k] for k in KEYS)
    monkeypatch.setattr(kaggle_page, "FREQUENCY", "daily")
    kaggle_page.main(str(out), datasets_path=str(toml))
    assert all(counts(out, k)["page_sha256"] != after_sources[k] for k in KEYS)


# --- L5.1: a dataset's own notes and tags, from its entry in datasets.toml ---

# SHA-256 of the page file and of the counts file of each fixture-built dataset, as kaggle_page.py wrote them before
# L5.1 (3 Dec 2026). An entry without `notes` or `tags` must still give these bytes, so the published pages' fingerprints
# in manifests/ stay valid. A deliberate change to the page text changes them: compute them again then.
BEFORE_L5 = {
    "wpl": ("36825cd6da97cd4c412bbd312772b6307f0d84226ffbde54f17314d45db458e5",
            "16e146ff77b936212017952a884fd1e65ac8cfc0b57814949a3a6e93b6498a6e"),
    "bbl": ("0095762a9b2be06ad7bd02da9f2fa4d0d9dfdcde50c389fa200bfe32d7b56c3e",
            "79a5a3f62213c3aeac26d82e7a01a76c04b65ec8a7967d310f7a4fd934ed1b73"),
    "wbbl": ("8afe4e615c23a504f0a407f34949a9c16eaf92d237faa7ca23e2a1b708ccf0e0",
             "1189eccb217078ce4afda142fc4725ab842ea673f5aea4dc56134027168b9034"),
    "all": ("d2f9f05c6989f0fb6e571838727f5f33ac8c3681293e6472dc66ea89bde45da9",
            "9c342b68e23fd785bf2c256a8c38041cf69df38063b2cbe0d35e851d3ff50bd4"),
}


def without_family(m, c):
    """A page and its counts as kaggle_page.py wrote them before L6.1: the family section taken out of the description
    and the page fingerprint made again from what is left, the way `page` makes it (L6 card, L6.1)."""
    m = {**m, "description": re.sub(r"### All datasets in this family\n.*?\n\n(?=### )", "", m["description"], flags=re.S)}
    shown = {k: v for k, v in m.items() if k != "id"}
    shown["description"] = shown["description"].replace(f"/datasets/{OWNER}/", "/datasets/<owner>/")
    return m, {**c, "page_sha256": hashlib.sha256(json.dumps(shown, sort_keys=True, ensure_ascii=False).encode()).hexdigest()}


def test_pages_of_entries_without_notes_or_tags_are_unchanged_byte_for_byte(built):
    """Every published dataset would get a page update nobody asked for, the week the IPL joins. Written from the
    repo's whole datasets.toml, the IPL entry and its extras included (the IPL and the PSL are not built from the
    fixtures, so they are skipped) (L5 card, L5.4, ruling 5). Since L6.1 every page also has the family section, so
    the bytes are those of the page with that section taken out (`without_family`), and the counts file's page
    fingerprint is made again from it."""
    out, _ = built
    kaggle_page.main(str(out), datasets_path=os.path.join(ROOT, "datasets.toml"))
    for key in KEYS:
        assert not {"notes", "tags", "changes"} & set(real_datasets()[key]), key
        m, c = without_family(meta(out, key), counts(out, key))
        page_file = hashlib.sha256((json.dumps(m, indent=2, ensure_ascii=False) + "\n").encode()).hexdigest()
        counts_file = hashlib.sha256((json.dumps(c, indent=2, ensure_ascii=False) + "\n").encode()).hexdigest()
        assert (page_file, counts_file) == BEFORE_L5[key], key
        assert "changes" not in counts(out, key) and "### What changed" not in meta(out, key)["description"]
    assert sorted(os.listdir(out / "manifests")) == sorted(f"{k}.json" for k in KEYS)


def test_an_entrys_notes_and_tags_are_added_to_its_page_in_order(pages):
    """A dataset's own notes would be missing or out of order, or a tag would be shown twice."""
    cfg = real_datasets()
    entry = {**cfg["wpl"], "notes": ["Second note.", "First note."],
             "tags": ["india", "cricket", "india", "beginner"]}
    m, c = kaggle_page.page("wpl", entry, cfg, OWNER, str(pages / "wpl"))
    assert notes_of(m) == notes_of(meta(pages, "wpl")) + ["Second note.", "First note."]
    d = m["description"]
    assert d.index("* First note.") < d.index("### Source and licence")
    assert m["keywords"] == kaggle_page.TAGS + ["india", "beginner"]
    plain = counts(pages, "wpl")
    assert c["page_sha256"] != plain["page_sha256"]  # so the extras reach Kaggle
    assert {k: v for k, v in c.items() if k != "page_sha256"} == {k: v for k, v in plain.items() if k != "page_sha256"}
    assert meta(pages, "wpl")["keywords"] == kaggle_page.TAGS  # the shared list itself is untouched


@pytest.mark.parametrize("field, value", [("notes", "One note."), ("notes", ["A note.", ""]), ("tags", "india"),
                                          ("tags", ["india", 3]), ("tags", [["india"]])])
def test_notes_or_tags_that_are_not_a_list_of_text_stop_the_run(built, field, value):
    """A typo in datasets.toml would put a broken note or tag on a public page, or end in a traceback."""
    out, toml = built
    entries = {k: v for k, v in real_datasets().items() if k in KEYS}
    entries["bbl"] = {**entries["bbl"], field: value}
    write_toml(toml, entries)
    with pytest.raises(SystemExit) as e:
        kaggle_page.main(str(out), datasets_path=str(toml))
    assert f"[bbl] `{field}` must be a list of text" in str(e.value)
    # checked before any page is written, the pages of the entries before it included
    assert not glob.glob(str(out / "*" / "dataset-metadata.json")) and not (out / "manifests").exists()


def test_the_ipl_entry_has_its_own_notes_and_tags():
    """The IPL page would lose the team renames, the venue-name change, the starter notebook or its extra tags."""
    ipl = real_datasets()["ipl"]
    assert {k: ipl[k] for k in ("prefix", "kaggle", "title", "competitions")} == {
        "prefix": "ipl", "kaggle": "ipl-complete-dataset-2008-2022", "title": "IPL Complete Dataset",
        "competitions": ["Indian Premier League"]}
    notes, tags, changes = kaggle_page.extras("ipl", ipl)
    assert len(notes) == 3
    for old, new in (("Delhi Daredevils", "Delhi Capitals"), ("Kings XI Punjab", "Punjab Kings"),
                     ("Royal Challengers Bangalore", "Royal Challengers Bengaluru")):
        assert f"{old} became {new}" in notes[0]
    assert "`Eden Gardens, Kolkata`" in notes[1] and "before December 2026" in notes[1]
    assert '"IPL 2008–2026: a first look"' in notes[2] and "Code tab" in notes[2]
    # only tags the live IPL page already has on Kaggle, read 3 Dec 2026 (L5 card, L5.4, ruling 1)
    assert tags == ["india", "data analytics"]


# --- L5.4: a dataset says what changed, on its page and in the version note ---

CHANGES = ["1 Jan 2026: the first change.", "2 Feb 2026: the second change."]


def test_the_ipl_entry_says_what_changed_on_3_dec_2026_and_the_venue_note_does_not_repeat_it():
    """The IPL's first update would not tell its users that columns were added and venue names changed."""
    ipl = real_datasets()["ipl"]
    assert ipl["changes"] == [
        "3 Dec 2026: This dataset is now refreshed every week by an automated pipeline. Nine columns were added at the "
        "end of the two files; no column was renamed or removed. Venue names are now Cricsheet's current ones, most "
        "with the city (Eden Gardens is now Eden Gardens, Kolkata): match on the new name, or use an earlier version "
        "from the version list."]
    assert "a filter on an old name" not in ipl["notes"][1] and "What changed" in ipl["notes"][1]


def test_an_entrys_changes_are_shown_newest_first_just_before_source_and_licence(pages):
    """A reader would not find what changed, or would read the oldest change first."""
    cfg = {k: v for k, v in real_datasets().items() if k in KEYS}  # the datasets the pages were built with
    m, c = kaggle_page.page("wpl", {**cfg["wpl"], "changes": CHANGES}, cfg, OWNER, str(pages / "wpl"))
    plain = meta(pages, "wpl")["description"]
    before, after = plain.split("\n### Source and licence")
    assert m["description"] == before + "\n### What changed\n* 2 Feb 2026: the second change.\n" \
        "* 1 Jan 2026: the first change.\n\n### Source and licence" + after
    assert notes_of(m) == notes_of(meta(pages, "wpl"))  # Good to know itself is unchanged


def test_the_counts_file_records_how_many_change_lines_the_page_has(pages):
    """The publish step could not tell which change lines no version note has carried yet."""
    cfg = real_datasets()
    _, c = kaggle_page.page("wpl", {**cfg["wpl"], "changes": CHANGES}, cfg, OWNER, str(pages / "wpl"))
    plain = counts(pages, "wpl")
    assert c["changes"] == 2 and "changes" not in plain
    assert c["page_sha256"] != plain["page_sha256"]  # so the page update carries the lines
    assert list(c) == [k for k in plain if k != "match_ids"] + ["changes", "match_ids"]
    assert {k: v for k, v in c.items() if k not in ("page_sha256", "changes")} == \
        {k: v for k, v in plain.items() if k != "page_sha256"}


@pytest.mark.parametrize("field", ["notes", "tags", "changes"])
@pytest.mark.parametrize("line", ["First line\nsecond line", "First line\r\nsecond line", "Line break",
                                  "# A heading", "### A heading", "  ## An indented heading"])
def test_a_line_with_a_line_break_or_a_heading_stops_the_run(built, field, line):
    """A line break would end the page's list early, and a `#` would add a heading to a public page (L5 card, L5.4,
    ruling 6)."""
    out, toml = built
    entries = {k: v for k, v in real_datasets().items() if k in KEYS}
    entries["bbl"] = {**entries["bbl"], field: ["1 Jan 2026: a fine line.", line]}
    write_toml(toml, entries)
    with pytest.raises(SystemExit) as e:
        kaggle_page.main(str(out), datasets_path=str(toml))
    assert f"[bbl] `{field}` has a line with a line break or starting with `#`" in str(e.value)
    assert not glob.glob(str(out / "*" / "dataset-metadata.json")) and not (out / "manifests").exists()


def test_a_line_with_a_hash_inside_it_is_fine(pages):
    """A note that mentions `#` (not at its start) would be refused for nothing."""
    cfg = real_datasets()
    m, _ = kaggle_page.page("wpl", {**cfg["wpl"], "notes": ["Match #3 was abandoned."]}, cfg, OWNER, str(pages / "wpl"))
    assert notes_of(m)[-1] == "Match #3 was abandoned."


def test_tags_are_shown_once_whatever_their_capitals(pages):
    """`India` and `india` would both be sent to Kaggle (L5 card, L5.4, ruling 6)."""
    cfg = real_datasets()
    entry = {**cfg["wpl"], "tags": ["India", "CRICKET", "india", "Data Analytics", "data analytics", "Sports"]}
    m, _ = kaggle_page.page("wpl", entry, cfg, OWNER, str(pages / "wpl"))
    assert m["keywords"] == kaggle_page.TAGS + ["India", "Data Analytics"]


# --- L6.1: the family section, a table of every dataset on every page ---

FAMILY = "### All datasets in this family"


def family_of(description):
    """The family section's lines, heading first, as the page has them."""
    lines = description.split("\n")
    start = lines.index(FAMILY)
    end = next(i for i in range(start + 1, len(lines)) if lines[i] == "")
    return lines[start:end]


def headings(description):
    return [line for line in description.split("\n") if line.startswith("### ")]


def row(key, owner=OWNER, text=None):
    """The family row of a dataset on a page that is not its own, from datasets.toml."""
    entry = real_datasets()[key]
    return f"| [{entry['title']}](https://www.kaggle.com/datasets/{owner}/{entry['kaggle']}) | {text or ''} |"


def test_every_page_has_the_family_table_with_the_all_cricket_dataset_first(pages):
    """A reader on one dataset's page would not find the others, or find them in an order that changes (L6 card, L6.1)."""
    cfg = real_datasets()
    order = ["all"] + [k for k in KEYS if k != "all"]
    for key in KEYS:
        section = family_of(meta(pages, key)["description"])
        assert section[:3] == [FAMILY, "| Dataset | What it holds |", "|---|---|"], key
        assert len(section) == 3 + len(KEYS), key
        for line, k in zip(section[3:], order):
            own = f"| **{cfg[k]['title']}** (this dataset) | "
            link = f"| [{cfg[k]['title']}](https://www.kaggle.com/datasets/{OWNER}/{cfg[k]['kaggle']}) | "
            assert line.startswith(own if k == key else link), (key, k, line)


def test_a_pages_own_row_is_bold_and_not_a_link(pages):
    """A page would link to itself, or its own row would look like the others."""
    for key in KEYS:
        section = family_of(meta(pages, key)["description"])
        own = [line for line in section if "(this dataset)" in line]
        assert len(own) == 1 and own[0].startswith(f"| **{real_datasets()[key]['title']}** (this dataset) | ")
        assert "](" not in own[0]
        assert sum("](" in line for line in section) == len(KEYS) - 1


def test_what_a_row_holds_is_made_from_the_counts_files(pages):
    """A row would hold years nobody read from the data, or a match count (L6 card, L6.1, review ruling 1)."""
    cfg = real_datasets()
    for key in KEYS:
        section = family_of(meta(pages, key)["description"])
        for k in KEYS:
            info = read_csv(pages / k / ("all_match_info_data.csv" if k == "all" else f"{k}_match_info_data.csv"))
            first, last = min(r["date"] for r in info)[:4], max(r["date"] for r in info)[:4]
            years = first if first == last else f"{first} to {last}"
            held = (f"Every match Cricsheet has, all formats, men and women, {years}" if k == "all" else
                    f"{' / '.join(cfg[k]['competitions'])}, {years}")
            line = next(x for x in section if f"[{cfg[k]['title']}]" in x or f"**{cfg[k]['title']}**" in x)
            assert line.endswith(f" | {held} |"), (key, k, line)
    assert "2006 to 2026 |" in family_of(meta(pages, "wpl")["description"])[3]
    assert not re.search(r"\d+ match", "\n".join(family_of(meta(pages, "wpl")["description"])))


def test_a_row_takes_its_numbers_from_the_counts_file_and_not_from_the_other_datasets_files(pages):
    """The row would not follow the counts the publish step compares."""
    cfg = real_datasets()
    path = pages / "manifests" / "bbl.json"
    c = json.loads(path.read_text(encoding="utf-8"))
    path.write_text(json.dumps({**c, "matches": 1234, "first_date": "2001-02-03", "last_date": "2030-01-01"}))
    m, _ = kaggle_page.page("wpl", cfg["wpl"], cfg, OWNER, str(pages / "wpl"))
    assert row("bbl", text="Big Bash League, 2001 to 2030") in m["description"]


def test_a_dataset_without_a_counts_file_has_its_name_and_link_only(pages):
    """A dataset not built in this run would show counts from nowhere (L6 card, L6.1)."""
    cfg = real_datasets()
    os.remove(pages / "manifests" / "bbl.json")
    m, _ = kaggle_page.page("wpl", cfg["wpl"], cfg, OWNER, str(pages / "wpl"))
    assert row("bbl") in family_of(m["description"])
    assert row("wbbl", text="Women's Big Bash League, 2026") in family_of(m["description"])


def test_a_counts_file_without_dates_stops_the_run(pages):
    """A page would show a row made from a file that is not a counts file."""
    cfg = real_datasets()
    (pages / "manifests" / "bbl.json").write_text("{}")
    with pytest.raises(SystemExit) as e:
        kaggle_page.page("wpl", cfg["wpl"], cfg, OWNER, str(pages / "wpl"))
    assert "bbl.json" in str(e.value) and "make pages" in str(e.value)


def test_the_family_section_is_before_what_changed_or_else_before_source_and_licence(pages):
    """A reader would find the family table after the licence, or between a change list and its page (L6 card, L6.1)."""
    cfg = {k: v for k, v in real_datasets().items() if k in KEYS}
    plain = headings(meta(pages, "wpl")["description"])
    assert plain[-3:] == ["### Good to know", FAMILY, "### Source and licence"]
    m, _ = kaggle_page.page("wpl", {**cfg["wpl"], "changes": CHANGES}, cfg, OWNER, str(pages / "wpl"))
    assert headings(m["description"])[-4:] == ["### Good to know", FAMILY, "### What changed", "### Source and licence"]


def test_every_link_of_every_page_names_the_owner_the_page_is_sent_for(pages):
    """Kaggle would accept a page whose family links point at another account (L4.4), so publish refuses it."""
    import publish
    for key in KEYS:
        m = meta(pages, key)
        assert publish.page_problem(m["id"], str(pages / key)) is None, key
        assert m["description"].count(f"kaggle.com/datasets/{OWNER}/") >= len(KEYS) - 1
        assert publish.page_problem(f"someone-else/{m['id'].split('/')[1]}", str(pages / key)) is not None


def test_a_page_does_not_depend_on_the_order_the_datasets_were_built_in(pages, built):
    """Whether a counts file from an earlier run was there (a stale one, a missing one) would change the other
    pages' family rows, so every dataset would look changed every week (L6 card, L6.1: counts first, then pages)."""
    out, toml = built
    paths = sorted(glob.glob(str(out / "*" / "dataset-metadata.json")) + glob.glob(str(out / "manifests" / "*.json")))
    first = {p: open(p, "rb").read() for p in paths}
    for stale in ("bbl", "wpl", "all"):  # one that is built before the first dataset's page and ones after it
        path = out / "manifests" / f"{stale}.json"
        path.write_text(json.dumps({**counts(out, stale), "matches": 99, "first_date": "1999-01-01"}))
        kaggle_page.main(str(out), datasets_path=str(toml))
        assert {p: open(p, "rb").read() for p in paths} == first, stale
    for p in glob.glob(str(out / "manifests" / "*.json")):
        os.remove(p)
    kaggle_page.main(str(out), datasets_path=str(toml))
    assert {p: open(p, "rb").read() for p in paths} == first


def drop_a_match_inside_the_years(out, key):
    """Take one match out of a built league's match file, one that is neither its first nor its last year, so the
    years of play stay the same; return how many matches it had."""
    path = out / key / f"{key}_match_info_data.csv"
    rows = read_csv(path)
    years = sorted(r["date"][:4] for r in rows)
    inside = [r for r in rows if years[0] < r["date"][:4] < years[-1]]
    assert inside, "the fixtures have no match inside the years"
    write_csv(path, list(rows[0]), [r for r in rows if r is not inside[0]])
    return len(rows)


def test_a_change_in_another_datasets_match_count_alone_changes_no_page_text_or_fingerprint(pages, built):
    """Every page would get a page update (and the all-cricket data would wait on a failed one) for a match count
    that grows every week (L6 card, review ruling 1)."""
    out, toml = built
    texts = {k: meta(out, k) for k in KEYS}
    before = {k: counts(out, k) for k in KEYS}
    n = drop_a_match_inside_the_years(out, "bbl")
    kaggle_page.main(str(out), datasets_path=str(toml))
    assert counts(out, "bbl")["matches"] == n - 1 and counts(out, "bbl")["first_date"] == before["bbl"]["first_date"]
    for k in KEYS:
        if k == "bbl":  # its own page has its own counts
            continue
        assert meta(out, k) == texts[k] and counts(out, k) == before[k], k


def test_a_change_in_another_datasets_years_changes_the_other_pages_but_not_the_other_counts(pages, built):
    """A page would keep a dataset's old years after its first or last season moved."""
    out, toml = built
    before = {k: counts(out, k) for k in KEYS}
    pages_before = {k: meta(out, k)["description"] for k in KEYS}
    path = out / "bbl" / "bbl_match_info_data.csv"
    rows = read_csv(path)
    last = max(rows, key=lambda r: r["date"])
    last["date"] = "2031-01-02"
    write_csv(path, list(rows[0]), rows)
    kaggle_page.main(str(out), datasets_path=str(toml))
    for k in KEYS:
        after = counts(out, k)
        if k == "bbl":
            assert after["last_date"] == "2031-01-02"
            continue
        assert {a: v for a, v in after.items() if a != "page_sha256"} == \
            {a: v for a, v in before[k].items() if a != "page_sha256"}, k
        assert after["page_sha256"] != before[k]["page_sha256"], k
        assert "Big Bash League, 2014 to 2031 |" in meta(out, k)["description"] != pages_before[k], k


def test_the_readme_lists_the_datasets_and_links_each_one_to_its_kaggle_page():
    """The README would name datasets that are not there, miss one, or send readers to another account's page."""
    with open(os.path.join(ROOT, "README.md"), encoding="utf-8") as fh:
        readme = fh.read()
    start = readme.index("## The datasets")
    section = readme[start:readme.index("\n## ", start + 1)]
    links = re.findall(r"\]\(https://www\.kaggle\.com/datasets/([^/\s)]+)/([^/\s)]+)\)", section)
    cfg = real_datasets()
    assert [slug for _, slug in links] == [cfg["all"]["kaggle"]] + [e["kaggle"] for k, e in cfg.items() if k != "all"]
    assert len({account for account, _ in links}) == 1
    for entry in cfg.values():
        assert f"[{entry['title']}](https://www.kaggle.com/datasets/{links[0][0]}/{entry['kaggle']})" in section
        assert f"`{entry['kaggle']}`" in section
    assert "links to the others" in section and not re.search(r"\d,\d{3}|\d+ matches", section)


def test_the_run_prints_each_datasets_own_link_name_and_counts(built, capsys):
    """The lines `make pages` prints (and the publish log shows) would name another dataset's link."""
    out, toml = built
    kaggle_page.main(str(out), datasets_path=str(toml))
    printed = capsys.readouterr().out
    cfg = real_datasets()
    for key in KEYS:
        assert f"{key}: slug={cfg[key]['kaggle']} matches={counts(out, key)['matches']} " in printed, key
