# manifests

One counts file per published dataset, `<key>.json` (the keys of `datasets.toml`): matches, deliveries, first and
last date, fingerprints of the match ids, of the CSV files and of the page text, and the sorted list of every match
id, one per line.

`make pages` writes a fresh counts file to `out/manifests/<key>.json`. `make publish` copies it here only after that
dataset's `kaggle` command has succeeded, so this folder always holds what was last published; commit it afterwards.
The next run compares against it:
- a build that lacks any match id listed here is not published (to accept a real removal, edit the list here by
  hand);
- a different CSV fingerprint makes a new version, and a different page fingerprint alone updates the page;
- a dataset with no file here is new, unless Kaggle already has it: then it is refused until its file here is
  restored from git.

If a new version went to Kaggle but its page update failed, the file holds the new CSV fingerprint with the old page
fingerprint, so the next run sends only the page. `make publish-dry` reads this folder and never writes to it.

No file here ever holds the Kaggle owner name.
