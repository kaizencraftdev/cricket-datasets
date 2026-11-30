"""Download Cricsheet's all-matches JSON zip and unpack it into raw/, replacing what was there.

usage: python3 fetch_raw.py [<raw dir>]      (default: raw)

The new set is unpacked beside raw/ in a git-ignored staging folder (raw-new-*), then swapped in by renaming
(the old copy goes aside first and is deleted last), so an interrupted run never loses both copies.
"""
import os
import shutil
import sys
import tempfile
import urllib.request
import zipfile

URL = "https://cricsheet.org/downloads/all_json.zip"


def previous_download_count(raw_dir):
    """Number of match files in raw_dir; refuses (nothing touched) if it holds anything but a Cricsheet download.

    The folder is deleted when replaced, so a mistyped argument must not reach other work (L1.3, finding 6):
    only match JSON files and Cricsheet's text files (and Finder's .DS_Store) may be in it.
    """
    if not os.path.lexists(raw_dir):
        return 0
    if not os.path.isdir(raw_dir):
        sys.exit(f"{raw_dir} is not a folder; refusing to replace it. Nothing was changed.")
    n = 0
    for name in os.listdir(raw_dir):
        if name == ".DS_Store":  # macOS Finder adds one when the folder is opened; not a foreign file (governor ruling, L1.3)
            continue
        if os.path.isfile(os.path.join(raw_dir, name)) and name.endswith(".json"):
            n += 1
        elif not (os.path.isfile(os.path.join(raw_dir, name)) and name.endswith(".txt")):
            sys.exit(f"{raw_dir} holds {name!r}, which is not a Cricsheet download file; refusing to replace it. "
                     "Nothing was changed.")
    return n


def fetch(raw_dir, url=URL):
    old_n = previous_download_count(raw_dir)
    parent = os.path.dirname(os.path.abspath(raw_dir))
    os.makedirs(parent, exist_ok=True)
    staging = tempfile.mkdtemp(prefix="raw-new-", dir=parent)
    keep_staging = False
    try:
        zip_path = os.path.join(staging, "all_json.zip")
        req = urllib.request.Request(url, headers={"User-Agent": "cricket-datasets"})
        with urllib.request.urlopen(req, timeout=120) as resp, open(zip_path, "wb") as out:
            shutil.copyfileobj(resp, out)
        new_raw = os.path.join(staging, "raw")
        os.makedirs(new_raw)
        n = 0
        seen = set()
        with zipfile.ZipFile(zip_path) as z:
            for name in z.namelist():
                # flat folder: keep only the file name, so no entry can write outside raw/
                base = os.path.basename(name)
                if not base.endswith(".json"):
                    continue
                if base in seen:  # two entries would overwrite each other and be counted twice (finding 8)
                    sys.exit(f"the download has two entries named {base}; raw/ left as it was")
                seen.add(base)
                with z.open(name) as src, open(os.path.join(new_raw, base), "wb") as dst:
                    shutil.copyfileobj(src, dst)
                n += 1
        if n == 0:
            sys.exit(f"the download from {url} held no match files; raw/ left as it was")
        # a set under 90% of the old one is a truncated or wrong download, not new data (L1.3, finding 7)
        if n * 10 < old_n * 9:
            sys.exit(f"the download has {n} match files, fewer than 90% of the {old_n} in {raw_dir}; "
                     "raw/ left as it was")
        # old aside, new in, then delete the old: a stop in between leaves one full copy in place (finding 5)
        aside = os.path.join(staging, "old")
        try:
            if os.path.isdir(raw_dir):
                os.replace(raw_dir, aside)
            os.replace(new_raw, raw_dir)
        except BaseException:
            keep_staging = True  # until the old copy is back, it only exists inside staging
            if os.path.isdir(aside) and not os.path.lexists(raw_dir):
                os.replace(aside, raw_dir)
            keep_staging = False
            raise
        print(f"raw={raw_dir} match_files={n}")
    finally:
        if not keep_staging:
            shutil.rmtree(staging, ignore_errors=True)


if __name__ == "__main__":
    fetch(sys.argv[1] if len(sys.argv) > 1 else "raw")
