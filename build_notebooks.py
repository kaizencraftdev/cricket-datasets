"""Write one starter notebook per league dataset from notebooks/template.ipynb (L7 card, L7.1).

    python3 build_notebooks.py [out_dir]        (or: make notebooks)

Every entry of datasets.toml with `notebook = true` gets `<prefix>-beyond-the-basics.ipynb`. A notebook reads only its
own dataset, so Kaggle lists it under that one dataset and no other. The notebooks are written without outputs; they are
run and saved with outputs by hand (L7.2). Standard library only.
"""
import json
import os
import re
import sys
import tomllib

HERE = os.path.dirname(os.path.abspath(__file__))
DATASETS = os.path.join(HERE, "datasets.toml")
TEMPLATE = os.path.join(HERE, "notebooks", "template.ipynb")
OUT_DIR = os.path.join(HERE, "notebooks")
STEM_SUFFIX = " Complete Dataset"
PLACEHOLDER = re.compile(r"\{\{([A-Za-z_]+)\}\}")


def notebook_entries(path=DATASETS):
    """The entries that get a notebook, in the file's order: {key: entry}."""
    with open(path, "rb") as fh:
        cfg = tomllib.load(fh)
    chosen = {}
    for key, entry in cfg.items():
        flag = entry.get("notebook", False)
        if not isinstance(flag, bool):
            sys.exit(f"{path}: [{key}] `notebook` must be true or false, not {flag!r}")
        if not flag:
            continue
        for field in ("prefix", "kaggle", "title"):
            if not entry.get(field):
                sys.exit(f"{path}: [{key}] has `notebook = true` but no `{field}`")
        chosen[key] = entry
    return chosen


def short_name(title):
    """`IPL Complete Dataset` -> `IPL`."""
    return title[: -len(STEM_SUFFIX)] if title.endswith(STEM_SUFFIX) else title


def search_url(link_name):
    return f"https://www.kaggle.com/datasets?search={link_name}"


def values(key, entries):
    """The text that fills each placeholder for one league."""
    entry = entries[key]
    others = [e for k, e in entries.items() if k != key]
    rows = [f"| {short_name(e['title'])} | `{e['kaggle']}` | [search]({search_url(e['kaggle'])}) |" for e in others]
    return {
        "name": short_name(entry["title"]),
        "dataset": entry["title"],
        "prefix": entry["prefix"],
        "PREFIX": entry["prefix"].upper(),
        "other_leagues": "\n".join(rows),
        "example_prefix": others[0]["prefix"] if others else entry["prefix"],
    }


def fill(text, vals, where):
    def one(m):
        if m.group(1) not in vals:
            sys.exit(f"{where}: the template has {m.group(0)}, which build_notebooks.py does not fill")
        return vals[m.group(1)]

    out = PLACEHOLDER.sub(one, text)
    if "{{" in out or "}}" in out:
        sys.exit(f"{where}: a placeholder is left unfilled")
    return out


def source_lines(text):
    lines = text.split("\n")
    return [line + "\n" for line in lines[:-1]] + [lines[-1]]


def make(key, entries, template):
    vals = values(key, entries)
    nb = json.loads(json.dumps(template))  # a copy
    for n, cell in enumerate(nb["cells"]):
        where = f"{key}, cell {n}"
        cell["source"] = source_lines(fill("".join(cell["source"]), vals, where))
    return json.dumps(nb, indent=1, ensure_ascii=False) + "\n"


def build(datasets_path=DATASETS, template_path=TEMPLATE, out_dir=OUT_DIR):
    """Write the notebooks; return {path: True if the file changed}."""
    entries = notebook_entries(datasets_path)
    if not entries:
        sys.exit(f"{datasets_path}: no entry has `notebook = true`")
    with open(template_path, encoding="utf-8") as fh:
        template = json.load(fh)
    os.makedirs(out_dir, exist_ok=True)
    result = {}
    for key, entry in entries.items():
        path = os.path.join(out_dir, f"{entry['prefix']}-beyond-the-basics.ipynb")
        text = make(key, entries, template)
        old = None
        if os.path.exists(path):
            with open(path, encoding="utf-8") as fh:
                old = fh.read()
        if text != old:
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(text)
        result[path] = text != old
    return result


def main(argv):
    out_dir = argv[1] if len(argv) > 1 else OUT_DIR
    for path, changed in build(out_dir=out_dir).items():
        print(f"{'wrote' if changed else 'unchanged'}  {os.path.relpath(path, HERE)}")


if __name__ == "__main__":
    main(sys.argv)
