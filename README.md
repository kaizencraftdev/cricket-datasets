# cricket-datasets

Builds open cricket datasets from [Cricsheet](https://cricsheet.org) ball-by-ball data, ready to publish to Kaggle.
Each league gets two CSV files that join on `match_id`: `<league>_match_info_data.csv` (one row per match)
and `<league>_match_ball_by_ball_data.csv` (one row per delivery). Leagues so far: WPL, BBL, WBBL, PSL.

## Commands

```
make fetch                 # download Cricsheet's full set into raw/ (replaces what was there; see below)
make build                 # build every league in datasets.toml into out/<league>/
make build LEAGUE=wpl      # or just one
make check                 # quality checks on what was built; non-zero exit if any fail (see below)
make test                  # the tests (no network; needs pytest)
```

`make fetch` refuses to replace a folder that holds anything other than a previous download (match `.json` files and
Cricsheet's `.txt` files), so a mistyped folder name deletes nothing. It unpacks into a `raw-new-*` folder beside
`raw/`, swaps it in by renaming, and keeps the old copy if the new set has fewer than 90% as many match files.

`make check` fails on: a duplicate match or ball; a ball whose match is missing; `ball` not equal to
`over.ball_in_over`; a missing or empty file; a header that is not exactly the expected column list; and a match that
has a winner but no balls. A match with no balls and no winner (washed out) is allowed.

Building uses only the Python standard library (Python 3.11 or newer). Tests need `python3 -m pip install pytest`.

To add a league, add one entry to `datasets.toml`: a short key, the file prefix, the Kaggle link name (no years in
it), the page title, and the competition names Cricsheet uses for it.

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
  `penalty` column.
- Only the first two dismissals on a ball are kept, and only the first one's fielders.

## Where the data comes from

Match data is from [Cricsheet](https://cricsheet.org), released under the
[Open Data Commons Attribution License (ODC-By) v1.0](https://opendatacommons.org/licenses/by/1-0/). Credit Cricsheet
when you use it. The code in this repository is MIT licensed (see `LICENSE`).
