"""Tests for fetch_raw.py. The "download" is a zip of real fixture files read through a file:// link: no network."""
import os
import zipfile

import pytest

import fetch_raw
from conftest import FIXTURES


def make_zip(path, names):
    with zipfile.ZipFile(path, "w") as z:
        for n in names:
            z.write(os.path.join(FIXTURES, "1358937.json"), n)


def test_fetch_replaces_what_was_in_raw(tmp_path):
    """Old match files that Cricsheet removed would linger and be built into the datasets."""
    zip_path = tmp_path / "all_json.zip"
    make_zip(zip_path, ["1358937.json", "sub/1469306.json", "README.txt"])
    raw = tmp_path / "raw"
    raw.mkdir()
    (raw / "old.json").write_text("{}")
    fetch_raw.fetch(str(raw), url=zip_path.as_uri())
    assert sorted(os.listdir(raw)) == ["1358937.json", "1469306.json"]
    assert sorted(os.listdir(tmp_path)) == ["all_json.zip", "raw"]  # no staging folder left behind


def test_fetch_never_writes_outside_raw(tmp_path):
    """A hostile or odd zip entry could write a file outside raw/."""
    zip_path = tmp_path / "all_json.zip"
    make_zip(zip_path, ["../escape.json"])
    raw = tmp_path / "work" / "raw"
    fetch_raw.fetch(str(raw), url=zip_path.as_uri())
    assert os.listdir(raw) == ["escape.json"]
    assert not (tmp_path / "work" / "escape.json").exists()


def test_empty_download_leaves_raw_as_it_was(tmp_path):
    """A bad download would wipe out the good copy of the data."""
    zip_path = tmp_path / "all_json.zip"
    make_zip(zip_path, ["README.txt"])
    raw = tmp_path / "raw"
    raw.mkdir()
    (raw / "keep.json").write_text("{}")
    with pytest.raises(SystemExit):
        fetch_raw.fetch(str(raw), url=zip_path.as_uri())
    assert os.listdir(raw) == ["keep.json"]
    assert sorted(os.listdir(tmp_path)) == ["all_json.zip", "raw"]


# --- L1.3, findings 5-8 ---

def snapshot(folder):
    """Every file under folder with its bytes, so a test can show nothing was deleted or changed."""
    return {os.path.relpath(os.path.join(d, f), folder): open(os.path.join(d, f), "rb").read()
            for d, _, files in os.walk(folder) for f in files}


def old_raw(raw, n=1):
    raw.mkdir()
    for i in range(n):
        (raw / f"old{i}.json").write_text("{}")


def test_fetch_refuses_a_folder_that_holds_other_files_and_deletes_nothing(tmp_path):
    """A mistyped folder name (say, your project folder) would be emptied by the next `make fetch`."""
    zip_path = tmp_path / "all_json.zip"
    make_zip(zip_path, ["1358937.json"])
    work = tmp_path / "work"
    work.mkdir()
    (work / "notes.md").write_text("my notes")
    (work / "script.py").write_text("print(1)")
    (work / "sub").mkdir()
    (work / "sub" / "deep.txt").write_text("keep me")
    (work / "1.json").write_text("{}")
    before = snapshot(work)
    with pytest.raises(SystemExit) as e:
        fetch_raw.fetch(str(work), url=zip_path.as_uri())
    assert "refusing to replace" in str(e.value) and "Nothing was changed" in str(e.value)
    assert snapshot(work) == before
    assert sorted(os.listdir(tmp_path)) == ["all_json.zip", "work"]  # no staging folder left behind


def test_fetch_refuses_a_file_given_as_the_folder(tmp_path):
    """Pointing the fetch at a file would delete that file."""
    zip_path = tmp_path / "all_json.zip"
    make_zip(zip_path, ["1358937.json"])
    target = tmp_path / "raw"
    target.write_text("not a folder")
    with pytest.raises(SystemExit):
        fetch_raw.fetch(str(target), url=zip_path.as_uri())
    assert target.read_text() == "not a folder"


def test_fetch_accepts_a_folder_of_match_json_and_cricsheet_text_files(tmp_path):
    """The previous download (match files plus Cricsheet's README.txt) must be replaceable, or `make fetch` could never update."""
    zip_path = tmp_path / "all_json.zip"
    make_zip(zip_path, ["1358937.json", "1469306.json"])
    raw = tmp_path / "raw"
    old_raw(raw)
    (raw / "README.txt").write_text("from Cricsheet")
    fetch_raw.fetch(str(raw), url=zip_path.as_uri())
    assert sorted(os.listdir(raw)) == ["1358937.json", "1469306.json"]


def test_fetch_fails_when_two_entries_share_a_base_name(tmp_path):
    """Two matches under one file name would overwrite each other, and the count would say there are more files than there are."""
    zip_path = tmp_path / "all_json.zip"
    make_zip(zip_path, ["a/1358937.json", "b/1358937.json"])
    raw = tmp_path / "raw"
    old_raw(raw)
    with pytest.raises(SystemExit) as e:
        fetch_raw.fetch(str(raw), url=zip_path.as_uri())
    assert "two entries named 1358937.json" in str(e.value)
    assert os.listdir(raw) == ["old0.json"]
    assert sorted(os.listdir(tmp_path)) == ["all_json.zip", "raw"]


def test_fetch_keeps_the_old_copy_when_the_new_set_is_under_ninety_percent(tmp_path):
    """A cut-off or wrong download would replace a full set with a small one and the next build would quietly lose matches."""
    zip_path = tmp_path / "all_json.zip"
    make_zip(zip_path, [f"{i}.json" for i in range(8)])
    raw = tmp_path / "raw"
    old_raw(raw, 10)
    before = snapshot(raw)
    with pytest.raises(SystemExit) as e:
        fetch_raw.fetch(str(raw), url=zip_path.as_uri())
    assert "fewer than 90% of the 10" in str(e.value)
    assert snapshot(raw) == before
    assert sorted(os.listdir(tmp_path)) == ["all_json.zip", "raw"]


def test_fetch_accepts_exactly_ninety_percent(tmp_path):
    """The limit is 'fewer than 90%', so 9 files replacing 10 is allowed (a few matches are removed now and then)."""
    zip_path = tmp_path / "all_json.zip"
    make_zip(zip_path, [f"{i}.json" for i in range(9)])
    raw = tmp_path / "raw"
    old_raw(raw, 10)
    fetch_raw.fetch(str(raw), url=zip_path.as_uri())
    assert sorted(os.listdir(raw)) == sorted(f"{i}.json" for i in range(9))


def test_fetch_swaps_by_renaming_so_the_old_copy_is_never_deleted_before_the_new_is_in(tmp_path, monkeypatch):
    """A stop part-way through the swap (Ctrl-C) would leave no raw folder at all and need a 90 MB download again."""
    zip_path = tmp_path / "all_json.zip"
    make_zip(zip_path, ["1358937.json"])
    raw = tmp_path / "raw"
    old_raw(raw, 1)
    real_replace = os.replace
    seen = {}

    def stopping_replace(src, dst):
        if os.path.basename(src) == "raw" and str(dst) == str(raw):  # the step that moves the new set in
            seen["raw_gone"] = not raw.exists()
            seen["old_kept_aside"] = [os.path.join(d, f) for d, _, fs in os.walk(tmp_path) for f in fs
                                      if f == "old0.json"]
            raise KeyboardInterrupt
        return real_replace(src, dst)

    monkeypatch.setattr(os, "replace", stopping_replace)
    with pytest.raises(KeyboardInterrupt):
        fetch_raw.fetch(str(raw), url=zip_path.as_uri())
    assert seen["raw_gone"] and len(seen["old_kept_aside"]) == 1  # the old copy existed, aside, at the risky moment
    assert os.listdir(raw) == ["old0.json"]  # and it was put back
    assert sorted(os.listdir(tmp_path)) == ["all_json.zip", "raw"]


def test_fetch_keeps_the_old_copy_aside_if_putting_it_back_fails_too(tmp_path, monkeypatch):
    """If even the restore fails, the old data must stay on disk where the owner can find it, not be cleaned away."""
    zip_path = tmp_path / "all_json.zip"
    make_zip(zip_path, ["1358937.json"])
    raw = tmp_path / "raw"
    old_raw(raw, 1)
    real_replace = os.replace

    def replace(src, dst):
        if str(src) == str(raw):  # the old copy going aside works; the new copy going in, and the restore, fail
            return real_replace(src, dst)
        raise OSError("disk trouble")

    monkeypatch.setattr(os, "replace", replace)
    with pytest.raises(OSError):
        fetch_raw.fetch(str(raw), url=zip_path.as_uri())
    kept = [os.path.join(d, f) for d, _, fs in os.walk(tmp_path) for f in fs if f == "old0.json"]
    assert len(kept) == 1
    assert [n for n in os.listdir(tmp_path) if n.startswith("raw-new-")]  # staging kept: it holds the old copy


def test_fetch_replaces_a_previous_download_that_finder_left_a_ds_store_in(tmp_path):
    """Opening raw/ in Finder adds .DS_Store; `make fetch` refusing then would look like a broken download."""
    zip_path = tmp_path / "all_json.zip"
    make_zip(zip_path, ["1358937.json", "1469306.json"])
    raw = tmp_path / "raw"
    old_raw(raw, 2)
    (raw / ".DS_Store").write_bytes(b"\x00\x00")
    fetch_raw.fetch(str(raw), url=zip_path.as_uri())
    assert sorted(os.listdir(raw)) == ["1358937.json", "1469306.json"]  # not kept in the new copy
    assert sorted(os.listdir(tmp_path)) == ["all_json.zip", "raw"]


def test_ds_store_is_not_counted_as_a_match_file(tmp_path):
    """A .DS_Store counted as a match file would let a truncated download slip past the 90% rule."""
    raw = tmp_path / "raw"
    old_raw(raw, 3)
    (raw / ".DS_Store").write_bytes(b"\x00")
    assert fetch_raw.previous_download_count(str(raw)) == 3


def test_ds_store_does_not_excuse_another_foreign_file(tmp_path):
    """Only the one Finder file is ignored; any other stray file still stops the fetch."""
    zip_path = tmp_path / "all_json.zip"
    make_zip(zip_path, ["1358937.json"])
    raw = tmp_path / "raw"
    old_raw(raw, 1)
    (raw / ".DS_Store").write_bytes(b"\x00")
    (raw / ".DS_Store.bak").write_bytes(b"x")
    with pytest.raises(SystemExit):
        fetch_raw.fetch(str(raw), url=zip_path.as_uri())
    assert sorted(os.listdir(raw)) == [".DS_Store", ".DS_Store.bak", "old0.json"]
