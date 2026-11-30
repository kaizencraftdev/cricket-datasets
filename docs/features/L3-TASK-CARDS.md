# L3 — publish to Kaggle with one command — task cards

Spec: `docs/DESIGN.md` → *How one run works*, *Quality checks before anything is published*, build order
step 4. Everything here is a 🔴 red zone: it writes to a public service under the owner's name.
Starts only after L2 is saved and the owner has confirmed the dataset names (they cannot change later).

Kaggle command-line facts, read from Kaggle's own docs on 30 Nov 2026
(https://github.com/Kaggle/kaggle-cli/blob/main/docs/datasets.md and `datasets_metadata.md`):

- `kaggle datasets create -p <folder>` makes a new dataset, **private by default** (`-u` makes it public).
- `kaggle datasets version -p <folder> -m "<note>"` adds a version; `kaggle datasets metadata <owner/slug> -p
  <folder> --update` updates the page text. `kaggle datasets status <owner/slug>` says whether one exists.
- `-t` / `--keep-tabular` is needed on create and version, or Kaggle converts tabular files (Parquet) to CSV.
- `dataset-metadata.json`: `title` 6–50 characters, `subtitle` 20–80, `id` = `<owner>/<slug>` with a slug of
  3–50, `licenses: [{"name": "ODC-BY-1.0"}]` (accepted by name), `keywords` (existing Kaggle tags only),
  `resources[]` with `path`, `description` and `schema.fields[]` (`name`, `description`, `type`; every column,
  in order), `expectedUpdateFrequency` (`weekly`; set by `metadata --update` only).
- Sign-in for unattended use: the `KAGGLE_API_TOKEN` environment variable, or `~/.kaggle/access_token`; the
  legacy `kaggle.json` still works. The docs do not mention `KAGGLE_USERNAME`/`KAGGLE_KEY`.
- Not stated in the docs, to be found out on the first private upload: size limits, whether a version
  re-uploads every file, whether a title can be changed from the command line.

**Names** (owner handed the choice to the governor, 30 Nov 2026; year-free links *instead of links with a
year range, because a Kaggle link can never change and the old IPL link still says 2008-2022*):

| Key | Kaggle link | Title stem |
|---|---|---|
| `all` | `cricket-complete-dataset` | Cricket Complete Dataset |
| `wpl` | `wpl-complete-dataset` | WPL Complete Dataset |
| `bbl` | `bbl-complete-dataset` | BBL Complete Dataset |
| `wbbl` | `wbbl-complete-dataset` | WBBL Complete Dataset |
| `psl` | `psl-complete-dataset` | PSL Complete Dataset |

## §1 Order

- **L3.1** — the page text and the counts file for every dataset, generated (no network)
- **L3.2** — the publish command, dry run first (talks to Kaggle only when told to)
- **L3.3** — the first real upload, private, run with the owner; the owner makes each dataset public by hand

## L3.1 — every dataset's Kaggle page is written by the build

- **Lane:** main · **Colour:** 🔴 · **Model · effort:** `opus` · `high`
- **Owns:** `kaggle_page.py`, `datasets.toml`, `Makefile`, `tests/**`, `README.md`, `manifests/**`, and in
  `build_league.py` only `load_datasets()`
- **Ruling (governor, 30 Nov 2026):** the all-cricket entry lives in `datasets.toml`, and
  `build_league.load_datasets()` returns only the entries that have `competitions` (the leagues), so the
  league build and league check never see it; one test for the build and one for the check, *instead of
  keeping the all-cricket names as a constant in the page script, because the dataset list must stay one
  file*. The page script reads the whole file itself. Tags are one short shared list in the page script
  *instead of a field per league, because an existing test pins the league entries' fields*.
- **Build:** `make pages` writes, into each built dataset's folder under `out/`, a `dataset-metadata.json`
  with the title (stem plus first and last year), a subtitle with the match and delivery counts, the
  description (what is in it, matches per season, a table of every column and its meaning, good to know,
  source and licence), the per-file and per-column descriptions, the licence, the tags and the owner's
  Kaggle name taken from the environment, never written in a file. The wording follows the owner's existing
  IPL page. It also writes the dataset's counts (matches, deliveries, first and last date, a fingerprint of
  its match ids and of its file contents) for `manifests/<key>.json`. `datasets.toml` gains the all-cricket
  entry. Counts and season tables are computed from the built files; nothing is typed.
- **Done when:** the generated titles, subtitles and slugs are inside Kaggle's length limits for every
  dataset (tested); every column of every file has a description (tested, against the builders' column
  lists); `make pages` is repeatable (same input, same output, byte for byte); no network is used.
- **Verify:** `make test && make pages`

## L3.4 — fix round: the page says only what is true for that dataset

- **Lane:** main · **Colour:** 🔴 · **Model · effort:** `opus` · `high`
- **Owns:** `kaggle_page.py`, `tests/**`, `README.md`
- **Read first:** `docs/reviews/L3.1-REVIEW.md`
- **Build** (governor's rulings on the L3.1 review, 30 Nov 2026):
  - **1, season labels:** the season table gains a computed "Played" column (first and last match date of the
    season); the `season` description and the note say the label is Cricsheet's and point to that column,
    *instead of explaining what `2022/23` means, because the meaning differs by league*.
  - **2, "Every":** league subtitles drop "Every" (`WBBL, ball by ball, 2015 to 2026: …`) *instead of keeping
    it with a caveat, because Cricsheet lacks early matches and a subtitle must be true on its own*. A computed
    note lists seasons whose match numbers have gaps, shown only when there are any.
  - **3, `stage`; 5, `match_type`; 7, `method`:** each description lists the values that occur in that
    dataset, computed, with `match_type` and `method` meanings from Cricsheet's format page; `method` covers
    tie-breaks as well as shortened matches.
  - **4, `date_1`:** "the match's second date, when it has one (a multi-day match or a reserve day)".
  - **6, tests:** each field's type is asserted against `to_parquet.TABLES`; every computed note has an assert
    counted from the fixtures by hand; paired columns (striker / non-striker, winner wickets / winner runs,
    wides / no-balls, byes / leg-byes) are pinned so a swap fails. No golden page file, *because it would
    need rewriting on every wording change and prove little*. The review's 11 missed mutations must each fail
    a test afterwards; list the result in the note.
  - **8:** the league intro says the all-cricket dataset holds every match of every competition, this league
    included.
  - **9:** an unknown `method` value stops the run. **10:** "has no final in the data yet" instead of "in
    progress". **12:** `KAGGLE_USERNAME` must look like a Kaggle name (letters, digits, hyphens) or the run
    stops. **13:** two entries with the same Kaggle link stop the run. **14 (part):** the league penalty note
    gives that league's computed count; README time corrected.
  - Findings 11 and 14 (stray files in the upload folder; a wording-only change must still reach Kaggle) go
    to L3.2.
- **Done when:** `make test && make pages && make check` green; no existing test deleted, weakened or
  skipped; the 11 missed mutations are caught; titles and subtitles still inside Kaggle's limits.
- **Verify:** `make test && make pages && make check`

## L3.2 — one command publishes what changed, and refuses anything that shrank

- **Lane:** main · **Colour:** 🔴 · **Model · effort:** `opus` · `high`
- **Owns:** `publish.py`, `Makefile`, `requirements.txt`, `tests/**`, `README.md`
- **Build:** `make publish-dry` prints, per dataset, what would happen and why: *new* (create, private),
  *changed* (new version, with a note such as "12 new matches, up to 2026-11-25"), *unchanged* (skip), or
  *refused* (fewer matches than `manifests/<key>.json`, or the quality check failed, or the all-cricket
  Parquet files are missing or stale). `make publish` does it, one dataset at a time, and only then updates
  that dataset's `manifests/<key>.json`. It runs the full check itself first and stops before any upload if
  anything fails. It calls the `kaggle` command and nothing else touches the network. It never makes a
  dataset public and never deletes a dataset or a version. From the L3.1 review: it refuses to upload a
  dataset folder that holds anything other than the expected data files and `dataset-metadata.json` (a
  `.DS_Store` or a `.tmp` file would be published as data); and a change to the page text alone counts as
  *page changed* and is sent with `metadata --update`, no new data version.
- **Done when:** with a stand-in `kaggle` command on the path (the tests never reach Kaggle), each of the
  four outcomes is shown to happen, the exact commands and flags are pinned (`-t` present; `-u` and `-d`
  never present), a failed upload leaves the manifest unchanged, and a shrunk dataset is refused.
- **Verify:** `make test && make pages && make publish-dry`

## L3.3 — the first upload, private

Run by the governor with the owner present, after the owner has signed in to Kaggle on this laptop
(`kaggle auth login`, typed by the owner). One small dataset first (WPL), looked at on Kaggle by the owner,
then the rest. The owner makes each dataset public in Kaggle's web page. What the docs did not state (limits,
re-upload, title changes) is written into `docs/DESIGN.md` from what is seen.
