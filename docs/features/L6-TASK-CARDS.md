# L6 — every page links the whole family — task cards

Spec: `docs/DESIGN.md` → *The datasets link to each other (3 Dec 2026)*.

## Decisions (governor, 3 Dec 2026, on the owner's question of the same day)

- **A "family" section on every page**, generated from `datasets.toml`, *instead of a Kaggle organisation,
  because moving datasets into one may change their links and the IPL link is used by other people's
  notebooks; and instead of a collection, because a collection puts no link on a dataset's page*.
- The section is the same list on all six pages, so a league added to `datasets.toml` appears on every page at
  the next run. The weekly run then sends a page update to every dataset once (no new data version), and again
  only when a dataset's years of play change (see the rulings below).

## L6.1 — the family section

- **Lane:** main · **Colour:** 🟡 · **Model · effort:** `sonnet` · `high`
- **Owns:** `kaggle_page.py`, `README.md`, `tests/**`
- **Read first:** `AGENTS.md`, `kaggle_page.py` (`page`, and how the link to the all-cricket dataset is written
  today), `publish.py` (`page_problem`: every `kaggle.com/datasets/<owner>/` link on a page must name the owner
  the page is sent for), `datasets.toml`, `tests/test_pages.py`
- **Build:**
  - Every page gets a section `### All datasets in this family`, placed just before `### What changed` when the
    page has one, otherwise just before `### Source and licence`. It is a table with the columns Dataset and
    What it holds:
    - one row per entry of `datasets.toml`, in the file's order, with the all-cricket dataset first;
    - Dataset is the entry's title stem as a link to `https://www.kaggle.com/datasets/<owner>/<kaggle>`; on the
      page's own row it is the title stem in bold with `(this dataset)`, no link;
    - What it holds is one short line per entry, made from the data: for a league, its competition name, its
      first and last season year of play and its match count (`Women's Premier League, 2023 to 2026, 88
      matches`); for the all-cricket dataset, `Every match Cricsheet has, all formats, men and women, <n>
      matches`. The counts are read from each dataset's own counts file in `<out_root>/manifests/` when it is
      there; when it is not (a dataset not built in this run), the row has the name and link only. Never a
      count typed by hand.
  - The line in *What is in it* that links up to the all-cricket dataset stays as it is.
  - Every link on a page still names one owner, the one in `KAGGLE_USERNAME`, so the L4.4 check keeps passing.
  - **Order of writing:** a page's family rows need the counts of the other datasets, so `kaggle_page.main`
    writes every counts file first, then every page. A page's fingerprint must not depend on the order the
    datasets are listed or built in.
  - A dataset's own counts file must not change because another dataset's counts changed (its page fingerprint
    will; that is wanted: the family rows are on its page).
  - **`README.md`:** a short "The datasets" table near the top: the six by title, each a link to its Kaggle page
    (`https://www.kaggle.com/datasets/<owner>/<kaggle>`), with one line on what each holds (no counts,
    which would go stale), and one line saying every page links to the others. *The owner agreed on 3 Dec 2026
    that the README names the public Kaggle account; it stays out of every other file, the counts files and
    the code included.*
- **Tests:** the section on a league page and on the all-cricket page, its place with and without *What
  changed*, its order, the own row unlinked, the counts taken from the counts files, a row without a counts
  file; every link passes `publish.page_problem`; the page does not depend on build order; each new check fails
  a test when removed.
- **Done when:** `make test` green; `KAGGLE_USERNAME=<placeholder> make pages` on a temp copy of `out/` (never
  `out/` itself, never `manifests/`) writes six pages, and `make publish-dry` on that copy says *page changed*
  for all six and nothing else; no git writes; nothing sent to Kaggle; the repo's `.venv` not used.
- **Verify:** `make test`

## Rulings on the L6.1 review (governor, 3 Dec 2026; `docs/reviews/L6.1-REVIEW.md`, approved with notes)

- **1, fixed: the family rows carry no match counts**, only the name, the years of play and the link (the
  all-cricket row: `Every match Cricsheet has, all formats, men and women, 2001 to 2026`), *instead of counts,
  because the all-cricket count grows almost every week, which would send a page update to all six datasets
  every Monday, ahead of the all-cricket data, and a failure in one would hold that data back a week*. Each
  page's own subtitle already has its counts. Pages now change for the family rows only when a dataset's first
  or last year of play changes.
- **2 and 3, accepted:** with years only, a row can be out of date only across a new season's first match, and
  the next full run corrects it; a leftover counts file only affects a local run.
- **4, fixed:** this card names `<owner>`, not the account.
- **5, noted:** the `slug=` line was not a bug; no change.
