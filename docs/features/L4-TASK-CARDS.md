# L4 — the weekly schedule — task cards

Spec: `docs/DESIGN.md` → *How one run works*, build order step 5. Everything here is a 🔴 red zone: it runs
unattended with the owner's Kaggle key.

## Decisions (governor, 1 Dec 2026; the owner handed these choices over on 30 Nov 2026)

- **When:** every Monday at 03:17 UTC (first written as 03:00; moved off the top of the hour, when GitHub
  warns runs can be late or dropped), plus a manual "Run workflow" button with a dry-run switch, *instead of
  daily, because Cricsheet adds matches in batches and a 2 GB upload a day is wasteful*.
- **Where the counts go:** the job commits the changed `manifests/*.json` straight to `main`, as the
  `github-actions` bot, *instead of opening a pull request each week, because the next run must compare
  against what was really published and a waiting pull request would leave it comparing against stale
  counts*. This is the one exception to "nothing reaches `main` except by pull request", and it covers those
  files only.
- **Sign-in:** the two repo secrets that already exist, `KAGGLE_USERNAME` and `KAGGLE_KEY`, given only to the
  step that publishes.
- **Schedules only run from the default branch**, so nothing is live until `dev` is merged into `main`.

## §1 Order

- **L4.1** — the two workflows
- **L4.2** — the first runs on GitHub: a manual dry run, then a manual real run, watched by the governor

## L4.1 — the weekly job and the test job

- **Lane:** main · **Colour:** 🔴 · **Model · effort:** `opus` · `high`
- **Owns:** `.github/workflows/**`, `Makefile`, `README.md`, `tests/**`
- **Read first:** `AGENTS.md`, `docs/DESIGN.md` (*How one run works*, *What the first real uploads showed*),
  `README.md`, `Makefile`, `publish.py` (its docstring and `main`), `requirements.txt`,
  `requirements-publish.txt`
- **Build:**
  - **`.github/workflows/publish.yml`** — on the schedule above and on the manual button (input `dry_run`,
    a yes/no switch, default no). One job, one run at a time (a second run waits, it is not cancelled),
    with a time limit. Steps: check out; Python 3.13; install `requirements.txt`, `requirements-publish.txt`
    and pytest; `make fetch`; `make build`; `make build-all`; `make parquet`; `make test`; then
    `make publish-dry` always, and `make publish` unless the dry-run switch is on. Afterwards, whether the
    publish step succeeded or failed, if any `manifests/*.json` changed it commits exactly those files to the
    branch the job ran on, with a message naming the datasets, and pushes (a failed publish can still have
    saved a first-step counts file, and losing it would strand that dataset). The job fails if the publish
    step failed.
  - The Kaggle secrets are in the environment of the publish step only, never of the fetch, build or test
    steps, and never echoed. The job's GitHub permission is `contents: write` and nothing else. No step runs
    code from outside this repo except the pinned actions and the pinned pip requirements. Actions are pinned
    to a full commit id with the version in a comment; look the ids up (`env -u GITHUB_TOKEN gh api
    repos/actions/checkout/git/ref/tags/<tag>` and the same for `actions/setup-python`), do not guess them.
  - Confirm from the kaggle 2.2.5 source (install it in a throwaway environment outside the repo; never use
    the repo's `.venv`, which is signed in) that `KAGGLE_USERNAME` and `KAGGLE_KEY` in the environment sign
    the tool in, cite file and line, and say so in the note. If they do not, stop and say what it needs.
  - A push of counts files must not start another publish run, and the schedule must not depend on it.
  - **`.github/workflows/test.yml`** — on every pull request and on pushes to `dev` and `main`: install
    `requirements.txt` and pytest, run `make test`. No secrets, read-only permission.
  - **`README.md`** — a short "The weekly run" section: when it runs, the button, the dry-run switch, where
    the counts go, what a failed run means (nothing wrong was published; read the log; run again).
  - **A test** that reads the two workflow files as text and pins the dangerous parts: the secrets appear
    only in the publish step; permissions are as above; every `uses:` is pinned to a 40-character id; the
    schedule line; `make publish` is skipped when the dry-run switch is on; the commit step adds only
    `manifests/*.json`. Standard library only (no YAML library).
- **Done when:** `make test` green; the workflow files pass `actionlint` if it can be installed outside the
  repo (say if it could not); nothing was pushed or run on GitHub; no git writes.
- **Verify:** `make test`

## L4.3 — fix round: the weekly job cannot go green on a failure or publish from the wrong place

- **Lane:** main · **Colour:** 🔴 · **Model · effort:** `opus` · `high`
- **Owns:** `.github/workflows/**`, `requirements-publish.lock` (new), `README.md`, `tests/**`
- **Read first:** `docs/reviews/L4.1-REVIEW.md`
- **Build** (governor's rulings on the L4.1 review, 1 Dec 2026):
  - **1:** the tests pin what makes a failed publish fail the job (the shell, the exit line, no
    `continue-on-error`).
  - **2:** checkout takes the branch's newest commit, not the commit of the event, so a re-run or a run that
    waited starts from the newest counts files.
  - **3:** a real run from anything but `main` fails in its first step, with a plain message; a dry run may
    run from any branch. *Instead of an environment limited to `main`, because that needs a repo setting
    only the owner can make; it can be added later.*
  - **4:** the publish job installs from `requirements-publish.lock`, every package pinned with hashes
    (`--require-hashes`), generated outside the repo for the runner's Python and platform; a test checks the
    lock holds the same `kaggle` and `kagglesdk` versions as `requirements-publish.txt`. `requirements.txt`
    (DuckDB) and pytest are installed the same hash-locked way in that job, in the same or a second lock
    file. The README says how to regenerate the lock.
  - **Notes:** the counts files are also kept as a run artifact (action pinned by commit id) in case the
    push fails; the upload progress bar is filtered out of the summary; the push goes straight to the URL
    so no token is left in the git config; the test gaps the review lists are closed by pinning the sign-in
    script and the single-command steps word for word; the README corrections; the schedule moves to
    03:17 UTC, off the top of the hour.
- **Done when:** `make test` green; actionlint with shellcheck clean; each mutation the review lists as
  missed fails a test; nothing pushed or run on GitHub.
- **Verify:** `make test`

## L4.2 — the first runs on GitHub

Run by the governor once L4.1 is merged into `dev` and `dev` into `main`: a manual run with the dry-run
switch on (expect all five *unchanged*, no commit), then a manual real run (expect nothing sent unless
Cricsheet has new matches). What is seen is written into `docs/DESIGN.md`.

**Done, 2 Dec 2026:** both runs were green; see `docs/DESIGN.md` → *What the first runs on GitHub showed*.

## L4.4 — a page with the wrong owner name is never sent

- **Lane:** main · **Colour:** 🔴 · **Model · effort:** `opus` · `high`
- **Owns:** `publish.py`, `tests/test_publish.py`
- **Read first:** `publish.py` (`update_page`, `send_data`, `main`), `kaggle_page.py` (how `id` and the link to
  the all-cricket dataset are written), `tests/test_publish.py`
- **Why (2 Dec 2026):** the governor re-sent one dataset's page by hand, calling `update_page` on a page file
  that had been generated with a placeholder owner name. Kaggle accepted it, and the page's link to the
  all-cricket dataset pointed at the placeholder owner until it was corrected. `make publish` regenerates the
  pages with the real name first, so the weekly job was not exposed; the function itself had no guard.
- **Build:** before anything is sent to Kaggle for a dataset (the page update, and a create or new version,
  which also carry the page file), the page file is checked against the dataset being sent: its `id` must be
  exactly `<owner>/<slug>` of that dataset, and every `kaggle.com/datasets/<owner>/` link in its description
  must name that same owner. On a mismatch nothing is sent, a plain line says which file and which names
  differ, and the run counts as failed. *Instead of only fixing how pages are generated, because the guard
  belongs where the sending happens, whatever produced the file.*
- **Tests:** a page with another owner in `id` is refused by the page update, by a create and by a new
  version, with no kaggle call made; the same for another owner in a description link; a correct page still
  goes through. Each new check must fail a test when removed.
- **Done when:** `make test` green; no git writes; nothing sent to Kaggle; the repo's `.venv` not used.
- **Verify:** `make test`
- **Rulings on the review** (governor, 2 Dec 2026; `docs/reviews/L4.4-REVIEW.md`, approved with notes):
  - **1, fixed:** a test now pins that the `id` is compared exactly, capitals included.
  - **2, not now:** the check stays at send time *instead of also checking every page before the first send,
    because the weekly run regenerates every page with the real name just before sending, so only a hand call
    can trip it, and a hand call sends one dataset*.
  - **3, accepted as limits:** a wrong `KAGGLE_USERNAME` itself, links of other shapes and owner names outside
    `id` and the description links are not covered; the page generator writes none of them today. A page can
    no longer link to another owner's dataset; if one ever needs to, this check is the place to allow it.

## L4.5 — the sign-in check fails on a wrong key

- **Lane:** main · **Colour:** 🔴 · **Model · effort:** `opus` · `high`
- **Owns:** `.github/workflows/publish.yml`, `tests/test_workflows.py`, `README.md`
- **Read first:** `.github/workflows/publish.yml` (the steps *Check the Kaggle sign-in* and *Publish to Kaggle*),
  `tests/test_workflows.py`, `docs/reviews/L4.1-REVIEW.md`
- **Why (3 Dec 2026):** the first run with something to send failed at the first upload with Kaggle's
  "Authentication required", after the sign-in check had passed. Nothing was sent and no counts file changed.
  Tried the same day with a made-up key: `kaggle -W datasets list --mine --csv -p 1` exits 0 and prints
  `No datasets found`, and the check accepts that line. So the check passes on a wrong key, and the two green
  runs of 2 Dec 2026 proved nothing about the key.
- **Build:**
  - The check passes only when the list's first line (after an optional `Next Page Token = …` line) is the CSV
    header **and at least one dataset row follows it**. `No datasets found` now fails, *instead of being
    accepted as "a valid account with no datasets", because the account that owns these datasets always has
    some, and a wrong key gives exactly that line*. The failure message says the key is wrong or expired and
    names the two secrets. None of the list's content reaches the log or the summary, as today.
  - The comment above the step is corrected: a wrong key does not make kaggle exit 1 on this call; say what it
    does, with the date it was tried.
  - The weekly job's summary and any text in the workflow or README that says "five datasets" no longer names
    a count.
  - The README's "The weekly run" section says what a failed sign-in check means and what the owner does
    (make a new key on Kaggle, put it in the `KAGGLE_KEY` secret, run again).
- **Tests:** the pinned text of the step is updated to the new script; a test runs the step's script with a
  stand-in `kaggle` on the PATH that prints (a) the header and a row: passes; (b) `No datasets found`: fails;
  (c) the header alone: fails; (d) the token line, the header and a row: passes; (e) exits 1: fails; and checks
  no line of the stand-in's output appears in what the step prints. Each new condition fails a test when
  removed.
- **Done when:** `make test` green; `actionlint` with `shellcheck` clean on both workflow files (install
  outside the repo; say if it could not be installed); nothing pushed or run on GitHub; no git writes; the
  repo's `.venv` and the real `kaggle` not used.
- **Verify:** `make test`
- **Added the same day (governor, 3 Dec 2026): the job signs in with an API token.** The owner removed every
  key and token on Kaggle to start fresh. The job now takes the secret `KAGGLE_API_TOKEN` (Kaggle's *Generate
  New Token*) in the two steps that had `KAGGLE_KEY`, and `KAGGLE_KEY` is no longer named anywhere in the
  workflow, *instead of a new legacy key, because Kaggle recommends tokens, a token can be removed on its own
  without expiring anything else, and making a legacy key expires the one before it*. kaggle 2.2.5 reads the
  token from the environment first (`kagglesdk/kaggle_env.py:97-104`, `kaggle_api_extended.py:1496`); with a
  wrong token it falls through to no sign-in, and listing then prints the sign-in help and exits 1 (corrected
  after the review; the check fails either way).
  `KAGGLE_USERNAME` stays a secret: the publish command needs the owner name. The README names the new secret.
- **Rulings on the review** (governor, 3 Dec 2026; `docs/reviews/L4.5-REVIEW.md`, approved with notes):
  - **1, fixed:** the failure message says "missing, wrong or expired".
  - **2, not now:** a header followed by a line holding only a carriage return would pass; Kaggle cannot print
    that.
  - **3, fixed:** the bullet above.
  - **4, accepted:** `actionlint` and `shellcheck` were not run this time (not installed, and not downloaded);
    the step's script is run by the tests in six cases and the changed lines were read by the reviewer.
  - **5, later:** on a laptop run the publish command still reads `No datasets found` as an empty list; the
    weekly job is covered by the sign-in check.
