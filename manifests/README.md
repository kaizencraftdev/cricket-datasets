# manifests

One counts file per published dataset, `<key>.json` (the keys of `datasets.toml`): matches, deliveries, first and
last date, and fingerprints of the match ids and of the CSV files.

`make pages` writes a fresh counts file to `out/manifests/<key>.json`. A file is copied here only by the publish
step, after that dataset's upload to Kaggle has succeeded, so this folder always holds what was last published. The
next run compares against it: a dataset with fewer matches than here is not published.

No file here ever holds the Kaggle owner name.
