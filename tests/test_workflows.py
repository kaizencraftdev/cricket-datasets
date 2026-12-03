"""The two GitHub workflows (L4.1, L4.3) and the publish job's hash lock, read as text with the standard library only
(no YAML library): the parts that could leak the Kaggle key, publish on a dry run or from the wrong branch, turn a
failed publish green, or commit more than the counts files. Nothing here runs a workflow; one test runs the sign-in
check's script with a stand-in `kaggle` (L4.5). Each docstring says what the owner would see go wrong if it failed."""
import os
import re
import shutil
import subprocess
import textwrap

import pytest

from conftest import ROOT

WORKFLOWS = os.path.join(ROOT, ".github", "workflows")
PUBLISH, TEST = "publish.yml", "test.yml"
LOCK = os.path.join(ROOT, "requirements-publish.lock")
ACTION = re.compile(r"^\s*(?:- )?uses: (actions/checkout|actions/setup-python|actions/upload-artifact)"
                    r"@([0-9a-f]{40})  # v\d+\.\d+\.\d+$")
# the commit ids looked up from each action's own repo with `gh api repos/actions/<name>/git/ref/tags/<tag>` (1 Dec
# 2026; L4.1 and L4.3 handoffs), so the same wrong id in both files still fails
ACTION_IDS = {"actions/checkout": "3d3c42e5aac5ba805825da76410c181273ba90b1",  # v7.0.1
              "actions/setup-python": "6d4fd22b20465ccc0f7354476588e8df7c9ca0e0",  # v7.1.0
              "actions/upload-artifact": "cf430e030ddbb5b0abf93d22962f4752f3646cd9"}  # v7.0.2
PINNED = re.compile(r"^[A-Za-z0-9_.-]+==[0-9][A-Za-z0-9.]*$")


def read(name):
    with open(os.path.join(WORKFLOWS, name), encoding="utf-8") as fh:
        return fh.read()


def indent(line):
    return len(line) - len(line.lstrip(" "))


def under(lines, i):
    """The lines below lines[i] that are indented deeper than it (blank lines kept)."""
    out = []
    for line in lines[i + 1:]:
        if line.strip() and indent(line) <= indent(lines[i]):
            break
        out.append(line)
    return out


def section(text, key):
    """The non-blank, non-comment lines under the one line `<key>:`, stripped."""
    lines = text.splitlines()
    at = [i for i, x in enumerate(lines) if x.strip() == f"{key}:"]
    assert len(at) == 1, f"`{key}:` appears {len(at)} times"
    return [x.strip() for x in under(lines, at[0]) if x.strip() and not x.strip().startswith("#")]


def steps(text):
    """The one job's steps, each as {key: its text}: the rest of the key's line, then every deeper line under it. A
    comment line at key depth belongs to no key; lines inside a `run: |` script are kept as they are."""
    lines = text.splitlines()
    at = [i for i, x in enumerate(lines) if x.strip() == "steps:"]
    assert len(at) == 1, "one job with one steps list"
    body = under(lines, at[0])
    dashes = [i for i, x in enumerate(body) if x.lstrip().startswith("- ")]
    depth = indent(body[dashes[0]])
    starts = [i for i in dashes if indent(body[i]) == depth]
    found = []
    for a, b in zip(starts, starts[1:] + [len(body)]):
        chunk = [body[a].replace("- ", "  ", 1)] + body[a + 1:b]
        keys, current = {}, None
        for line in chunk:
            if line.strip() and not line.strip().startswith("#") and indent(line) == depth + 2:
                current, _, rest = line.strip().partition(":")
                keys[current] = [rest.strip()]
            elif current is not None and (not line.strip() or indent(line) > depth + 2):
                keys[current].append(line)
        found.append({k: "\n".join(v).strip() for k, v in keys.items()})
    return found


def runs(step):
    return step.get("run", "")


def makes(step):
    """The `make` targets a step's script runs."""
    return re.findall(r"(?m)^\s*(?:status=0\s*)?make ([a-z-]+)", runs(step))


def one_step(all_steps, target):
    found = [s for s in all_steps if target in makes(s)]
    assert len(found) == 1, f"one step runs `make {target}`"
    return found[0]


def commit_step(all_steps):
    found = [s for s in all_steps if "git commit" in runs(s)]
    assert len(found) == 1, "one step commits"
    return found[0]


def sign_in_step(all_steps):
    found = [s for s in all_steps if "kaggle " in runs(s) and not makes(s)]
    assert len(found) == 1, "one step runs kaggle itself: the sign-in check"
    return found[0]


SIGN_IN_ERROR = ('echo "::error::Kaggle sign-in failed: the token is missing, wrong or expired; check the '
                 'KAGGLE_USERNAME and KAGGLE_API_TOKEN secrets"')
FAIL = "fail() { " + SIGN_IN_ERROR + "; exit 1; }"
KEY_GUARD = '[ -n "$KAGGLE_USERNAME" ] && [ -n "$KAGGLE_API_TOKEN" ] || fail'


def test_the_kaggle_key_is_only_in_the_sign_in_check_and_the_publish_step():
    """Otherwise the fetch, build or test steps (which run downloaded data through our code, and pip packages) would
    hold the owner's Kaggle token, or a script could print it into the public log. Since 3 Dec 2026 the job signs in
    with an API token, KAGGLE_API_TOKEN, and the old legacy key, KAGGLE_KEY, is named nowhere (card L4.5)."""
    text = read(PUBLISH)
    all_steps = steps(text)
    publish, dry = one_step(all_steps, "publish"), one_step(all_steps, "publish-dry")
    sign_in = sign_in_step(all_steps)
    keyed = (sign_in, publish)
    assert set(re.findall(r"secrets\.(\w+)", text)) == {"KAGGLE_USERNAME", "KAGGLE_API_TOKEN"}
    assert text.count("secrets.KAGGLE_API_TOKEN") == 2
    assert text.count("secrets.KAGGLE_USERNAME") == 3
    assert "KAGGLE_KEY" not in text
    for s in keyed:
        assert "KAGGLE_API_TOKEN: ${{ secrets.KAGGLE_API_TOKEN }}" in s.get("env", "")
        assert "KAGGLE_USERNAME: ${{ secrets.KAGGLE_USERNAME }}" in s.get("env", "")
    # every secret sits in a step's env, never at the workflow or job level and never in a script or an action input
    in_envs = sum(s.get("env", "").count("secrets.") for s in all_steps)
    assert text.count("secrets.") == in_envs
    for s in all_steps:
        if s not in keyed:
            assert "KAGGLE_API_TOKEN" not in s.get("env", ""), s
        if s not in keyed and s is not dry:
            assert "secrets." not in s.get("env", ""), s
        # no script names the token, so none can echo it; the sign-in check only tests that it is not empty
        named = [x.strip() for x in runs(s).splitlines() if "KAGGLE_API_TOKEN" in x]
        assert named == ([FAIL, KEY_GUARD] if s is sign_in else []), s
    # the dry run gets the owner name only: it is a name, not the key, and the dry run contacts nothing
    assert "KAGGLE_USERNAME: ${{ secrets.KAGGLE_USERNAME }}" in dry.get("env", "")


def test_the_sign_in_check_prints_nothing_of_the_list():
    """It runs just before `make publish` on a real run only, so a week with nothing to send still proves the key
    works; the owner's list may name private datasets, so nothing of it may reach the public log or the summary, and
    a failure must say which secrets to check."""
    all_steps = steps(read(PUBLISH))
    sign_in, publish = sign_in_step(all_steps), one_step(all_steps, "publish")
    assert all_steps.index(sign_in) == all_steps.index(publish) - 1
    assert sign_in.get("if") == "${{ !inputs.dry_run }}"
    script = runs(sign_in)
    assert "kaggle -W datasets list --mine --csv -p 1 2>/dev/null) || fail" in script
    assert "GITHUB_STEP_SUMMARY" not in script and "tee" not in script
    printing = [x.strip() for x in script.splitlines() if re.search(r"\b(echo|printf|cat)\b", x)]
    assert printing == [FAIL]


# what kaggle 2.2.5 prints for `datasets list --csv`: an optional token line, then csv rows ending in \r\n
# (kaggle_api_extended.py:5275-5286, 9153-9168)
LIST_HEADER = "ref,title,size,lastUpdated,downloadCount,voteCount,usabilityRating"
LIST_ROW = "someone/some-league,Some League,1000,2026-12-01 03:17:00.000000,10,1,1.0"
LIST_TOKEN = "Next Page Token = stand-in-token"
STAND_IN_ERR = "stand-in kaggle on stderr"


@pytest.mark.parametrize("printed, code, passes", [
    (f"{LIST_HEADER}\r\n{LIST_ROW}\r\n", 0, True),                  # (a) the header and a row
    ("No datasets found\n", 0, False),                                # (b) what a wrong legacy key got (3 Dec 2026)
    (f"{LIST_HEADER}\r\n", 0, False),                                 # (c) the header alone
    (f"{LIST_TOKEN}\n{LIST_HEADER}\r\n{LIST_ROW}\r\n", 0, True),      # (d) the token line, the header and a row
    (f"{LIST_HEADER}\r\n{LIST_ROW}\r\n", 1, False),                   # (e) kaggle exits 1, as on a wrong token
    ("User cancelled operation\nsomething else\n", 0, False),         # exit 0 after a failure (cli.py:103-105)
], ids=["header-and-row", "no-datasets-found", "header-alone", "token-header-row", "exit-1", "not-the-list"])
def test_the_sign_in_check_passes_only_on_a_list_with_a_dataset(tmp_path, printed, code, passes):
    """A wrong legacy key made `kaggle datasets list --mine` exit 0 with "No datasets found" (tried 3 Dec 2026), so a
    check that accepts that line let a run with a wrong key go on to the first upload and fail there; the account that
    owns these datasets always lists some. The step's script runs here as GitHub runs it, with a stand-in `kaggle` first
    on a PATH that holds no other; on a failure it prints the one error line, and never a line of the list (L4.5)."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (tmp_path / "list.txt").write_bytes(printed.encode())
    stand_in = bin_dir / "kaggle"
    stand_in.write_text(f'#!/bin/sh\necho "$@" > "{tmp_path}/args.txt"\ncat "{tmp_path}/list.txt"\n'
                        f'echo "{STAND_IN_ERR}" >&2\nexit {code}\n')
    stand_in.chmod(0o755)
    (tmp_path / "step.sh").write_text(script(sign_in_step(steps(read(PUBLISH)))) + "\n")
    env = {"PATH": os.pathsep.join([str(bin_dir), "/usr/bin", "/bin"]),
           "KAGGLE_USERNAME": "someone", "KAGGLE_API_TOKEN": "made-up-token"}
    # `shell: bash` on GitHub runs `bash --noprofile --norc -eo pipefail {0}`
    bash = [shutil.which("bash"), "--noprofile", "--norc", "-eo", "pipefail"]
    done = subprocess.run(bash + [str(tmp_path / "step.sh")], env=env, capture_output=True, text=True, timeout=30)
    assert (tmp_path / "args.txt").read_text() == "-W datasets list --mine --csv -p 1\n", "the stand-in ran"
    error = SIGN_IN_ERROR[len('echo "'):-1] + "\n"
    assert (done.returncode, done.stdout, done.stderr) == ((0, "", "") if passes else (1, error, ""))
    for line in printed.splitlines() + [STAND_IN_ERR]:
        assert line.strip() not in done.stdout + done.stderr


def test_the_test_workflow_has_no_secrets():
    """Pull requests run it, so a secret there would be within reach of any proposed change."""
    text = read(TEST)
    assert "secrets." not in text and "KAGGLE" not in text and "github.token" not in text


def test_permissions():
    """The weekly job may push the counts files and nothing more; the test job may only read."""
    assert section(read(PUBLISH), "permissions") == ["contents: write"]
    assert section(read(TEST), "permissions") == ["contents: read"]
    all_steps = steps(read(PUBLISH))
    # the push token is handed only to the step that commits the counts files
    assert [s for s in all_steps if "github.token" in s.get("env", "")] == [commit_step(all_steps)]
    assert read(PUBLISH).count("github.token") == 1


def test_every_action_is_pinned_to_a_commit_id():
    """A tag can be moved to other code; a full commit id cannot. Only GitHub's own actions are used, at the ids that
    were looked up."""
    ids = {}
    for name, count in ((PUBLISH, 3), (TEST, 2)):
        uses = [x for x in read(name).splitlines() if "uses:" in x and not x.strip().startswith("#")]
        assert len(uses) == count, name
        for line in uses:
            m = ACTION.match(line)
            assert m, f"{name}: not pinned to a 40-character commit id with its version: {line.strip()}"
            ids.setdefault(m.group(1), set()).add(m.group(2))
    assert all(len(v) == 1 for v in ids.values()), "both workflows use the same commit of each action"
    assert {k: v.pop() for k, v in ids.items()} == ACTION_IDS
    for name in (PUBLISH, TEST):
        checkout = [s for s in steps(read(name)) if s.get("uses", "").startswith("actions/checkout@")]
        assert len(checkout) == 1 and "persist-credentials: false" in checkout[0].get("with", ""), name


def test_every_package_is_pinned():
    """Only pinned packages are installed, so no step runs code that changed since; the weekly job installs from the
    hash lock alone, so the packages kaggle pulls in are pinned too (card L4.3, 4)."""
    installs = [s for s in steps(read(PUBLISH)) if "pip install" in runs(s)]
    assert [script(s) for s in installs] == \
        ["python3 -m pip install --require-hashes --only-binary=:all: -r requirements-publish.lock"]
    for name in (TEST,):
        installs = [s for s in steps(read(name)) if "pip install" in runs(s)]
        assert len(installs) == 1, name
        words = runs(installs[0]).split("pip install", 1)[1].split()
        for i, word in enumerate(words):
            if word == "-r":
                assert words[i + 1].startswith("requirements") and words[i + 1].endswith(".txt"), word
            else:
                assert words[i - 1] == "-r" or PINNED.match(word), f"{name}: unpinned {word!r}"
    assert "requirements-publish.txt" not in read(TEST), "the test job does not install the Kaggle tool"


def test_the_schedule_and_the_button():
    """Monday 03:17 UTC (off the top of the hour, card L4.3) and a manual button with a dry-run switch that is off
    unless turned on; and nothing else starts a publish, so the push of the counts files cannot start another run."""
    text = read(PUBLISH)
    assert re.findall(r"(?m)^\s*- cron: (.*)$", text) == ['"17 3 * * 1"']
    on = [x for x in text.splitlines()[text.splitlines().index("on:") + 1:]]
    triggers = []
    for line in on:
        if line.strip() and not line.startswith(" "):
            break
        if indent(line) == 2 and not line.strip().startswith("#"):
            triggers.append(line.strip())
    assert triggers == ["schedule:", "workflow_dispatch:"]
    assert section(text, "dry_run") == ['description: "Dry run: say what would be sent to Kaggle, and send nothing"',
                                        "type: boolean", "default: false"]


def test_the_test_workflow_triggers():
    """The tests run on every pull request and on pushes to dev and main."""
    assert section(read(TEST), "on") == ["pull_request:", "push:", "branches: [dev, main]"]
    assert [makes(s) for s in steps(read(TEST)) if makes(s)] == [["test"]]


def test_the_run_order_and_the_dry_run_switch():
    """Everything is rebuilt and tested before the dry run, the dry run always comes before the real one, and the
    real one is skipped when the switch is on (a scheduled run has no switch, so it publishes)."""
    all_steps = steps(read(PUBLISH))
    assert [t for s in all_steps for t in makes(s)] == ["fetch", "build", "build-all", "parquet", "test",
                                                        "publish-dry", "publish"]
    publish, dry = one_step(all_steps, "publish"), one_step(all_steps, "publish-dry")
    assert publish.get("if") == "${{ !inputs.dry_run }}"
    assert publish.get("id") == "publish"
    assert "if" not in dry, "the dry run runs on every run"
    guarded = [publish, sign_in_step(all_steps), commit_step(all_steps), all_steps[0], artifact_step(all_steps)]
    for s in all_steps:
        if all(s is not g for g in guarded):
            assert "if" not in s, s


def test_the_commit_step_saves_only_the_counts_files():
    """It runs after the publish step whether that succeeded, failed or was cut off, never on a dry run, adds only
    manifests/*.json, as the bot, and never forces a push."""
    all_steps = steps(read(PUBLISH))
    step = commit_step(all_steps)
    assert step is all_steps[-1]
    script = runs(step)
    assert re.findall(r"git add[^\n]*", script) == ["git add -- 'manifests/*.json'"]
    assert "git diff --cached --quiet" in script, "nothing changed means no commit"
    assert not re.search(r"git commit[^\n]*(?:\s-a\b|--all|\s-[a-z]*a[a-z]*\b)", script)
    assert not re.search(r"git push[^\n]*(?:--force|\s-f\b|\+)", script)
    assert script.count("git pull --rebase") == 1, "one rebase after a refused push, then a loud failure"
    assert 'git config user.name "github-actions[bot]"' in script
    condition = step.get("if", "")
    assert condition.startswith("${{ always() && !inputs.dry_run && (")
    for outcome in ("success", "failure", "cancelled"):
        assert f"steps.publish.outcome == '{outcome}'" in condition
    assert "skipped" not in condition
    for s in all_steps:
        if s is not step:
            assert "git " not in runs(s), "only the commit step runs git"


def test_no_expression_is_pasted_into_a_script():
    """GitHub pastes a ${{ }} expression into a script before the shell sees it, so a branch name or an input could
    become a command. Values reach scripts through env instead."""
    for name in (PUBLISH, TEST):
        for s in steps(read(name)):
            assert "${{" not in runs(s), f"{name}: {s.get('name')}"


def test_one_run_at_a_time_with_time_limits():
    """A second run waits for the first instead of cancelling an upload; the job and the publish step have time
    limits, the publish step's shorter, so the counts files are still saved when it is cut off."""
    text = read(PUBLISH)
    assert section(text, "concurrency") == ["group: publish", "cancel-in-progress: false"]
    job = re.findall(r"(?m)^    timeout-minutes: (\d+)$", text)
    publish = one_step(steps(text), "publish")
    assert len(job) == 1 and int(publish["timeout-minutes"]) < int(job[0])


# --- card L4.3: the fix round on the L4.1 review -------------------------------------------------------------------

def artifact_step(all_steps):
    found = [s for s in all_steps if s.get("uses", "").startswith("actions/upload-artifact@")]
    assert len(found) == 1, "one step keeps the counts files with the run"
    return found[0]


def script(step):
    """A step's `run`, as the shell gets it: a `run: |` block without its indent, or the one line."""
    run = runs(step)
    return textwrap.dedent("\n".join(run.splitlines()[1:])) if run.startswith("|") else run


def env_of(step):
    """A step's env as {name: value}, inline comments dropped."""
    found = {}
    for line in step.get("env", "").splitlines():
        line = line.split("  #")[0].strip()
        if line and not line.startswith("#"):
            name, _, value = line.partition(":")
            found[name.strip()] = value.strip()
    return found


DRY = r"""
: "${KAGGLE_USERNAME:?the KAGGLE_USERNAME repo secret is not set}"
status=0
make publish-dry 2>&1 | tee "$RUNNER_TEMP/publish-dry.txt" || status=$?
{
  echo "### Dry run (exit $status)"
  echo '```'
  # the owner name is a repo secret: the log masks it, and the summary says <owner> instead
  sed "s/$KAGGLE_USERNAME/<owner>/gI" "$RUNNER_TEMP/publish-dry.txt"
  echo '```'
} >> "$GITHUB_STEP_SUMMARY"
exit "$status"
"""[1:-1]
SIGN_IN = r"""
fail() { echo "::error::Kaggle sign-in failed: the token is missing, wrong or expired; check the KAGGLE_USERNAME and KAGGLE_API_TOKEN secrets"; exit 1; }
[ -n "$KAGGLE_USERNAME" ] && [ -n "$KAGGLE_API_TOKEN" ] || fail
out=$(env -u VERBOSE -u VERBOSE_OUTPUT kaggle -W datasets list --mine --csv -p 1 2>/dev/null) || fail
if [[ $out == "Next Page Token = "* ]]; then
  out=${out#*$'\n'}
fi
header=${out%%$'\n'*}
row=${out#"$header"}
row=${row#$'\n'}
row=${row%%$'\n'*}
[ "${header%$'\r'}" = "ref,title,size,lastUpdated,downloadCount,voteCount,usabilityRating" ] \
  && [ -n "$row" ] || fail
"""[1:-1]
PUBLISH_SCRIPT = r"""
: "${KAGGLE_USERNAME:?the KAGGLE_USERNAME repo secret is not set}"
status=0
make publish 2>&1 | tee "$RUNNER_TEMP/publish.txt" || status=$?
{
  echo "### Publish (exit $status)"
  echo '```'
  # kaggle's upload progress bar redraws one line with \r; the summary keeps only its last drawing (card
  # L4.3, notes). The owner name is a repo secret: the log masks it, and the summary says <owner> instead
  sed -e 's/.*\r//' -e "s/$KAGGLE_USERNAME/<owner>/gI" "$RUNNER_TEMP/publish.txt"
  echo '```'
} >> "$GITHUB_STEP_SUMMARY"
exit "$status"
"""[1:-1]
COMMIT = r"""
git add -- 'manifests/*.json'
if git diff --cached --quiet; then
  echo "No counts file changed; nothing to commit." | tee -a "$GITHUB_STEP_SUMMARY"
  exit 0
fi
names=$(git diff --cached --name-only | sed -e 's|^manifests/||' -e 's|\.json$||' | paste -sd, -)
names=${names//,/, }
git config user.name "github-actions[bot]"
git config user.email "41898282+github-actions[bot]@users.noreply.github.com"
git commit -q -m "chore(manifests): the counts Kaggle took: $names"
# pushed straight to the address, so the token is never written into the git config (card L4.3, notes)
url="https://x-access-token:${GITHUB_TOKEN}@github.com/${GITHUB_REPOSITORY}.git"
if ! git push "$url" "HEAD:$BRANCH"; then
  # the branch moved during the run: rebase on it once and try again, then stop loudly
  echo "The push was refused; rebasing on $BRANCH once and trying again."
  if ! git pull --rebase origin "$BRANCH" || ! git push "$url" "HEAD:$BRANCH"; then
    echo "::error::The counts files for $names were NOT saved to $BRANCH. Kaggle has the data they describe. See README, The weekly run."
    exit 1
  fi
fi
echo "Saved the counts files to $BRANCH: $names" | tee -a "$GITHUB_STEP_SUMMARY"
"""[1:-1]
MAIN_ONLY = ('echo "::error::A real run must start from main; tick dry_run to try another branch"\n'
             'exit 1')
# every step of the weekly job, in order: its name, and its script word for word (an action step has none)
PUBLISH_STEPS = [
    ("A real run starts only from main", MAIN_ONLY),
    ("Check out", ""),
    ("Set up Python", ""),
    ("Install DuckDB, the Kaggle tool and pytest",
     "python3 -m pip install --require-hashes --only-binary=:all: -r requirements-publish.lock"),
    ("Download Cricsheet", "make fetch"),
    ("Build the league datasets", "make build"),
    ("Build the all-cricket dataset", "make build-all"),
    ("Write the Parquet files", "make parquet"),
    ("Run the tests", "make test"),
    ("Dry run (what would be sent, and why)", DRY),
    ("Check the Kaggle sign-in", SIGN_IN),
    ("Publish to Kaggle", PUBLISH_SCRIPT),
    ("Keep the counts files with the run", ""),
    ("Save the new counts files", COMMIT),
]
TEST_STEPS = [
    ("Check out", ""),
    ("Set up Python", ""),
    ("Install DuckDB and pytest", "python3 -m pip install -r requirements.txt pytest==9.2.0"),
    ("Run the tests", "make test"),
]
USERNAME = "${{ secrets.KAGGLE_USERNAME }}"
TOKEN = "${{ secrets.KAGGLE_API_TOKEN }}"
# each step's environment, exactly: nothing more reaches a script than this
PUBLISH_ENVS = {
    "Dry run (what would be sent, and why)": {"KAGGLE_USERNAME": USERNAME},
    "Check the Kaggle sign-in": {"KAGGLE_USERNAME": USERNAME, "KAGGLE_API_TOKEN": TOKEN},
    "Publish to Kaggle": {"KAGGLE_USERNAME": USERNAME, "KAGGLE_API_TOKEN": TOKEN, "PYTHONUNBUFFERED": '"1"'},
    "Save the new counts files": {"GITHUB_TOKEN": "${{ github.token }}", "BRANCH": "${{ github.ref_name }}"},
}
PUBLISH_RAN = ("${{ always() && !inputs.dry_run && (steps.publish.outcome == 'success' || "
               "steps.publish.outcome == 'failure' || steps.publish.outcome == 'cancelled') }}")


def test_every_script_word_for_word():
    """Any change to what a step runs (tracing switched on, the list or the key printed, a value handed on through
    GITHUB_ENV, an extra install, a downloaded script, an exit that hides a failure) fails here, and must be made on
    purpose in this test as well (card L4.3, notes; L4.1 review, findings 1 and 7)."""
    assert [(s.get("name"), script(s)) for s in steps(read(PUBLISH))] == PUBLISH_STEPS
    assert [(s.get("name"), script(s)) for s in steps(read(TEST))] == TEST_STEPS


def test_every_step_environment_exactly():
    """A secret, a token or a setting such as VERBOSE (which makes kaggle print its sign-in header) cannot be added to
    a step unnoticed."""
    for s in steps(read(PUBLISH)):
        assert env_of(s) == PUBLISH_ENVS.get(s["name"], {}), s["name"]
    for s in steps(read(TEST)):
        assert env_of(s) == {}, s["name"]


def test_a_failed_publish_fails_the_job():
    """`make publish ... | tee` hides make's exit code unless bash runs with pipefail, and the script must end with
    make's code: otherwise a Monday run that sent nothing, or only part, shows green (card L4.3, 1)."""
    text = read(PUBLISH)
    assert section(text, "defaults")[0] == "run:"
    assert [x.split("  #")[0] for x in section(text, "defaults")[1:]] == ["shell: bash"]
    for name in (PUBLISH, TEST):
        body = [x for x in read(name).splitlines() if not x.strip().startswith("#")]
        assert not any("continue-on-error" in x for x in body), name
        assert [x.strip().split("  #")[0] for x in body if x.strip().startswith("shell:")] == \
            (["shell: bash"] if name == PUBLISH else []), "no step picks another shell"
    all_steps = steps(text)
    for target in ("publish-dry", "publish"):
        lines = script(one_step(all_steps, target)).splitlines()
        assert lines[1] == "status=0" and lines[-1] == 'exit "$status"', target
        assert sum(bool(re.search(r"(^|[;&|]\s*)exit\b", x.strip())) for x in lines) == 1, target


def test_nothing_traces_or_hands_values_on():
    """Belt and braces beside the word-for-word scripts: no tracing (which prints every value a script uses), nothing
    written to GITHUB_ENV or GITHUB_PATH (which hands values to every later step), no downloaded code, and VERBOSE
    only where the sign-in check removes it."""
    text = read(PUBLISH) + read(TEST)
    for word in ("set -x", "xtrace", "GITHUB_ENV", "GITHUB_PATH", "GITHUB_OUTPUT", "curl", "wget", "pip3", "BASH_ENV"):
        assert word not in text, word
    assert text.count("VERBOSE") == 2 and "env -u VERBOSE -u VERBOSE_OUTPUT kaggle" in text


def test_a_real_run_starts_only_from_main():
    """A real run from another branch (or a tag) would publish code that is not on main and leave main's counts files
    stale; it fails in its first step. A dry run may start anywhere (card L4.3, 3)."""
    first = steps(read(PUBLISH))[0]
    assert first.get("if") == "${{ !inputs.dry_run && github.ref != 'refs/heads/main' }}"
    assert script(first) == MAIN_ONLY


def test_checkout_takes_the_newest_commit_of_the_branch():
    """Without `ref`, checkout takes the commit the run was started with, so a re-run or a run that waited would
    compare against old counts files and send datasets again (card L4.3, 2). `github.ref` is the branch the run was
    started on, the one a dry run from a feature branch checks out too."""
    checkout = [s for s in steps(read(PUBLISH)) if s.get("uses", "").startswith("actions/checkout@")][0]
    lines = [x.strip() for x in checkout["with"].splitlines() if x.strip() and not x.strip().startswith("#")]
    assert lines == ["ref: ${{ github.ref }}", "persist-credentials: false"]


def test_the_counts_files_are_kept_with_the_run():
    """If both pushes fail, the counts files would go with the runner; the run keeps them for 30 days, after the
    same publish steps as the commit, and before it (card L4.3, notes)."""
    all_steps = steps(read(PUBLISH))
    step = artifact_step(all_steps)
    assert all_steps.index(step) == all_steps.index(commit_step(all_steps)) - 1
    assert step.get("if") == PUBLISH_RAN and commit_step(all_steps).get("if") == PUBLISH_RAN
    lines = [x.strip() for x in step["with"].splitlines() if x.strip() and not x.strip().startswith("#")]
    # overwrite: a re-run uploads them again, and the newest are the ones to keep (L4.1 review, second look, note 4)
    assert lines == ["name: counts-files", "path: manifests/*.json", "retention-days: 30", "overwrite: true"]


def test_setup_python_is_given_the_version_only():
    """Anything more in its `with:` (a pip cache, say) would put files into the key-holding job that the hash lock
    never checked (L4.1 review, second look, note 1)."""
    for name in (PUBLISH, TEST):
        setup = [s for s in steps(read(name)) if s.get("uses", "").startswith("actions/setup-python@")]
        assert len(setup) == 1, name
        lines = [x.strip() for x in setup[0]["with"].splitlines() if x.strip() and not x.strip().startswith("#")]
        assert lines == ['python-version: "3.13"'], name


def lock_entries():
    """{package: (version, hashes)} from requirements-publish.lock; any line that is not a pin, a hash or a comment
    fails."""
    entries, current = {}, None
    with open(LOCK, encoding="utf-8") as fh:
        for line in fh:
            line = line.rstrip("\n")
            if not line.strip() or line.lstrip().startswith("#"):
                continue
            pin = re.fullmatch(r"([a-z0-9][a-z0-9._-]*)==([0-9][A-Za-z0-9.]*) \\", line)
            digest = re.fullmatch(r"    --hash=sha256:([0-9a-f]{64})( \\)?", line)
            assert pin or (digest and current), f"not a pin or a hash: {line!r}"
            if pin:
                current = pin.group(1)
                assert current not in entries, current
                entries[current] = (pin.group(2), [])
            else:
                entries[current][1].append(digest.group(1))
    return entries


# the 38 packages of requirements-publish.lock
LOCKED = {"attrs", "bleach", "certifi", "charset-normalizer", "duckdb", "fastjsonschema", "idna", "iniconfig",
          "jsonschema", "jsonschema-specifications", "jupyter-core", "jupytext", "kaggle", "kagglesdk",
          "markdown-it-py", "mdit-py-plugins", "mdurl", "nbformat", "packaging", "platformdirs", "pluggy", "protobuf",
          "pygments", "pytest", "python-dateutil", "python-dotenv", "python-slugify", "pyyaml", "referencing",
          "requests", "rpds-py", "six", "text-unidecode", "tqdm", "traitlets", "tzdata", "urllib3", "webencodings"}


def pins(path):
    with open(os.path.join(ROOT, path), encoding="utf-8") as fh:
        return dict(x.strip().split("==") for x in fh if "==" in x and not x.strip().startswith("#"))


def test_the_lock_pins_every_package_with_hashes():
    """pip refuses, in --require-hashes mode, anything not in the lock with a matching hash; and the lock holds the
    versions publish.py and the build were checked with, so it cannot drift from requirements-publish.txt,
    requirements.txt or the test job's pytest (card L4.3, 4)."""
    entries = lock_entries()
    assert len(entries) > 30, "kaggle's own dependencies are in it too"
    # exactly what the resolver gave on 1 Dec 2026 (L4.3 handoff): a package added to the lock, or one taken out,
    # fails here, and the change is made on purpose in this list too (L4.1 review, second look, note 2)
    assert set(entries) == LOCKED
    assert all(hashes for _, hashes in entries.values())
    for name, version in {**pins("requirements.txt"), **pins("requirements-publish.txt")}.items():
        assert entries[name][0] == version, name
    assert set(pins("requirements-publish.txt")) == {"kaggle", "six", "kagglesdk"}
    test_pin = re.search(r"pytest==(\S+)", read(TEST)).group(1)
    assert entries["pytest"][0] == test_pin
