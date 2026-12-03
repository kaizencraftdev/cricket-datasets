"""Write the first counts file of a dataset that is already on Kaggle but was never sent from here. No network.

usage: python3 adopt.py <key> <folder>          (or: make adopt DATASET=<key> FROM=<folder>)
  e.g. python3 adopt.py ipl ipl-on-kaggle-now
<folder> holds the dataset's two files as they are on Kaggle now, and nothing else. Writes manifests/<key>.json with
the same fields `make pages` writes (matches, deliveries, first and last date, the match ids, each file's rows and
fingerprint, the fingerprint of the files together), computed from those files, and no page fingerprint: so the first
`make publish` sends a new version, then the page update, and refuses a build that lost any match that is on Kaggle.
It refuses, writing nothing, when the key is not a league in datasets.toml, manifests/<key>.json is already there, the
folder does not hold exactly that league's two files, a file's header does not start with the IPL layout's columns
(a file with only those is accepted), a ball's match is not in the match file, or a match id repeats.
It prints each file's rows and SHA-256, to compare with the download. It never runs `kaggle`.
"""
import csv
import os
import sys
from collections import Counter

import kaggle_page
from build_league import load_datasets
from check_built import IPL_BALL_COLS, IPL_INFO_COLS
from publish import PUBLISHED


def refuse(why):
    sys.exit(f"{why}. Nothing was written.")


def some(ids):
    """Up to ten ids, and how many more."""
    ids = sorted(ids)
    return ", ".join(ids[:10]) + (f" and {len(ids) - 10:,} more" if len(ids) > 10 else "")


def main(key, folder, datasets_path=kaggle_page.DATASETS, published_root=PUBLISHED):
    leagues = load_datasets(datasets_path)
    if key not in leagues:
        refuse(f"{key!r} is not a league in datasets.toml; its leagues are {', '.join(leagues)}")
    target = os.path.join(published_root, f"{key}.json")
    if os.path.exists(target):
        refuse(f"manifests/{key}.json is already here, so {key} is published from here already")
    entry = leagues[key]
    info_name, ball_name = (f"{entry['prefix']}_match_info_data.csv", f"{entry['prefix']}_match_ball_by_ball_data.csv")
    if not os.path.isdir(folder):
        refuse(f"{folder} is not a folder")
    held = sorted(os.listdir(folder))
    if held != sorted([info_name, ball_name]):
        refuse(f"{folder} must hold exactly {info_name} and {ball_name}, and holds: {', '.join(held) or 'nothing'}")

    info_path, ball_path = os.path.join(folder, info_name), os.path.join(folder, ball_name)
    with open(info_path, newline="", encoding="utf-8") as fh:
        rd = csv.DictReader(fh)
        if (rd.fieldnames or [])[:len(IPL_INFO_COLS)] != IPL_INFO_COLS:
            refuse(f"{info_name}: the header does not start with the IPL layout's match columns, in order")
        info = list(rd)
    if not info:
        refuse(f"{info_name} has no matches")
    repeated = [m for m, n in Counter(r["match_id"] for r in info).items() if n > 1]
    if repeated:
        refuse(f"{info_name}: match id repeated: {some(repeated)}")
    ids = {r["match_id"] for r in info}

    deliveries, orphans = 0, set()
    with open(ball_path, newline="", encoding="utf-8") as fh:
        rd = csv.reader(fh)
        if (next(rd, None) or [])[:len(IPL_BALL_COLS)] != IPL_BALL_COLS:
            refuse(f"{ball_name}: the header does not start with the IPL layout's ball columns, in order")
        mid = IPL_BALL_COLS.index("match_id")
        for row in rd:
            deliveries += 1
            if row[mid] not in ids:
                orphans.add(row[mid])
    if orphans:
        refuse(f"{ball_name}: balls of matches that are not in {info_name}: {some(orphans)}")

    files = [(info_name, len(info), kaggle_page.sha256_of(info_path)),
             (ball_name, deliveries, kaggle_page.sha256_of(ball_path))]
    counts = kaggle_page.counts_of(key, kaggle_page.checked("slug", entry["kaggle"]), info, deliveries, files)
    kaggle_page.write_json(target, counts)
    print(f"{key}: manifests/{key}.json written: matches={counts['matches']:,} deliveries={deliveries:,} "
          f"{counts['first_date']} to {counts['last_date']}, no page fingerprint, so the next `make publish` sends a "
          f"new version, then the page update")
    # so the files can be compared with a download at a glance (L5 card, L5.4, ruling 7)
    for name, rows, sha in files:
        print(f"  {name}: rows={rows:,} sha256={sha}")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(sys.argv[1], sys.argv[2])
