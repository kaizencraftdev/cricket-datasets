# AGENTS.md

Guidance for AI agents working in this repository. Read `docs/DESIGN.md` first.

## Kaizen card

- **What this is:** anyone on Kaggle can download every cricket match, ball by ball, as plain tables that are rebuilt from Cricsheet and refreshed on a schedule.
- **Stage:** L1 — league datasets built on the laptop (design steps 1–2). Then L2 the all-cricket dataset (step 3), L3 publish to Kaggle by one command (step 4), L4 the weekly schedule (step 5).
- **Plan from:** `docs/DESIGN.md` (decisions table, quality checks, build order). The owner approved it on 29 Nov 2026.
- **Not building:** `docs/DESIGN.md` → *Not in the first version* (29 Nov 2026). The owner's existing IPL dataset on Kaggle is never changed by this repo.
- **Work lives in:** spec = `docs/DESIGN.md` · task cards `docs/features/<module>-TASK-CARDS.md` (ids `L<n>.<k>`) · handoffs `.agents/handoffs/` (git-ignored) · reviews `docs/reviews/<id>-REVIEW.md`
- **Decisions:** the *Decisions taken* table in `docs/DESIGN.md`, dated, each "instead of X, because Y" · generator: none
- **Run it:** `make fetch` (download Cricsheet), `make build` (all leagues) or `make build LEAGUE=wpl`, `make check` (quality checks on what was built)
- **Checks:** none yet (standard library only; no linter configured)
- **Tests:** `make test` (`python3 -m pytest -q`) · one file: `python3 -m pytest tests/test_<area>.py -q` · fixtures are real Cricsheet match files in `tests/fixtures/`, never typed by hand · tests write only to temp dirs and never use the network
- **Rules that must hold:** the four quality checks in `docs/DESIGN.md` (never shrink; every ball has a match; no duplicate matches or balls; columns are only added, never renamed or removed) · a league file's first columns are exactly the owner's IPL layout, in order · standard library only for building (no new dependency without the owner's yes) · no data files in git (`raw/`, `out/`) · stress evaluations: none
- **Try it:** `make fetch && make build && make check`, then open the two CSVs under `out/<league>/`
- **Proof:** none, output only
- **Red zones (🔴):** anything that publishes or schedules: the Kaggle push code, `.github/workflows/`, `manifests/`, any use of the Kaggle key
- **New checkout:** nothing to install for building; `python3 -m pip install pytest` for tests
- **Git:** commits through `kura` from the governor or a fresh session, on the owner's yes (one yes per branch) · base branch `main` · one branch per module `feat/<module>-<name>` · trailer `Module: <task-id>` · attribution none · hooks none · push and pull request through `kura` on the owner's yes, every `gh` command run as `env -u GITHUB_TOKEN gh …` (the shell's token is refused by the org; the keychain login works, checked 29 Nov 2026) · never: merge a pull request, push to `main`, force-push; the owner merges in the GitHub web UI
- **CI:** none yet
- **Builders:** normal `sonnet`/`high` · 🔴 `opus`/`high` · mechanical `sonnet`/`medium` · reviews `opus`/`medium` (🔴 `opus`/`high`) · governor and plans `fable` · permission mode `auto` · time limit 60 min · one builder at a time
- **Usage:** none
- **Packs on:** none
- **Knowledge:** the dataset list and each league's Cricsheet names: `datasets.toml` · column lists: `build_league.py` · Cricsheet's file format: https://cricsheet.org/format/json/ · **Recipes:** none
- **Owner contract:** the shared kaizen home's `OWNER-CONTRACT.md` (`archon/kaizen/`, beside this repo on the owner's machine)

## Gotchas

- This repo is public. Nothing private goes in it: no keys, no personal paths, no email addresses.
- Cricsheet keeps correcting old matches (22 WPL venue names changed between Sep and Nov 2026), so counts and text in a test come from the fixture files, never from a live download.
- Cricsheet files The Hundred under `T20` with 5 balls per over, and super overs appear as innings 3 and above.
