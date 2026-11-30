"""Shared test helpers. Fixtures are real Cricsheet match files in tests/fixtures/ (never typed by hand).
Tests write only to temp folders and never use the network, raw/ or out/.
"""
import csv
import json
import os
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

FIXTURES = os.path.join(ROOT, "tests", "fixtures")
WPL = "Women's Premier League"


def fixture_json(match_id):
    with open(os.path.join(FIXTURES, f"{match_id}.json"), encoding="utf-8") as fh:
        return json.load(fh)


def read_csv(path):
    with open(path, newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def write_csv(path, header, rows):
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, header)
        w.writeheader()
        w.writerows(rows)


def run_script(script, *args):
    return subprocess.run([sys.executable, os.path.join(ROOT, script), *args],
                          capture_output=True, text=True, cwd=ROOT)


def build(tmp_path, prefix, events, src=FIXTURES):
    """Build one league from `src` into tmp_path/prefix; return (info rows, ball rows)."""
    import build_league
    out = tmp_path / prefix
    build_league.main(src, str(out), prefix, set(events))
    return (read_csv(out / f"{prefix}_match_info_data.csv"),
            read_csv(out / f"{prefix}_match_ball_by_ball_data.csv"))


@pytest.fixture
def wpl(tmp_path):
    return build(tmp_path, "wpl", [WPL])
