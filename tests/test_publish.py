"""The publish command (L3.2): publish.py. A stand-in `kaggle` program on PATH records every call and exits as told,
so nothing here reaches Kaggle. The datasets are built from the fixtures in temp dirs; out/, raw/ and the repo's
manifests/ are never used. Each docstring says what the owner (or a dataset user) would see go wrong if it failed."""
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
# real tool says: the 404 hint (1031-1035, printed after the HTTP error by format_http_error), the success lines of
# create (6235), version (5962), the page update (5494, 5496) and the page download (5499), and the sign-in help
# that a 401 prints on stdout (1086-1089, first line)
NOT_FOUND = ("404 Client Error: Not Found for url: https://www.kaggle.com/api/v1/datasets/status/x/y\n\n"
             "The resource was not found. Check the spelling of the reference you passed.\n"
             "References are usually '<owner>/<slug>', which you can find in the resource's URL.\n"
             "To search for one, try 'kaggle search <query>'.\n")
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
name = args[1] if len(args) > 1 else args[0] if args else ""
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


def downloaded(**info):
    """A downloaded page as kaggle 2.2.5 writes it: {"info": {...}}, for the dataset of the call by default."""
    return json.dumps({"info": {"title": "x", "ownerUser": "<OWNER>", "datasetSlug": "<SLUG>", **info}})


PRIVATE = downloaded(isPrivate=True)  # what kaggle 2.2.5 downloads for a private dataset
PUBLIC = downloaded()  # and for a public one: kaggle leaves a false `isPrivate` out


def pinned():
    with open(os.path.join(ROOT, "requirements-publish.txt"), encoding="utf-8") as fh:
        return next(line.strip().split("==")[1] for line in fh if line.startswith("kaggle=="))


DEFAULT_PLAN = {"status": {"exit": 1, "stderr": NOT_FOUND}, "metadata": {"write": PRIVATE},
                "--version": {"stdout": f"Kaggle CLI {pinned()}\n"}, "create": {"stdout": CREATED},
                "version": {"stdout": VERSIONED}, "metadata --update": {"stdout": UPDATED}}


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
    """The stand-in `kaggle` first on PATH; by default `datasets status` says the dataset is not on Kaggle."""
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
    repo_manifests = sorted(os.listdir(os.path.join(ROOT, "manifests")))
    yield k
    for call in k.calls():
        assert not FORBIDDEN & set(call), call
        if call == ["--version"]:
            continue
        assert call[0] == "datasets" and call[1] in {"create", "version", "metadata", "status"}, call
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


def page_update(ref):
    """The calls of a page update: the current page read from Kaggle, then ours sent."""
    return [["datasets", "metadata", ref, "-p", "<tmp>"], ["datasets", "metadata", ref, "-p", "<tmp>", "--update"]]


def names(calls):
    """Each call by its subcommand (`--version` for the version call)."""
    return [c[1] if c[0] == "datasets" else c[0] for c in calls]


def our_page(built, key):
    return json.loads((built.out / key / "dataset-metadata.json").read_text(encoding="utf-8"))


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
        assert f"({key}): new — create it on Kaggle, private: not published from here before (matches none → " \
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
    # the version, then every new dataset looked up before the first create (L3 card, L3.5, rulings 2 and 6)
    expected = [VERSION] + [["datasets", "status", built.ref(k)] for k in ORDER] + \
        [["datasets", "create", "-p", built.folder(k), "-t"] for k in ORDER]
    assert kaggle.calls() == expected
    assert built.published_files() == sorted(f"{k}.json" for k in ORDER)
    for key in ORDER:
        assert (built.published / f"{key}.json").read_bytes() == built.fresh(key)
        assert OWNER not in (built.published / f"{key}.json").read_text(encoding="utf-8")
    lines = lines_of(capsys)
    assert "WPL Complete Dataset (wpl): done; manifests/wpl.json updated" in lines


def test_on_kaggle_without_a_counts_file_is_refused_and_nothing_is_sent(built, kaggle):
    """A lost counts file would let a shrunk build replace the good data on Kaggle (L3 card, L3.5, ruling 2)."""
    built.rebuild_wpl(["1358937"])  # a shrunk build: nothing here can tell
    kaggle.plan({"status": {"exit": 0, "stdout": "ready\n", "when": "wpl-complete-dataset"}})
    message = built.run()
    assert message == "WPL Complete Dataset (wpl): refused — dummy-owner/wpl-complete-dataset is on Kaggle, but " \
                      "manifests/wpl.json is not here: restore manifests/wpl.json from git. Nothing was published."
    # WBBL is smaller and not on Kaggle, but every lookup comes before the first send, so it was not created either
    assert kaggle.calls() == [VERSION, ["datasets", "status", built.ref("wbbl")], ["datasets", "status", built.ref("wpl")]]
    assert built.published_files() == []


@pytest.mark.parametrize("answer", [
    {"exit": 1, "stdout": AUTH_HELP},  # not signed in: the help goes to stdout (kaggle_api_extended.py:1086)
    {"exit": 1, "stderr": "403 Client Error: Forbidden for url: https://www.kaggle.com/api/v1/x\n\nYou don't have "
                          "access to this resource.\n"},
    # a network failure: its text holds a memory address and line numbers with 404 in them (review finding 5)
    {"exit": 1, "stderr": "ConnectionError: HTTPSConnectionPool(host='www.kaggle.com', port=443): Max retries "
                          "exceeded (Caused by NewConnectionError('<urllib3.connection.HTTPSConnection object at "
                          "0x104045a90>: Failed to establish a new connection'))\n  File \"x.py\", line 404\n"},
    {"exit": 1, "stderr": "404 Client Error: Not Found for url: https://www.kaggle.com/api/v1/x\n"},  # no hint
    {"exit": 0, "stdout": NOT_FOUND},  # the hint, but exit 0: the dataset is there
])
def test_only_kaggles_not_found_line_means_not_on_kaggle(built, kaggle, answer):
    """A network or sign-in error would be read as "not on Kaggle", and a dataset created (L3 card, L3.5, ruling 5)."""
    kaggle.plan({"status": answer})
    assert "Nothing was published." in built.run()
    assert kaggle.calls() == [VERSION, ["datasets", "status", built.ref("wbbl")]] and built.published_files() == []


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
                                                "1 new match, up to 2025-02-24", "-t"]] + page_update(built.ref("wpl"))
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
    assert kaggle.sent() == [{**our_page(built, k), "isPrivate": True} for k in ORDER]
    assert all("isPrivate" not in our_page(built, k) for k in ORDER)


@pytest.mark.parametrize("download, private", [
    (PRIVATE, True),  # what kaggle writes for a private dataset
    (PUBLIC, False),  # and for a public one: no `isPrivate` key
    (downloaded(isPrivate=False), False),
])
def test_a_page_update_sends_back_who_can_see_the_dataset(built, kaggle, monkeypatch, download, private):
    """A page update would make a private dataset public, or hide a public one (L3 card, Rulings after the build)."""
    assert built.run(only="wpl") is None
    kaggle.clear()
    monkeypatch.setitem(kaggle_page.INFO_MEANING, "venue", "Ground, as Cricsheet names it")
    page_before = json.loads(built.fresh("wpl"))["page_sha256"]
    kaggle.plan({"metadata": {"write": download}})
    assert built.run(only="wpl") is None
    assert shown(kaggle.calls()) == [VERSION] + page_update(built.ref("wpl"))
    assert kaggle.sent() == [{**our_page(built, "wpl"), "isPrivate": private}]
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
@pytest.mark.parametrize("download", [PUBLIC, PRIVATE])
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
    assert kaggle.sent() == [{**our_page(built, "wpl"), "isPrivate": False}]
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
                                                "1 new match, up to 2025-02-24", "-t"]] + page_update(built.ref("wpl"))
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
    kaggle.plan({"status": {"exit": 1, "stderr": NOT_FOUND}, "create": {"exit": 1, "stderr": "upload failed\n"}})
    message = built.run()
    assert "WBBL Complete Dataset (wbbl): the kaggle command failed. Stopped here; manifests/wbbl.json is unchanged" \
        in message
    assert kaggle.calls() == [VERSION] + [["datasets", "status", built.ref(k)] for k in ORDER] + \
        [["datasets", "create", "-p", built.folder("wbbl"), "-t"]]
    assert built.published_files() == []


def test_a_later_failure_keeps_the_counts_of_what_was_sent_before_it(built, kaggle):
    """The first dataset's counts would be lost, or the third dataset sent after the second failed."""
    kaggle.plan({"status": {"exit": 1, "stderr": NOT_FOUND},
                 "create": {"exit": 1, "when": os.path.join("out", "wpl")}})
    assert "(wpl): the kaggle command failed" in built.run()
    assert names(kaggle.calls()) == ["--version", "status", "status", "status", "create", "create"]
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
    assert names(kaggle.calls()) == ["--version", "status", "create"] and built.published_files() == ["wpl.json"]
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
    assert len(kaggle.envs()) == len(kaggle.calls()) == 7 and all(e == [] for e in kaggle.envs())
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
                 "KAGGLE_API_TOKEN", "kaggle.json", "access_token", ".kaggle", "import kaggle\n", "import requests",
                 "urllib", "http.client", "socket"):
        assert word not in src, word
    assert '"create", "-p", folder, "-t"]' in src and '"version", "-p", folder, "-m", note, "-t"]' in src


def test_kagglesdk_is_pinned_beside_kaggle():
    """A newer kagglesdk could change how the downloaded page is written, and a private dataset be read as public
    (L3 card, L3.5, ruling 1)."""
    with open(os.path.join(ROOT, "requirements-publish.txt"), encoding="utf-8") as fh:
        pins = [line.strip() for line in fh if line.strip() and not line.startswith("#")]
    names = [p.split("==")[0] for p in pins]
    assert names.count("kaggle") == 1 and names.count("kagglesdk") == 1, pins
    assert all("==" in p and p.split("==")[1] for p in pins), pins  # every line an exact version
