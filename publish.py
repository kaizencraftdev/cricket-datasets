"""Publish the built datasets to Kaggle: only what changed, and nothing that shrank or failed a check.

usage: KAGGLE_USERNAME=<Kaggle name> python3 publish.py [--dry-run] <out_root> [<key>]
  e.g. KAGGLE_USERNAME=someone python3 publish.py --dry-run out
First runs the full quality check (check_built.py) and writes the pages and counts again (kaggle_page.py). Then, for
each dataset, it compares the fresh counts file <out_root>/manifests/<key>.json with the published one,
manifests/<key>.json, and says what it does and why:
  new           not published from here before: create it on Kaggle, private (the real run refuses it if Kaggle
                already has it, because only the counts file proves it has not shrunk)
  changed       the data differs: a new version, with a note such as "12 new matches, up to 2026-11-25", then the
                page update when the page text differs too
  page changed  only the page text differs: the page is updated, no new data version
  unchanged     skipped
  refused       a published match is missing, a failed check, missing Parquet files, or a file in the upload folder
                that is not one of its data files or dataset-metadata.json. Then nothing is published at all.
--dry-run stops there: it never runs `kaggle` and never uses the network. Without it, each dataset is sent with the
`kaggle` command, one at a time, smallest first; manifests/<key>.json is written only after that dataset's command
succeeded, and the run stops at the first failure. It never makes a dataset public and never deletes anything.
A page update first reads from Kaggle whether the dataset is private and sends that same value back, so it never
changes who can see the dataset; if it cannot read the value, it sends nothing.
After a create or a new version, the page update waits until `kaggle datasets status` says `ready`.
Before any send, the page file must be for that dataset: its `id` is <owner>/<slug>, and every Kaggle dataset link
in its description names the same owner; otherwise nothing is sent and the run stops.
"""
import contextlib
import csv
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import tomllib

import check_built
import kaggle_page

ROOT = os.path.dirname(os.path.abspath(__file__))
PUBLISHED = os.path.join(ROOT, "manifests")
ALL = kaggle_page.ALL
METADATA = "dataset-metadata.json"
PINS = os.path.join(ROOT, "requirements-publish.txt")
# The lines the pinned kaggle prints when Kaggle has taken a create, a version or a page update
# (kaggle/api/kaggle_api_extended.py: 6235, 5962, 5496). kaggle can exit 0 after a refusal, so a send succeeded only
# when its line was printed and it exited 0; the create line also says the dataset is private (L3 card, L3.5, ruling 4)
CREATED = "Your private Dataset is being created. Please check progress at "
VERSIONED = "Dataset version is being created. Please check progress at "
UPDATED = "successfully updated dataset metadata"
# Whether a dataset is on Kaggle is read from the owner's own list, instead of from `datasets status`, because Kaggle
# answers 403 there both for "does not exist" and "no access" (L3 card, L3.6). The pinned kaggle prints a page of
# `datasets list --mine --csv -p <n>` as an optional "Next Page Token = ..." line, then either this header and one row
# per dataset, `ref` being <owner>/<slug>, or "No datasets found" (kaggle_api_extended.py: dataset_fields and
# dataset_labels 1254-1255, dataset_list_cli 5220-5284, print_csv 9153-9168). -W keeps kaggle's out-of-date warning
# off stdout (kaggle/cli.py:46-50 and 78, --no-warn; kaggle_api_extended.py:9999), where it would break the listing.
LISTED = ["ref", "title", "size", "lastUpdated", "downloadCount", "voteCount", "usabilityRating"]
NO_DATASETS = "No datasets found"
NEXT_PAGE = "Next Page Token = "
MOST_PAGES = 50  # 1,000 datasets at kaggle's 20 a page; a listing that has not ended by then stops the run
# After a create or a new version Kaggle needs a little while before the page can be read (a 403 on the download,
# seen 30 Nov 2026), so the page update waits until `datasets status` says `ready`, asking every 15 seconds for at
# most 30 minutes (L3 card, L3.8). The pinned kaggle prints the status name in lower case and nothing else
# (kaggle_api_extended.py:5604; kaggle/cli.py:120, no newline). Its values are kagglesdk's DatabundleVersionStatus
# (kagglesdk/datasets/types/dataset_enums.py): these mean "still being processed"; `failed`, `deleted` and anything
# else stop at once. The 403 Kaggle gives while a new dataset is not yet visible (L3 card, L3.6) means "keep waiting".
READY = "ready"
PROCESSING = {"not_yet_persisted", "blobs_received", "blobs_decompressed", "blobs_copied_to_sds",
              "individual_blobs_compressed", "reprocessing"}
# The 403 as kaggle 2.2.5 prints it: the HTTP error, a blank line, then the whole 403 hint (kaggle_api_extended.py:
# _HTTP_ERROR_HINTS 1025-1030 and format_http_error 1040-1047); seen on Kaggle 30 Nov 2026 (L3 card, L3.8; L3.2 review,
# sixth look). Blank lines and the hint's indent are ignored, as the lines are compared stripped.
NOT_YET_VISIBLE = "403 Client Error: Forbidden for url:"
HINT_403 = ["You don't have access to this resource.",
            "If this is a competition, you may need to accept its rules first at",
            "https://www.kaggle.com/competitions/<competition>/rules"]
ASK_EVERY, WAIT_AT_MOST = 15, 30 * 60  # seconds
# The longest version note sent. kaggle 2.2.5 sets no limit: `-m` is only required (kaggle/cli.py:1204), the note is
# passed on as it is (kaggle_api_extended.py:5883) and kagglesdk checks only that it is text
# (kagglesdk/datasets/types/dataset_api_service.py:564-571), while the same function checks the subtitle's length
# (kaggle_api_extended.py:5871-5873). What Kaggle itself accepts is not in the source, so this is a cautious limit
# that the first IPL note (379 characters) fits under (L5 card, L5.4)
NOTE_MOST = 500
sleep, clock = time.sleep, time.monotonic  # module names, so a test can wait without sleeping
# with either set, kaggle prints every request with its sign-in header, so they are removed from its environment
# (L3 card, L3.5, notes; kaggle_api_extended.py:1178, kagglesdk/kaggle_http_client.py:142-148)
LOUD = ("VERBOSE", "VERBOSE_OUTPUT")
INSTALL = "python3 -m pip install -r requirements-publish.txt, then sign in with Kaggle's own `kaggle auth login`"


def read_json(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def quality_problems(key, entry, folder):
    """The quality check's problems for one built dataset; the all-cricket set must also have every Parquet twin,
    which plain `make check` does not ask for (L3 card, L3.2: refused when the Parquet files are missing or stale)."""
    if key != ALL:
        return check_built.check_league(folder, entry["prefix"])[0]
    problems = check_built.check_all(folder)[0]  # compares every Parquet file there with its CSV, value by value
    csvs = sorted(n for n in os.listdir(folder) if n.endswith(".csv"))
    missing = [n for n in csvs if not os.path.isfile(os.path.join(folder, n[:-4] + ".parquet"))]
    if missing:
        problems.append(f"no Parquet twin for {', '.join(missing)} (run `make parquet`)")
    return problems


def stray_files(folder):
    """Anything in the upload folder that is not on the page: Kaggle would publish it as data (L3.1 review, finding
    11). It is refused, never deleted."""
    meta = read_json(os.path.join(folder, METADATA))
    expected = {r["path"] for r in meta["resources"]} | {METADATA}
    return sorted(set(os.listdir(folder)) - expected)


def many(n, one, more):
    return f"{n:,} {one if n == 1 else more}"


def version_note(lines, note):
    """The change lines, one per line, then the command's own note on its own line. Over NOTE_MOST, the change lines
    are cut at a word with `…` and the note is kept whole (L5 card, L5.4; L5.4 review, ruling 3)."""
    if not lines:
        return note
    text, room = "\n".join(lines), NOTE_MOST - len(note) - 1  # 1 for the line break before the note
    if len(text) > room:
        head = text[:room]
        end = max(head.rfind(" "), head.rfind("\n"))
        text = (head[:end] if end > 0 else head[:room - 1]).rstrip() + "…"
    return text + "\n" + note


def decide(fresh, published, changes=()):
    """(outcome, what is done, why, the version note) from the fresh and the published counts files; `changes` is the
    entry's change list, whose lines the published counts file has not counted go first in a version note."""
    if published is None:
        # create ignores the Sources line and the update frequency, so the page update follows it (L3 card, L3.7)
        return "new", "create it on Kaggle, private, then the page update", "not published from here before", None
    if not isinstance(published.get("match_ids"), list):
        return "refused", "nothing is published", "the published counts file has no `match_ids` list", None
    if not all(isinstance(i, str) for i in published["match_ids"]):
        # a hand-edited file with numbers for ids would otherwise end in a traceback (L3 card, leftovers before L3.6)
        return "refused", "nothing is published", "the published counts file's `match_ids` holds something that is " \
            "not text: write every id in quotes, as `make pages` does", None
    announced = published.get("changes", 0)
    if type(announced) is not int or announced < 0:
        # a hand edit would otherwise end in a traceback or announce the wrong lines (L5.4 review, ruling 1)
        return "refused", "nothing is published", "the published counts file's `changes` is not a whole number of " \
            "zero or more: write the number of change lines, as `make pages` does", None
    # never shrink: no published match may disappear, instead of comparing counts, because one match lost and one
    # gained keeps the count (docs/DESIGN.md, check 1; L3 card, L3.5, ruling 3)
    lost = sorted(set(published["match_ids"]) - set(fresh["match_ids"]))
    if lost:
        more = f" and {len(lost) - 10:,} more" if len(lost) > 10 else ""
        gone = many(len(lost), "published match is", "published matches are")
        return "refused", "nothing is published", f"{gone} missing: {', '.join(lost[:10])}{more}", None
    if fresh["files_sha256"] != published["files_sha256"]:
        added = len(set(fresh["match_ids"]) - set(published["match_ids"]))  # counted from the ids (L3.6 leftovers)
        note = (f"{many(added, 'new match', 'new matches')}, up to {fresh['last_date']}" if added else
                "corrections to existing matches")
        # a version does not carry the title, so a changed page follows it (L3 card, L3.2 Rulings after the build)
        then = ", then the page update" if fresh.get("page_sha256") != published.get("page_sha256") else ""
        # the change lines no version has announced yet, oldest first, where Kaggle's version history shows them; a
        # published file without the field has announced none (L5 card, L5.4)
        new = list(changes[announced:fresh.get("changes", 0)])
        return "changed", "a new version" + then, note, version_note(new, note)
    if fresh.get("page_sha256") != published.get("page_sha256"):
        # the page alone is sent with `metadata --update`, no new data version (L3.1 review, finding 14)
        return "page changed", "update the page text, no new version, keeping who can see it", \
            "only the page text differs", None
    return "unchanged", "skip", "the same data and page as published", None


def run_kaggle(exe, args, capture_errors=False, echo=True):
    """Run `kaggle <args>` as a program (no shell); its output goes to the terminal too, unless `echo` is off. Return
    (exit code, output); the output holds stderr only with `capture_errors`."""
    quiet = {k: v for k, v in os.environ.items() if k not in LOUD}
    r = subprocess.run([exe] + args, stdout=subprocess.PIPE, stderr=subprocess.PIPE if capture_errors else None,
                       text=True, env=quiet)
    out = (r.stdout or "") + (r.stderr or "")
    if echo and out.strip():
        print("  " + out.strip().replace("\n", "\n  "))
    return r.returncode, out


def printed(out, line):
    """True when kaggle printed this line (or a line starting with it)."""
    return any(x.strip().startswith(line) for x in out.splitlines())


def my_datasets(exe):
    """Every <owner>/<slug> in the signed-in owner's own Kaggle list, read page by page until an empty one; or (None,
    why) when the listing failed or does not look like one, which stops the run (L3 card, L3.6). The list is not
    printed: it may hold the owner's private datasets."""
    refs = set()
    for page in range(1, MOST_PAGES + 1):
        code, out = run_kaggle(exe, ["-W", "datasets", "list", "--mine", "--csv", "-p", str(page)], echo=False)
        lines = out.splitlines()
        if lines and lines[0].startswith(NEXT_PAGE):
            lines = lines[1:]
        if code == 0 and lines == [NO_DATASETS]:
            return refs, None
        rows = list(csv.reader(lines))
        found = [r[0] for r in rows[1:] if len(r) == len(LISTED) and r[0].count("/") == 1]
        if code != 0 or not rows or rows[0] != LISTED or not found or len(found) != len(rows) - 1:
            print("  " + out.strip().replace("\n", "\n  "))
            return None, f"`kaggle datasets list --mine --csv -p {page}` failed (exit {code}) or did not print a list"
        if refs & set(found) or len(set(found)) != len(found):
            return None, f"`kaggle datasets list --mine --csv -p {page}` repeated a dataset of an earlier page"
        refs |= set(found)
    return None, f"`kaggle datasets list --mine --csv` had not ended after {MOST_PAGES} pages"


def page_problem(ref, folder):
    """None when the page file in the upload folder is for `ref` (<owner>/<slug>), else which names differ. A page
    written with another owner name would be accepted by Kaggle, its links pointing at that owner (L4 card, L4.4)."""
    path = os.path.join(folder, METADATA)
    page = read_json(path)
    if page.get("id") != ref:
        return f"{path} has the id {page.get('id')!r}, not {ref!r}"
    owner = ref.split("/")[0]
    linked = set(re.findall(r"kaggle\.com/datasets/([^/\s]+)/", str(page.get("description", "")), re.IGNORECASE))
    if linked - {owner}:
        return f"{path} links to datasets of {', '.join(sorted(linked - {owner}))}, not of {owner}"
    return None


def page_is_for(ref, folder):
    """True when the page file is for `ref`; else says why and returns False, and nothing is sent (L4 card, L4.4)."""
    problem = page_problem(ref, folder)
    if problem:
        print(f"  {problem}, so nothing was sent")
    return problem is None


def send_data(exe, ref, outcome, folder, note):
    """Create the dataset or add a version; return True when Kaggle took it. `-t` keeps the Parquet files as Parquet
    (L3 card, Kaggle facts). No flag that makes a dataset public or deletes old versions is ever passed (L3 card,
    L3.2). The page file goes too, so it must be for `ref` (L4 card, L4.4)."""
    if not page_is_for(ref, folder):
        return False
    if outcome == "new":
        code, out = run_kaggle(exe, ["datasets", "create", "-p", folder, "-t"])
        return code == 0 and printed(out, CREATED)
    code, out = run_kaggle(exe, ["datasets", "version", "-p", folder, "-m", note, "-t"])
    return code == 0 and printed(out, VERSIONED)


def pinned_kaggle():
    """The kaggle version pinned in requirements-publish.txt, read from that file; None if it has no single pin."""
    try:
        with open(PINS, encoding="utf-8") as fh:
            pins = [line.strip()[len("kaggle=="):] for line in fh if line.strip().startswith("kaggle==")]
    except OSError:
        return None
    return pins[0] if len(pins) == 1 and pins[0] else None


def privacy_of(code, path, ref):
    """(isPrivate, None) from a downloaded page, or (None, why it cannot be read). The pinned kaggle writes the
    download as {"info": {...}} and leaves `isPrivate` out when it is false (kaggle_api_extended.py, dataset_metadata;
    kagglesdk/kaggle_object.py drops default values), so a missing key is read as public, but only from a download
    that exited 0 and holds a titled `info` of this dataset (L3 card, L3.2 Rulings after the build; L3.5)."""
    if code != 0:
        return None, f"the download exited {code}"
    try:
        page = read_json(path)
    except (OSError, ValueError) as e:
        return None, f"the downloaded page cannot be read ({type(e).__name__})"
    info = page.get("info") if isinstance(page, dict) else None
    if not isinstance(info, dict):
        return None, "the downloaded page has no `info`"
    if not isinstance(info.get("title"), str) or not info["title"].strip():
        return None, "the downloaded page has no title"
    # the page must be this dataset's, so the value read is about it (L3 card, L3.5, notes)
    if f"{info.get('ownerUser')}/{info.get('datasetSlug')}" != ref:
        return None, f"the downloaded page is for {info.get('ownerUser')}/{info.get('datasetSlug')}, not {ref}"
    if "isPrivate" not in info:
        return False, None
    if not isinstance(info["isPrivate"], bool):
        return None, f"`isPrivate` is {info['isPrivate']!r}, not true or false"
    return info["isPrivate"], None


def licences_of(path):
    """The licences exactly as the downloaded page reports them, or None when it reports none. Kaggle's page update
    accepts only its own spelling (`ODC Attribution License (ODC-By)`), and create only the short one our page
    carries, so the update sends Kaggle's back (L3 card, L3.7)."""
    licences = read_json(path)["info"].get("licenses")
    if isinstance(licences, list) and licences and all(
            isinstance(x, dict) and isinstance(x.get("name"), str) and x["name"].strip() for x in licences):
        return [{"name": x["name"]} for x in licences]
    return None


def version_problem(exe):
    """None when the installed kaggle is the version pinned in requirements-publish.txt, else what is wrong. What this
    script reads from kaggle's output and files was read from that version's source, so every send needs it (L3 card,
    L3.2 Rulings after the build; L3.5, ruling 6). The version text is printed by kaggle's argument parser, but
    `import kaggle` signs in first, which can contact Kaggle when a token is set (kaggle/__init__.py)."""
    pin = pinned_kaggle()
    if pin is None:
        return "requirements-publish.txt has no single kaggle pin"
    code, out = run_kaggle(exe, ["--version"], capture_errors=True)
    if code != 0 or out.strip() != f"Kaggle CLI {pin}":
        return f"publishing needs kaggle {pin} (requirements-publish.txt), and `kaggle --version` said " \
               f"{out.strip()!r} (exit {code})"
    return None


def wait_until_ready(exe, ref):
    """None once `kaggle datasets status <ref>` says `ready`; else why the page update must not start (L3 card,
    L3.8)."""
    start = clock()
    while True:
        # -W keeps kaggle's out-of-date warning off stdout, as for the list (L3.2 review, sixth look)
        code, out = run_kaggle(exe, ["-W", "datasets", "status", ref], capture_errors=True, echo=False)
        lines = [x.strip() for x in out.splitlines() if x.strip()]
        if code == 0 and lines == [READY]:
            return None
        waiting = (code == 0 and len(lines) == 1 and lines[0] in PROCESSING) or \
            (len(lines) == 4 and lines[0].startswith(NOT_YET_VISIBLE) and lines[1:] == HINT_403)
        said = " / ".join(lines) or "nothing"
        if not waiting:
            return f"`kaggle datasets status {ref}` said {said!r} (exit {code})"
        if clock() - start >= WAIT_AT_MOST:
            return f"{ref} was still not ready after {WAIT_AT_MOST // 60} minutes (last: {said!r})"
        print(f"  {ref} is not ready yet ({lines[0][:60]}); asking again in {ASK_EVERY} seconds")
        sleep(ASK_EVERY)


def ready(exe, ref):
    """True once Kaggle has finished the data just sent; else says why and returns False (L3 card, L3.8)."""
    problem = wait_until_ready(exe, ref)
    if problem:
        print(f"  {problem}, so the page was not sent")
    return problem is None


def update_page(exe, ref, folder, just_created=False):
    """Send the page with `metadata --update` without changing who can see the dataset; return True on success.
    kaggle sends "not private" unless the page file says `isPrivate`, so the current value is read from Kaggle and
    sent back; if it cannot be read, nothing is sent (L3 card, L3.2 Rulings after the build). Both files are in a
    temp folder: the page in out/ and its fingerprint stay without `isPrivate`. `just_created`: the dataset was
    created private in this run, so only `isPrivate: true` is accepted. The page file must be for `ref`, checked
    before the download (L4 card, L4.4)."""
    if not page_is_for(ref, folder):
        return False
    with tempfile.TemporaryDirectory() as tmp:
        current, ours = os.path.join(tmp, "current"), os.path.join(tmp, "ours")
        code, _ = run_kaggle(exe, ["datasets", "metadata", ref, "-p", current], capture_errors=True)
        private, why = privacy_of(code, os.path.join(current, METADATA), ref)
        if private is None:
            print(f"  could not read from Kaggle whether {ref} is private: {why}, so the page was not sent")
            return False
        if just_created and private is not True:
            # Kaggle has just said it created the dataset private, so a missing or false value is not read as
            # public here (L3 card, L3.7, from the fourth look)
            print(f"  {ref} was just created private, but its downloaded page does not say `isPrivate: true`, so the "
                  f"page was not sent")
            return False
        licences = licences_of(os.path.join(current, METADATA))
        if licences is None:
            print(f"  the downloaded page of {ref} has no licence, so the page was not sent")
            return False
        page = read_json(os.path.join(folder, METADATA))
        page["isPrivate"], page["licenses"] = private, licences
        kaggle_page.write_json(os.path.join(ours, METADATA), page)
        code, out = run_kaggle(exe, ["datasets", "metadata", ref, "-p", ours, "--update"])
        return code == 0 and printed(out, UPDATED)


def main(out_root, only=None, dry_run=False, datasets_path=kaggle_page.DATASETS, published_root=PUBLISHED):
    with open(datasets_path, "rb") as fh:
        cfg = tomllib.load(fh)
    if only is not None and only not in cfg:
        sys.exit(f"unknown dataset {only!r}; datasets.toml has: {', '.join(cfg)}")
    keys = []
    for key in [only] if only else list(cfg):
        if os.path.isdir(os.path.join(out_root, key)):
            keys.append(key)
            continue
        name, run = f"{cfg[key]['title']} ({key})", f"(run `make {'build-all' if key == ALL else 'build'}`)"
        if only:
            sys.exit(f"{name}: not built {run}")  # the one dataset asked for cannot be sent (L3 card, L3.5, notes)
        print(f"{name}: not built, skipped {run}")

    # 1. the full quality check, before anything else (docs/DESIGN.md, How one run works)
    failed = {k: quality_problems(k, cfg[k], os.path.join(out_root, k)) for k in keys}
    failed = {k: p for k, p in failed.items() if p}
    if failed:
        for key in keys:
            name = f"{cfg[key]['title']} ({key})"
            if key in failed:
                more = f" (and {len(failed[key]) - 1:,} more)" if len(failed[key]) > 1 else ""
                print(f"{name}: refused — the quality check failed: {failed[key][0]}{more}")
            else:
                print(f"{name}: held back — its check passed, but nothing is published while any dataset fails")
        sys.exit("Nothing was published.")

    # 2. the pages and counts, written again from the built files (their own output is not needed here)
    with contextlib.redirect_stdout(io.StringIO()):
        kaggle_page.main(out_root, datasets_path=datasets_path)
    owner = os.environ["KAGGLE_USERNAME"].strip()  # kaggle_page.main has checked it is a Kaggle name

    # 3. what happens to each dataset, smallest first, the all-cricket set last
    plan = []
    for key in keys:
        fresh = read_json(os.path.join(out_root, "manifests", f"{key}.json"))
        published_path = os.path.join(published_root, f"{key}.json")
        published = read_json(published_path) if os.path.isfile(published_path) else None
        outcome, action, why, note = decide(fresh, published, cfg[key].get("changes", []))
        stray = stray_files(os.path.join(out_root, key))
        if stray:
            outcome, action, why = "refused", "nothing is published", \
                f"the upload folder holds files that are not on the page: {', '.join(stray)} (move them out)"
        plan.append((key == ALL, fresh["matches"], key, outcome, action, why, note, fresh, published))
    plan.sort()
    for _, _, key, outcome, action, why, _, fresh, published in plan:
        before = "none" if published is None else f"{published['matches']:,}"
        print(f"{cfg[key]['title']} ({key}): {outcome} — {action}: {why} (matches {before} → {fresh['matches']:,}, "
              f"deliveries {'none' if published is None else format(published['deliveries'], ',')} → "
              f"{fresh['deliveries']:,})")
    if any(p[3] == "refused" for p in plan):
        sys.exit("Nothing was published.")
    todo = [p for p in plan if p[3] != "unchanged"]
    if dry_run:
        print(f"Dry run: nothing was sent. `make publish` would send {many(len(todo), 'dataset', 'datasets')}.")
        return
    if not todo:
        print("Nothing to publish.")
        return

    # 4. send each dataset, one at a time; its published counts file is written only once Kaggle has taken it
    exe = shutil.which("kaggle")
    if exe is None:
        sys.exit(f"The `kaggle` command is not installed: {INSTALL}.")
    problem = version_problem(exe)
    if problem:
        sys.exit(f"{problem}. Nothing was published.")
    # the owner's list is read once, before the first send, so a new dataset that is already on Kaggle stops the whole
    # run: without its counts file nothing proves it has not shrunk (L3 card, L3.5, ruling 2; L3.6)
    if any(p[3] == "new" for p in todo):
        listed, problem = my_datasets(exe)
        if problem:
            sys.exit(f"{problem}. Nothing was published.")
        for _, _, key, outcome, _, _, _, _, _ in todo:
            ref = f"{owner}/{cfg[key]['kaggle']}"
            if outcome == "new" and ref in listed:
                sys.exit(f"{cfg[key]['title']} ({key}): refused — {ref} is on Kaggle, but manifests/{key}.json is "
                         f"not here: restore manifests/{key}.json from git. Nothing was published.")
    for _, _, key, outcome, _, _, note, fresh, published in todo:
        name, folder, ref = f"{cfg[key]['title']} ({key})", os.path.join(out_root, key), f"{owner}/{cfg[key]['kaggle']}"
        saved = os.path.join(published_root, f"{key}.json")
        print(f"{name}: sending ({outcome})")
        if outcome == "page changed":
            ok = update_page(exe, ref, folder)
        else:
            ok = send_data(exe, ref, outcome, folder, note)
        if not ok:
            sys.exit(f"{name}: the kaggle command failed. Stopped here; manifests/{key}.json is unchanged, and the "
                     f"datasets after it were not sent.")
        os.makedirs(published_root, exist_ok=True)
        old_page = (published or {}).get("page_sha256")
        if outcome != "page changed":
            # The data went: its counts file is written now, with the old page fingerprint (none after a create), so a
            # run cut off before the page update leaves a dataset the next run can finish (L3 card, L3.7, from the
            # fourth look). After a version (whose title does not change) and after a create (which ignores the
            # Sources line and the update frequency) the page update follows (L3.2 Rulings after the build; L3.7).
            kept = {k: v for k, v in fresh.items() if k != "page_sha256"}
            if old_page is not None:
                kept["page_sha256"] = old_page
            kaggle_page.write_json(saved, kept)
        if outcome != "page changed" and fresh.get("page_sha256") != old_page and \
                not (ready(exe, ref) and update_page(exe, ref, folder, just_created=outcome == "new")):
            went = "the dataset was created" if outcome == "new" else "the new version was sent"
            old = "no page fingerprint" if old_page is None else "the old page fingerprint"
            sys.exit(f"{name}: {went}, but the page update failed. manifests/{key}.json now holds the new data with "
                     f"{old}, so the next run sends only the page. Stopped here; the datasets after it were not sent.")
        shutil.copyfile(os.path.join(out_root, "manifests", f"{key}.json"), saved)
        print(f"{name}: done; manifests/{key}.json updated")


if __name__ == "__main__":
    args = sys.argv[1:]
    dry = args[:1] == ["--dry-run"]
    args = args[1:] if dry else args
    if len(args) not in (1, 2):
        sys.exit(__doc__)
    main(args[0], args[1] if len(args) == 2 else None, dry_run=dry)
