# cricket-datasets

Builds open cricket datasets from [Cricsheet](https://cricsheet.org) ball-by-ball data, ready to publish to Kaggle.
Each league gets two CSV files that join on `match_id`: `<league>_match_info_data.csv` (one row per match)
and `<league>_match_ball_by_ball_data.csv` (one row per delivery). Leagues so far: WPL, BBL, WBBL, PSL.

The all-cricket dataset holds every match Cricsheet has, all formats, men and women, in three tables (see below).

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

## The Kaggle pages

`make pages` writes, for every dataset in `datasets.toml` that has been built, its Kaggle page as
`out/<key>/dataset-metadata.json`. The page has the title (the page title and the first and last year), a subtitle
with the match and delivery counts, the description (what is in it, matches per season, or per year for the
all-cricket set, a table of every column and its meaning, good to know, source and licence), a description of every
file and every column in file order (the Parquet files too), the licence `ODC-BY-1.0` and the tags. It also writes the
dataset's counts to `out/manifests/<key>.json`: matches, deliveries, first and last date, a SHA-256 fingerprint of
the match ids, and the rows and SHA-256 of every CSV. Only the CSVs are fingerprinted, because Parquet files with the
same values come out slightly different from run to run, and `make check` proves the Parquet files hold the CSVs'
values. The counts file sits outside the dataset's folder because Kaggle uploads every file in that folder as data.
Every count and table is read from the built files, and the same files always give the same output, byte for byte.
Column meanings that list values (`stage`, `method`, `match_type`, ...) list only the values in that dataset, and a
Good-to-know note appears only where that dataset's files show it, with its count. A league's penalty-run note is
counted from the all-cricket innings file when `out/all/` is built. It takes about 12 seconds for all five
datasets, and nothing is uploaded and no network is used.

The Kaggle owner name comes from the `KAGGLE_USERNAME` environment variable and goes only into the page's `id`
(`<owner>/<link name>`) and the league pages' link to the all-cricket dataset; `make pages` stops if it is not set or
is not a Kaggle name (letters, digits and hyphens).
The all-cricket dataset needs its Parquet files (`make parquet`) first. A page whose title, subtitle or link name is
outside Kaggle's limits (6 to 50, 20 to 80 and 3 to 50 characters) stops the run, and so do two entries with the same
Kaggle link name and a `method` value that `kaggle_page.py` has no meaning for (add it to `METHODS` first).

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
