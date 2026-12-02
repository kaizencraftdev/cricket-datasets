"""The publish command (L3.2): publish.py. A stand-in `kaggle` program on PATH records every call and exits as told,
so nothing here reaches Kaggle. The datasets are built from the fixtures in temp dirs; out/, raw/ and the repo's
manifests/ are never used. Each docstring says what the owner (or a dataset user) would see go wrong if it failed."""
import csv
import io
import json
import os
import shutil
import socket
import sys
import tomllib

import pytest

import build_all_cricket
import build_league
import check_built
import kaggle_page
import publish
from conftest import FIXTURES, ROOT, WPL, read_csv, write_csv

OWNER = "dummy-owner"  # a stand-in; the real name only ever comes from the environment
KEYS = ["wpl", "bbl", "wbbl", "all"]
ORDER = ["wbbl", "wpl", "bbl"]  # smallest first: the fixtures hold 1 WBBL, 2 WPL and 3 BBL matches
# flags that would make a dataset public or delete old versions; never in any call of any test
FORBIDDEN = {"-u", "--public", "-d", "--delete-old-versions"}
# What kaggle 2.2.5 prints, copied from its source (kaggle/api/kaggle_api_extended.py), so the stand-in says what the
# real tool says: a page of `datasets list --mine --csv` (1254-1255, 5220-5284, 9153-9168: an optional "Next Page
# Token = ..." line, the header and a row per dataset, or "No datasets found"), the success lines of
# create (6235), version (5962), the page update (5494, 5496) and the page download (5499), and the sign-in help
# that a 401 prints on stdout (1086-1089, first line)
LISTED = ["ref", "title", "size", "lastUpdated", "downloadCount", "voteCount", "usabilityRating"]
# what `datasets status` printed on Kaggle for a dataset that does not exist (L3 card, L3.6), exit 0
# what `datasets status` printed on Kaggle, in full (exit 0 that time): the error, a blank line, then kaggle's whole
# 403 hint (kaggle_api_extended.py:1025-1030, 1040-1047; L3 card, L3.8; L3.2 review, sixth look)
STATUS_403 = ("403 Client Error: Forbidden for url: https://api.kaggle.com/v1/datasets.DatasetApiService/"
              "GetDatasetStatus\n\nYou don't have access to this resource.\n"
              "If this is a competition, you may need to accept its rules first at\n"
              "  https://www.kaggle.com/competitions/<competition>/rules\n")
CREATED = "Your private Dataset is being created. Please check progress at https://www.kaggle.com/datasets/x/y\n"
VERSIONED = "Dataset version is being created. Please check progress at https://www.kaggle.com/datasets/x/y\n"
UPDATED = "updating dataset metadata\nsuccessfully updated dataset metadata\n"
AUTH_HELP = "Authentication required to call the Kaggle API.\n\nFirst, you will need a Kaggle account.\n"

# The stand-in. A plan step is keyed by subcommand, with `metadata` (the page download) and `metadata --update` (the
# page update) apart. `write` is the text of the dataset-metadata.json a download leaves in its -p folder, with
# <OWNER> and <SLUG> filled in from the call; an update records the page it was given, so a test can see the
# `isPrivate` value that would reach Kaggle. Every call also records which of VERBOSE / VERBOSE_OUTPUT it was given.
STAND_IN = """
import json, os, sys
args = sys.argv[1:]
with open(os.environ["STAND_IN_LOG"], "a", encoding="utf-8") as fh:
    fh.write(json.dumps(args) + "\\n")
with open(os.environ["STAND_IN_ENV"], "a", encoding="utf-8") as fh:
    fh.write(json.dumps([k for k in ("VERBOSE", "VERBOSE_OUTPUT") if k in os.environ]) + "\\n")
rest = args[1:] if args[:1] == ["-W"] else args
with open(os.environ["STAND_IN_PLAN"], encoding="utf-8") as fh:
    if json.load(fh).get("outdated") and args[:1] != ["-W"] and args != ["--version"]:
        # kaggle prints its out-of-date warning on stdout unless -W is given (kaggle/cli.py:46-50, 78; ext:9999)
        sys.stdout.write("Warning: Looks like you're using an outdated `kaggle` version (installed: 2.2.5)\\n")
name = rest[1] if len(rest) > 1 else rest[0] if rest else ""
if name == "metadata" and "--update" in args:
    name = "metadata --update"
    with open(os.path.join(args[args.index("-p") + 1], "dataset-metadata.json"), encoding="utf-8") as fh:
        page = json.load(fh)
    with open(os.environ["STAND_IN_SENT"], "a", encoding="utf-8") as fh:
        fh.write(json.dumps(page) + "\\n")
with open(os.environ["STAND_IN_PLAN"], encoding="utf-8") as fh:
    plan = json.load(fh)
step = plan.get(name, {})
if step.get("when", "") not in " ".join(args):
    step = plan.get("default:" + name, {})
if name == "metadata --update" and page.get("licenses") != plan["accepted licence"]:
    # what Kaggle answered on 30 Nov 2026 to a page update with any other licence name (L3 card, L3.7)
    step = {"stdout": "updating dataset metadata\\nYou've specified an invalid license\\n", "exit": 1}
if "answers" in step:  # `datasets status`: the n-th call with these arguments gets the n-th answer, then the last
    with open(os.environ["STAND_IN_LOG"], encoding="utf-8") as fh:
        n = sum(1 for line in fh if json.loads(line) == args) - 1
    step = {**step, **step["answers"][min(n, len(step["answers"]) - 1)]}
if "pages" in step:  # `datasets list -p <n>`: page n of the plan, then kaggle's empty-page line
    n = int(args[args.index("-p") + 1])
    entry = step["pages"][n - 1] if n <= len(step["pages"]) else "No datasets found\\n"
    if isinstance(entry, dict):  # a page that fails or prints something else
        step = {**step, **entry}
    else:
        sys.stdout.write(entry)
if "write" in step:
    folder = args[args.index("-p") + 1]
    os.makedirs(folder, exist_ok=True)
    owner, slug = args[2].split("/")
    with open(os.path.join(folder, "dataset-metadata.json"), "w", encoding="utf-8") as fh:
        fh.write(step["write"].replace("<OWNER>", owner).replace("<SLUG>", slug))
    sys.stdout.write("Downloaded metadata to " + os.path.join(folder, "dataset-metadata.json") + "\\n")
sys.stdout.write(step.get("stdout", ""))
sys.stderr.write(step.get("stderr", ""))
sys.exit(step.get("exit", 0))
"""


def listing(refs, more=False):
    """A page of `kaggle datasets list --mine --csv` as kaggle 2.2.5 prints it, with a page token when `more`."""
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(LISTED)
    for ref in refs:
        w.writerow([ref, "A title, with a comma", "1024", "2026-11-30 10:00:00.000000", "0", "0", "0.0"])
    return ("Next Page Token = CAEQAQ\n" if more else "") + buf.getvalue()


# the licence name Kaggle's download reports and its page update accepts, seen 30 Nov 2026 (L3 card, L3.7)
KAGGLE_LICENCE = [{"name": "ODC Attribution License (ODC-By)"}]


def downloaded(**info):
    """A downloaded page as kaggle 2.2.5 wrote it for the real WPL dataset on 30 Nov 2026 (L3 card, L3.7): {"info":
    {...}} with the fields seen, for the dataset of the call by default. `isPrivate` is left out unless given, as
    kaggle leaves out a false one."""
    return json.dumps({"info": {
        "ownerUser": "<OWNER>", "datasetSlug": "<SLUG>", "title": "WPL Complete Dataset (2023 - 2026)",
        "subtitle": "WPL, ball by ball, 2023 to 2026: 88 matches, 20,656 deliveries",
        "description": "### What is in it",
        "keywords": ["cricket", "sports", "tabular"], "licenses": KAGGLE_LICENCE,
        "expectedUpdateFrequency": "not specified", "usabilityRating": 0.625, **info}})


PRIVATE = downloaded(isPrivate=True)  # what kaggle 2.2.5 downloads for a private dataset
PUBLIC = downloaded()  # and for a public one: kaggle leaves a false `isPrivate` out


def pinned():
    with open(os.path.join(ROOT, "requirements-publish.txt"), encoding="utf-8") as fh:
        return next(line.strip().split("==")[1] for line in fh if line.startswith("kaggle=="))


DEFAULT_PLAN = {"list": {"pages": []}, "metadata": {"write": PRIVATE}, "accepted licence": KAGGLE_LICENCE,
                "--version": {"stdout": f"Kaggle CLI {pinned()}\n"}, "create": {"stdout": CREATED},
                "version": {"stdout": VERSIONED}, "metadata --update": {"stdout": UPDATED},
                # `datasets status` prints the name alone, with no newline (kaggle/cli.py:120; L3 card, L3.8)
                "status": {"stdout": "ready"}}


class StandIn:
    def __init__(self, log, plan_path, sent):
        self.log, self.plan_path, self.sent_log = log, plan_path, sent

    def plan(self, steps):
        """What each subcommand prints and exits with, on top of the default plan (not on Kaggle; private); `when`
        limits a step to calls whose arguments contain it."""
        defaults = {f"default:{k}": v for k, v in DEFAULT_PLAN.items()}  # for a call a `when` does not match
        self.plan_path.write_text(json.dumps({**defaults, **DEFAULT_PLAN, **steps}), encoding="utf-8")

    def sent(self):
        """Every page a `metadata --update` was given."""
        if not self.sent_log.exists():
            return []
        return [json.loads(line) for line in self.sent_log.read_text(encoding="utf-8").splitlines()]

    def calls(self):
        if not self.log.exists():
            return []
        return [json.loads(line) for line in self.log.read_text(encoding="utf-8").splitlines()]

    def envs(self):
        """For every call, which of VERBOSE / VERBOSE_OUTPUT it was given."""
        path = self.log.with_name("kaggle-env.jsonl")
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []

    def clear(self):
        for path in (self.log, self.sent_log, self.log.with_name("kaggle-env.jsonl")):
            if path.exists():
                path.unlink()


@pytest.fixture(autouse=True)
def kaggle(tmp_path, monkeypatch):
    """The stand-in `kaggle` first on PATH; by default the owner's list is empty ("No datasets found")."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    exe = bin_dir / "kaggle"
    exe.write_text(f"#!{sys.executable}\n{STAND_IN}", encoding="utf-8")
    exe.chmod(0o755)
    k = StandIn(tmp_path / "kaggle-calls.jsonl", tmp_path / "kaggle-plan.json", tmp_path / "kaggle-sent.jsonl")
    k.plan({})
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("STAND_IN_LOG", str(k.log))
    monkeypatch.setenv("STAND_IN_PLAN", str(k.plan_path))
    monkeypatch.setenv("STAND_IN_SENT", str(k.sent_log))
    monkeypatch.setenv("STAND_IN_ENV", str(tmp_path / "kaggle-env.jsonl"))
    monkeypatch.setenv("KAGGLE_USERNAME", OWNER)
    # no test sleeps: the wait for `ready` is given a clock that moves only when the script sleeps (L3 card, L3.8)
    k.slept, now = [], [0.0]

    def fake_sleep(seconds):
        k.slept.append(seconds)
        now[0] += seconds
        if len(k.slept) > 500:  # far past the 120 waits of 30 minutes: the wait does not end
            raise AssertionError("the wait for `ready` never ended")
    monkeypatch.setattr(publish, "sleep", fake_sleep)
    monkeypatch.setattr(publish, "clock", lambda: now[0])
    repo_manifests = sorted(os.listdir(os.path.join(ROOT, "manifests")))
    yield k
    for call in k.calls():
        assert not FORBIDDEN & set(call), call
        if call == ["--version"]:
            continue
        if call[:3] == ["-W", "datasets", "status"]:  # only to wait for `ready` (L3 card, L3.8)
            assert len(call) == 4 and call[3].startswith(OWNER + "/"), call
            continue
        if call[:1] == ["-W"]:  # the owner's list, a page at a time (L3 card, L3.6)
            assert call[1:6] == ["datasets", "list", "--mine", "--csv", "-p"] and call[6].isdigit(), call
            assert len(call) == 7, call
            continue
        assert call[0] == "datasets" and call[1] in {"create", "version", "metadata"}, call
        if call[1] == "metadata":
            # the page is read and sent through a temp folder, never the upload folder, which is gone afterwards
            folder = call[call.index("-p") + 1]
            assert not folder.startswith(str(tmp_path / "out")) and not os.path.exists(folder), call
    for page in k.sent():
        assert isinstance(page.get("isPrivate"), bool), page  # never a page update without the current value
    assert all(e == [] for e in k.envs())  # kaggle never gets the settings that print the sign-in token
    assert sorted(os.listdir(os.path.join(ROOT, "manifests"))) == repo_manifests  # the repo's own is never touched


def real_datasets():
    with open(os.path.join(ROOT, "datasets.toml"), "rb") as fh:
        return tomllib.load(fh)


def write_toml(path, entries):
    lines = []
    for key, entry in entries.items():
        lines.append(f"[{key}]")
        lines += [f"{k} = {json.dumps(v)}" for k, v in entry.items()]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


class Built:
    """Leagues built from the fixtures in a temp out/, a temp datasets.toml and a temp published-counts folder."""
    def __init__(self, tmp_path):
        self.tmp = tmp_path
        self.toml = tmp_path / "datasets.toml"
        write_toml(self.toml, {k: v for k, v in real_datasets().items() if k in KEYS})
        self.out = tmp_path / "out"
        self.published = tmp_path / "manifests"
        build_league.build_all(FIXTURES, str(self.out), datasets_path=str(self.toml))

    def run(self, dry_run=False, only=None):
        """Run publish; return the exit message (None when it finished without one)."""
        try:
            publish.main(str(self.out), only, dry_run=dry_run, datasets_path=str(self.toml),
                         published_root=str(self.published))
        except SystemExit as e:
            return str(e.code)
        return None

    def published_files(self):
        return sorted(os.listdir(self.published)) if self.published.exists() else []

    def fresh(self, key):
        return (self.out / "manifests" / f"{key}.json").read_bytes()

    def folder(self, key):
        return str(self.out / key)

    def ref(self, key):
        return f"{OWNER}/{real_datasets()[key]['kaggle']}"

    def rebuild_wpl(self, ids):
        """WPL built again from only these fixture matches."""
        src = self.tmp / f"src-{'-'.join(ids)}"
        src.mkdir()
        for mid in ids:
            shutil.copy(os.path.join(FIXTURES, f"{mid}.json"), src)
        shutil.rmtree(self.out / "wpl")
        build_league.main(str(src), str(self.out / "wpl"), "wpl", {WPL})

    def build_all_cricket(self):
        build_all_cricket.build(FIXTURES, str(self.out / "all"))


@pytest.fixture
def built(tmp_path):
    return Built(tmp_path)


def lines_of(capsys):
    return capsys.readouterr().out.splitlines()


def outcome_line(lines, key):
    return next(line for line in lines if f"({key}): " in line)


def shown(calls):
    """The calls, with the temp folder of a page download or update written `<tmp>` (the autouse fixture checks it
    is outside the upload folder and gone)."""
    return [c[:4] + ["<tmp>"] + c[5:] if c[1:2] == ["metadata"] else c for c in calls]


VERSION = ["--version"]  # asked once, before anything is sent (L3 card, L3.5, ruling 6)


def page(n):
    """The call that reads page n of the owner's list (L3 card, L3.6)."""
    return ["-W", "datasets", "list", "--mine", "--csv", "-p", str(n)]


def page_update(ref):
    """The calls of a page update: the current page read from Kaggle, then ours sent."""
    return [["datasets", "metadata", ref, "-p", "<tmp>"], ["datasets", "metadata", ref, "-p", "<tmp>", "--update"]]


def names(calls):
    """Each call by its subcommand (`--version` for the version call)."""
    return [c[2] if c[0] == "-W" else c[1] if c[0] == "datasets" else c[0] for c in calls]


def our_page(built, key):
    return json.loads((built.out / key / "dataset-metadata.json").read_text(encoding="utf-8"))


def sent_page(built, key, private):
    """Our page as a page update sends it: with the `isPrivate` and the licence the download reported."""
    return {**our_page(built, key), "isPrivate": private, "licenses": KAGGLE_LICENCE}


def created(built, key):
    """A create and the page update that follows it, because create ignores the Sources line and the update
    frequency (L3 card, L3.7)."""
    return [["datasets", "create", "-p", built.folder(key), "-t"]] + waited(built, key) + page_update(built.ref(key))


def waited(built, key, times=1):
    """The `status` calls of the wait for `ready` before a page update (L3 card, L3.8)."""
    return [["-W", "datasets", "status", built.ref(key)]] * times


def test_dry_run_says_new_for_each_and_never_runs_kaggle(built, capsys, monkeypatch):
    """The dry run would upload, use the network, or write the published counts the next run compares with."""
    def refuse(*a, **k):
        raise AssertionError("network used")
    monkeypatch.setattr(socket, "socket", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)
    assert built.run(dry_run=True) is None
    lines = lines_of(capsys)
    for key in ORDER:
        n = len(read_csv(built.out / key / f"{key}_match_info_data.csv"))
        assert f"({key}): new — create it on Kaggle, private, then the page update: not published from here " \
               f"before (matches none → " \
               f"{n:,}, deliveries none → " in outcome_line(lines, key)
    assert [line.split("(")[1].split(")")[0] for line in lines if ": new" in line] == ORDER  # smallest first
    assert "Cricket Complete Dataset (all): not built, skipped (run `make build-all`)" in lines
    assert "Dry run: nothing was sent. `make publish` would send 3 datasets." in lines
    assert not built.published.exists()


def test_dry_run_makes_zero_kaggle_calls_and_needs_no_kaggle(built, kaggle, monkeypatch, capsys):
    """A dry run would fail on a machine without `kaggle`, or would call it."""
    assert built.run(dry_run=True) is None
    assert kaggle.calls() == [] and not built.published.exists()
    monkeypatch.setenv("PATH", str(built.tmp / "nothing-here"))
    assert built.run(dry_run=True) is None
    assert kaggle.calls() == []


def test_new_is_created_private_with_exact_commands_then_its_counts_are_saved(built, kaggle, capsys):
    """A first upload would be made public, convert the files, or the counts would not be saved for the next run."""
    assert built.run() is None
    # the version, then the owner's list read once, before the first create (L3 card, L3.5 rulings 2 and 6; L3.6)
    expected = [VERSION, page(1)] + [c for k in ORDER for c in created(built, k)]
    assert shown(kaggle.calls()) == expected
    assert kaggle.sent() == [sent_page(built, k, True) for k in ORDER]
    assert built.published_files() == sorted(f"{k}.json" for k in ORDER)
    for key in ORDER:
        assert (built.published / f"{key}.json").read_bytes() == built.fresh(key)
        assert OWNER not in (built.published / f"{key}.json").read_text(encoding="utf-8")
    lines = lines_of(capsys)
    assert "WPL Complete Dataset (wpl): done; manifests/wpl.json updated" in lines


def test_on_kaggle_without_a_counts_file_is_refused_and_nothing_is_sent(built, kaggle):
    """A lost counts file would let a shrunk build replace the good data on Kaggle (L3 card, L3.5, ruling 2)."""
    built.rebuild_wpl(["1358937"])  # a shrunk build: nothing here can tell
    kaggle.plan({"list": {"pages": [listing(["dummy-owner/other-dataset"], more=True),
                                     listing(["dummy-owner/wpl-complete-dataset"], more=True)]}})
    message = built.run()
    assert message == "WPL Complete Dataset (wpl): refused — dummy-owner/wpl-complete-dataset is on Kaggle, but " \
                      "manifests/wpl.json is not here: restore manifests/wpl.json from git. Nothing was published."
    # WBBL is smaller and not on Kaggle, but the list is read before the first send, so it was not created either
    assert kaggle.calls() == [VERSION, page(1), page(2), page(3)]
    assert built.published_files() == []


def test_a_dataset_absent_from_every_page_of_the_list_is_created(built, kaggle, capsys):
    """A dataset Kaggle does not have would never be created, as with `status` answering 403 (L3 card, L3.6)."""
    near = ["Dummy-Owner/wpl-complete-dataset", "someone-else/wpl-complete-dataset",
            "dummy-owner/wpl-complete-dataset-2", "dummy-owner/wpl-complete"]  # close is not the same
    kaggle.plan({"list": {"pages": [listing(near[:2], more=True), listing(near[2:], more=True)]}})
    assert built.run(only="wpl") is None
    assert shown(kaggle.calls()) == [VERSION, page(1), page(2), page(3)] + created(built, "wpl")
    assert built.published_files() == ["wpl.json"]
    # the owner's list may name private datasets, so it is not printed (L3.2 review, third look, note 3)
    out = capsys.readouterr().out
    assert not any(ref in out for ref in near) and "A title, with a comma" not in out


ODD = {
    "listing fails": ({"exit": 1, "stdout": AUTH_HELP}, "failed (exit 1) or did not print a list"),
    "403 with exit 0": ({"stdout": STATUS_403}, "failed (exit 0) or did not print a list"),
    "empty output": ({"stdout": ""}, "failed (exit 0) or did not print a list"),
    "a table, not CSV": ({"stdout": "ref  title\n---  -----\ndummy-owner/x  X\n"}, "did not print a list"),
    "header only": ({"stdout": ",".join(LISTED) + "\n"}, "did not print a list"),
    "another header": ({"stdout": "ref,title\ndummy-owner/x,X\n"}, "did not print a list"),
    # seven columns, as kaggle's, but not its names: another command's output, or a changed kaggle
    "a header with other names": ({"stdout": listing(["dummy-owner/x"]).replace("ref,title", "id,name", 1)},
                                  "did not print a list"),
    "a short row": ({"stdout": ",".join(LISTED) + "\ndummy-owner/x,X\n"}, "did not print a list"),
    "a ref with no owner": ({"stdout": listing(["wpl-complete-dataset"])}, "did not print a list"),
    "a warning before the list": ({"stdout": "Warning: Looks like you're using an outdated `kaggle` version\n" +
                                   listing(["dummy-owner/x"])}, "did not print a list"),
    "no datasets but exit 1": ({"stdout": "No datasets found\n", "exit": 1}, "failed (exit 1)"),
    # the no-datasets line with anything else is not kaggle's empty page (L3.2 review, third look, note 2)
    "a warning, then no datasets": ({"stdout": "Warning: Looks like you're using an outdated `kaggle` version\n"
                                               "No datasets found\n"}, "did not print a list"),
    "no datasets, then more": ({"stdout": "No datasets found\nsomething else\n"}, "did not print a list"),
    # a later page that fails or is odd stops the run like the first (L3.2 review, third look, note 1)
    "page 2 fails": ({"pages": [listing(["dummy-owner/x"], more=True), {"exit": 1, "stdout": AUTH_HELP}]},
                     "-p 2` failed (exit 1)"),
    "page 2 is odd": ({"pages": [listing(["dummy-owner/x"], more=True), {"stdout": "ref  title\n"}]},
                      "-p 2` failed (exit 0) or did not print a list"),
    "a page that repeats": ({"pages": [listing(["dummy-owner/x"], more=True)] * 3}, "repeated a dataset"),
}


@pytest.mark.parametrize("case", list(ODD))
def test_a_failed_or_odd_listing_stops_everything(built, kaggle, case):
    """An unread list would be taken as "not on Kaggle", and a dataset already there created or a shrunk one sent
    (L3 card, L3.6)."""
    step, why = ODD[case]
    kaggle.plan({"list": step})
    message = built.run()
    assert why in message and message.endswith("Nothing was published."), message
    assert names(kaggle.calls())[0] == "--version" and set(names(kaggle.calls())[1:]) == {"list"}
    assert built.published_files() == []


def test_a_listing_that_never_ends_stops_everything(built, kaggle, monkeypatch):
    """A list Kaggle keeps paging would be read for ever, or cut short and a dataset on a later page missed."""
    monkeypatch.setattr(publish, "MOST_PAGES", 3)
    kaggle.plan({"list": {"pages": [listing([f"dummy-owner/d{n}"], more=True) for n in range(5)]}})
    assert built.run() == "`kaggle datasets list --mine --csv` had not ended after 3 pages. Nothing was published."
    assert kaggle.calls() == [VERSION, page(1), page(2), page(3)]


def test_the_list_is_read_only_when_a_dataset_is_new(built, kaggle, monkeypatch):
    """Every run would read the owner's whole list even when nothing new is to be created."""
    assert built.run() is None
    kaggle.clear()
    monkeypatch.setitem(kaggle_page.INFO_MEANING, "venue", "Ground, as Cricsheet names it")
    kaggle.plan({"list": {"exit": 1}})  # would stop the run if it were read
    assert built.run() is None
    assert "list" not in names(kaggle.calls())


def test_changed_data_makes_a_new_version_with_a_note(built, kaggle, capsys):
    """New matches or corrected ones would not reach Kaggle, or the version note would say the wrong thing."""
    built.rebuild_wpl(["1358937"])
    assert built.run(only="wpl") is None
    kaggle.clear()
    built.rebuild_wpl(["1358937", "1469306"])
    capsys.readouterr()
    assert built.run(dry_run=True, only="wpl") is None
    assert "WPL Complete Dataset (wpl): changed — a new version, then the page update: 1 new match, up to " \
           "2025-02-24 (matches 1 → 2, deliveries " in outcome_line(lines_of(capsys), "wpl")
    assert built.run(only="wpl") is None
    # the subtitle's counts changed too, and a version does not carry the title: the page follows the version
    assert shown(kaggle.calls()) == [VERSION, ["datasets", "version", "-p", built.folder("wpl"), "-m",
                                                "1 new match, up to 2025-02-24", "-t"]] + \
        waited(built, "wpl") + page_update(built.ref("wpl"))
    assert (built.published / "wpl.json").read_bytes() == built.fresh("wpl")
    # the same matches with a corrected value
    kaggle.clear()
    path = built.out / "wpl" / "wpl_match_info_data.csv"
    path.write_text(path.read_text(encoding="utf-8").replace("Delhi Capitals", "Delhi Capitals XI"), encoding="utf-8")
    capsys.readouterr()
    assert built.run(only="wpl") is None
    # a team name is not on the page, so only the data goes
    assert "(wpl): changed — a new version: corrections to existing matches" in outcome_line(lines_of(capsys), "wpl")
    assert kaggle.calls() == [VERSION, ["datasets", "version", "-p", built.folder("wpl"), "-m",
                                         "corrections to existing matches", "-t"]]


def test_a_page_text_change_alone_updates_the_page_and_makes_no_version(built, kaggle, monkeypatch, capsys):
    """A wording fix would never reach Kaggle, or would cost a whole new data version (L3.1 review, finding 14)."""
    assert built.run() is None
    kaggle.clear()
    capsys.readouterr()
    monkeypatch.setitem(kaggle_page.INFO_MEANING, "venue", "Ground, as Cricsheet names it")
    assert built.run() is None
    assert shown(kaggle.calls()) == [VERSION] + [c for k in ORDER for c in page_update(built.ref(k))]
    assert "WPL Complete Dataset (wpl): page changed — update the page text, no new version, keeping who can see " \
           "it: only the page text differs (matches 2 → 2, " in outcome_line(lines_of(capsys), "wpl")
    for key in ORDER:
        assert (built.published / f"{key}.json").read_bytes() == built.fresh(key)
    # what was sent is our page plus the current `isPrivate`; the page in out/ is left without it
    assert kaggle.sent() == [sent_page(built, k, True) for k in ORDER]
    assert all("isPrivate" not in our_page(built, k) for k in ORDER)


@pytest.mark.parametrize("download, private", [
    (PRIVATE, True),  # what kaggle writes for a private dataset
    (PUBLIC, False),  # and for a public one: no `isPrivate` key
    (downloaded(isPrivate=False), False),
], ids=["private", "public, key left out", "public, false"])
def test_a_page_update_sends_back_who_can_see_the_dataset(built, kaggle, monkeypatch, download, private):
    """A page update would make a private dataset public, or hide a public one (L3 card, Rulings after the build)."""
    assert built.run(only="wpl") is None
    kaggle.clear()
    monkeypatch.setitem(kaggle_page.INFO_MEANING, "venue", "Ground, as Cricsheet names it")
    page_before = json.loads(built.fresh("wpl"))["page_sha256"]
    kaggle.plan({"metadata": {"write": download}})
    assert built.run(only="wpl") is None
    assert shown(kaggle.calls()) == [VERSION] + page_update(built.ref("wpl"))
    assert kaggle.sent() == [sent_page(built, "wpl", private)]
    # the fingerprint is of our page alone, so the value read from Kaggle does not make it look changed again
    assert json.loads(built.fresh("wpl"))["page_sha256"] != page_before
    assert (built.published / "wpl.json").read_bytes() == built.fresh("wpl")
    kaggle.clear()
    assert built.run(only="wpl") is None and kaggle.calls() == []


UNREADABLE = {
    "download fails": ({"exit": 1, "stderr": "403 Client Error: Forbidden\n"}, "the download exited 1"),
    "no file written": ({}, "the downloaded page cannot be read"),
    "no title, no isPrivate": ({"write": json.dumps({"info": {}})}, "the downloaded page has no title"),
    "blank title, no isPrivate": ({"write": json.dumps({"info": {"title": " "}})}, "the downloaded page has no title"),
    "title not text": ({"write": json.dumps({"info": {"title": 5}})}, "the downloaded page has no title"),
    "no title, isPrivate true": ({"write": json.dumps({"info": {"isPrivate": True}})},
                                 "the downloaded page has no title"),
    "isPrivate as text": ({"write": downloaded(isPrivate="true")}, "`isPrivate` is 'true', not true or false"),
    "isPrivate as a number": ({"write": downloaded(isPrivate=1)}, "`isPrivate` is 1, not true or false"),
    # the page must be this dataset's (L3 card, L3.5, notes)
    "another owner": ({"write": downloaded(isPrivate=True, ownerUser="someone-else")},
                      "the downloaded page is for someone-else/wpl-complete-dataset, not "
                      "dummy-owner/wpl-complete-dataset"),
    "another link": ({"write": downloaded(isPrivate=True, datasetSlug="bbl-complete-dataset")},
                     "the downloaded page is for dummy-owner/bbl-complete-dataset, not "
                     "dummy-owner/wpl-complete-dataset"),
    "no owner or link": ({"write": json.dumps({"info": {"title": "x", "isPrivate": True}})},
                         "the downloaded page is for None/None, not dummy-owner/wpl-complete-dataset"),
    "no info": ({"write": json.dumps({"title": "x", "isPrivate": True})}, "the downloaded page has no `info`"),
    "not JSON": ({"write": "{not json"}, "the downloaded page cannot be read"),
    "a list": ({"write": "[]"}, "the downloaded page has no `info`"),
    "written but exit 1": ({"write": PRIVATE, "exit": 1}, "the download exited 1"),
    "public page but exit 1": ({"write": PUBLIC, "exit": 1}, "the download exited 1"),
}


@pytest.mark.parametrize("case", list(UNREADABLE))
def test_an_unreadable_privacy_value_sends_nothing(built, kaggle, monkeypatch, capsys, case):
    """A page update would go out without knowing whether the dataset is private, and could publish it."""
    assert built.run(only="wpl") is None
    before = (built.published / "wpl.json").read_bytes()
    kaggle.clear()
    monkeypatch.setitem(kaggle_page.INFO_MEANING, "venue", "Ground, as Cricsheet names it")
    step, why = UNREADABLE[case]
    kaggle.plan({"metadata": step})
    capsys.readouterr()
    assert "(wpl): the kaggle command failed" in built.run(only="wpl")
    assert shown(kaggle.calls()) == [VERSION] + page_update(built.ref("wpl"))[:1] and kaggle.sent() == []
    assert f"could not read from Kaggle whether {built.ref('wpl')} is private: {why}" in capsys.readouterr().out
    assert (built.published / "wpl.json").read_bytes() == before


@pytest.mark.parametrize("version", [
    {"stdout": "Kaggle CLI 0.0.1\n"},  # another version
    {"stdout": f"Kaggle CLI {pinned()}.1\n"},  # close is not enough
    {"stdout": "", "exit": 2, "stderr": "boom\n"},  # unreadable
    {"stdout": f"Kaggle CLI {pinned()}\n", "exit": 1},  # the right text, but the command failed
])
@pytest.mark.parametrize("download", [PUBLIC, PRIVATE], ids=["public", "private"])
def test_a_page_update_needs_the_pinned_kaggle_version(built, kaggle, monkeypatch, capsys, version, download):
    """The downloaded page would be read by another kaggle version's rules, and a missing value taken as public."""
    assert built.run(only="wpl") is None
    before = (built.published / "wpl.json").read_bytes()
    kaggle.clear()
    monkeypatch.setitem(kaggle_page.INFO_MEANING, "venue", "Ground, as Cricsheet names it")
    kaggle.plan({"--version": version, "metadata": {"write": download}})
    message = built.run(only="wpl")
    assert message.startswith(f"publishing needs kaggle {pinned()} (requirements-publish.txt)")
    assert message.endswith("Nothing was published.")
    assert kaggle.calls() == [VERSION] and kaggle.sent() == []  # not even the download
    assert (built.published / "wpl.json").read_bytes() == before


@pytest.mark.parametrize("version", [{"stdout": "Kaggle CLI 0.0.1\n"}, {"stdout": "", "exit": 1}])
def test_every_send_needs_the_pinned_kaggle_version(built, kaggle, version):
    """A create or a version would run under a kaggle whose output this script was not checked against (L3 card,
    L3.5, ruling 6)."""
    kaggle.plan({"--version": version})
    assert "Nothing was published." in built.run()
    assert kaggle.calls() == [VERSION] and built.published_files() == []
    built.rebuild_wpl(["1358937"])
    kaggle.plan({})
    assert built.run(only="wpl") is None
    kaggle.clear()
    built.rebuild_wpl(["1358937", "1469306"])
    kaggle.plan({"--version": version})
    assert "Nothing was published." in built.run(only="wpl")
    assert kaggle.calls() == [VERSION]


def test_the_pinned_version_is_read_from_requirements_publish(built, kaggle, monkeypatch, tmp_path, capsys):
    """The version check would rest on a number copied into the script, and drift from the real pin."""
    assert built.run(only="wpl") is None
    kaggle.clear()
    monkeypatch.setitem(kaggle_page.INFO_MEANING, "venue", "Ground, as Cricsheet names it")
    pins = tmp_path / "requirements-publish.txt"
    pins.write_text("# a comment\nkaggle==9.8.7\nsix==1.0\n", encoding="utf-8")
    monkeypatch.setattr(publish, "PINS", str(pins))
    kaggle.plan({"--version": {"stdout": "Kaggle CLI 9.8.7\n"}, "metadata": {"write": PUBLIC}})
    assert built.run(only="wpl") is None
    assert kaggle.sent() == [sent_page(built, "wpl", False)]
    for text in ("six==1.0\n", "kaggle==1\nkaggle==2\n", "kaggle==\n"):
        kaggle.clear()
        monkeypatch.setitem(kaggle_page.INFO_MEANING, "venue", f"Ground {text!r}")
        pins.write_text(text, encoding="utf-8")
        assert built.run(only="wpl") == "requirements-publish.txt has no single kaggle pin. Nothing was published."
        assert kaggle.calls() == [] and kaggle.sent() == []
    monkeypatch.setattr(publish, "PINS", str(tmp_path / "missing.txt"))
    assert built.run(only="wpl") == "requirements-publish.txt has no single kaggle pin. Nothing was published."


def test_a_failed_page_update_after_a_version_leaves_only_the_page_to_retry(built, kaggle, capsys):
    """The new data would be sent again next run, or the page would never be retried (Rulings after the build)."""
    built.rebuild_wpl(["1358937"])
    assert built.run(only="wpl") is None
    old = json.loads((built.published / "wpl.json").read_text(encoding="utf-8"))
    kaggle.clear()
    built.rebuild_wpl(["1358937", "1469306"])
    kaggle.plan({"metadata --update": {"exit": 1}})
    message = built.run(only="wpl")
    assert "WPL Complete Dataset (wpl): the new version was sent, but the page update failed. manifests/wpl.json " \
           "now holds the new data with the old page fingerprint, so the next run sends only the page." in message
    assert shown(kaggle.calls()) == [VERSION, ["datasets", "version", "-p", built.folder("wpl"), "-m",
                                                "1 new match, up to 2025-02-24", "-t"]] + \
        waited(built, "wpl") + page_update(built.ref("wpl"))
    saved = json.loads((built.published / "wpl.json").read_text(encoding="utf-8"))
    fresh = json.loads(built.fresh("wpl"))
    assert saved == {**fresh, "page_sha256": old["page_sha256"]} and fresh["page_sha256"] != old["page_sha256"]
    # the next run sends the page alone
    kaggle.clear()
    kaggle.plan({})
    capsys.readouterr()
    assert built.run(only="wpl") is None
    assert "(wpl): page changed" in outcome_line(lines_of(capsys), "wpl")
    assert shown(kaggle.calls()) == [VERSION] + page_update(built.ref("wpl"))
    assert (built.published / "wpl.json").read_bytes() == built.fresh("wpl")


def test_a_change_line_sent_in_a_version_whose_page_update_failed_is_not_announced_again(built, kaggle):
    """The next version would repeat a change line that Kaggle's version history already shows (L5.4 review, ruling
    6): the counts file saved after the version keeps `changes`."""
    built.rebuild_wpl(["1358937"])
    assert built.run(only="wpl") is None
    kaggle.clear()
    entries = {k: v for k, v in real_datasets().items() if k in KEYS}
    entries["wpl"] = {**entries["wpl"], "changes": ["3 Dec 2026: a first change."]}
    write_toml(built.toml, entries)
    built.rebuild_wpl(["1358937", "1469306"])
    kaggle.plan({"metadata --update": {"exit": 1}})
    assert "the new version was sent, but the page update failed" in built.run(only="wpl")
    assert ["datasets", "version", "-p", built.folder("wpl"), "-m",
            "3 Dec 2026: a first change.\n1 new match, up to 2025-02-24", "-t"] in kaggle.calls()
    assert json.loads((built.published / "wpl.json").read_text(encoding="utf-8"))["changes"] == 1
    # the next run has corrected data too: a new version, whose note does not repeat the line, then the page
    kaggle.clear()
    kaggle.plan({})
    path = built.out / "wpl" / "wpl_match_info_data.csv"
    path.write_text(path.read_text(encoding="utf-8").replace("Delhi Capitals", "Delhi Capitals XI"), encoding="utf-8")
    assert built.run(only="wpl") is None
    assert shown(kaggle.calls()) == [VERSION, ["datasets", "version", "-p", built.folder("wpl"), "-m",
                                                "corrections to existing matches", "-t"]] + \
        waited(built, "wpl") + page_update(built.ref("wpl"))
    assert (built.published / "wpl.json").read_bytes() == built.fresh("wpl")


def test_a_hand_edited_change_count_stops_the_run_before_anything_is_sent(built, kaggle, capsys):
    """A wrong `changes` in a published counts file would end the weekly run in a traceback (L5.4 review, ruling 1)."""
    assert built.run(only="wpl") is None
    path = built.published / "wpl.json"
    path.write_text(json.dumps({**json.loads(path.read_text(encoding="utf-8")), "changes": "1"}), encoding="utf-8")
    before = path.read_bytes()
    kaggle.clear()
    capsys.readouterr()
    assert built.run(only="wpl") == "Nothing was published."
    assert "(wpl): refused — nothing is published: the published counts file's `changes` is not a whole number" in \
        outcome_line(lines_of(capsys), "wpl")
    assert kaggle.calls() == [] and path.read_bytes() == before


@pytest.mark.parametrize("update", [{"write": downloaded()}, {"write": json.dumps({"info": {}})}])
def test_a_page_update_that_cannot_be_sent_after_a_version_leaves_the_page_to_retry(built, kaggle, update):
    """A version whose page could not be sent safely, or that Kaggle did not confirm, would be saved as done."""
    built.rebuild_wpl(["1358937"])
    assert built.run(only="wpl") is None
    old = json.loads((built.published / "wpl.json").read_text(encoding="utf-8"))
    kaggle.clear()
    built.rebuild_wpl(["1358937", "1469306"])
    if "{}" in update["write"]:
        kaggle.plan({"metadata": update})  # no title: nothing is sent
    else:
        kaggle.plan({"metadata": update, "metadata --update": {"stdout": "updating dataset metadata\n"}})
    assert "the page update failed" in built.run(only="wpl")
    saved = json.loads((built.published / "wpl.json").read_text(encoding="utf-8"))
    assert saved == {**json.loads(built.fresh("wpl")), "page_sha256": old["page_sha256"]}


def test_unchanged_is_skipped(built, kaggle, capsys):
    """Every run would upload every dataset again."""
    assert built.run() is None
    kaggle.clear()
    capsys.readouterr()
    assert built.run() is None
    assert kaggle.calls() == []
    lines = lines_of(capsys)
    assert "WPL Complete Dataset (wpl): unchanged — skip: the same data and page as published (matches 2 → 2, " \
           "deliveries " in outcome_line(lines, "wpl")
    assert "Nothing to publish." in lines


def test_a_shrunk_dataset_is_refused_and_nothing_is_sent(built, kaggle, capsys):
    """A broken download with fewer matches would replace the good dataset on Kaggle (docs/DESIGN.md, check 1)."""
    assert built.run() is None
    before = {k: (built.published / f"{k}.json").read_bytes() for k in ORDER}
    kaggle.clear()
    built.rebuild_wpl(["1358937"])
    for dry in (True, False):
        capsys.readouterr()
        assert built.run(dry_run=dry) == "Nothing was published."
        assert "WPL Complete Dataset (wpl): refused — nothing is published: 1 published match is missing: 1469306 " \
               "(matches 2 → 1, " in outcome_line(lines_of(capsys), "wpl")
    assert kaggle.calls() == []
    assert {k: (built.published / f"{k}.json").read_bytes() for k in ORDER} == before


def test_a_match_swapped_for_another_is_refused_though_the_count_and_deliveries_grow(built, kaggle, capsys):
    """One lost match and one gained would keep the count and pass as "corrections" (review finding 3, mutation 14)."""
    built.rebuild_wpl(["1358937"])
    assert built.run(only="wpl") is None
    before = (built.published / "wpl.json").read_bytes()
    kaggle.clear()
    built.rebuild_wpl(["1469306"])  # another WPL match, with more deliveries
    capsys.readouterr()
    assert built.run(only="wpl") == "Nothing was published."
    fresh, published = json.loads(built.fresh("wpl")), json.loads(before)
    assert fresh["matches"] == published["matches"] and fresh["deliveries"] > published["deliveries"]
    assert "(wpl): refused — nothing is published: 1 published match is missing: 1358937 (matches 1 → 1, " in \
        outcome_line(lines_of(capsys), "wpl")
    assert kaggle.calls() == [] and (built.published / "wpl.json").read_bytes() == before


def test_the_refusal_names_up_to_ten_missing_matches():
    """A refusal would not say which matches went missing, or would list thousands."""
    published = {"match_ids": [f"{n:03}" for n in range(25)], "matches": 25}
    fresh = {"match_ids": ["000", "024"], "matches": 2}
    assert publish.decide(fresh, published)[:3] == (
        "refused", "nothing is published",
        "23 published matches are missing: 001, 002, 003, 004, 005, 006, 007, 008, 009, 010 and 13 more")
    grown = {"match_ids": ["001", "002"], "matches": 2, "files_sha256": "a", "page_sha256": "p", "last_date": "d"}
    assert publish.decide(grown, {"match_ids": ["002"], "matches": 1, "files_sha256": "b", "page_sha256": "p"}) == \
        ("changed", "a new version", "1 new match, up to d", "1 new match, up to d")


def test_a_published_counts_file_without_its_match_list_is_refused(built, kaggle, capsys):
    """A counts file from before the id list would let any shrink through."""
    assert built.run(only="wpl") is None
    path = built.published / "wpl.json"
    path.write_text(json.dumps({k: v for k, v in json.loads(path.read_text()).items() if k != "match_ids"}))
    kaggle.clear()
    capsys.readouterr()
    assert built.run(only="wpl") == "Nothing was published."
    assert "(wpl): refused — nothing is published: the published counts file has no `match_ids` list" in \
        outcome_line(lines_of(capsys), "wpl")
    assert kaggle.calls() == []


def test_a_shrunk_dataset_blocks_the_others_even_when_they_changed(built, kaggle, monkeypatch):
    """One dataset that shrank would still let the rest of a bad run go out (docs/DESIGN.md: stop, publish nothing)."""
    assert built.run() is None
    kaggle.clear()
    built.rebuild_wpl(["1358937"])
    monkeypatch.setitem(kaggle_page.INFO_MEANING, "venue", "Ground, as Cricsheet names it")
    assert built.run() == "Nothing was published."
    assert kaggle.calls() == []


@pytest.mark.parametrize("stray", [".DS_Store", "wpl_match_info_data.csv.tmp", "notes.txt", "notes.json",
                                   "datapackage.json"])
def test_a_stray_file_in_the_upload_folder_is_refused_not_deleted(built, kaggle, capsys, stray):
    """Kaggle would publish a Finder or temp file as data, with no description (L3.1 review, finding 11)."""
    (built.out / "wpl" / stray).write_text("x", encoding="utf-8")
    for dry in (True, False):
        assert built.run(dry_run=dry) == "Nothing was published."
        line = outcome_line(lines_of(capsys), "wpl")
        assert f"(wpl): refused — nothing is published: the upload folder holds files that are not on the page: " \
               f"{stray} (move them out)" in line
    assert (built.out / "wpl" / stray).read_text(encoding="utf-8") == "x"
    assert kaggle.calls() == [] and built.published_files() == []


def test_a_stray_folder_in_the_upload_folder_is_refused(built, kaggle):
    """A folder inside the dataset's folder would be uploaded or zipped as data."""
    (built.out / "bbl" / "old").mkdir()
    assert built.run() == "Nothing was published."
    assert kaggle.calls() == []


def test_a_failed_check_is_refused_and_nothing_is_sent(built, kaggle, capsys):
    """A build with a duplicate match would be published (docs/DESIGN.md, check 3)."""
    path = built.out / "bbl" / "bbl_match_info_data.csv"
    rows = read_csv(path)
    write_csv(path, list(rows[0]), rows + [rows[0]])
    for dry in (True, False):
        assert built.run(dry_run=dry) == "Nothing was published."
        lines = lines_of(capsys)
        assert f"BBL Complete Dataset (bbl): refused — the quality check failed: duplicate match " \
               f"{rows[0]['match_id']}" in lines
        assert "WPL Complete Dataset (wpl): held back — its check passed, but nothing is published while any " \
               "dataset fails" in lines
    assert kaggle.calls() == [] and built.published_files() == []


def test_missing_parquet_files_for_all_cricket_are_refused(built, kaggle, capsys):
    """The all-cricket dataset would go out without its Parquet files, which `make check` alone allows."""
    built.build_all_cricket()
    assert check_built.check_all(built.folder("all"))[0] == []  # plain `make check` passes without them
    for dry in (True, False):
        assert built.run(dry_run=dry) == "Nothing was published."
        line = outcome_line(lines_of(capsys), "all")
        assert line.startswith("Cricket Complete Dataset (all): refused — the quality check failed: no Parquet twin "
                               "for all_")
        assert "(run `make parquet`)" in line
    assert kaggle.calls() == [] and built.published_files() == []


@pytest.fixture
def with_parquet(built):
    pytest.importorskip("duckdb", reason="DuckDB is not installed (python3 -m pip install -r requirements.txt)")
    import to_parquet
    built.build_all_cricket()
    to_parquet.main(built.folder("all"))
    return built


def test_all_cricket_goes_last_and_a_stale_parquet_file_is_refused(with_parquet, kaggle, capsys):
    """The 2 GB dataset would go before the small ones, or Parquet files from an older build would be published."""
    built = with_parquet
    assert built.run() is None
    assert [c[3] for c in kaggle.calls() if names([c]) == ["create"]] == [built.folder(k) for k in ORDER + ["all"]]
    kaggle.clear()
    path = built.out / "all" / "all_match_info_data.csv"
    path.write_text(path.read_text(encoding="utf-8").replace("Delhi Capitals", "Delhi Capitals XI"), encoding="utf-8")
    capsys.readouterr()
    assert built.run() == "Nothing was published."
    line = outcome_line(lines_of(capsys), "all")
    assert "(all): refused — the quality check failed: all_match_info_data.parquet: column " in line
    assert kaggle.calls() == []


def test_a_failed_upload_stops_the_run_and_leaves_the_counts_unchanged(built, kaggle):
    """A dataset Kaggle never got would be marked published, so the next run would skip it."""
    kaggle.plan({"create": {"exit": 1, "stderr": "upload failed\n"}})
    message = built.run()
    assert "WBBL Complete Dataset (wbbl): the kaggle command failed. Stopped here; manifests/wbbl.json is unchanged" \
        in message
    assert kaggle.calls() == [VERSION, page(1), ["datasets", "create", "-p", built.folder("wbbl"), "-t"]]
    assert built.published_files() == []


def test_a_later_failure_keeps_the_counts_of_what_was_sent_before_it(built, kaggle):
    """The first dataset's counts would be lost, or the third dataset sent after the second failed."""
    kaggle.plan({"create": {"exit": 1, "when": os.path.join("out", "wpl")}})
    assert "(wpl): the kaggle command failed" in built.run()
    assert names(kaggle.calls()) == ["--version", "list", "create", "status", "metadata", "metadata", "create"]
    assert built.published_files() == ["wbbl.json"]


@pytest.mark.parametrize("step, printed", [
    ("create", "Dataset creation error: x\n"),
    ("create", "Your public Dataset is being created. Please check progress at https://www.kaggle.com/x\n"),
    ("create", ""),
    ("version", "Dataset version creation error: x\n"),
    # kaggle 2.2.5 prints this and never looks at the status (kaggle_api_extended.py:5956; review finding 4)
    ("version", "The following are not valid tags and could not be added to the dataset: ['x']\n"),
    ("version", ""),
])
def test_only_kaggles_success_line_means_it_was_taken(built, kaggle, step, printed):
    """kaggle can exit 0 after Kaggle turned an upload down; the dataset would be marked published (L3 card, L3.5,
    ruling 4). A create that says "public" is not taken as a success either."""
    before = None
    if step == "version":
        assert built.run(only="wpl") is None
        before = (built.published / "wpl.json").read_bytes()
        kaggle.clear()
        path = built.out / "wpl" / "wpl_match_info_data.csv"
        path.write_text(path.read_text(encoding="utf-8").replace("Delhi Capitals", "Delhi Capitals XI"),
                        encoding="utf-8")
    kaggle.plan({step: {"exit": 0, "stdout": printed}})
    assert "(wpl): the kaggle command failed" in built.run(only="wpl")
    assert kaggle.calls()[-1][1] == step
    if before is None:
        assert built.published_files() == []
    else:
        assert (built.published / "wpl.json").read_bytes() == before


def test_a_failed_page_update_leaves_the_counts_unchanged(built, kaggle, monkeypatch):
    """A page Kaggle refused would be marked as sent and never tried again."""
    assert built.run(only="wpl") is None
    before = (built.published / "wpl.json").read_bytes()
    kaggle.clear()
    monkeypatch.setitem(kaggle_page.INFO_MEANING, "venue", "Ground, as Cricsheet names it")
    kaggle.plan({"metadata --update": {"exit": 1}})
    assert "(wpl): the kaggle command failed" in built.run(only="wpl")
    assert (built.published / "wpl.json").read_bytes() == before
    assert shown(kaggle.calls()) == [VERSION] + page_update(built.ref("wpl"))
    # exit 0 without kaggle's "successfully updated" line is a failure too (L3 card, L3.5, ruling 4)
    kaggle.clear()
    kaggle.plan({"metadata --update": {"stdout": "updating dataset metadata\n"}})
    assert "(wpl): the kaggle command failed" in built.run(only="wpl")
    assert (built.published / "wpl.json").read_bytes() == before


def test_one_dataset_with_its_key(built, kaggle, capsys):
    """`make publish DATASET=wpl` would send the others too."""
    assert built.run(only="wpl") is None
    assert names(kaggle.calls()) == ["--version", "list", "create", "status", "metadata", "metadata"]
    assert built.published_files() == ["wpl.json"]
    assert built.run(only="nope").startswith("unknown dataset 'nope'")


def test_naming_one_dataset_that_is_not_built_fails(built, kaggle):
    """`make publish DATASET=all` with nothing built would look like a run with nothing to do (L3 card, L3.5)."""
    for dry in (True, False):
        assert built.run(dry_run=dry, only="all") == "Cricket Complete Dataset (all): not built (run `make build-all`)"
    assert kaggle.calls() == []


def test_kaggle_never_gets_the_settings_that_print_the_sign_in_token(built, kaggle, monkeypatch):
    """With VERBOSE set, kaggle prints every request with its sign-in header, and this script echoes it (L3.5)."""
    monkeypatch.setenv("VERBOSE", "1")
    monkeypatch.setenv("VERBOSE_OUTPUT", "yes")
    assert built.run() is None
    assert len(kaggle.envs()) == len(kaggle.calls()) == 14 and all(e == [] for e in kaggle.envs())
    assert os.environ["VERBOSE"] == "1"  # only kaggle's copy of the environment loses them


def test_without_kaggle_installed_the_run_says_how_to_install_it(built, kaggle, monkeypatch):
    """The owner would get a traceback instead of what to install."""
    monkeypatch.setenv("PATH", str(built.tmp / "nothing-here"))
    message = built.run()
    assert "The `kaggle` command is not installed" in message and "requirements-publish.txt" in message
    assert built.published_files() == []


def test_the_owner_name_must_be_set_and_never_reaches_the_published_counts(built, kaggle, monkeypatch):
    """The counts files committed to this public repo would hold the owner's name, or a run would have no owner."""
    monkeypatch.delenv("KAGGLE_USERNAME")
    assert "KAGGLE_USERNAME is not set" in built.run()
    assert kaggle.calls() == []
    monkeypatch.setenv("KAGGLE_USERNAME", OWNER)
    assert built.run() is None
    for name in built.published_files():
        assert OWNER not in (built.published / name).read_text(encoding="utf-8")


def test_the_script_has_no_way_to_make_public_delete_or_handle_credentials():
    """A later edit could slip in a public upload, a deletion, a shell, or read the Kaggle key."""
    with open(os.path.join(ROOT, "publish.py"), encoding="utf-8") as fh:
        src = fh.read()
    for flag in ("-u", "--public", "-d", "--delete-old-versions"):
        assert f'"{flag}"' not in src and f"'{flag}'" not in src, flag
    # kaggle gets a copy of this environment, without the two settings that print the token, and nothing else
    assert src.count("env=") == 1 and "env=quiet" in src and 'LOUD = ("VERBOSE", "VERBOSE_OUTPUT")' in src
    for word in ('"delete"', "'delete'", "shell=True", "os.system", "os.popen", "KAGGLE_KEY",
                 "KAGGLE_API_TOKEN", "kaggle.json", "access_token", "/.kaggle", '".kaggle', "import kaggle\n",
                 "import requests", "urllib", "http.client", "socket"):
        assert word not in src, word
    assert '"create", "-p", folder, "-t"]' in src and '"version", "-p", folder, "-m", note, "-t"]' in src
    # existence is read from the owner's list, never from `status` (L3 card, L3.6)
    # `status` is asked only to wait for `ready`, never to decide whether a dataset exists (L3 card, L3.6, L3.8)
    assert src.count('"status"') == 1 and '["-W", "datasets", "status", ref]' in src
    assert '["-W", "datasets", "list", "--mine", "--csv", "-p", str(page)]' in src


def test_kagglesdk_is_pinned_beside_kaggle():
    """A newer kagglesdk could change how the downloaded page is written, and a private dataset be read as public
    (L3 card, L3.5, ruling 1)."""
    with open(os.path.join(ROOT, "requirements-publish.txt"), encoding="utf-8") as fh:
        pins = [line.strip() for line in fh if line.strip() and not line.startswith("#")]
    names = [p.split("==")[0] for p in pins]
    assert names.count("kaggle") == 1 and names.count("kagglesdk") == 1, pins
    assert all("==" in p and p.split("==")[1] for p in pins), pins  # every line an exact version


def test_the_version_note_counts_new_matches_from_the_id_lists():
    """A counts file whose total was edited by hand would give a wrong "N new matches" note (L3.6 leftovers)."""
    published = {"match_ids": ["a", "b"], "matches": 5, "files_sha256": "old", "page_sha256": "p"}  # total edited
    fresh = {"match_ids": ["a", "b", "c"], "matches": 3, "files_sha256": "new", "page_sha256": "p", "last_date": "d"}
    assert publish.decide(fresh, published)[2] == "1 new match, up to d"
    assert publish.decide({**fresh, "match_ids": ["a", "b"]}, published)[2] == "corrections to existing matches"


# --- L5.4: the version note starts with the change lines no version has carried yet ---

LINES = ["1 Jan 2026: the first change.", "2 Feb 2026: the second change.", "3 Mar 2026: the third change."]
SENT = {"match_ids": ["a"], "matches": 1, "files_sha256": "old", "page_sha256": "p"}
NEXT = {"match_ids": ["a", "b"], "matches": 2, "files_sha256": "new", "page_sha256": "q", "last_date": "d"}


def test_the_version_note_starts_with_the_new_change_lines_oldest_first():
    """Kaggle's version history would not say what changed in a version that can break someone's code."""
    assert publish.decide({**NEXT, "changes": 3}, {**SENT, "changes": 1}, LINES) == (
        "changed", "a new version, then the page update", "1 new match, up to d",
        "2 Feb 2026: the second change.\n3 Mar 2026: the third change.\n1 new match, up to d")


def test_the_version_note_is_as_before_when_no_change_line_is_new():
    """A change already announced would be repeated in every later version's note."""
    for published, fresh in (({**SENT, "changes": 3}, {**NEXT, "changes": 3}), (SENT, NEXT)):
        assert publish.decide(fresh, published, LINES)[2:] == ("1 new match, up to d", "1 new match, up to d")
    assert publish.decide(NEXT, SENT)[3] == "1 new match, up to d"


def test_a_published_counts_file_without_the_field_has_announced_no_change_line():
    """The first version after a dataset was adopted, or after its first change line, would not carry the line."""
    assert publish.decide({**NEXT, "changes": 2}, SENT, LINES[:2])[3] == \
        "1 Jan 2026: the first change.\n2 Feb 2026: the second change.\n1 new match, up to d"


def test_a_version_note_longer_than_kaggle_takes_is_cut_at_a_word():
    """A long change line would make the version fail, be cut in the middle of a word, or push "N new matches" out of
    the note (L5.4 review, ruling 3: the change lines are cut, the command's own note is kept whole)."""
    tail = "\n1 new match, up to d"
    lines = [f"{n} Dec 2026: " + " ".join(["a reasonably long word list"] * 20) + "." for n in range(1, 4)]
    full = "\n".join(lines)
    note = publish.decide({**NEXT, "changes": 3}, SENT, lines)[3]
    assert note.endswith("…" + tail) and publish.NOTE_MOST >= len(note) > publish.NOTE_MOST - 15
    kept = note[:-len("…" + tail)]
    assert full.startswith(kept) and full[len(kept)] in " \n" and not kept.endswith(" ")
    just = "x" * (publish.NOTE_MOST - len(tail))
    assert publish.decide({**NEXT, "changes": 1}, SENT, [just])[3] == just + tail  # exactly the limit: not cut
    assert publish.decide({**NEXT, "changes": 1}, SENT, [just + "x"])[3] == "x" * (len(just) - 1) + "…" + tail
    word = "y" * publish.NOTE_MOST  # no space to cut at: cut in the word, still within the limit
    assert publish.decide({**NEXT, "changes": 1}, SENT, [word])[3] == "y" * (len(just) - 1) + "…" + tail


@pytest.mark.parametrize("value", ["1", 1.0, 1.5, [1], None, True, False, -1])
def test_a_published_change_count_that_is_not_a_whole_number_is_refused(value):
    """A hand edit would end the run in a traceback, or announce the wrong lines again (L5.4 review, ruling 1)."""
    assert publish.decide({**NEXT, "changes": 1}, {**SENT, "changes": value}, LINES[:1]) == (
        "refused", "nothing is published", "the published counts file's `changes` is not a whole number of zero or "
        "more: write the number of change lines, as `make pages` does", None)
    assert publish.decide({**NEXT, "changes": 1}, {**SENT, "changes": 0}, LINES[:1])[0] == "changed"  # 0 is fine


def test_a_page_change_alone_sends_no_version_note_though_a_change_line_is_new():
    """A new change line alone would make a data version with nothing new in it; the page update carries the line."""
    assert publish.decide({**SENT, "page_sha256": "q", "changes": 1}, SENT, LINES[:1]) == \
        ("page changed", "update the page text, no new version, keeping who can see it", "only the page text differs",
         None)


def test_a_new_version_sends_the_entrys_new_change_lines_as_its_note(built, kaggle):
    """The lines in datasets.toml would never reach the version note that `kaggle datasets version` sends."""
    built.rebuild_wpl(["1358937"])
    assert built.run(only="wpl") is None
    kaggle.clear()
    entries = {k: v for k, v in real_datasets().items() if k in KEYS}
    entries["wpl"] = {**entries["wpl"], "changes": ["3 Dec 2026: a first change."]}
    write_toml(built.toml, entries)
    built.rebuild_wpl(["1358937", "1469306"])
    assert built.run(only="wpl") is None
    assert shown(kaggle.calls()) == [VERSION, ["datasets", "version", "-p", built.folder("wpl"), "-m",
                                                "3 Dec 2026: a first change.\n1 new match, up to 2025-02-24", "-t"]] + \
        waited(built, "wpl") + page_update(built.ref("wpl"))
    assert json.loads((built.published / "wpl.json").read_text(encoding="utf-8"))["changes"] == 1
    # a second line and the same data: only the page goes, and it carries the line
    kaggle.clear()
    entries["wpl"]["changes"].append("4 Dec 2026: a second change.")
    write_toml(built.toml, entries)
    assert built.run(only="wpl") is None
    assert shown(kaggle.calls()) == [VERSION] + page_update(built.ref("wpl"))
    assert "* 4 Dec 2026: a second change.\n* 3 Dec 2026: a first change." in kaggle.sent()[-1]["description"]
    assert json.loads((built.published / "wpl.json").read_text(encoding="utf-8"))["changes"] == 2


def test_numbers_for_ids_in_a_hand_edited_counts_file_get_a_plain_message(built, kaggle, capsys):
    """A hand-edited counts file with ids written as numbers would stop the run with a traceback (L3.6 leftovers)."""
    assert built.run(only="wpl") is None
    path = built.published / "wpl.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    path.write_text(json.dumps({**data, "match_ids": [int(i) for i in data["match_ids"]]}), encoding="utf-8")
    kaggle.clear()
    capsys.readouterr()
    assert built.run(only="wpl") == "Nothing was published."
    assert "(wpl): refused — nothing is published: the published counts file's `match_ids` holds something that is " \
           "not text: write every id in quotes, as `make pages` does" in outcome_line(lines_of(capsys), "wpl")
    assert kaggle.calls() == []


# --- L3.7: what the first real upload showed ---

def test_a_page_update_sends_the_licence_as_kaggles_download_reports_it(built, kaggle, monkeypatch):
    """Kaggle refuses a page update with our licence name, so no page would ever be updated (L3 card, L3.7)."""
    assert built.run(only="wpl") is None
    kaggle.clear()
    monkeypatch.setitem(kaggle_page.INFO_MEANING, "venue", "Ground, as Cricsheet names it")
    assert built.run(only="wpl") is None
    page = kaggle.sent()[0]
    assert page["licenses"] == KAGGLE_LICENCE and our_page(built, "wpl")["licenses"] == [{"name": "ODC-BY-1.0"}]
    assert page["userSpecifiedSources"] == kaggle_page.SOURCES and page["expectedUpdateFrequency"] == "weekly"
    # another spelling reported by the download is sent as it is, not ours
    other = [{"name": "Some Other Spelling"}]
    kaggle.clear()
    monkeypatch.setitem(kaggle_page.INFO_MEANING, "venue", "Ground, as Cricsheet writes it")
    kaggle.plan({"metadata": {"write": downloaded(isPrivate=True, licenses=other)}, "accepted licence": other})
    assert built.run(only="wpl") is None
    assert kaggle.sent()[0]["licenses"] == other


@pytest.mark.parametrize("licences", [None, [], [{}], [{"name": ""}], [{"name": 5}], "ODC-By", [{"name": "x"}, "y"]],
                         ids=["missing", "empty", "no name", "blank name", "number", "text", "one not a dict"])
def test_a_downloaded_page_with_no_licence_sends_nothing(built, kaggle, monkeypatch, capsys, licences):
    """A page update would go out with a licence Kaggle refuses, or with none (L3 card, L3.7)."""
    assert built.run(only="wpl") is None
    before = (built.published / "wpl.json").read_bytes()
    kaggle.clear()
    monkeypatch.setitem(kaggle_page.INFO_MEANING, "venue", "Ground, as Cricsheet names it")
    info = json.loads(PRIVATE)["info"]
    if licences is None:
        del info["licenses"]
    else:
        info["licenses"] = licences
    kaggle.plan({"metadata": {"write": json.dumps({"info": info})}})
    capsys.readouterr()
    assert "(wpl): the kaggle command failed" in built.run(only="wpl")
    assert f"the downloaded page of {built.ref('wpl')} has no licence, so the page was not sent" in \
        capsys.readouterr().out
    assert kaggle.sent() == [] and (built.published / "wpl.json").read_bytes() == before


def test_kaggles_refusal_of_a_licence_stops_the_run_and_keeps_the_old_page_fingerprint(built, kaggle):
    """A page Kaggle refused (`You've specified an invalid license`) would be marked as sent (L3 card, L3.7)."""
    built.rebuild_wpl(["1358937"])
    assert built.run(only="wpl") is None
    old = json.loads((built.published / "wpl.json").read_text(encoding="utf-8"))
    kaggle.clear()
    built.rebuild_wpl(["1358937", "1469306"])
    ours = [{"name": "ODC-BY-1.0"}]  # a download that reported our short name: Kaggle's update refuses it
    kaggle.plan({"metadata": {"write": downloaded(isPrivate=True, licenses=ours)}})
    assert "the new version was sent, but the page update failed" in built.run(only="wpl")
    saved = json.loads((built.published / "wpl.json").read_text(encoding="utf-8"))
    assert saved == {**json.loads(built.fresh("wpl")), "page_sha256": old["page_sha256"]}


def test_a_create_is_followed_by_the_page_update_and_a_failed_one_is_retried_alone(built, kaggle, capsys):
    """The Sources line and the weekly update frequency would never reach Kaggle, which create ignores, or a create
    whose page failed would be sent again (L3 card, L3.7)."""
    kaggle.plan({"metadata --update": {"exit": 1}})
    message = built.run(only="wpl")
    assert message == "WPL Complete Dataset (wpl): the dataset was created, but the page update failed. " \
                      "manifests/wpl.json now holds the new data with no page fingerprint, so the next run sends " \
                      "only the page. Stopped here; the datasets after it were not sent."
    assert shown(kaggle.calls()) == [VERSION, page(1)] + created(built, "wpl")
    saved = json.loads((built.published / "wpl.json").read_text(encoding="utf-8"))
    assert saved == {k: v for k, v in json.loads(built.fresh("wpl")).items() if k != "page_sha256"}
    kaggle.clear()
    kaggle.plan({})
    capsys.readouterr()
    assert built.run(only="wpl") is None
    assert "(wpl): page changed" in outcome_line(lines_of(capsys), "wpl")
    assert shown(kaggle.calls()) == [VERSION] + page_update(built.ref("wpl"))  # no list, no second create
    assert (built.published / "wpl.json").read_bytes() == built.fresh("wpl")


def test_a_page_changed_run_updates_the_page_once(built, kaggle, monkeypatch):
    """A page-only change would be sent twice: once as the change and once as the follow-up of a send."""
    assert built.run(only="wpl") is None
    kaggle.clear()
    monkeypatch.setitem(kaggle_page.INFO_MEANING, "venue", "Ground, as Cricsheet names it")
    assert built.run(only="wpl") is None
    assert names(kaggle.calls()) == ["--version", "metadata", "metadata"] and len(kaggle.sent()) == 1


# --- L3.7, from the fourth look ---

@pytest.mark.parametrize("cut", [KeyboardInterrupt, RuntimeError], ids=["Ctrl-C", "a crash"])
def test_the_counts_file_is_written_as_soon_as_kaggle_confirms_a_create(built, kaggle, monkeypatch, cut):
    """A run cut off between the create and its page update would leave a dataset on Kaggle with no counts file,
    which every later run refuses (L3.2 review, fourth look, finding 1)."""
    real, seen = publish.update_page, []

    def cut_off(*args, **kwargs):
        seen.append(json.loads((built.published / "wpl.json").read_text(encoding="utf-8")))
        raise cut("cut off")
    monkeypatch.setattr(publish, "update_page", cut_off)
    with pytest.raises(cut):
        built.run(only="wpl")
    without_page = {k: v for k, v in json.loads(built.fresh("wpl")).items() if k != "page_sha256"}
    assert seen == [without_page]  # already written when the page update began
    assert json.loads((built.published / "wpl.json").read_text(encoding="utf-8")) == without_page
    assert names(kaggle.calls()) == ["--version", "list", "create", "status"]
    # the next run finishes the page alone: no list, no second create
    monkeypatch.setattr(publish, "update_page", real)
    kaggle.clear()
    assert built.run(only="wpl") is None
    assert shown(kaggle.calls()) == [VERSION] + page_update(built.ref("wpl"))
    assert (built.published / "wpl.json").read_bytes() == built.fresh("wpl")


def test_the_counts_file_is_written_as_soon_as_kaggle_confirms_a_version(built, kaggle, monkeypatch):
    """A run cut off after a new version would send the same data again next time (fourth look, finding 1)."""
    built.rebuild_wpl(["1358937"])
    assert built.run(only="wpl") is None
    old = json.loads((built.published / "wpl.json").read_text(encoding="utf-8"))
    kaggle.clear()
    built.rebuild_wpl(["1358937", "1469306"])
    real = publish.update_page

    def crash(*args, **kwargs):
        raise RuntimeError("cut off")
    monkeypatch.setattr(publish, "update_page", crash)
    with pytest.raises(RuntimeError):
        built.run(only="wpl")
    saved = json.loads((built.published / "wpl.json").read_text(encoding="utf-8"))
    assert saved == {**json.loads(built.fresh("wpl")), "page_sha256": old["page_sha256"]}
    monkeypatch.setattr(publish, "update_page", real)
    kaggle.clear()
    assert built.run(only="wpl") is None
    assert shown(kaggle.calls()) == [VERSION] + page_update(built.ref("wpl"))  # the page only, no second version


@pytest.mark.parametrize("download", [PUBLIC, downloaded(isPrivate=False)], ids=["isPrivate left out", "false"])
def test_the_page_update_after_a_create_needs_the_download_to_say_private(built, kaggle, capsys, download):
    """A dataset Kaggle has just created private would be made public by its first page update, if the download
    left `isPrivate` out at that moment (L3.2 review, fourth look, finding 2)."""
    kaggle.plan({"metadata": {"write": download}})
    message = built.run(only="wpl")
    assert "the dataset was created, but the page update failed" in message
    assert f"{built.ref('wpl')} was just created private, but its downloaded page does not say `isPrivate: true`, " \
           f"so the page was not sent" in capsys.readouterr().out
    assert shown(kaggle.calls()) == [VERSION, page(1), ["datasets", "create", "-p", built.folder("wpl"), "-t"]] + \
        waited(built, "wpl") + page_update(built.ref("wpl"))[:1] and kaggle.sent() == []
    saved = json.loads((built.published / "wpl.json").read_text(encoding="utf-8"))
    assert "page_sha256" not in saved
    # a later run is an ordinary page update, where the usual rule reads the download (L3 card, L3.7)
    kaggle.clear()
    assert built.run(only="wpl") is None
    assert kaggle.sent() == [sent_page(built, "wpl", False)]


def test_the_page_update_after_a_create_goes_ahead_when_the_download_says_private(built, kaggle):
    """A dataset just created would never get its page, though Kaggle says it is private."""
    assert built.run(only="wpl") is None  # the stand-in downloads `isPrivate: true` by default
    assert kaggle.sent() == [sent_page(built, "wpl", True)]
    assert (built.published / "wpl.json").read_bytes() == built.fresh("wpl")


def test_several_licences_are_sent_exactly_as_reported(built, kaggle, monkeypatch):
    """Only the first of several licences would be sent back, or their order changed (fourth look, note 4)."""
    assert built.run(only="wpl") is None
    kaggle.clear()
    monkeypatch.setitem(kaggle_page.INFO_MEANING, "venue", "Ground, as Cricsheet names it")
    two = [{"name": "ODC Attribution License (ODC-By)"}, {"name": "Other (specified in description)"}]
    kaggle.plan({"metadata": {"write": downloaded(isPrivate=True, licenses=two)}, "accepted licence": two})
    assert built.run(only="wpl") is None
    assert kaggle.sent()[0]["licenses"] == two


# --- L3.8: wait for Kaggle to finish before the page update ---

PROCESSING = ["not_yet_persisted", "blobs_received", "blobs_decompressed", "blobs_copied_to_sds",
              "individual_blobs_compressed", "reprocessing"]  # kagglesdk 0.1.38 DatabundleVersionStatus, lower case


def test_the_page_update_waits_until_kaggle_says_ready(built, kaggle, capsys):
    """Every create would stop at its page download (403 while Kaggle is processing) and need a second run (L3 card,
    L3.8)."""
    kaggle.plan({"status": {"answers": [{"stdout": "blobs_received"}, {"stderr": STATUS_403, "exit": 1},
                                        {"stdout": STATUS_403}, {"stdout": "ready"}]}})
    assert built.run(only="wpl") is None
    assert shown(kaggle.calls()) == [VERSION, page(1), ["datasets", "create", "-p", built.folder("wpl"), "-t"]] + \
        waited(built, "wpl", 4) + page_update(built.ref("wpl"))
    assert kaggle.slept == [15, 15, 15]  # asked every 15 seconds
    assert kaggle.sent() == [sent_page(built, "wpl", True)]
    assert (built.published / "wpl.json").read_bytes() == built.fresh("wpl")
    out = capsys.readouterr().out
    assert f"{built.ref('wpl')} is not ready yet (blobs_received); asking again in 15 seconds" in out


@pytest.mark.parametrize("answer", [{"stdout": v} for v in PROCESSING] +
                         [{"stdout": STATUS_403}, {"stderr": STATUS_403, "exit": 1}],
                         ids=PROCESSING + ["403, exit 0", "403, exit 1"])
def test_each_still_processing_answer_keeps_waiting(built, kaggle, answer):
    """A dataset Kaggle is still processing would be treated as failed, and its page left for a second run."""
    kaggle.plan({"status": {"answers": [answer, {"stdout": "ready"}]}})
    assert built.run(only="wpl") is None
    assert kaggle.slept == [15] and len(kaggle.sent()) == 1


@pytest.mark.parametrize("answer", [
    {"stdout": "failed"}, {"stdout": "deleted"}, {"stdout": "Ready"}, {"stdout": "ready\nmore"}, {"stdout": ""},
    {"stdout": "ready", "exit": 1}, {"stdout": "blobs_received", "exit": 1}, {"stdout": "processing"},
    {"stdout": AUTH_HELP, "exit": 1}, {"stderr": "403 Client Error: Forbidden for url: x\n", "exit": 1},
    # the card's shortened two-line quote is not what kaggle prints (L3.2 review, sixth look)
    {"stdout": "403 Client Error: Forbidden for url: x\nYou don't have access to this resource.\n"},
    {"stdout": STATUS_403.replace("accept its rules", "accept the rules")},
    {"stdout": STATUS_403 + "and more\n"},
    {"stdout": STATUS_403.replace("403 Client Error", "500 Server Error")},
], ids=["failed", "deleted", "Ready", "ready and more", "nothing", "ready, exit 1", "processing value, exit 1",
        "an unknown value", "not signed in", "403 without Kaggle's line", "403 in two lines", "403 hint changed",
        "403 and more", "500 with the 403 hint"])
def test_any_other_status_stops_at_once_with_the_first_counts_file_kept(built, kaggle, capsys, answer):
    """A failed or unknown state would be waited on for 30 minutes, or the page sent anyway (L3 card, L3.8)."""
    kaggle.plan({"status": answer})
    message = built.run(only="wpl")
    assert "the dataset was created, but the page update failed" in message
    out = capsys.readouterr().out
    assert f"`kaggle datasets status {built.ref('wpl')}` said " in out and "so the page was not sent" in out
    assert kaggle.slept == [] and kaggle.sent() == []
    assert names(kaggle.calls()) == ["--version", "list", "create", "status"]  # no download
    saved = json.loads((built.published / "wpl.json").read_text(encoding="utf-8"))
    assert "page_sha256" not in saved
    kaggle.clear()
    kaggle.plan({})
    assert built.run(only="wpl") is None and names(kaggle.calls()) == ["--version", "metadata", "metadata"]


def test_the_wait_ends_after_30_minutes(built, kaggle, capsys):
    """A dataset Kaggle never finishes would hold the run for ever (L3 card, L3.8)."""
    kaggle.plan({"status": {"stdout": "blobs_received"}})
    message = built.run(only="wpl")
    assert "the dataset was created, but the page update failed" in message
    assert f"{built.ref('wpl')} was still not ready after 30 minutes (last: 'blobs_received'), so the page was not " \
           f"sent" in capsys.readouterr().out
    assert kaggle.slept == [15] * 120 and names(kaggle.calls()).count("status") == 121  # at 0, 15, ..., 1,800 s
    assert kaggle.sent() == [] and "page_sha256" not in json.loads((built.published / "wpl.json").read_text())


def test_a_new_version_waits_too_and_a_page_only_run_does_not(built, kaggle, monkeypatch):
    """A new version's page update would fail the same way while Kaggle processes it; a page-only change has nothing
    to wait for."""
    built.rebuild_wpl(["1358937"])
    assert built.run(only="wpl") is None
    kaggle.clear()
    kaggle.slept.clear()
    built.rebuild_wpl(["1358937", "1469306"])
    kaggle.plan({"status": {"answers": [{"stdout": "reprocessing"}, {"stdout": "ready"}]}})
    assert built.run(only="wpl") is None
    assert names(kaggle.calls()) == ["--version", "version", "status", "status", "metadata", "metadata"]
    assert kaggle.slept == [15]
    kaggle.clear()
    monkeypatch.setitem(kaggle_page.INFO_MEANING, "venue", "Ground, as Cricsheet names it")
    assert built.run(only="wpl") is None
    assert "status" not in names(kaggle.calls())


def test_a_new_version_of_a_public_dataset_is_followed_by_its_page_update(built, kaggle):
    """Once the owner has made a dataset public, a weekly version's page update would be refused by the rule meant
    only for the update right after a create, or would make it private again (L3.2 review, fifth look, note 1)."""
    built.rebuild_wpl(["1358937"])
    assert built.run(only="wpl") is None
    kaggle.clear()
    built.rebuild_wpl(["1358937", "1469306"])
    kaggle.plan({"metadata": {"write": PUBLIC}})  # made public by the owner: kaggle leaves `isPrivate` out
    assert built.run(only="wpl") is None
    assert names(kaggle.calls()) == ["--version", "version", "status", "metadata", "metadata"]
    assert kaggle.sent() == [sent_page(built, "wpl", False)]
    assert (built.published / "wpl.json").read_bytes() == built.fresh("wpl")


def test_the_status_call_passes_w_so_kaggles_warning_does_not_count(built, kaggle):
    """Once a newer kaggle is out, 2.2.5's out-of-date warning before `ready` would stop every page update (L3.2
    review, sixth look)."""
    kaggle.plan({"outdated": True})
    assert built.run(only="wpl") is None
    assert waited(built, "wpl") == [c for c in kaggle.calls() if names([c]) == ["status"]]
    assert len(kaggle.sent()) == 1


# --- L4.4: a page with the wrong owner name is never sent ---

LINK = f"kaggle.com/datasets/{OWNER}/"  # the WPL page's link to the all-cricket dataset (kaggle_page.page)
WRONG_PAGES = {
    "another owner in the id": (lambda p: {**p, "id": "other-owner/wpl-complete-dataset"},
                                "has the id 'other-owner/wpl-complete-dataset', not 'dummy-owner/wpl-complete-dataset'"),
    "another dataset in the id": (lambda p: {**p, "id": "dummy-owner/bbl-complete-dataset"},
                                  "has the id 'dummy-owner/bbl-complete-dataset', not "
                                  "'dummy-owner/wpl-complete-dataset'"),
    # close is not the same, as for the owner's list (L3 card, L3.6; L4.4 review, finding 1)
    "the owner in capitals in the id": (lambda p: {**p, "id": "Dummy-Owner/wpl-complete-dataset"},
                                        "has the id 'Dummy-Owner/wpl-complete-dataset', not "
                                        "'dummy-owner/wpl-complete-dataset'"),
    "no id": (lambda p: {k: v for k, v in p.items() if k != "id"},
              "has the id None, not 'dummy-owner/wpl-complete-dataset'"),
    "another owner in the link": (lambda p: {**p, "description": p["description"].replace(
        LINK, "kaggle.com/datasets/other-owner/")}, "links to datasets of other-owner, not of dummy-owner"),
    # close is not the same, as for the owner's list (L3 card, L3.6)
    "the owner in capitals in the link": (lambda p: {**p, "description": p["description"].replace(
        LINK, "kaggle.com/datasets/Dummy-Owner/")}, "links to datasets of Dummy-Owner, not of dummy-owner"),
    "Kaggle in capitals in the link": (lambda p: {**p, "description": p["description"].replace(
        LINK, "Kaggle.com/datasets/other-owner/")}, "links to datasets of other-owner, not of dummy-owner"),
    "a second link, to another owner": (lambda p: {**p, "description": p["description"] +
                                                   "[x](https://www.kaggle.com/datasets/someone/x)\n"},
                                        "links to datasets of someone, not of dummy-owner"),
}


def wrong_page(built, key, case):
    """The page file in the upload folder changed as in WRONG_PAGES; returns its path."""
    path = built.out / key / "dataset-metadata.json"
    page = json.loads(path.read_text(encoding="utf-8"))
    assert LINK in page["description"]  # the link is there to be changed
    kaggle_page.write_json(str(path), WRONG_PAGES[case][0](page))
    return path


@pytest.mark.parametrize("case", list(WRONG_PAGES))
def test_a_page_for_another_owner_or_dataset_is_never_sent(built, kaggle, capsys, case):
    """A page file written with a placeholder owner, sent by hand, would be accepted by Kaggle, with its link to the
    all-cricket dataset pointing at that owner (L4 card, L4.4)."""
    assert built.run(dry_run=True, only="wpl") is None  # writes the page with the owner's name
    path = wrong_page(built, "wpl", case)
    exe, ref, folder = shutil.which("kaggle"), built.ref("wpl"), built.folder("wpl")
    capsys.readouterr()
    assert publish.update_page(exe, ref, folder) is False
    assert publish.update_page(exe, ref, folder, just_created=True) is False
    assert publish.send_data(exe, ref, "new", folder, None) is False
    assert publish.send_data(exe, ref, "changed", folder, "1 new match, up to 2025-02-24") is False
    assert kaggle.calls() == [] and kaggle.sent() == []  # not even the page download
    assert lines_of(capsys) == [f"  {path} {WRONG_PAGES[case][1]}, so nothing was sent"] * 4


def test_a_page_for_this_dataset_still_goes_through_each_send(built, kaggle, capsys):
    """The check would stop a correct page, so nothing would ever be published again (L4 card, L4.4)."""
    assert built.run(dry_run=True, only="wpl") is None
    exe, ref, folder = shutil.which("kaggle"), built.ref("wpl"), built.folder("wpl")
    capsys.readouterr()
    assert publish.send_data(exe, ref, "new", folder, None) is True
    assert publish.send_data(exe, ref, "changed", folder, "1 new match, up to 2025-02-24") is True
    assert publish.update_page(exe, ref, folder) is True
    assert shown(kaggle.calls()) == [["datasets", "create", "-p", folder, "-t"],
                                     ["datasets", "version", "-p", folder, "-m", "1 new match, up to 2025-02-24",
                                      "-t"]] + page_update(ref)
    assert kaggle.sent() == [sent_page(built, "wpl", True)]
    assert "nothing was sent" not in capsys.readouterr().out


@pytest.mark.parametrize("outcome", ["new", "changed", "page changed"])
@pytest.mark.parametrize("case", ["another owner in the id", "another owner in the link"])
def test_a_run_whose_page_names_another_owner_fails_before_the_send(built, kaggle, monkeypatch, capsys, outcome,
                                                                    case):
    """A run whose page file named another owner would create, version or update the dataset with it, or carry on
    as if it had been sent (L4 card, L4.4)."""
    if outcome == "changed":
        built.rebuild_wpl(["1358937"])
    if outcome != "new":
        assert built.run(only="wpl") is None
        kaggle.clear()
    if outcome == "changed":
        built.rebuild_wpl(["1358937", "1469306"])
    if outcome == "page changed":
        monkeypatch.setitem(kaggle_page.INFO_MEANING, "venue", "Ground, as Cricsheet names it")
    before = None if outcome == "new" else (built.published / "wpl.json").read_bytes()
    real, paths = kaggle_page.main, []

    def pages_then_wrong(*args, **kwargs):  # whatever produced the page, the send checks it
        real(*args, **kwargs)
        paths.append(wrong_page(built, "wpl", case))
    monkeypatch.setattr(kaggle_page, "main", pages_then_wrong)
    capsys.readouterr()
    assert built.run(only="wpl") == "WPL Complete Dataset (wpl): the kaggle command failed. Stopped here; " \
                                    "manifests/wpl.json is unchanged, and the datasets after it were not sent."
    lines = lines_of(capsys)
    assert f"(wpl): {outcome} — " in outcome_line(lines, "wpl")
    assert f"  {paths[0]} {WRONG_PAGES[case][1]}, so nothing was sent" in lines
    assert names(kaggle.calls()) == (["--version", "list"] if outcome == "new" else ["--version"])
    assert kaggle.sent() == []
    if before is None:
        assert built.published_files() == []
    else:
        assert (built.published / "wpl.json").read_bytes() == before
