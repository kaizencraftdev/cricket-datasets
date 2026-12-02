# L5 — the IPL dataset joins the weekly run — task cards

Spec: `docs/DESIGN.md` → *The IPL dataset joins (3 Dec 2026)*. Everything here is a 🔴 red zone: it changes what
is sent to a public dataset that people already use.

## Decisions (governor, 3 Dec 2026, on the owner's request of the same day)

- **One more entry in `datasets.toml`**, key `ipl`, prefix `ipl`, Kaggle link `ipl-complete-dataset-2008-2022`
  (the existing link; it cannot change), title stem `IPL Complete Dataset`, competition `Indian Premier League`.
- **A dataset's own page extras live in its entry**: optional `notes` (extra lines for *Good to know*) and
  optional `tags` (added to the shared tags), *instead of a second hand-kept page for the IPL, because the
  counts on a hand-kept page go stale with every update*.
- **Joining is a counts file made from what is on Kaggle now**, written by a named command, *instead of
  switching off the "on Kaggle but no counts file" refusal for one dataset, because that refusal is what stops
  a first send from shrinking a live dataset*.
- **Nothing reaches the IPL dataset until this is on `main`**, and it goes to `main` only after the owner has
  seen the preview.

## §1 Order

- **L5.1** — the entry, the page extras and the adopt command
- **L5.2** — the governor adopts the live files, previews, and (after the owner's yes) watches the first update
- **L5.3** — a second notebook for the IPL dataset, on the added columns (after L5.1; owner, 3 Dec 2026)

## L5.1 — the IPL entry, page extras, and the adopt command

- **Lane:** main · **Colour:** 🔴 · **Model · effort:** `opus` · `high`
- **Owns:** `datasets.toml`, `kaggle_page.py`, `adopt.py` (new), `Makefile`, `README.md`, `tests/**`
- **Read first:** `AGENTS.md`, `docs/DESIGN.md` (*The IPL dataset joins*, *What goes in the datasets*),
  `datasets.toml`, `kaggle_page.py` (`page`, `good_to_know`, `main`, the counts file it writes), `publish.py`
  (`decide`, and the refusal in `main` for a dataset on Kaggle with no counts file), `tests/test_pages.py`,
  `tests/test_leagues.py`
- **Build:**
  - **`datasets.toml`** — the `ipl` entry as decided above, with
    - `notes`: (1) teams were renamed over the years (Delhi Daredevils → Delhi Capitals, Kings XI Punjab →
      Punjab Kings, Royal Challengers Bangalore → Royal Challengers Bengaluru) and the data keeps the name used
      at the time; (2) venue names are Cricsheet's current ones and include the city (`Eden Gardens, Kolkata`),
      and versions of this dataset before December 2026 had the shorter names; (3) the starter notebook
      "IPL 2008–2026: a first look" on this dataset's Code tab.
    - `tags`: `india`, `beginner`, `data analytics`.
    The file's header comment explains the two optional fields.
  - **`kaggle_page.py`** — a league entry's `notes` are appended to its *Good to know* list, in order, after
    the generated notes; its `tags` are appended to the shared tags without repeats. Both are optional; an
    entry without them gives byte-for-byte the page it gives today (the four published leagues and the
    all-cricket page must not change: their page fingerprints in `manifests/` stay valid). Wrong types
    (not a list of text) stop with a plain message naming the entry and the field.
  - **`adopt.py`** and `make adopt DATASET=<key> FROM=<folder>` — writes `manifests/<key>.json` for a dataset
    that is already on Kaggle but was never sent from here, from a folder holding the dataset's files as they
    are on Kaggle now. The counts file has the same fields as the ones `make pages` writes, computed from those
    files (matches, deliveries, dates, the match ids, each file's rows and fingerprint, the fingerprint of the
    files together), and **no page fingerprint**, so the first send is "a new version, then the page update".
    It reuses the functions `kaggle_page.py` already has instead of a second copy of the arithmetic.
    It refuses, writing nothing, when: the key is not a league in `datasets.toml`; `manifests/<key>.json`
    already exists; the folder does not hold exactly that league's two files; a file's header is not the IPL
    layout's first columns in order (a file with only those columns, without the added ones, is accepted:
    that is what the IPL has on Kaggle); a ball's `match_id` is not in the match file; a match id repeats.
    It never runs `kaggle` and never uses the network.
  - **`README.md`** — the IPL in the dataset list; a short "A dataset that is already on Kaggle" section with
    the adopt command; the two optional fields.
  - No change to `publish.py` or `.github/workflows/` is expected. If you find one is needed, stop and say why
    in the note instead of making it.
- **Tests** (fixtures are the real match files in `tests/fixtures/`; a "live" folder for adopt is made in a temp
  dir by building a league and, for the IPL-shaped case, cutting the files to the IPL layout's columns):
  - the pages of the entries without `notes` or `tags` are unchanged, byte for byte;
  - notes and tags appear on a page that has them, in order, tags without repeats; wrong types are refused;
  - after `adopt` on an IPL-shaped folder, `publish.decide(fresh, adopted)` gives `changed` with the page
    update following, for a fresh build of the same matches;
  - with one match fewer in the fresh build than in the adopted files, `decide` gives `refused`, naming it;
  - each refusal of `adopt` listed above, with nothing written;
  - each new check fails a test when removed.
- **Done when:** `make test` green; `make build LEAGUE=ipl` builds 1,243 matches from `raw/` (say the counts in
  the note); no git writes; nothing sent to Kaggle; the repo's `.venv` not used; `manifests/` not changed (the
  governor runs the adopt command on the real files).
- **Verify:** `make test`

## L5.2 — adopt, preview, first update

Run by the governor once L5.1 is reviewed: download the files now on Kaggle, check they are the ones the
comparison of 3 Dec 2026 used, run `make adopt DATASET=ipl FROM=<that folder>`, then `make publish-dry` (expect
the IPL *changed*, the other five *unchanged*). The owner sees the new page text and the list of changes. After
the owner's yes the work goes `dev` → `main`, and the first update is sent by a manual run from `main`, watched;
what is seen is written into `docs/DESIGN.md`.

## L5.3 — a notebook on the added columns

- **Lane:** main · **Colour:** 🟡 · **Model · effort:** `sonnet` · `high`
- **Owns:** `notebooks/**` (new), `README.md` (one line naming the notebook)
- **Read first:** `docs/DESIGN.md` (*What goes in the datasets*, *The IPL dataset joins*), `build_league.py`
  (the column lists), the built files in `out/ipl/` (`make build LEAGUE=ipl` if they are not there)
- **Why:** the first IPL update adds nine columns. The existing starter notebook ("IPL 2008–2026: a first
  look") does not use them. A second notebook shows what they are for, so the update reads as a gain.
- **Build:** `notebooks/ipl-beyond-the-basics.ipynb`, title "IPL: fielders, phases and play-offs", written for
  Kaggle (pandas and matplotlib only, both on Kaggle by default). It finds the two files under `/kaggle/input/`
  and, when that folder is absent, under a path given in the environment variable `IPL_DATA` (so it runs on a
  laptop without a personal path in the file). Sections, each a short plain-words note, one or two code cells
  and a table or chart:
  1. Load, and a line on the added columns.
  2. Phases of an innings with `over` (powerplay overs 0 to 5, middle 6 to 14, death 15 to 19): run rate and
     wickets per phase by season.
  3. Fielders with `fielder`: most catches, most run outs, and how often a substitute took one.
  4. Players by id instead of by name (`striker_id`, `bowler_id`): the players whose name is written more than
     one way, and career runs counted by id.
  5. Play-offs with `stage`: who wins finals and qualifiers, batting first or chasing.
  6. A join to another league: three lines showing that the same code works on the WPL, BBL, WBBL and PSL
     datasets and on the all-cricket dataset, with their Kaggle links.
  Every number in the notes comes from a cell's output, not typed by hand. Venue names are never matched by
  exact text.
- **Done when:** the notebook runs top to bottom with no error on the files in `out/ipl/` (run it in a
  throwaway environment outside the repo with pandas, matplotlib and nbconvert or papermill; never the repo's
  `.venv`), and is saved **with its outputs**; no personal path, name or key anywhere in it (check the saved
  outputs and metadata too); `make test` still green; no git writes; nothing sent to Kaggle.
- **Verify:** `make test`, and the notebook run named above.

## L5.4 — a dataset says what changed, and the fix round on the L5.1 review

- **Lane:** main · **Colour:** 🔴 · **Model · effort:** `opus` · `high`
- **Owns:** `datasets.toml`, `kaggle_page.py`, `publish.py`, `adopt.py`, `README.md`, `tests/**`
- **Read first:** `docs/reviews/L5.1-REVIEW.md`, `.agents/handoffs/L5.1.md`, `publish.py` (`decide`, and where
  the version note is passed to `kaggle datasets version`), `kaggle_page.py` (`page`, `counts_of`)
- **Why (owner, 3 Dec 2026):** an update that can break someone's code should say so where they will see it:
  on the page, and in the version note Kaggle shows in the version history. Today the first IPL update's note
  would read only "corrections to existing matches".
- **Build:**
  - **A change list per dataset.** An entry in `datasets.toml` may have `changes`: a list of text lines, oldest
    first, each starting with its date (`3 Dec 2026: …`). Lines are only ever added at the end. The page shows
    them under a `### What changed` heading placed just before *Source and licence*, newest first. An entry
    without `changes` gives byte-for-byte the page it gives today.
  - **The counts file records how many change lines its page has** (a field `changes`, written only when the
    entry has the list, so the five published counts files and pages do not change).
  - **The version note carries the unannounced lines.** When a new version is sent and the fresh counts file
    has more change lines than the published one (a published file without the field counts as none), the
    version note is those new lines, oldest first, followed by the note the command makes today. Find the
    longest note kaggle 2.2.5 and Kaggle accept from the tool's source (throwaway environment outside the repo;
    cite file and line in the handoff note); if the joined note is longer, it is cut at a word with `…` and the
    page still holds the full text. When only the page changed, nothing else changes: the page update already
    carries the lines.
  - **The IPL entry's first change line:** `3 Dec 2026: This dataset is now refreshed every week by an
    automated pipeline. Nine columns were added at the end of the two files; no column was renamed or removed.
    Venue names are now Cricsheet's current ones, most with the city (Eden Gardens is now Eden Gardens,
    Kolkata): match on the new name, or use an earlier version from the version list.` Shorten the venue line
    in `notes` so the two do not say the same thing twice.
  - **Rulings on the review** (governor, 3 Dec 2026):
    - **1, fixed here:** the live IPL page's tags were read from Kaggle on 3 Dec 2026: `cricket`, `india`,
      `sports`, `data analytics`, `tabular`. `beginner` is not among them, so it is removed from the IPL
      entry; the other two are tags Kaggle holds.
    - **2, by plan:** `manifests/ipl.json` is committed in the same pull request as the entry. The IPL belongs
      to the account in `KAGGLE_USERNAME` (read from Kaggle's own list, 3 Dec 2026).
    - **3, fixed here:** the change list above.
    - **4, checked:** the live page has the same licence, Sources text that is only Cricsheet's address, and
      update frequency "annually"; the page update replaces the last two with the pipeline's. No collaborators.
    - **5, fixed here:** the byte-for-byte test builds from the repo's full `datasets.toml`.
    - **6, fixed here:** a note, tag or change line with a line break, or one that starts with `#`, is refused
      with the entry and field named; tags are compared without regard to capitals when repeats are dropped.
    - **7, fixed here:** `adopt` prints each file's fingerprint so it can be compared with a download; the
      README no longer says "all five"; the comment above `TAGS` is brought up to date. "before December 2026"
      in the venue note stays: it is true of every earlier version.
  - The accepted change to `tests/test_build.py::test_datasets_list_is_complete` (L5.1) is extended to allow
    `changes` and nothing else.
- **Tests:** the pages and counts of entries without `changes` unchanged; the section's place and order; the
  count in the counts file; `decide`'s note with new lines, with none, with a published file that has no field,
  and cut when too long; each refusal in ruling 6; each new check fails a test when removed.
- **Done when:** `make test` green; with the built files in `out/`, the five published datasets' page and files
  fingerprints still equal `manifests/` (check read-only, with `KAGGLE_USERNAME` set to a placeholder only in a
  temp copy of `out/`, never writing to `out/` or `manifests/`); no git writes; nothing sent to Kaggle; the
  repo's `.venv` not used.
- **Verify:** `make test`
- **Rulings on the L5.4 review** (governor, 3 Dec 2026; `docs/reviews/L5.4-REVIEW.md`, approved with notes):
  - **1, fix:** a published `changes` that is not a whole number of zero or more (text, a decimal, a list,
    `null`, true or false) is refused with a plain line, like `match_ids`, before anything is sent.
  - **2, not now:** a removed or reordered change line is not detected, *instead of fingerprinting the list,
    because the list is edited by hand a few times a year and the file's header says lines are only added at
    the end*.
  - **3, fix:** when the note is too long, the change lines are cut and the command's own note ("N new
    matches, up to …") is always kept whole.
  - **4, done by the governor:** the owner's preview shows the version note.
  - **5, accepted:** the 500-character limit and the line break are first seen in the watched first send.
  - **6, fix:** a test for "the version was sent, the page update failed" with a change line: the line is not
    announced again by the next run.
  - **7, not now:** the weekly job's summary still says "five datasets"; it is in `.github/workflows/`, outside
    this card, and goes with the next change to that file.
