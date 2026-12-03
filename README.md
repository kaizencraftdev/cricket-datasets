# cricket-datasets

Builds open cricket datasets from [Cricsheet](https://cricsheet.org) ball-by-ball data, ready to publish to Kaggle.
Each league gets two CSV files that join on `match_id`: `<league>_match_info_data.csv` (one row per match)
and `<league>_match_ball_by_ball_data.csv` (one row per delivery). Leagues so far: WPL, BBL, WBBL, PSL, IPL.

The all-cricket dataset holds every match Cricsheet has, all formats, men and women, in three tables (see below).

## The datasets

| Dataset | Kaggle link name | What it holds |
|---|---|---|
| [Cricket Complete Dataset](https://www.kaggle.com/datasets/biswajitbrahmma/cricket-complete-dataset) | `cricket-complete-dataset` | Every match Cricsheet has, all formats, men and women |
| [WPL Complete Dataset](https://www.kaggle.com/datasets/biswajitbrahmma/wpl-complete-dataset) | `wpl-complete-dataset` | Women's Premier League |
| [BBL Complete Dataset](https://www.kaggle.com/datasets/biswajitbrahmma/bbl-complete-dataset) | `bbl-complete-dataset` | Big Bash League |
| [WBBL Complete Dataset](https://www.kaggle.com/datasets/biswajitbrahmma/wbbl-complete-dataset) | `wbbl-complete-dataset` | Women's Big Bash League |
| [PSL Complete Dataset](https://www.kaggle.com/datasets/biswajitbrahmma/psl-complete-dataset) | `psl-complete-dataset` | Pakistan Super League |
| [IPL Complete Dataset](https://www.kaggle.com/datasets/biswajitbrahmma/ipl-complete-dataset-2008-2022) | `ipl-complete-dataset-2008-2022` | Indian Premier League |

Every dataset's Kaggle page has a table, *All datasets in this family*, that links to the others, with each one's
competition and first and last year of play, read from its counts file.

## Commands

```
make fetch                 # download Cricsheet's full set into raw/ (replaces what was there; see below)
make build                 # build every league in datasets.toml into out/<league>/
make build LEAGUE=wpl      # or just one
make build-all             # build the all-cricket dataset into out/all/ (about 2 minutes, about 2 GB)
make parquet              # write a Parquet file beside every CSV in out/all/ (needs DuckDB, see below)
make check                 # quality checks on what was built; non-zero exit if any fail (see below)
make check LEAGUE=all      # or only out/all/
KAGGLE_USERNAME=<name> make pages   # write each built dataset's Kaggle page and counts file (see below)
KAGGLE_USERNAME=<name> make publish-dry   # say what would be sent to Kaggle and why; sends nothing (see below)
KAGGLE_USERNAME=<name> make publish       # send what changed to Kaggle, private (or DATASET=wpl for one)
make adopt DATASET=ipl FROM=<folder>      # first counts file of a dataset already on Kaggle (see below)
make test                  # the tests (no network; needs pytest)
```

`make fetch` refuses to replace a folder that holds anything other than a previous download (match `.json` files and
Cricsheet's `.txt` files), so a mistyped folder name deletes nothing. It unpacks into a `raw-new-*` folder beside
`raw/`, swaps it in by renaming, and keeps the old copy if the new set has fewer than 90% as many match files.

`make check` fails on: a duplicate match or ball; a ball whose match is missing; `ball` not equal to
`over.ball_in_over`; a missing or empty file; a header that is not exactly the expected column list; and a match that
has a winner but no balls. A match with no balls and no winner (washed out) is allowed. On `out/all/` it also fails
on: a duplicate innings; an innings whose match is missing; balls whose innings has no innings row; an innings whose
`runs` are not its balls' runs plus its two penalty columns; an innings whose `wickets` are not the wickets on its
balls (see the notes for which dismissals count); and an innings whose `balls` or `legal_balls` are not the
deliveries in its ball file. The check keeps its own list of dismissals that are not wickets, and one short list of
innings that may hold more wickets than the ball file shows (see the notes). It also fails on a dismissal kind it has
never seen (it knows the 14 in Cricsheet's files today), naming it, so a new kind is decided on and not counted as a
wicket by default. `make check` with no `LEAGUE` checks `out/all/` too once
`make build-all` has made it, and says `all: not built` before then.

Building the CSVs uses only the Python standard library (Python 3.11 or newer). Tests need
`python3 -m pip install pytest`. `make parquet` needs DuckDB (`python3 -m pip install -r requirements.txt`); the
tests of the Parquet files are skipped when DuckDB is not installed.

To add a league, add one entry to `datasets.toml`: a short key, the file prefix, the Kaggle link name (no years in
it), the page title, and the competition names Cricsheet uses for it. The last entry, `[all]`, is the all-cricket
dataset's Kaggle link name and page title; it has no competition names, so `make build` and `make check` skip it.
Three optional fields add a dataset's own text to its generated page: `notes`, extra lines added in order at the end
of its *Good to know* list; `tags`, extra tags added after the shared ones (a tag already there, in any capitals, is not
repeated); and `changes`, what changed for the dataset's users, oldest first, each line starting with its date
(`3 Dec 2026: ...`). Lines are only ever added to `changes` at the end. The page shows them newest first under
*What changed*, just before *Source and licence*; the counts file records how many there are, and the next new
version's note on Kaggle starts with the lines added since the last version (see Publishing). Each field is a list of
one-line text that does not start with `#`; anything else stops `make pages`, naming the entry and the field. An entry
without them gets the same page as before, byte for byte. The IPL entry uses all three (team renames, the venue-name
change, its starter notebook; its extra tags; the 3 Dec 2026 change).
A second IPL notebook, `notebooks/ipl-beyond-the-basics.ipynb` ("IPL: fielders, phases and play-offs"), uses the added columns; to run it on a laptop, set `IPL_DATA` to the folder that holds the two IPL files.

## The Kaggle pages

`make pages` writes, for every dataset in `datasets.toml` that has been built, its Kaggle page as
`out/<key>/dataset-metadata.json`. The page has the title (the page title and the first and last year), a subtitle
with the match and delivery counts, the description (what is in it, matches per season, or per year for the
all-cricket set, a table of every column and its meaning, good to know, the family table, source and licence), a description of every
file and every column in file order (the Parquet files too), the licence `ODC-BY-1.0`, the tags (with the entry's
own, see above), the Sources line
(Cricsheet, its address and the licence) and the update frequency, `weekly`. It also writes the dataset's counts to
`out/manifests/<key>.json`: matches, deliveries, first and last date, a SHA-256 fingerprint of the match ids, and the
rows and SHA-256 of every CSV. Only the CSVs are fingerprinted, because Parquet files with the same values come out
slightly different from run to run, and `make check` proves the Parquet files hold the CSVs' values. The counts file
sits outside the dataset's folder because Kaggle uploads every file in that folder as data. Every count and table is
read from the built files, and the same files always give the same output, byte for byte. Column meanings that list
values (`stage`, `method`, `match_type`, ...) list only the values in that dataset, and a Good-to-know note appears
only where that dataset's files show it, with its count. A league's penalty-run note is counted from the all-cricket
innings file when `out/all/` is built. It takes about 13 seconds for all six datasets (most of it the all-cricket set),
and nothing is uploaded and no network is used.

The family table (*All datasets in this family*, just before *What changed*, or before *Source and licence* when there is
none) has one row per entry of `datasets.toml`, the all-cricket dataset first: the page's own dataset in bold, the others
linked, each with its competition and first and last year of play (the all-cricket row: every match, all formats), read
from the dataset's counts file; a dataset not built in this run has the name and link only. So `make pages` writes every
counts file first and every page after, and a page's text depends on the other datasets' counts, never on the order they
were built in.

The Kaggle owner name comes from the `KAGGLE_USERNAME` environment variable and goes only into the page's `id`
(`<owner>/<link name>`) and the links in the page's text (to the all-cricket dataset and the family table); `make pages` stops if it is not set or
is not a Kaggle name (letters, digits and hyphens).
The all-cricket dataset needs its Parquet files (`make parquet`) first. A page whose title, subtitle or link name is
outside Kaggle's limits (6 to 50, 20 to 80 and 3 to 50 characters) stops the run, and so do two entries with the same
Kaggle link name and a `method` value that `kaggle_page.py` has no meaning for (add it to `METHODS` first).
The counts file also holds a fingerprint of the page (everything on it except its `id`, with the owner name taken
out), so a change to the page text alone is noticed, and the sorted list of every match id, one per line (about
340 KB for the all-cricket set), so the publish step can tell whether any published match is missing. No counts file
holds the owner name.

## Publishing

Install Kaggle's command-line tool once (`python3 -m pip install -r requirements-publish.txt`; building does not need
it), and sign in with Kaggle's own login command, `kaggle auth login`, typed by the owner. On the laptop this repo
never handles the Kaggle key; the weekly run on GitHub gets it from the repo's secrets (see below).

`KAGGLE_USERNAME=<name> make publish-dry` runs the full quality check (and, for the all-cricket set, also requires
every Parquet file and compares it with its CSV), writes the pages again, and prints one line per dataset: what would
happen and why, with the matches and deliveries published before and now. It compares each fresh counts file,
`out/manifests/<key>.json`, with the published one, `manifests/<key>.json`:

- **new**: not published from here before, so it is created on Kaggle, private, and then its page is updated,
  because create ignores the Sources line and the update frequency (refused in the real run if Kaggle already has it:
  restore `manifests/<key>.json` from git, because only that file proves the dataset has not shrunk);
- **changed**: the data differs, so a new version is made, with a note such as "12 new matches, up to 2026-11-25"
  (or "corrections to existing matches" when the number of matches is the same); when the page text differs too, the
  page update follows, because a new version does not carry the title. When the entry's `changes` has lines that
  the published counts file has not counted (a counts file without the field has counted none), the note starts with
  those lines, oldest first, one per line, so Kaggle's version history says what changed. When the note would be
  longer than 500 characters, the change lines are cut at a word with `…` and the note "12 new matches, ..." is
  kept whole at the end (the page has the full text). When only the page changed, the page update carries the new
  lines;
- **page changed**: only the page text differs, so the page is updated and no new data version is made;
- **unchanged**: skipped;
- **refused**: a published match is missing from the build (up to ten are named; to accept a real removal, edit
  that dataset's `manifests/<key>.json` by hand), a published counts file whose `changes` is not a whole number of
  zero or more, a failed check, missing or stale Parquet files, or a file in the
  dataset's folder that is not one of its data files or `dataset-metadata.json` (a `.DS_Store`, a `.tmp` file). The
  file is not deleted; move it out. When any dataset is refused, nothing is published at all.

The dry run never runs `kaggle` and never uses the network. `KAGGLE_USERNAME=<name> make publish` does the same and
then sends each dataset with `kaggle`, one at a time, smallest first and the all-cricket set last. Before the first
send it checks that `kaggle --version` is the version pinned in `requirements-publish.txt` (with the `kagglesdk` it
was checked against pinned beside it): every send needs that version, and with any other one nothing is sent. When a
dataset is new, it then reads the owner's own list once, `kaggle datasets list --mine --csv`, page by page until
Kaggle prints "No datasets found", and a dataset is on Kaggle only if its `<owner>/<link name>` is in that list,
exactly. (`kaggle datasets status` cannot tell: Kaggle answers "You don't have access to this resource." both for a
dataset that does not exist and for one you may not see.) A listing that fails or does not look like Kaggle's list
stops the run; the list itself is not printed. A send counts only when `kaggle` exits 0 and prints Kaggle's own
success line ("Your private Dataset is being created", "Dataset version is being created", "successfully updated
dataset metadata"). `manifests/<key>.json` is written only after that, and the run stops at the first failure; commit
the new counts files afterwards. `kaggle` is run without the `VERBOSE` and `VERBOSE_OUTPUT` settings, which would make
it print the sign-in token.

A page update never changes who can see a dataset: it first downloads the dataset's current page from Kaggle into a
temp folder, reads whether it is private (`isPrivate`) and its licence, and sends our page with those same values from
a temp copy (the page in `out/` stays without them). The licence goes back exactly as Kaggle reports it (`ODC
Attribution License (ODC-By)`), because Kaggle's page update refuses our short name `ODC-BY-1.0` ("You've specified an
invalid license") while create accepts only that one. If it cannot read either value, it sends nothing and stops.
After a create or a new version, Kaggle needs a little while before the page can be read, so the page update first
waits until `kaggle datasets status` prints `ready`, asking every 15 seconds for at most 30 minutes; only Kaggle's
still-processing answers (and its "You don't have access" answer while a new dataset is not yet visible) mean wait,
and any other answer, or the 30 minutes running out, stops the run before the page is sent. The counts file is written
the moment Kaggle confirms a create or a new version, with the new data's fingerprint and the old page fingerprint
(none after a create), and written again once the page update succeeds; so a run whose page update fails, or that is
cut off, leaves a counts file from which the next run sends only the page. A dataset whose downloaded page has no
`isPrivate` is read as public only when the download succeeded and the page has its title and is this dataset's (same
owner and link), and never in the page update straight after a create: there only `isPrivate: true` is accepted,
because Kaggle has just said the dataset is private. A page update replaces the page's collaborators with the page
file's, which has none, so collaborators added by hand on Kaggle's site are removed by the next page update. It also
replaces the *Sources* text with ours, and may drop a cover image set by hand on the site.

If Kaggle has a dataset from a run whose create was never confirmed (no counts file was written, so every later run
refuses it as "on Kaggle"), check the dataset on Kaggle's site, then copy `out/manifests/<key>.json` into `manifests/`
by hand; the next run then sends only what differs.

`DATASET=wpl` acts on one dataset (naming one that is not built fails). Datasets start private: the owner looks at
each one and makes it public on Kaggle's site. Nothing here makes a dataset public or deletes a dataset or a version.

## A dataset that is already on Kaggle

A dataset made on Kaggle before this repo (the IPL dataset) has no counts file here, so `make publish` refuses it as
"on Kaggle". To bring it in, download its files as they are on Kaggle now into an empty folder, then run

```
make adopt DATASET=ipl FROM=<folder>
```

It writes `manifests/ipl.json` from those files: the same fields `make pages` writes (matches, deliveries, first and
last date, the match ids, each file's rows and fingerprint), and no page fingerprint. The next `make publish` then
sends a new version and the page update, and refuses a build that has lost any match that is on Kaggle. It refuses,
writing nothing, when the key is not a league in `datasets.toml`, `manifests/<key>.json` is already there, the folder
holds anything but that league's two files, a file's header does not start with the IPL layout's columns in order (a
file with only those columns, as the IPL dataset has on Kaggle, is fine), a ball's match is not in the match file, a
match id repeats, or the match file has no matches. It prints each file's rows and SHA-256, to compare with the
download. It never runs `kaggle` and never uses the network. Commit the new counts file.

## The weekly run

Every Monday at 03:17 UTC, GitHub runs `.github/workflows/publish.yml` on `main`: it checks out the branch's newest
commit, installs its packages from `requirements-publish.lock`, downloads Cricsheet, builds every dataset and its
Parquet files, runs the tests, prints the dry run, then runs `make publish`, with the same checks and rules as on the
laptop, so only new and changed datasets are sent, private. It signs in to Kaggle with the repo
secrets `KAGGLE_USERNAME` (the owner name, which the pages need) and `KAGGLE_API_TOKEN` (a Kaggle API token), which
only the sign-in check and the publish step get (the dry run gets the owner name, for the page ids). The run's
summary page shows the dry run's and the publish's lines, with the owner name written `<owner>`.

- **Sign-in check:** on a real run, just before `make publish`, the run reads the owner's Kaggle list (printing none
  of it) and goes on only if it lists at least one dataset: a wrong sign-in does not always make Kaggle refuse, it
  can list none. Otherwise it stops with "Kaggle sign-in failed: the token is missing, wrong or expired; check the
  KAGGLE_USERNAME and KAGGLE_API_TOKEN secrets". Nothing was sent. Make a new token on Kaggle (Settings → API
  Tokens → *Generate New Token*), put it in the `KAGGLE_API_TOKEN` repo secret (GitHub: Settings → Secrets and
  variables → Actions), and run again.
- **Run it now:** Actions → *publish* → *Run workflow*. A real run starts only from `main`; from any other branch it
  stops in its first step. Tick **dry_run** to see what would be sent, from any branch; nothing is sent and nothing
  is committed.
- **Where the counts go:** after the publish step, whether it succeeded or failed, the run commits the changed
  `manifests/*.json`, and nothing else, straight to `main`, as `github-actions[bot]`. That push does not start
  another run, nor the tests. The run also keeps those files for 30 days, as *counts-files* on its page, in case the
  push fails.
- **One at a time:** a run started while another is going waits for it; an upload is never cancelled. The publish
  step stops after 4 hours, the whole run after 5.
- **A failed run** means nothing wrong was published: every check runs before anything is sent, and a dataset's
  counts file is saved only once Kaggle has taken it. Read the log of the step that failed, then *Re-run jobs* or
  *Run workflow* again: either starts from the newest counts files, and sends only what still differs. If the last
  step says the counts files were *not saved*, Kaggle has data that `manifests/` does not describe: a new version is
  simply sent again next time, but a new dataset is refused as "on Kaggle" until its counts file is put back, from
  the run's *counts-files* (copy that dataset's file into `manifests/` and commit it).
- **Schedules run only from `main`.** GitHub turns a schedule off after 60 days with no activity in the repo, and
  emails the owner; turn it back on under Actions. A week with new matches commits counts files, which should count
  as activity (not yet seen); nothing else here keeps it alive.
- **The packages** are installed with `pip install --require-hashes`, so every package, with the ones the Kaggle tool
  pulls in, is the exact file that was checked. After changing `requirements.txt`, `requirements-publish.txt` or the
  pytest version in the workflows, make the lock again with [uv](https://docs.astral.sh/uv/) and commit it:

  ```
  echo "pytest==9.2.0" | uv pip compile --no-cache --generate-hashes --python-platform x86_64-unknown-linux-gnu \
    --python-version 3.13 requirements.txt requirements-publish.txt - -o requirements-publish.lock
  ```

  then put back the three comment lines at its top. `make test` checks that the lock and the requirement files agree.

`.github/workflows/test.yml` runs `make test` on every pull request and on every push to `dev` and `main`, with no
secrets. The bot's counts commits do not start it, because a push made with the run's own token starts no run.

## The all-cricket dataset

`make build-all` writes into `out/all/`:

| File | One row is | Columns |
|---|---|---|
| `all_match_info_data.csv` | a match | the league match columns, in the same order, then `team_type` (`international` or `club`), `event_group` (the group within a tournament), `scheduled_overs` (blank for Tests and other multi-day matches) and `end_date` (the last day) |
| `all_innings_data.csv` | one team's innings | `match_id`, `innings`, `batting_team`, `bowling_team`, `runs`, `wickets`, `balls`, `legal_balls`, `target_runs`, `target_overs`, `declared`, `forfeited`, `super_over`, `penalty_runs_pre`, `penalty_runs_post` |
| `all_<match_type>_<gender>_ball_by_ball_data.csv` | a delivery | the league ball columns, unchanged; one file per format and gender (`t20`, `it20`, `odi`, `odm` one-day domestic, `test`, `mdm` multi-day domestic; `male`, `female`) |

The files join on `match_id`, and the innings and ball files on (`match_id`, `innings`).

`make parquet` writes a `.parquet` file beside each of these CSVs, with the same rows and columns, written with
DuckDB (zstd compression). The types are declared, not guessed. Text: ids (`match_id` and the three player ids),
names, `season`, `event_group` (numbers and text), `target_overs` (`10.3` is ten overs and three balls), `date_1` and
`ball` (`19.10` stays `19.10`). Whole numbers: runs, wickets, counts, `innings`, `over`, `ball_in_over`,
`match_number`, `scheduled_overs`, `balls_per_over`. Dates: `date`, `end_date`, `start_date`. True or false:
`declared`, `forfeited`, `super_over`. A blank in the CSV is a null in Parquet. A value that does not fit its type
stops `make parquet`; nothing is rounded. Every column of every table is named in `to_parquet.py` with its type: a
CSV column it does not name, or a named column the CSV lacks, stops the run with the column named. The files are
renamed into place only when every table has been written, so a run that stops leaves the previous set whole.
When Parquet files are there, `make check` compares each one with its CSV: row count, column names and every value of
every column (CSV read as text, Parquet cast back to the CSV's spelling), so a Parquet file left over from an earlier
build fails with the table and column named. This adds about 30 seconds to the check and uses about 1.3 GB of memory.

- `runs` is the innings total: the runs off every ball plus the penalty runs given to the batting side before the
  innings (`penalty_runs_pre`) or after it (`penalty_runs_post`). Unlike a league ball file, it is never 5 short.
- `wickets` counts every dismissal except `retired hurt` and `retired not out`: those batters are not out and may
  come back. `retired out` is a wicket.
- `balls` counts every delivery; `legal_balls` leaves out wides and no-balls.
- `target_runs` and `target_overs` are the target Cricsheet gives a chasing side (blank otherwise). `target_overs`
  is written in overs and balls (`10.3` is ten overs and three balls) when a target was revised.
- `declared`, `forfeited` and `super_over` are `True` or `False`. A forfeited innings has its row, with no balls.
- `result_type` is `innings` for a win by an innings (`winner_runs` then holds the runs margin). A match decided by a
  bowl-out is a tie with the bowl-out winner in `eliminator` and `method` `bowl out`, like a super-over winner.
- A match with no competition name (89 as of Nov 2026) has a blank `event`.
- `result_type` is `defended` when the winner won by runs, `chased` when by wickets. `defended` therefore also covers
  about 154 matches (as of 30 Nov 2026, mostly Duckworth-Lewis) where the side batting second won by runs because it
  was ahead on the rain rule when play stopped. It is blank for about 6 matches (as of 30 Nov 2026) that have a winner
  and no margin: awarded matches, or one decided on wickets lost.

## Notes on the data

- The first columns of each file follow the layout of the author's existing IPL dataset, in the same order.
  Columns are only ever added at the end, never renamed or removed.
- `ball` is written `over.delivery` (`19.10`), which breaks if read as a number. Use the whole-number columns
  `over` and `ball_in_over` instead. `ball_in_over` counts every delivery, wides and no-balls included.
- `fielder` is the fielder(s) of the first dismissal on the ball, joined with ` / `. A substitute fielder is
  written `Name (sub)`, and a substitute Cricsheet does not name is written `(sub)`.
- `stage` is `Final`, `Qualifier 1`, ... for knockout matches, otherwise blank. A blank `match_number` does not by
  itself mean a knockout: some league matches have neither (111 BBL matches, as of Nov 2026). Use `stage` to pick out
  knockouts.
- Penalty runs awarded to a team between deliveries (not on a ball) are not in the ball file, so a team's total
  summed from the ball file can be 5 runs short in those matches. Penalty runs given on a delivery are in the
  `penalty` column. The all-cricket innings table carries the others.
- Only the first two dismissals on a ball are kept, and only the first one's fielders. One match has more on one ball
  (1483765: ten batters retired out on one delivery); its innings row has all ten wickets.
- Cricsheet marks some overs as miscounted. About 85 limited-overs innings (as of 30 Nov 2026) therefore show one or
  two more `legal_balls` than their overs allow; the extra ball is Cricsheet's own count, and nothing is removed.
- A super over ends after two wickets, yet one super-over innings (1064706, innings 4) has 3 in Cricsheet's data
  (as of 30 Nov 2026); it is kept as given.
- Not carried: the bowl-out's individual deliveries, a series name (`sub_name`, 90 matches), powerplays, players
  absent hurt, overs Cricsheet marks as miscounted, reviews, replacements, and whether a four was run.

## Where the data comes from

Match data is from [Cricsheet](https://cricsheet.org), released under the
[Open Data Commons Attribution License (ODC-By) v1.0](https://opendatacommons.org/licenses/by/1-0/). Credit Cricsheet
when you use it. The code in this repository is MIT licensed (see `LICENSE`).
