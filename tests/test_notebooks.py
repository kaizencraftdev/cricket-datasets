"""The notebook generator (L7.1): one notebook per league dataset, each reading only its own dataset.

Nothing here runs a notebook (that is L7.2, in a throwaway environment with pandas) and nothing uses pandas, the
network, raw/ or out/. The generator writes into temp folders only. `problems()` is the one list of rules a generated
notebook must pass; the mutation tests below hand it a notebook with one rule broken and check that exactly that rule
speaks, so each rule fails a test when it is removed. Each docstring says what the owner would see go wrong.
"""
import ast
import copy
import json
import os
import re

import pytest

import build_notebooks as nbs
from conftest import ROOT

OWNERS = ("ipl", "bbl", "wbbl", "wpl", "psl")
LINK = re.compile(r"kaggle\.com/datasets/[^/\s)\"']+/")


def prefix_hits(text, prefix):
    """Whole-word uses of a league prefix, so `bbl` is not found inside `wbbl`."""
    return re.findall(rf"(?<![a-z]){prefix}(?![a-z])", text, flags=re.I)


@pytest.fixture(scope="module")
def entries():
    return nbs.notebook_entries()


@pytest.fixture(scope="module")
def written(tmp_path_factory):
    out = tmp_path_factory.mktemp("notebooks")
    nbs.build(out_dir=str(out))
    return {name: json.load(open(out / name, encoding="utf-8")) for name in sorted(os.listdir(out))}


def code_text(nb):
    return "\n".join("".join(c["source"]) for c in nb["cells"] if c["cell_type"] == "code")


def markdown_text(nb):
    return "\n".join("".join(c["source"]) for c in nb["cells"] if c["cell_type"] == "markdown")


def problems(nb, key, entries):
    """Every rule a generated notebook must pass; a list of what is wrong (empty when all is well)."""
    found = []
    everything = json.dumps(nb)
    if nb.get("nbformat") != 4:
        found.append("not nbformat 4")
    ids = [c.get("id") for c in nb["cells"]]
    if None in ids or len(set(ids)) != len(ids):
        found.append("cell ids missing or repeated")
    for c in nb["cells"]:
        if c["cell_type"] == "code" and (c.get("outputs") or c.get("execution_count") is not None):
            found.append("a code cell has saved output")
            break
    for n, c in enumerate(nb["cells"]):
        if c["cell_type"] == "code":
            try:
                ast.parse("".join(c["source"]))
            except SyntaxError:
                found.append(f"code cell {n} does not compile")
    sources = [("".join(c["source"])) for c in nb["cells"]]
    if any("{{" in t or "}}" in t for t in sources):
        found.append("a placeholder is left")
    code = code_text(nb)
    mine = entries[key]["prefix"]
    if not prefix_hits(code, mine):
        found.append("the code never names its own file prefix")
    for other, entry in entries.items():
        if other != key and prefix_hits(code, entry["prefix"]):
            found.append(f"the code names {entry['prefix']}")
    others = {e["kaggle"] for k, e in entries.items() if k != key}
    listed = set(re.findall(r"^\| [^|]+ \| `([^`]+)` \|", markdown_text(nb), flags=re.M))
    if listed != others:
        found.append("the Other leagues list is not the other notebook leagues")
    if "cricket-complete-dataset" in everything:
        found.append("the all-cricket dataset is named")
    if LINK.search(everything):
        found.append("a link names an account")
    if "/Users/" in everything or "/home/" in everything or "@" in everything:
        found.append("a personal path or address")
    if os.environ.get("KAGGLE_USERNAME") and os.environ["KAGGLE_USERNAME"] in everything:
        found.append("the Kaggle account name")
    return found


def test_the_five_leagues_get_a_notebook_and_all_cricket_does_not(entries):
    """A league missing its notebook, or all-cricket getting one, means datasets.toml and the card disagree."""
    assert set(entries) == set(OWNERS)
    assert "all" not in entries


def test_five_files_are_written_with_the_named_paths(written):
    """The IPL notebook must keep its file name so it is the same notebook on Kaggle."""
    assert sorted(written) == sorted(f"{p}-beyond-the-basics.ipynb" for p in OWNERS)


@pytest.mark.parametrize("key", OWNERS)
def test_every_generated_notebook_passes_every_rule(written, entries, key):
    """A notebook that fails a rule would reach Kaggle with a stray placeholder, a second data source, or a path."""
    assert problems(written[f"{key}-beyond-the-basics.ipynb"], key, entries) == []


def test_a_second_run_changes_nothing(tmp_path):
    """`make notebooks` run twice must leave git clean, or every run makes a pointless diff."""
    nbs.build(out_dir=str(tmp_path))
    again = nbs.build(out_dir=str(tmp_path))
    assert set(again.values()) == {False}


def test_the_template_names_no_league():
    """A league word left in the template would show in the other leagues' notebooks."""
    with open(nbs.TEMPLATE, encoding="utf-8") as fh:
        text = fh.read()
    for prefix in OWNERS:
        assert not prefix_hits(text, prefix), prefix
    assert "2008" not in text and "2026" not in text


def test_the_ipl_notebook_keeps_its_title_and_variable(written):
    """Other people may have opened the IPL notebook: its title and its data folder variable stay."""
    nb = written["ipl-beyond-the-basics.ipynb"]
    assert nb["cells"][0]["source"][0] == "# IPL: fielders, phases and play-offs\n"
    assert 'os.environ.get("IPL_DATA")' in code_text(nb)


def test_each_league_reads_its_own_variable_and_files(written):
    """A BBL notebook that read `IPL_DATA` or the IPL file would silently run on the wrong league."""
    for p in OWNERS:
        code = code_text(written[f"{p}-beyond-the-basics.ipynb"])
        assert f'os.environ.get("{p.upper()}_DATA")' in code
        assert f'PREFIX = "{p}"' in code
        assert "_match_ball_by_ball_data.csv" in code and "_match_info_data.csv" in code


def test_the_other_leagues_section_has_no_code_cell(written):
    """A code cell in the last sections could load another dataset, which lists the notebook under it on Kaggle."""
    for nb in written.values():
        cells = nb["cells"]
        at = next(i for i, c in enumerate(cells) if "".join(c["source"]).startswith("## 6. Other leagues"))
        assert all(c["cell_type"] == "markdown" for c in cells[at:])


def test_the_play_off_cell_reads_the_stages_from_the_data(written):
    """A typed stage list would draw an empty bar for a stage a league does not have (and crash on `.loc`)."""
    for nb in written.values():
        code = code_text(nb)
        assert "found = set(games[\"group\"])" in code
        assert 'by_group.loc[["Final"' not in code


def test_a_league_with_no_repeated_ids_does_not_crash_the_table():
    """WPL has no id with two names; the cells must print a plain line instead of failing on an empty table."""
    with open(nbs.TEMPLATE, encoding="utf-8") as fh:
        code = code_text(json.load(fh))
    assert "No id is written with more than one name" in code
    assert "No name belongs to more than one id" in code
    assert 'columns=["name", "player_id"' in code


# --- each rule fails a test when removed: break one thing, expect that one rule to speak -----------------------------

@pytest.fixture
def good(written):
    return written["bbl-beyond-the-basics.ipynb"]


def mutate(nb, fn):
    nb = copy.deepcopy(nb)
    fn(nb)
    return nb


def first_code(nb):
    return next(c for c in nb["cells"] if c["cell_type"] == "code")


@pytest.mark.parametrize("name, fn, said", [
    ("format", lambda nb: nb.update(nbformat=3), "not nbformat 4"),
    ("repeated id", lambda nb: nb["cells"][1].update(id=nb["cells"][0]["id"]), "cell ids"),
    ("output", lambda nb: first_code(nb).update(outputs=[{"output_type": "stream"}]), "saved output"),
    ("syntax", lambda nb: first_code(nb).update(source=["def (:\n"]), "does not compile"),
    ("placeholder", lambda nb: first_code(nb).update(source=["x = '{{prefix}}'\n"]), "placeholder"),
    ("other prefix", lambda nb: first_code(nb)["source"].append("\nPATH = 'wbbl_match_info_data.csv'\n"), "names wbbl"),
    ("own prefix gone", lambda nb: [c.update(source=[re.sub("bbl", "xyz", s, flags=re.I) for s in c["source"]])
                                    for c in nb["cells"] if c["cell_type"] == "code"], "own file prefix"),
    ("list wrong", lambda nb: nb["cells"][-2].update(source=["## 6. Other leagues\n"]), "Other leagues list"),
    ("all-cricket", lambda nb: nb["cells"][-1]["source"].append("\ncricket-complete-dataset\n"), "all-cricket"),
    ("account link", lambda nb: nb["cells"][-1]["source"].append("\nhttps://www.kaggle.com/datasets/someone/x\n"),
     "names an account"),
    ("path", lambda nb: nb["cells"][-1]["source"].append("\n/Users/someone/data\n"), "personal path"),
    ("address", lambda nb: nb["metadata"].update(owner="someone@example.com"), "personal path or address"),
])
def test_each_rule_catches_its_own_fault(good, entries, name, fn, said):
    """If a rule were deleted from `problems`, the notebook with that one fault would pass and this test would fail."""
    found = problems(mutate(good, fn), "bbl", entries)
    assert any(said in f for f in found), (name, found)


def test_the_account_name_rule_uses_the_environment(good, entries, monkeypatch):
    """The account name is never in the repo, so the rule reads it from KAGGLE_USERNAME like the page code does."""
    monkeypatch.setenv("KAGGLE_USERNAME", "stand-in-account")
    bad = mutate(good, lambda nb: nb["cells"][-1]["source"].append("\nstand-in-account\n"))
    assert any("account name" in f for f in problems(bad, "bbl", entries))


# --- the generator's own errors ---------------------------------------------------------------------------------------

def write_toml(tmp_path, text):
    path = tmp_path / "datasets.toml"
    path.write_text(text, encoding="utf-8")
    return str(path)


ENTRY = 'prefix = "{p}"\nkaggle = "{p}-complete-dataset"\ntitle = "{u} Complete Dataset"\ncompetitions = ["{u}"]\n'


def entry(p, extra=""):
    return f"[{p}]\n" + ENTRY.format(p=p, u=p.upper()) + extra


def test_notebook_must_be_true_or_false(tmp_path):
    """`notebook = "yes"` is a typo; it must stop the run rather than quietly mean true."""
    path = write_toml(tmp_path, entry("aaa", 'notebook = "yes"\n'))
    with pytest.raises(SystemExit, match="true or false"):
        nbs.notebook_entries(path)


def test_a_notebook_entry_needs_a_prefix_a_link_and_a_title(tmp_path):
    """A half-written entry would make a notebook named `None-beyond-the-basics`."""
    path = write_toml(tmp_path, '[aaa]\nkaggle = "aaa"\ntitle = "AAA Complete Dataset"\nnotebook = true\n')
    with pytest.raises(SystemExit, match="no `prefix`"):
        nbs.notebook_entries(path)


def test_only_flagged_entries_are_chosen_in_file_order(tmp_path):
    """The Other leagues list follows the file's order and leaves out datasets without a notebook."""
    path = write_toml(tmp_path, entry("bbb", "notebook = true\n") + entry("ccc") + entry("aaa", "notebook = true\n"))
    assert list(nbs.notebook_entries(path)) == ["bbb", "aaa"]


def test_an_unknown_placeholder_in_the_template_stops_the_run(tmp_path):
    """A placeholder the generator cannot fill must fail loudly, not ship as `{{something}}`."""
    template = {"cells": [{"cell_type": "markdown", "id": "a", "metadata": {}, "source": ["{{surprise}}"]}],
                "metadata": {}, "nbformat": 4, "nbformat_minor": 5}
    t = tmp_path / "t.ipynb"
    t.write_text(json.dumps(template), encoding="utf-8")
    path = write_toml(tmp_path, entry("aaa", "notebook = true\n"))
    with pytest.raises(SystemExit, match="surprise"):
        nbs.build(path, str(t), str(tmp_path / "out"))


def test_no_flagged_entry_is_an_error(tmp_path):
    """A datasets.toml with no `notebook = true` would otherwise write nothing and look like success."""
    path = write_toml(tmp_path, entry("aaa"))
    with pytest.raises(SystemExit, match="no entry has"):
        nbs.build(path, nbs.TEMPLATE, str(tmp_path / "out"))


def test_the_short_name_comes_from_the_title():
    """`IPL Complete Dataset` is `IPL` in the notebook's title; a title without the stem is used whole."""
    assert nbs.short_name("IPL Complete Dataset") == "IPL"
    assert nbs.short_name("Something Else") == "Something Else"


def test_the_makefile_has_the_notebooks_target():
    """`make notebooks` is how the owner runs the generator."""
    with open(os.path.join(ROOT, "Makefile"), encoding="utf-8") as fh:
        text = fh.read()
    assert re.search(r"^notebooks:\n\tpython3 build_notebooks\.py$", text, flags=re.M)
    assert re.search(r"^\.PHONY:.*\bnotebooks\b", text, flags=re.M)
