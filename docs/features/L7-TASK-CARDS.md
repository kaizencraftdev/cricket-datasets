# L7 — a notebook for each league dataset — task cards

Spec: `docs/DESIGN.md` → *Not in the first version* (the line "Starter notebooks for each league" is lifted for the
five T20 leagues by this module) and *The IPL dataset joins* (the second notebook).

## Decisions (governor, 19 Dec 2026, on the owner's questions of the same day)

- **Why:** the IPL notebook "IPL: fielders, phases and play-offs" lists six data sources, because its section 6
  loads the other leagues. Kaggle shows a notebook under every dataset it uses as input, so the notebook appears on
  the Code tab of BBL, WBBL, WPL, PSL and all-cricket. On BBL it reads as a mistake. The owner saw it on 19 Dec 2026.
- **One notebook per T20 league dataset (IPL, BBL, WBBL, WPL, PSL), each reading only its own dataset**, *instead of
  one shared notebook, because a notebook that loads several datasets is listed on all of them; and instead of six
  hand-written notebooks, because the columns are the same in every league file, so one template does the work and
  a new column or fix is made once*.
- **A generator, not copies.** `notebooks/template.ipynb` plus `build_notebooks.py` (standard library only) write
  one notebook per entry of `datasets.toml` that has `notebook = true`. Adding a league later means that entry and
  a run of the generator.
- **No notebook for the all-cricket dataset now**, *instead of one, because it mixes formats (the phase overs only
  mean something in six-ball T20), so it would be a different notebook, not a copy; it can be its own card later*.
- **The IPL notebook keeps its title, file name and Kaggle link** (other people may have opened it). It is
  regenerated from the template: same sections, section 6 replaced by a note with no second data source.
- **No account name and no other league's file name in any notebook.** Links to other leagues are written as
  "search Kaggle for `bbl-complete-dataset`", as the IPL notebook already does for its table.
- **Nothing goes to Kaggle without the owner's yes** (🔴). The weekly run does not push notebooks.

## §1 Order

L7.1 (template, generator, tests, IPL regenerated) → L7.2 (run every notebook on the built files, saved with
outputs, README) → L7.3 (🔴 the push, one league at a time, private first). One builder at a time.

## L7.1 — the template and the generator

- **Lane:** main · **Colour:** 🟡 · **Model · effort:** `sonnet` · `high`
- **Owns:** `notebooks/template.ipynb` (new), `build_notebooks.py` (new), `datasets.toml` (the `notebook` field
  only), `Makefile` (one target), `tests/test_notebooks.py` (new), `docs/DESIGN.md` (the decision and the
  *Not in the first version* line)
- **Read first:** `AGENTS.md`, `notebooks/ipl-beyond-the-basics.ipynb` (every cell; it is the template's source),
  `datasets.toml`, `build_league.py` (the column lists), `kaggle_page.py` (how titles and link names are read from
  `datasets.toml`)
- **Build:**
  - `notebooks/template.ipynb`: the IPL notebook with each league-specific word replaced by a placeholder: league
    name, title, file prefix (`<prefix>_match_info_data.csv`, `<prefix>_match_ball_by_ball_data.csv`), the Kaggle
    link name, and the environment variable (`IPL_DATA` becomes `<PREFIX>_DATA`, so IPL keeps its name).
  - `datasets.toml`: `notebook = true` on `ipl`, `bbl`, `wbbl`, `wpl`, `psl`; not on `all`. Document the field in
    the file's header comment.
  - `build_notebooks.py`: for each entry with `notebook = true`, fill the placeholders and write
    `notebooks/<prefix>-beyond-the-basics.ipynb` (for IPL this is the existing file name, so its path does not
    change). Standard library only (`json`, `tomllib`); a missing placeholder value or a placeholder left in the
    output is an error. `make notebooks` runs it. Saved outputs are **not** produced here (that is L7.2).
  - **Section 6 of the template** ("The same code on other leagues") is replaced by a short markdown section "Other
    leagues": one paragraph saying the same columns are in every league dataset in this family, and a list of the
    other datasets by link name (read from `datasets.toml`, never typed), with the line "search Kaggle for the link
    name". No code cell, no second data source.
  - **Section 5 (play-offs) is driven by the data, not a typed list.** The stage values differ by league (checked
    19 Dec 2026 on the built files: WPL has Eliminator and Final; BBL adds Semi Final, Qualifier, Knockout and
    Challenger; PSL has Qualifier, Qualifier 1 to 3 and Eliminator; IPL has Elimination Final and a 3rd-place
    match). The cell takes every non-blank `stage` from the match file, leaves out `3rd Place Play-Off`, orders them
    by one fixed list (Final, Qualifier 1, Qualifier 2, Qualifier 3, Qualifier, Eliminator, Elimination Final,
    Challenger, Semi Final, Knockout, then any other alphabetically), and draws one bar per value present. The
    chart prints the match count for each bar, since WPL has only 8 play-off matches.
  - **Prose never states a number or a fact the cell might not produce.** Section 4 (players known by more than
    one name) may find none in a small league; its cell then prints a plain line saying so, and the note above it
    says "if any".
  - The phase overs stay 0–5, 6–14, 15–19, applied to six-ball T20 matches only, as now (all five leagues are
    six-ball T20 on the built files).
  - `docs/DESIGN.md`: a dated row in the decisions list for this module (instead of one shared notebook, because a
    notebook is listed under every dataset it loads) and the line "Starter notebooks for each league" under *Not
    in the first version* reworded to say the five T20 leagues have one from 19 Dec 2026 and all-cricket does not.
- **Tests (`tests/test_notebooks.py`; no network, no pandas):** the generator writes five files; each is valid
  notebook JSON (`nbformat` 4, no outputs); every code cell compiles with `compile()`; no `{{` placeholder
  remains; each notebook's code cells name only its own file prefix and none of the other four; the "Other leagues"
  list is exactly the other `notebook = true` entries and no `all`; no account name, no `/Users/`, no
  `kaggle.com/datasets/<name>/` link (checked on every cell, outputs and metadata too); the IPL notebook keeps its
  title and its environment variable `IPL_DATA`; each check fails a test when removed.
- **Done when:** `make test` green; `make notebooks` writes five notebooks and a second run changes nothing; no git
  writes; nothing sent to Kaggle; the repo's `.venv` not used.
- **Verify:** `make test`

## L7.2 — run every notebook and say so in the README

- **Lane:** main · **Colour:** 🟡 · **Model · effort:** `sonnet` · `medium`
- **Owns:** `notebooks/*.ipynb` (outputs only), `README.md`
- **Read first:** L5.3's *Done when* (the way the IPL notebook was run), `build_notebooks.py`, `out/<league>/`
  (`make build` first if they are not there)
- **Build:**
  - In a throwaway environment **outside the repo** (pandas, matplotlib, nbconvert or papermill; never the repo's
    `.venv`), run each of the five notebooks top to bottom against its own folder in `out/`, through its
    `<PREFIX>_DATA` variable, and save each with its outputs. A cell that errors is a bug in the template: fix the
    template, run `make notebooks`, run again; never edit one league's notebook by hand.
  - Read every saved output once: the numbers a note quotes are the ones the cell printed; a chart's labels are
    legible; the WPL play-off chart says it rests on few matches.
  - `README.md`: the line that names the IPL notebook becomes one line that names all five and says each reads
    only its own dataset; no account name.
- **Done when:** five notebooks saved with outputs, each with no error; the check from L7.1's tests still passes on
  the saved files (no personal path or name in outputs or metadata); `make test` green; no git writes; nothing
  sent to Kaggle.
- **Verify:** `make test`, and the run named above (the governor re-runs one league as a spot check).

## L7.3 — 🔴 put them on Kaggle

- **Lane:** main · **Colour:** 🔴 · **Model · effort:** `opus` · `high`
- **Owns:** `notebooks/` (a push helper, if one is written), `datasets.toml` (a `notes` line per dataset, last
  step only)
- **Read first:** `AGENTS.md` (red zones), `docs/DESIGN.md` → *The IPL dataset joins* (how the second IPL notebook
  was pushed private from the laptop), the Kaggle command line's notebook push (`kernel-metadata.json`)
- **Build:**
  - **Needs the owner's yes before each push**, and the owner makes each notebook public by hand, as for the IPL.
  - For each league, in this order: **IPL** (a new version of the existing notebook, the other five data sources
    removed, so it leaves the other datasets' Code tabs), then **BBL, WBBL, WPL, PSL** (new, private first).
  - Each push uses a `kernel-metadata.json` written into a **temp folder** at push time, with the account name
    from `KAGGLE_USERNAME` and exactly one entry in `dataset_sources` (the league's own dataset). The file is never
    written into the repo.
  - After each push, check on Kaggle that the notebook ran without error against the live dataset and that its Code
    tab entry sits on that one dataset only; for IPL, that it is gone from the other five datasets' Code tabs. The
    governor reads the notebook page for each before the owner makes it public.
  - **Last step, only for a league whose notebook is public:** one `notes` line in its `datasets.toml` entry
    ("A starter notebook, “<title>”, is on this dataset's Code tab."), as the IPL has. This changes the page, so the
    next weekly run sends a page update to that dataset; say so to the owner when asking for the yes.
- **Done when:** five notebooks on Kaggle, each listed under its own dataset only, the IPL one gone from the other
  datasets; `make test` green; the `notes` lines added only for public notebooks; nothing else sent to Kaggle.
- **Verify:** the Code tab of each of the six datasets (all-cricket shows no notebook of ours), and
  `make publish-dry`, which should say *page changed* only for datasets that got a `notes` line.

## Rulings

(none yet)
