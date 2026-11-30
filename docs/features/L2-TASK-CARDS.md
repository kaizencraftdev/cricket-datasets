# L2 — the all-cricket dataset built on the laptop — task cards

Spec: `docs/DESIGN.md` → *What goes in the datasets* (the flagship paragraphs) and build order step 3.
Starts only after L1 is saved. One lane, one builder at a time.

## §1 Order

- **L2.1** — the three flagship tables as CSV, with their checks and tests
- **L2.3** — fix round from `docs/reviews/L2.1-REVIEW.md` (built before L2.2)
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

## L2.3 — fix round: the innings checks stand on their own

- **Lane:** main · **Colour:** 🟡 · **Model · effort:** `sonnet` · `high`
- **Owns:** `check_built.py`, `tests/**`, `README.md`
- **Read first:** `AGENTS.md`, `docs/reviews/L2.1-REVIEW.md` (findings and its mutation table), the L2.1 card
  above, then `check_built.py`, `build_all_cricket.py` (read only: the review found its output correct on
  every match; do not change it or `build_league.py`) and `tests/test_all_cricket.py`.
- **Build** (governor's rulings on the L2.1 review, 30 Nov 2026):
  - **Finding 1:** the check keeps its own written-out list of dismissal kinds that are not wickets
    *instead of importing the builder's, because a check that shares the builder's list cannot catch the
    builder's mistake*. Add a real fixture from `raw/` with a `retired not out` and pin its innings row by
    hand. The review's mutation 7 must then fail a test and fail the real check.
  - **Finding 2:** the allowance for more wickets than the ball file shows applies only to innings named in
    a short written-out list in the check (today one: match 1483765, the innings with ten retired out on one
    ball; confirm which innings), each with a comment saying why, *instead of every innings that has a
    two-dismissal ball, because that let a too-high value pass in 17 innings*. Add a test that a too-high
    `wickets` fails in an innings with a two-dismissal ball that is not on the list. Mutation 8 must fail.
  - **Finding 7:** the check also compares each innings row's `balls` and `legal_balls` with the ball
    files, in the same pass and with flat memory. Mutation 9 must then fail the real check too.
  - **Finding 9:** the retired-hurt test pins its expected number by hand.
  - **Findings 3, 4, 8, `README.md` notes only:** `defended` means "won by runs", including 154 matches
    where the side batting second won by runs on a rain rule; `result_type` is blank for 6 matches with a
    winner and no margin (awarded, or decided on wickets lost); 85 limited-overs innings have one or two
    more legal balls than their overs allow because Cricsheet marks an over as miscounted; one super-over
    innings has 3 wickets. Give counts as "about" or "as of 30 Nov 2026", since they move.
  - Findings 5 and 6: no change (6 is handled by the publish step).
- **Done when:**
  1. `make test` passes; no existing test deleted, weakened or skipped.
  2. The review's mutations 7 and 8 each fail a test; mutations 7 and 9 each fail the real check (try them
     in a temp copy of the repository and of a small built set; list results in the note).
  3. `make check` still passes on `out/all/` and the four leagues, in about the same time and memory.
  4. `build_all_cricket.py`, `build_league.py`, `datasets.toml` and `Makefile` are unchanged.
- **Verify:** `make test && make check`

## L2.4 — fix round: a stale or mistyped Parquet file cannot pass

- **Lane:** main · **Colour:** 🟡 · **Model · effort:** `sonnet` · `high`
- **Owns:** `to_parquet.py`, `check_built.py`, `tests/**`, `README.md`
- **Read first:** `docs/reviews/L2.2-REVIEW.md`, and the section appended to `docs/reviews/L2.1-REVIEW.md`.
- **Build** (governor's rulings, 30 Nov 2026):
  - **Finding 1:** when Parquet files exist, the check compares every value of every column with the CSV
    (CSV read as text; Parquet cast back to the CSV's spelling) *instead of a recorded hash or file time,
    because comparing the values proves the thing itself and needs no state*. A stale or edited file fails
    with the table and column named. Keep DuckDB's memory capped; report the added time.
  - **Finding 2:** `to_parquet.py` has its own written-out type for every column of every table, text
    columns included. A CSV column it does not name, or a named column the CSV lacks, stops the run with the
    column named *instead of defaulting to text, because a new count column would silently ship as text*.
    A test adds a column to a temp CSV and expects the stop.
  - **Finding 4:** convert every table to its `.tmp` file first and rename them all only when every table
    has succeeded; remove leftover `.tmp` files at the start of a run. A run that stops partway leaves the
    previous set whole.
  - **Finding 7 (L2.3 note):** the check keeps a written-out list of every dismissal kind it knows (the 14 in
    the raw files today, confirmed by a scan) and fails on a kind it has never seen, naming it *instead of
    counting an unknown kind as a wicket without a word*.
  - Findings 3, 5, 6, 8: no change (3 is the publish step's job: it must require the Parquet files).
- **Done when:**
  1. `make test` passes with DuckDB and, with DuckDB hidden, skips only Parquet tests; nothing deleted,
     weakened or skipped otherwise.
  2. Editing a name in a built CSV without rerunning `make parquet` makes the check fail (a test, on a temp
     fixture build).
  3. `make parquet && make check` passes on `out/all/`; the note gives both times.
  4. `build_league.py`, `build_all_cricket.py`, `datasets.toml`, `Makefile` are unchanged.
- **Verify:** `make test && make parquet && make check`
