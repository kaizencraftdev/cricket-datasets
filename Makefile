.PHONY: fetch build build-all parquet pages check publish-dry publish adopt notebooks test

# Download Cricsheet's full set into raw/
fetch:
	python3 fetch_raw.py raw

# Build every league into out/<key>/, or one with: make build LEAGUE=wpl
build:
	python3 build_league.py --all raw out $(LEAGUE)

# Build the all-cricket dataset (every match, innings and ball) into out/all/
build-all:
	python3 build_all_cricket.py raw out/all

# Write a Parquet file beside every CSV in out/all/ (needs DuckDB: python3 -m pip install -r requirements.txt)
parquet:
	python3 to_parquet.py out/all

# Write each built dataset's Kaggle page, out/<key>/dataset-metadata.json, and its counts, out/manifests/<key>.json
# (needs KAGGLE_USERNAME in the environment; nothing is uploaded)
pages:
	python3 kaggle_page.py out

# Quality checks on what was built (all leagues and out/all/, or LEAGUE=wpl, or LEAGUE=all for out/all/ only)
check:
	python3 check_built.py out $(LEAGUE)

# Say what `make publish` would send to Kaggle and why, without running `kaggle` (or DATASET=wpl for one)
publish-dry:
	python3 publish.py --dry-run out $(DATASET)

# Check, write the pages, and send what changed to Kaggle, private (needs requirements-publish.txt and a Kaggle login)
publish:
	python3 publish.py out $(DATASET)

# Write manifests/<key>.json for a dataset already on Kaggle but never sent from here, from a folder holding its files
# as they are on Kaggle now: make adopt DATASET=ipl FROM=<folder> (no network, never runs kaggle)
adopt:
	python3 adopt.py $(DATASET) $(FROM)

# Write notebooks/<prefix>-beyond-the-basics.ipynb for every dataset with `notebook = true`, from notebooks/template.ipynb
# (no outputs; no network; nothing is uploaded)
notebooks:
	python3 build_notebooks.py

test:
	python3 -m pytest -q
