.PHONY: fetch build check test

# Download Cricsheet's full set into raw/
fetch:
	python3 fetch_raw.py raw

# Build every league into out/<key>/, or one with: make build LEAGUE=wpl
build:
	python3 build_league.py --all raw out $(LEAGUE)

# Quality checks on what was built (all leagues, or LEAGUE=wpl)
check:
	python3 check_built.py out $(LEAGUE)

test:
	python3 -m pytest -q
