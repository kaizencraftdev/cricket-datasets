# AGENTS.md

Guidance for AI agents working in this repository. Read `docs/DESIGN.md` first.

## Kaizen card

- **What this is:** anyone on Kaggle can download every cricket match, ball by ball, as plain tables that are rebuilt from Cricsheet and refreshed on a schedule.
- **Stage:** L1 to L4 are done: all five datasets are on Kaggle since 30 Nov 2026 (public since 2 Dec 2026), and the weekly schedule is live since 1 Dec 2026 (first runs on GitHub: 2 Dec 2026). L5 (the IPL dataset joins, with a change list per dataset) is built and waits for the owner's yes before its first update. Next: watch the first run that has new matches; more leagues are added as entries in `datasets.toml`.
- **Plan from:** `docs/DESIGN.md` (decisions table, quality checks, build order). The owner approved it on 29 Nov 2026.
- **Not building:** `docs/DESIGN.md` → *Not in the first version* (29 Nov 2026). The owner's existing IPL dataset joins the weekly run (owner, 3 Dec 2026; `docs/DESIGN.md` → *The IPL dataset joins*); until its first update has gone out with the owner's yes, nothing is sent to it.
- **Work lives in:** spec = `docs/DESIGN.md` · task cards `docs/features/<module>-TASK-CARDS.md` (ids `L<n>.<k>`) · handoffs `.agents/handoffs/` (git-ignored) · reviews `docs/reviews/<id>-REVIEW.md`
- **Decisions:** the *Decisions taken* table in `docs/DESIGN.md`, dated, each "instead of X, because Y" · generator: none
- **Run it:** `make fetch` (download Cricsheet), `make build` (all leagues) or `make build LEAGUE=wpl`, `make build-all` (every match, innings and ball into `out/all/`), `make parquet` (the same tables as Parquet), `KAGGLE_USERNAME=<name> make pages` (each dataset's Kaggle page text and counts file), `make adopt DATASET=<key> FROM=<folder>` (first counts file for a dataset that is already on Kaggle), `make check` (quality checks on what was built; `make check LEAGUE=all` for the all-cricket set alone)
- **Checks:** none yet (standard library only; no linter configured)
- **Tests:** `make test` (`python3 -m pytest -q`) · one file: `python3 -m pytest tests/test_<area>.py -q` · fixtures are real Cricsheet match files in `tests/fixtures/`, never typed by hand · tests write only to temp dirs and never use the network
- **Rules that must hold:** the four quality checks in `docs/DESIGN.md` (never shrink; every ball has a match; no duplicate matches or balls; columns are only added, never renamed or removed) · a league file's first columns are exactly the owner's IPL layout, in order · standard library only for building; DuckDB only for `make parquet` (no other dependency without the owner's yes) · no data files in git (`raw/`, `out/`) · stress evaluations: none
- **Try it:** `make fetch && make build && make check`, then open the two CSVs under `out/<league>/`
- **Proof:** none, output only
- **Red zones (🔴):** anything that publishes or schedules: the Kaggle push code, `.github/workflows/`, `manifests/`, any use of the Kaggle key
- **New checkout:** nothing to install for building; `python3 -m pip install pytest` for tests, `python3 -m pip install -r requirements.txt` for Parquet
- **Git:** the same flow as the owner's other projects: feature → `dev` by pull request, and `dev` → `main` by pull request at the end (owner, 30 Nov 2026; *instead of feature → `main`, because `main` should only ever hold finished, published-quality work*) · commits through `kura` from the governor or a fresh session, on the owner's yes (one yes per branch) · base branch `dev` · one branch per module `feat/<module>-<name>`, started from GitHub's `dev` once the module before it is merged · trailer `Module: <task-id>` · attribution none · hooks none · push and pull request through `kura` on the owner's yes, every `gh` command run as `env -u GITHUB_TOKEN gh …` (the shell's token is refused by the org; the keychain login works, checked 29 Nov 2026), `gh pr create --base dev` · never: merge a pull request, push to `dev` or `main`, force-push; the owner merges in the GitHub web UI
- **CI:** `.github/workflows/test.yml` runs `make test` on every pull request and on pushes to `dev` and `main` · `.github/workflows/publish.yml` is the weekly publish (Mondays 03:17 UTC, plus the manual button with a dry-run switch); it commits changed `manifests/*.json` straight to `main`
- **Builders:** normal `sonnet`/`high` · 🔴 `opus`/`high` · mechanical `sonnet`/`medium` · reviews `opus`/`medium` (🔴 `opus`/`high`) · governor and plans `fable` · permission mode `auto` · time limit 60 min · one builder at a time
- **Usage:** none
- **Packs on:** none
- **Knowledge:** the dataset list and each league's Cricsheet names: `datasets.toml` · column lists: `build_league.py` · Cricsheet's file format: https://cricsheet.org/format/json/ · **Recipes:** none
- **Owner contract:** the shared kaizen home's `OWNER-CONTRACT.md` (`archon/kaizen/`, beside this repo on the owner's machine)

## Gotchas

- This repo is public. Nothing private goes in it: no keys, no personal paths, no email addresses. The owner's public Kaggle account name appears in `README.md` only, for its links to the datasets (owner, 3 Dec 2026); code, tests, counts files and pages take it from `KAGGLE_USERNAME`.
- Cricsheet keeps correcting old matches (22 WPL venue names changed between Sep and Nov 2026), so counts and text in a test come from the fixture files, never from a live download.
- Cricsheet files The Hundred under `T20` with 5 balls per over, and super overs appear as innings 3 and above.
