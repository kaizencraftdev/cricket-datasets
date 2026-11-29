# L1 — league datasets built on the laptop — task cards

Spec: `docs/DESIGN.md` (build order steps 1 and 2). One lane, one builder at a time.

## §1 Order

- **L1.1** — the league builder and the WPL files (built 29 Nov 2026; reviewed in `docs/reviews/L1.1-REVIEW.md`)
- **L1.2** — the dataset list, the download, the quality checks, the tests; BBL, WBBL and PSL (reviewed in `docs/reviews/L1.2-REVIEW.md`)
- **L1.3** — fix round from that review

## L1.1 — one script builds a league's two files

- **Lane:** main · **Colour:** 🟡 · **Model · effort:** built in the planning session; reviewed by a fresh session
- **Owns:** `build_league.py`, `.gitignore`
- **Build:** a script that reads raw Cricsheet match files and writes `<prefix>_match_info_data.csv` and
  `<prefix>_match_ball_by_ball_data.csv` for the competition names it is given.
- **Done when:**
  1. The first 27 match columns and the first 22 ball columns are the owner's IPL layout, same names, same order.
  2. Added after them: `match_type`, `balls_per_over` (match file); `over`, `ball_in_over`, `fielder`,
     `striker_id`, `non_striker_id`, `bowler_id` (ball file).
  3. Run over the IPL matches, the output equals the owner's existing IPL files on every shared column.
  4. The WPL builds: 88 matches as of 29 Nov 2026.
  5. A competition name that matches no file stops the run with an error.
- **Verify:** `python3 build_league.py <raw dir> out/wpl wpl "Women's Premier League"`

## L1.2 — add a league by adding one entry; download, check and test with one command each

- **Lane:** main · **Colour:** 🟡 · **Model · effort:** `sonnet` · `high`
- **Owns:** `build_league.py`, `datasets.toml`, `fetch_raw.py`, `check_built.py`, `Makefile`, `tests/**`,
  `README.md`, `.gitignore`
- **Read first:** `AGENTS.md` (the card and Gotchas), `docs/DESIGN.md`, `build_league.py`,
  `docs/reviews/L1.1-REVIEW.md` (fix every finding it lists that falls in the files above; say so in the note)
- **Build:**
  - **The dataset list, `datasets.toml`** (read with the standard library's `tomllib`, instead of YAML, because
    YAML needs a dependency). One entry per league: a short key (`wpl`), the file prefix, the Kaggle link name
    with no years in it (`wpl-complete-dataset`), the page title stem (`WPL Complete Dataset`), and the list of
    competition names Cricsheet uses for it. Entries: WPL, BBL, WBBL, PSL. Before writing a league's names,
    list the distinct competition names in the raw files and confirm the league has no other spelling.
  - **Rulings on the L1.1 review** (governor, 29 Nov 2026), all in `build_league.py`:
    - Finding 1: a substitute fielder is written `Name (sub)` *instead of the bare name, because a substitute
      must not be counted as that player's catch without the reader knowing*.
    - Finding 2: a fielder entry with no name is written `(sub)` *instead of a blank, because a blank reads as
      "no fielder"*.
    - Finding 3: penalty runs given at innings level stay out of the ball file (see `docs/DESIGN.md` → *Known
      gaps*); say so in the README's notes. No code change.
    - Finding 6: the duplicate-ball check compares `ball` as text.
    - Finding 8: add one more match-file column at the end, `stage`, from the file's event stage (`Final`,
      `Qualifier 1`, ...), blank when there is none. Confirm the field's name and shape in a raw file first.
    - Finding 10: open match files as UTF-8; a missing or empty raw folder gets its own clear message.
    - Findings 4, 5, 7, 9: no change in L1.
    - Add a one-line comment where `fielder` takes only the first dismissal, citing `docs/DESIGN.md`.
  - **The download, `fetch_raw.py`:** fetch Cricsheet's all-matches JSON zip
    (`https://cricsheet.org/downloads/all_json.zip`) and unpack it into `raw/`, replacing what was there.
  - **The build:** `build_league.py` builds every league in the list into `out/<key>/`, or one league when
    asked. Keep the direct four-argument form working too, or replace it and update L1.1's Verify line here.
  - **The quality checks, `check_built.py`:** for each built league — no duplicate match; no duplicate ball
    (match, innings, ball); every ball's match is in the match file; the header starts with the IPL layout
    (Done-when 1 of L1.1); `ball` equals `over.ball_in_over` (compared as text). It prints one line per league with its match and
    ball counts and first and last dates, and exits non-zero on any failure. A match with no balls is allowed
    (washed out).
  - **The tests, `tests/`:** pytest, on real match files copied into `tests/fixtures/` from `raw/` — keep it to
    about six small files chosen to cover: a normal WPL match, a match with a super over, an over of ten or
    more deliveries, a dismissal with two fielders, two dismissals on one ball if any league here has one, and
    a match with no ball bowled. Each test names what a dataset user would see go wrong if it failed.
    Include the two failure cases: an unknown competition name, and a check that fails on a deliberately
    broken built file (written in a temp dir).
  - **`Makefile`:** `fetch`, `build` (with optional `LEAGUE=`), `check`, `test`.
  - **`README.md`:** what the repo does, the four commands, where the data comes from and its licence
    (ODC-By, credit Cricsheet). Short.
  - **`.gitignore`:** add `.agents/` and `.proof/`.
- **Done when:**
  1. `make fetch` leaves the full Cricsheet set in `raw/` (more than 22,000 match files).
  2. `make build` writes two files for each of WPL, BBL, WBBL and PSL; match counts are at least 88, 662, 519
     and 357 (the counts in a September copy; newer seasons may have added matches).
  3. `make check` passes for all four and fails, non-zero, on a broken file.
  4. `make test` passes with no network and no use of `raw/` or `out/`.
  5. Adding a league needs only a new entry in `datasets.toml`.
  7. Run over the IPL matches, the output still equals the owner's existing IPL files on every shared column
     (the files are outside this repo; the governor runs this check at landing, the builder need not).
  6. Standard library only for building; pytest only for tests.
- **Verify:** `make test && make build && make check`

## L1.3 — fix round: the checks and the tests catch a wrong dataset

- **Lane:** main · **Colour:** 🟡 · **Model · effort:** `sonnet` · `high`
- **Owns:** `check_built.py`, `fetch_raw.py`, `tests/**`, `README.md`, `.gitignore`
- **Read first:** `AGENTS.md`, `docs/reviews/L1.2-REVIEW.md` (findings and the mutation list), `docs/DESIGN.md` →
  *Quality checks before anything is published*, then the files above and `build_league.py` (read only: the
  review found its output correct; do not change it).
- **Build** (governor's rulings on the L1.2 review, 29 Nov 2026):
  - **Finding 1:** a test that builds two or more leagues from the fixtures and shows each league's files hold
    only that league's matches.
  - **Findings 2 and 11:** tests that pin whole ball rows, every column, for a few real deliveries from the
    fixtures: an ordinary ball, a wide, a no-ball, a dismissal with a fielder, and the second of two dismissals
    on one ball (with `fielder` from the first dismissal). The expected values are written out in the test,
    read off the fixture file by you, *instead of computed by the code under test*. After this, each of the
    review's mutations M4, M5, M6, M7, M9 and M12 must make at least one test fail; try each in a temp copy
    and list the result in the note.
  - **Finding 3:** `make check` must fail on: an empty match file or ball file; a header that is not exactly
    the full expected column list, added columns included (import the lists from `build_league.py`
    *instead of copying them, so they cannot drift*); a match that has a winner but no balls. A match with no
    balls and no winner is still allowed (washed out). Before fixing the rule for "winner but no balls", look
    in `raw/` for matches with a winner and no deliveries (awarded or forfeited games) and, if any league here
    has one, allow exactly that case and say so. Never-shrink stays out: it belongs to the publish step.
  - **Finding 4:** correct the README line: a blank `match_number` does not by itself mean a knockout; `stage`
    names knockouts, and some league matches have neither.
  - **Findings 5–8, `fetch_raw.py`:** unpack into a sibling staging folder that is git-ignored; swap by
    renaming (old aside, new in, then delete old) so an interrupted run never loses both copies; refuse to
    replace a folder that holds anything other than a previous download (match JSON files and Cricsheet's
    text files), so a mistyped argument cannot delete other work; fail if two zip entries share a base name;
    fail and keep the old copy if the new set has fewer than 90% as many match files as the old one.
    Each with a test (no network: the tests already build small zips locally).
  - Findings 9 and 10 are page text for the publish step: no change.
- **Done when:**
  1. `make test` passes; no existing test deleted, weakened or skipped.
  2. Mutations M4, M5, M6, M7, M9 and M12 from the review are each caught by a test.
  3. `make check` passes on the four built leagues and fails on each broken case named under Finding 3.
  4. `fetch_raw.py` given a folder containing other files refuses and deletes nothing.
  5. `build_league.py`, `datasets.toml` and `Makefile` are unchanged.
- **Verify:** `make test && make build && make check`
