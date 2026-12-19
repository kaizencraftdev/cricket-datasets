# Design: cricket datasets on Kaggle, kept fresh automatically

Status: all five steps of the build order are done. All five datasets are on Kaggle since 30 Nov 2026 and
public since 2 Dec 2026, and the weekly schedule is live on `main` since 1 Dec 2026. Still to see: a run with
new matches.

## What we are building

A small public pipeline that turns Cricsheet's open match files into Kaggle datasets and
keeps them up to date without anyone doing it by hand.

It publishes two kinds of dataset:

- **One flagship:** every match Cricsheet has, all formats, men and women.
- **Small league datasets:** one per league (WPL, BBL, PSL, ...), because people search
  Kaggle by league name. Each one links back to the flagship.

## Decisions taken (29 Nov 2026)

| Decision | Choice |
|---|---|
| Shape | Flagship plus per-league datasets |
| Where it runs | GitHub Actions in this repo, proven on the laptop first |
| How often | Weekly, plus a manual "run now" button for big match days |
| Existing IPL dataset | Left exactly as it is. It is an older project and is not part of this pipeline for now (changed 3 Dec 2026, see *The IPL dataset joins*) |
| First new league | WPL |
| Code licence / data licence | MIT for the code; ODC-By for the data, credited to Cricsheet |

## How one run works

```mermaid
flowchart LR
    A[Download the full<br/>Cricsheet zip] --> B[Rebuild every<br/>table from scratch]
    B --> C{Quality<br/>checks pass?}
    C -- no --> X[Stop. Publish nothing.<br/>The run shows as failed.]
    C -- yes --> D{Anything changed<br/>since last run?}
    D -- no --> Y[Stop. Nothing to do.]
    D -- yes --> E[Push new versions<br/>to Kaggle]
    E --> F[Save the new counts<br/>in this repo]
```

- **Full rebuild every run.** The job downloads everything and rebuilds everything. It is
  slower than adding only new matches, but it cannot drift out of sync, and it picks up
  Cricsheet's corrections to old matches.
- **The repo remembers the last run.** After each publish the job saves a small counts file
  per dataset (matches, balls, last match date) in `manifests/`. The next run compares
  against it. This also gives a public history of every update. In weeks with new
  matches it keeps the repo active; GitHub pauses a schedule after 60 days with no activity in the repo,
  so after a long gap with no new matches and no other commits the schedule has to be switched back on by
  hand.
- **Only changed datasets are pushed.** If the WPL has no new matches, it gets no new version.

## Quality checks before anything is published

1. **Never shrink.** A dataset with fewer matches than last time is not published.
2. **Every ball belongs to a match** in the match table, and every match has balls
   (except the few Cricsheet marks as having none).
3. **No duplicate matches or balls.**
4. **Columns are only ever added, never renamed or removed**, so notebooks people build
   on a dataset keep working.

## What goes in the datasets

**League datasets** follow the layout of the owner's existing IPL dataset, which is the
template:

- two files, `<league>_match_info_data.csv` and `<league>_match_ball_by_ball_data.csv`,
  joined on `match_id`
- the same columns in the same order as the IPL files
- the same page: title "<League> Complete Dataset (first year - last year)", a subtitle
  with the counts, then What is in it, Matches per season, the column tables, Good to
  know, Source and licence
- CSV only

These columns are added on top of the IPL layout, at the end of each file:

| New column | File | Why |
|---|---|---|
| `over`, `ball_in_over` | ball by ball | Whole numbers. The `ball` column (`19.10`) breaks when read as a decimal |
| `fielder` | ball by ball | Who took the catch or made the run out, for the first dismissal on the ball. Two fielders are joined with ` / `; a substitute is marked `(sub)` |
| `match_type`, `balls_per_over` | match info | Lets people stack several leagues safely |
| `stage` | match info | `Final`, `Qualifier 1`, ... for knockout matches, where `match_number` is blank |
| `striker_id`, `non_striker_id`, `bowler_id` | ball by ball | Cricsheet's permanent player ids. Names change and collide; ids do not |

**The page text is generated from this repo**, not pasted by hand, so the counts in the
subtitle and the season table are right after every update. (To confirm in step 4 that
the Kaggle API can update the description and the column descriptions.)

**The flagship** (planned 29 Nov 2026 from the full download: 23,477 matches, 11.8 million
balls, 19 Dec 2001 to 25 Nov 2026) has three tables.

| Table | Rows | One row is |
|---|---|---|
| matches | 23,477 | a match |
| innings | about 52,000 | one team's innings in a match |
| ball by ball | 11.8 million | a delivery |

- **Matches** has the league columns plus: international or club; the group within a
  tournament; the scheduled overs; the last day of the match.
- **Innings** is new. It holds each innings' runs, wickets and balls, the target a chasing
  side was set, and the things that belong to an innings and not to a ball: declared,
  forfeited, super over, and penalty runs given between balls. It closes the penalty-run
  gap below, and it gives beginners scores without adding up 11.8 million rows.
  Chosen *instead of squeezing these into the ball file, because none of them happens on a
  delivery*.
- **Ball by ball** has the league columns. It is one file per format and gender (11 files:
  T20, IT20, ODI, one-day domestic, Test, first-class; men and women) *instead of one
  2 GB file, because few laptops open that comfortably*. The largest is men's first-class,
  3.8 million rows.
- **Every file comes as CSV and as Parquet** (a compact format that loads much faster).
  Parquet is written with DuckDB, the one dependency this adds.
- **Balls per over** is in the match table (The Hundred has 5, and Cricsheet files it under
  T20), and super overs are flagged in the innings table.
- **Wins by an innings** say so in `result_type` instead of `defended`.
- **No "day of the match" column.** The first draft promised one for Tests; Cricsheet does
  not record which day a ball was bowled, so it cannot be built.

## The dataset list is one config file

Adding a league means adding one entry: its Kaggle link, its title, and the names Cricsheet
uses for it. Several leagues changed name over the years, so one league maps to many names.
Counts in our local copy today:

| League | Cricsheet names | Matches |
|---|---|---|
| Women's Premier League | 1 name | 88 |
| Big Bash League | 1 name | 662 |
| Women's Big Bash League | 1 name | 519 (552 in the 29 Nov 2026 download) |
| Pakistan Super League | 1 name | 357 |
| T20 Blast (England) | NatWest T20 Blast, Vitality Blast, Vitality Blast Men | 1,570 |
| County Championship | County Championship, Specsavers ..., LV= ... | 1,447 |

89 matches have no competition name at all. They appear in the flagship only.
IPL matches (1,243) are in the flagship too, but there is no IPL league dataset from this
pipeline.

## Build order

Each step ends with something the owner can check.

1. **Generalise the IPL script and build the WPL on the laptop.**
   Check: 88 WPL matches; and, as a test of the script only, its IPL output matches the
   existing IPL files on every shared column. Nothing is published.
2. **Add the config file and the name mapping; build BBL, WBBL and PSL.**
   Check: match counts equal the table above.
3. **Build the flagship on the laptop.**
   Check: 22,818 matches or more, all quality checks green.
4. **Publish from the laptop with one command.**
   Check: the WPL dataset is live on Kaggle.
5. **Switch on GitHub Actions:** weekly schedule plus the manual button.
   Check: a run with no new matches publishes nothing; a run with new matches does.

## Known risks

- **Pushing to this repo from the laptop.** The org rejects the `gh` token on this Mac
  (its lifetime is over the org's 366-day limit). Plain `git push` may work through the
  keychain; untested.
- **Kaggle upload size.** Each new flagship version re-uploads about 2 GB. Fine weekly;
  to be checked before going more often.
- **Kaggle link names cannot change later.** Choose each league's link carefully the first
  time, with no years in it (the old IPL link will always say 2008-2022).

## What the first real uploads showed (30 Nov 2026)

All five datasets were created on Kaggle, private, with Kaggle's command-line tool 2.2.5.

- **Size and time.** The all-cricket dataset (26 files, about 2 GB) uploaded in about 13 minutes from a
  home connection and Kaggle accepted it without complaint. Parquet files stay Parquet.
- **Kaggle does not say "not found".** Asking about a dataset that does not exist is answered with "no
  access". Whether a dataset exists is read from the owner's own dataset list instead.
- **A new dataset cannot be read for a few seconds.** Kaggle is still processing it, so the page update
  waits until Kaggle reports it ready.
- **Creating a dataset does not set everything on its page.** The source text and the update frequency
  only go in with a page update, so one follows every create.
- **The licence has two spellings.** Kaggle takes the short name when creating and only its own long name
  when updating a page, so a page update sends back the spelling Kaggle reports.
- **A page update sends "public" unless told otherwise.** The publish command reads the dataset's current
  visibility from Kaggle and sends the same value back; a page update on a private dataset was tried and it
  stayed private.
- **A page update replaces** the source text, the collaborator list and possibly a cover image set by hand.
- **Not yet seen:** a second version of a dataset (whether every file is re-uploaded, whether the source
  text and update frequency survive it). Column descriptions: see *What the public pages showed*.

## What the first runs on GitHub showed (2 Dec 2026)

Two manual runs from `main`, both green.

- **Dry run** (4 minutes): downloaded Cricsheet, rebuilt everything, ran the 344 tests, and reported all five
  datasets *unchanged*. Nothing was sent and nothing was saved. A build on GitHub's Linux machine gives the
  same data fingerprints as the laptop build that was published.
- **Real run** (7 minutes): the sign-in check passed, so the `KAGGLE_USERNAME` and `KAGGLE_KEY` repo secrets
  work as they are. The publish step reported all five *unchanged* and "Nothing to publish"; no counts file
  changed, so nothing was committed.
- **Not yet seen on GitHub:** a run that sends a new version (the 2 GB upload from GitHub's machine, the
  counts files committed to `main` by the job, and whether the source text and update frequency survive a
  new version). The first week with new matches will show it; the first scheduled run is Monday 7 Dec 2026.

## What the first run with something to send showed (3 Dec 2026)

- **It failed at the first upload, and sent nothing.** Kaggle answered "Authentication required". No dataset
  and no counts file changed.
- **The sign-in check had passed on a key Kaggle does not accept.** With a wrong legacy key, listing the
  owner's datasets exits 0 and says "No datasets found", and the check took that for a valid, empty account.
  So the two green runs of 2 Dec 2026 said nothing about the key; the line above that says the secrets "work
  as they are" was wrong.
- **What changed:** the check now passes only on a real list with at least one dataset in it, and the job
  signs in with an API token (the `KAGGLE_API_TOKEN` secret) *instead of a legacy key, because Kaggle
  recommends tokens and one token can be removed without expiring anything else*.
- **Seen the same day:** see the next section.

## What the first update from GitHub showed (3 Dec 2026)

After the switch to an API token, a manual run from `main` sent three datasets, and all three were checked on
Kaggle afterwards.

- **The IPL's first update went out as planned:** version 4 with the nine added columns, the generated page,
  its *What changed* section and weekly frequency. The cover set by hand, the 19 votes, the downloads and the
  notebooks were kept, and the usability score stayed 10.00.
- **The version note shows in Kaggle's version history**, change line first, so a note with a line break is
  accepted.
- **WBBL** (8 new matches) and **all cricket** (53 new matches) got new versions. The all-cricket upload of
  about 2 GB took 40 seconds from GitHub's machine; its new files showed on Kaggle about a minute after the
  page did.
- **The job committed the three counts files to `main` itself.**
- **The new notebook** was pushed private from the laptop, ran on Kaggle against the live datasets without an
  error, and the owner made it public. The owner posted the change note in the IPL dataset's discussion.

## The datasets link to each other (3 Dec 2026)

Kaggle has no dataset that holds other datasets. Every page gets the same generated list of all the datasets
in `datasets.toml`, with links, *instead of a Kaggle organisation, because moving datasets into one may change
their links and the IPL link is used by other people's notebooks*. See `docs/features/L6-TASK-CARDS.md`.

## A notebook for each league (19 Dec 2026)

The IPL notebook "IPL: fielders, phases and play-offs" loaded the other leagues in its last section, so Kaggle listed
it on the Code tab of all six datasets, BBL included. Each of the five T20 leagues (IPL, BBL, WBBL, WPL, PSL) now gets
its own notebook, written by `make notebooks` from one template (`notebooks/template.ipynb`) for every
`datasets.toml` entry with `notebook = true`, *instead of one shared notebook, because a notebook is listed under every
dataset it loads; and instead of six hand-written notebooks, because the columns are the same in every league file, so
a fix is made once*. Each notebook reads only its own dataset. There is none for the all-cricket dataset, *because it
mixes formats, so the phase overs would not mean the same thing; it would be its own notebook, not a copy*. The IPL
notebook keeps its title, file name and link. Nothing goes to Kaggle without the owner's yes. See
`docs/features/L7-TASK-CARDS.md`.

## What the public pages showed (2 Dec 2026)

The owner made all five datasets public on 2 Dec 2026, after a read of every page.

- **Column descriptions are not kept.** They are sent with a create and with every page update, and Kaggle's
  Column view still shows none, also after a second page update days later. File descriptions are kept. Every
  column is explained in the tables of the page text, so nothing is missing for a reader; filling several
  hundred boxes by hand is not planned.
- **A cover image survives a page update.** Covers were set by hand on Kaggle's site; a page update sent
  afterwards left the cover in place, so the weekly job does not wipe them.
- **Kaggle's own cover upload from the command line is too small** (it crops a fixed 560 by 280 corner), so
  covers stay a by-hand step on the site.
- **The usability score and its "pending actions" cards lag.** They still listed a cover, file information and
  provenance as missing after all three were in place.
- **A page sent by hand carried a placeholder owner name.** One page was re-sent from a local file generated
  with a placeholder owner, and its link to the all-cricket dataset was wrong until corrected the same day.
  `make publish` regenerates pages with the real name, so the weekly job was not exposed. The publish command
  now refuses any page whose owner name does not match the dataset it is sent to.

## The IPL dataset joins (3 Dec 2026)

The owner asked for the existing IPL dataset on Kaggle to be refreshed by the weekly run like the others,
*instead of leaving it as a hand-updated older project, because it is the most used of the datasets and the one
most likely to go stale*.

- **Same link, same files.** The dataset keeps its Kaggle link (which still says 2008-2022 and cannot change),
  its two file names, its votes and its notebooks. It becomes one more entry in `datasets.toml`.
- **What a reader of the dataset sees change with the first update** (measured on 3 Dec 2026 against the files
  now on Kaggle: 1,243 matches and 295,732 deliveries on both sides, every shared column equal but one):
  - nine columns are added at the end of the files, the same ones every league dataset has;
  - `venue` now carries Cricsheet's newer names, with the city, in 845 of the 1,243 matches
    (`Eden Gardens` is now `Eden Gardens, Kolkata`). A notebook that filters on an old venue name finds no rows.
    *Accepted instead of freezing the old names, because the pipeline rebuilds from Cricsheet every run and a
    hand-kept name table would drift.*
  - the page text is generated like the other leagues', and keeps the IPL's own notes (team renames, the
    starter notebook) and its extra tags.
- **Joining without a first upload.** The publish command refuses a dataset that is on Kaggle with no counts
  file here. For the IPL the first counts file is made from the files that are on Kaggle now, so the first
  update is checked against them like any later one: no published match may disappear.
- **The first update is sent after the owner has seen its preview**, not by the schedule on its own.
- **A dataset says what changed.** An entry in `datasets.toml` may carry a dated change list. The page shows it
  under *What changed*, and lines no version has announced yet go into the next version note, *instead of a
  note that only says "corrections to existing matches", because a change that can break someone's code should
  be said where they will see it*. The IPL's first line names the added columns and the venue names.
- **Tags come from the live page.** The IPL's extra tags are the ones its page already had on Kaggle; a tag
  Kaggle does not hold makes the command-line tool report a failed update.
- **A second notebook**, `notebooks/ipl-beyond-the-basics.ipynb`, shows what the added columns are for. It goes
  on Kaggle after the first update, since it needs the new columns.

## Known gaps, to settle when the flagship is designed (review of 29 Nov 2026)

- **Penalty runs given between balls** (not on a delivery) are not in the ball file, so a
  team's ball-by-ball total is 5 runs short in 28 matches (2 in the BBL). They are not
  added as a made-up ball *instead of inventing a delivery that was never bowled*; the
  page text says so. An innings table in the flagship is the natural home.
- **More than two dismissals on one ball** (1 match) and the fielders of a second dismissal
  (2 matches) are not carried.
- **A bowl-out win** (2 matches) shows as a tie; to be fixed with the flagship.
- Only the first player of the match, the first two umpires and the second date are kept,
  as in the IPL layout.

## Not in the first version

- Whether a four was run rather than hit to the boundary, and player replacements.

- Player and squad tables.
- Starter notebooks for each league: lifted for the five T20 leagues on 19 Dec 2026 (see *A notebook for each league*);
  the all-cricket dataset has none.
- Daily updates.
