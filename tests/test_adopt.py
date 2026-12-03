"""Adopting a dataset that is already on Kaggle (L5.1): adopt.py, and what the publish step then decides. The fixtures
have no IPL match, so an `ipl` entry is built from the fixtures' BBL matches, and the "live" folder holds those files
cut to the IPL layout's columns, as the IPL dataset has them on Kaggle. Everything is in temp dirs; the repo's
manifests/ is never used. Each docstring says what the owner (or a dataset user) would see go wrong if it failed."""
import csv
import json
import os
import shutil
import socket
import subprocess
import tomllib

import pytest

import adopt
import build_league
import kaggle_page
import publish
from check_built import IPL_BALL_COLS, IPL_INFO_COLS
from conftest import FIXTURES, ROOT, read_csv, run_script

OWNER = "test-owner"  # a stand-in; adopt never needs the owner name
BBL = ["1195633", "1386111", "654097"]  # the fixtures' three BBL matches
INFO, BALLS = "ipl_match_info_data.csv", "ipl_match_ball_by_ball_data.csv"


def real_datasets():
    with open(os.path.join(ROOT, "datasets.toml"), "rb") as fh:
        return tomllib.load(fh)


def cut(src, dst):
    """Copy the two league files from src to dst with only the IPL layout's columns."""
    os.makedirs(dst)
    for name, n in ((INFO, len(IPL_INFO_COLS)), (BALLS, len(IPL_BALL_COLS))):
        with open(os.path.join(src, name), newline="", encoding="utf-8") as fh:
            rows = [r[:n] for r in csv.reader(fh)]
        with open(os.path.join(dst, name), "w", newline="", encoding="utf-8") as fh:
            csv.writer(fh).writerows(rows)


def rewrite(path, change):
    """Rewrite a CSV with `change(rows)`, header included."""
    with open(path, newline="", encoding="utf-8") as fh:
        rows = list(csv.reader(fh))
    with open(path, "w", newline="", encoding="utf-8") as fh:
        csv.writer(fh).writerows(change(rows))


class Setup:
    """The real `ipl` entry with the BBL fixtures as its competition, built into out/ipl; the live folder; an empty
    published-counts folder."""
    def __init__(self, tmp_path):
        self.tmp = tmp_path
        cfg = real_datasets()
        self.cfg = {"ipl": {**cfg["ipl"], "competitions": ["Big Bash League"]}, "all": cfg["all"]}
        self.toml = tmp_path / "datasets.toml"
        self.toml.write_text("".join(f"[{k}]\n" + "".join(f"{f} = {json.dumps(v)}\n" for f, v in e.items())
                                     for k, e in self.cfg.items()), encoding="utf-8")
        self.out = tmp_path / "out"
        build_league.build_all(FIXTURES, str(self.out), datasets_path=str(self.toml))
        self.live = tmp_path / "live"
        cut(self.out / "ipl", self.live)
        self.published = tmp_path / "manifests"

    def adopt(self, key="ipl", folder=None):
        """Run adopt; return the exit message (None when it finished without one)."""
        try:
            adopt.main(key, str(folder or self.live), datasets_path=str(self.toml), published_root=str(self.published))
        except SystemExit as e:
            return str(e.code)
        return None

    def adopted(self):
        with open(self.published / "ipl.json", encoding="utf-8") as fh:
            return json.load(fh)

    def fresh(self, folder=None):
        """The counts `make pages` writes for a build of the `ipl` entry."""
        return kaggle_page.page("ipl", self.cfg["ipl"], self.cfg, OWNER, str(folder or self.out / "ipl"))[1]

    def nothing_written(self):
        return not self.published.exists() or os.listdir(self.published) == []


@pytest.fixture
def s(tmp_path):
    return Setup(tmp_path)


def test_the_live_folder_has_the_ipl_layout_only(s):
    """The tests below would not be adopting files shaped like the IPL dataset on Kaggle."""
    assert list(read_csv(s.live / INFO)[0]) == IPL_INFO_COLS
    assert list(read_csv(s.live / BALLS)[0]) == IPL_BALL_COLS
    assert sorted(r["match_id"] for r in read_csv(s.live / INFO)) == sorted(BBL)


def test_adopt_writes_the_counts_of_the_files_on_kaggle_without_a_page_fingerprint(s, capsys):
    """The first update would be compared with counts that are not the files on Kaggle, or would skip the page."""
    assert s.adopt() is None
    adopted, fresh = s.adopted(), s.fresh()
    # the fields `make pages` writes, in its order, without the page's: no page fingerprint, and no count of change
    # lines, as no version on Kaggle has announced any (L5 card, L5.4)
    assert list(adopted) == [k for k in fresh if k not in ("page_sha256", "changes")]
    assert fresh["changes"] == 1
    for field in ("dataset", "slug", "matches", "deliveries", "first_date", "last_date", "match_ids_sha256",
                  "match_ids"):
        assert adopted[field] == fresh[field], field
    assert adopted["slug"] == "ipl-complete-dataset-2008-2022" and adopted["match_ids"] == sorted(BBL)
    assert adopted["deliveries"] == len(read_csv(s.live / BALLS))
    shas = [kaggle_page.sha256_of(s.live / n) for n in (INFO, BALLS)]
    assert adopted["files"] == [{"path": INFO, "rows": 3, "sha256": shas[0]},
                                {"path": BALLS, "rows": adopted["deliveries"], "sha256": shas[1]}]
    assert adopted["files_sha256"] != fresh["files_sha256"]  # the files on Kaggle lack the added columns
    out = capsys.readouterr().out
    assert "ipl: manifests/ipl.json written: matches=3 " in out and "new version, then the page update" in out
    # each file's fingerprint, to compare with the download (L5 card, L5.4, ruling 7)
    assert out.splitlines()[-2:] == [f"  {INFO}: rows=3 sha256={shas[0]}",
                                     f"  {BALLS}: rows={adopted['deliveries']:,} sha256={shas[1]}"]


def test_files_with_the_added_columns_too_give_the_same_arithmetic_as_make_pages(s):
    """adopt would count or fingerprint files differently from `make pages`, so an unchanged dataset looked changed."""
    full = s.tmp / "full"
    shutil.copytree(s.out / "ipl", full)
    assert s.adopt(folder=full) is None
    assert s.adopted() == {k: v for k, v in s.fresh().items() if k not in ("page_sha256", "changes")}


def test_after_adopt_the_same_matches_are_a_new_version_then_the_page_update(s):
    """The IPL's first update would be refused, skipped, or sent without its new page, or its version note would not
    say what changed."""
    assert s.adopt() is None
    outcome, action, why, note = publish.decide(s.fresh(), s.adopted(), s.cfg["ipl"]["changes"])
    assert (outcome, action) == ("changed", "a new version, then the page update")
    assert why == "corrections to existing matches"
    assert note == s.cfg["ipl"]["changes"][0] + "\ncorrections to existing matches"
    assert len(note) == 379 <= publish.NOTE_MOST  # the first IPL note goes whole


def test_after_adopt_a_build_with_one_match_fewer_is_refused_naming_it(s):
    """A build that lost a match the IPL dataset has on Kaggle would be published, and the match would disappear."""
    assert s.adopt() is None
    src = s.tmp / "two"
    src.mkdir()
    for mid in BBL[:2]:
        shutil.copy(os.path.join(FIXTURES, f"{mid}.json"), src)
    build_league.main(str(src), str(s.tmp / "smaller"), "ipl", {"Big Bash League"})
    outcome, action, why, _ = publish.decide(s.fresh(s.tmp / "smaller"), s.adopted())
    assert (outcome, action) == ("refused", "nothing is published")
    assert why == f"1 published match is missing: {BBL[2]}"


def test_the_ipl_page_ends_its_good_to_know_with_the_entrys_notes_and_has_its_tags(s):
    """The IPL page would be generated without the IPL's own notes, tags or what changed."""
    meta = kaggle_page.page("ipl", s.cfg["ipl"], s.cfg, OWNER, str(s.out / "ipl"))[0]
    d = meta["description"]
    good = [line[2:] for line in d[d.index("### Good to know"):d.index("### What changed")].splitlines()
            if line.startswith("* ")]
    assert good[-3:] == s.cfg["ipl"]["notes"]
    assert d[d.index("### What changed"):d.index("### Source")] == \
        "### What changed\n* " + s.cfg["ipl"]["changes"][0] + "\n\n"
    assert meta["keywords"] == ["cricket", "sports", "tabular", "india", "data analytics"]
    # the link keeps its years; the title is generated (654097 is 5 Feb 2014, 1386111 is 29 Dec 2023)
    assert meta["id"] == f"{OWNER}/ipl-complete-dataset-2008-2022"
    assert meta["title"] == "IPL Complete Dataset (2014 - 2023)"


# --- each refusal writes nothing ---

def test_a_key_that_is_not_a_league_is_refused(s):
    """A typo would write a counts file no dataset uses, or the all-cricket set would be adopted as a league."""
    for key in ("ilp", "all"):
        why = s.adopt(key=key)
        assert f"{key!r} is not a league in datasets.toml" in why and why.endswith("Nothing was written."), key
    assert s.nothing_written()


def test_an_existing_counts_file_is_refused_and_left_as_it_is(s):
    """The counts of what was last sent from here would be replaced, and a lost match could then be published."""
    s.published.mkdir()
    (s.published / "ipl.json").write_text("{}\n", encoding="utf-8")
    assert "manifests/ipl.json is already here" in s.adopt()
    assert os.listdir(s.published) == ["ipl.json"] and (s.published / "ipl.json").read_text() == "{}\n"


@pytest.mark.parametrize("change", ["extra file", "one file", "other league", "no folder"])
def test_a_folder_without_exactly_the_two_files_is_refused(s, change):
    """Counts would be made from the wrong files, or from half of the dataset."""
    if change == "extra file":
        (s.live / ".DS_Store").write_bytes(b"")
    elif change == "one file":
        os.remove(s.live / BALLS)
    elif change == "other league":
        os.rename(s.live / INFO, s.live / "bbl_match_info_data.csv")
    else:
        shutil.rmtree(s.live)
    why = s.adopt()
    assert (f"must hold exactly {INFO} and {BALLS}" if change != "no folder" else "is not a folder") in why
    assert s.nothing_written()


@pytest.mark.parametrize("name, swap", [(INFO, ("city", "venue")), (BALLS, ("striker", "non_striker")),
                                        (INFO, ("match_id", "match_id")), (BALLS, ("ball", "ball"))])
def test_a_header_that_is_not_the_ipl_layout_is_refused(s, name, swap):
    """Counts would be made from files whose columns a notebook on the IPL dataset could not read."""
    a, b = swap

    def change(rows):
        h = rows[0]
        if a == b:  # renamed instead of moved
            h[h.index(a)] = a + "_x"
        else:
            i, j = h.index(a), h.index(b)
            h[i], h[j] = h[j], h[i]
        return rows
    rewrite(s.live / name, change)
    assert f"{name}: the header does not start with the IPL layout's" in s.adopt()
    assert s.nothing_written()


def test_a_ball_whose_match_is_not_in_the_match_file_is_refused(s):
    """The counts would leave out a match whose balls are on Kaggle, so its loss could not be noticed."""
    rewrite(s.live / INFO, lambda rows: [r for r in rows if r[0] != BBL[0]])
    why = s.adopt()
    assert f"{BALLS}: balls of matches that are not in {INFO}: {BBL[0]}" in why
    assert s.nothing_written()


def test_a_repeated_match_id_is_refused(s):
    """The counts would say there are more matches than there are."""
    rewrite(s.live / INFO, lambda rows: rows + [rows[1]])
    assert f"{INFO}: match id repeated: {read_csv(s.out / 'ipl' / INFO)[0]['match_id']}" in s.adopt()
    assert s.nothing_written()


def test_a_match_file_with_no_matches_is_refused(s):
    """An empty download would become counts with no matches, and every later build would look new."""
    rewrite(s.live / INFO, lambda rows: rows[:1])
    rewrite(s.live / BALLS, lambda rows: rows[:1])
    assert f"{INFO} has no matches" in s.adopt()
    assert s.nothing_written()


def test_adopt_never_runs_a_program_or_uses_the_network(s, monkeypatch):
    """Adopting would talk to Kaggle, or run `kaggle`."""
    def refuse(*a, **k):
        raise AssertionError("network or program used")
    for name in ("socket", "create_connection"):
        monkeypatch.setattr(socket, name, refuse)
    for name in ("run", "Popen", "call", "check_call", "check_output"):
        monkeypatch.setattr(subprocess, name, refuse)
    monkeypatch.setattr(os, "system", refuse)
    assert s.adopt() is None and (s.published / "ipl.json").is_file()


def test_make_adopt_runs_adopt_py_and_without_arguments_says_how(s):
    """`make adopt DATASET=ipl FROM=<folder>` would not reach adopt.py, or a bare run would end in a traceback."""
    with open(os.path.join(ROOT, "Makefile"), encoding="utf-8") as fh:
        assert "\nadopt:\n\tpython3 adopt.py $(DATASET) $(FROM)\n" in fh.read()
    r = run_script("adopt.py")
    assert r.returncode != 0 and "usage: python3 adopt.py <key> <folder>" in r.stderr
