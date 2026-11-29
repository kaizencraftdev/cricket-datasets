# L2 — the all-cricket dataset built on the laptop — task cards

Spec: `docs/DESIGN.md` → *What goes in the datasets* (the flagship paragraphs) and build order step 3.
Starts only after L1 is saved. One lane, one builder at a time.

## §1 Order

- **L2.1** — the three flagship tables as CSV, with their checks and tests
- **L2.2** — the same files as Parquet

## L2.1 — every match, every innings and every ball, in one build

- **Lane:** main · **Colour:** 🟡 · **Model · effort:** `opus` · `high` (the widest shapes: Tests, first-class,
  forfeits, declarations; a wrong assumption here reaches every user of the main dataset)
- **Owns:** `build_league.py`, `build_all_cricket.py`, `check_built.py`, `datasets.toml`, `Makefile`,
  `tests/**`, `README.md`
- **Read first:** `AGENTS.md`, `docs/DESIGN.md`, `docs/reviews/L1.1-REVIEW.md` (findings 3, 4, 5, 7 describe
  what the league layout loses on other formats), Cricsheet's format page
  (https://cricsheet.org/format/json/), then the code and tests.
- **Build:**
  - **Before writing code,** survey `raw/` with small scripts (never list it into the conversation) for every
    field and shape the three tables use, across all formats: innings keys (`target`, `declared`, `forfeited`,
    `super_over`, `penalty_runs`, `absent_hurt`, `miscounted_overs`), outcome shapes (`by.innings`,
    `bowl_out`, `method`), event keys (`group`, `stage`, `sub_name`), matches with no `event`, innings with no
    overs. Put what you find that the card did not expect in the note.
  - **`make build-all`** writes into `out/all/`:
    - `all_match_info_data.csv` — one row per match in `raw/`. The league match columns, unchanged and in the
      same order, then: `team_type`, `event_group`, `scheduled_overs`, `end_date`. Matches with no competition
      name have a blank `event`.
    - `all_innings_data.csv` — one row per innings: `match_id`, `innings`, `batting_team`, `bowling_team`,
      `runs` (ball runs plus innings-level penalty runs), `wickets`, `balls` (every delivery) and
      `legal_balls`, `target_runs`, `target_overs`, `declared`, `forfeited`, `super_over`,
      `penalty_runs_pre`, `penalty_runs_post`. A forfeited innings with no balls still gets its row.
    - `all_<match_type>_<gender>_ball_by_ball_data.csv` — the league ball columns, unchanged, one file per
      `match_type` and gender found in `raw/` (lower-case in the name).
  - **Shared fixes in `build_league.py`** (they do not change any league file built so far; prove it):
    `result_type` is `innings` for a win by an innings; a bowl-out win names the winner in `eliminator` with
    `method` `bowl out`. Confirm each shape in a raw file first.
  - **Reuse** the league row functions *instead of a second copy, because two builders would drift*.
  - **Checks:** `make check` covers `out/all/` too: the league checks on each ball file against the match
    table; every innings row's match exists; every ball's (match, innings) has an innings row; for every
    innings, `runs` equals the ball file's runs plus the two penalty columns, and `wickets` equals the
    dismissals that count as wickets (say in the README which kinds do not: retired hurt, and any other you
    confirm). It must run in a few minutes on a laptop without loading 11.8 million rows into memory at once.
  - **Tests:** real fixtures added for: a Test won by an innings, a declared innings, a forfeited innings, a
    match with innings-level penalty runs, a match with no competition name, a 5-ball-over match. Whole rows
    pinned by hand as in `tests/test_rows.py`. The league tests stay as they are.
  - **`README.md`:** the new command, the three tables, the notes on what is not carried.
- **Done when:**
  1. `make build-all` builds from the current `raw/`: the match table has one row per raw match file, and the
     ball files together have one row per raw delivery (the note gives both counts and the build time).
  2. `make check` passes on `out/all/` and on the four leagues, and fails on a broken innings total.
  3. For each league in `datasets.toml`, the rows of that league inside the flagship files equal the league's
     own files on every shared column.
  4. The four league builds are byte-identical to before this task (compare with copies taken first).
  5. `make test` passes; no existing test deleted, weakened or skipped.
  6. Standard library only.
- **Verify:** `make test && make build && make build-all && make check`

## L2.2 — the same tables as Parquet

- **Lane:** main · **Colour:** 🟡 · **Model · effort:** `sonnet` · `high`
- **Owns:** `to_parquet.py`, `Makefile`, `requirements.txt`, `tests/**`, `README.md`, `check_built.py`
- **Read first:** `AGENTS.md`, `docs/DESIGN.md`, the L2.1 handoff note.
- **Build:** `make parquet` writes a `.parquet` file beside every CSV in `out/all/`, with DuckDB (the one
  dependency, pinned in `requirements.txt`). Column types are declared, not guessed: ids, names and `ball`
  are text; runs and counts are whole numbers; blanks become nulls. The check compares each Parquet file's
  row count and column names with its CSV.
- **Done when:** every CSV in `out/all/` has a Parquet twin with the same rows and columns; `ball` reads
  back as text (`19.10` stays `19.10`); `make test` passes with DuckDB installed and the Parquet tests skip
  with a clear reason when it is not.
- **Verify:** `make test && make parquet && make check`
