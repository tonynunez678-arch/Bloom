"""Measure tagging accuracy against photos you've labeled yourself.

Make a CSV with one row per photo:

    path,lighting,style
    photos/philz-1.jpg,natural,industrial
    photos/roys-2.jpg,dim,cozy

Leave a cell blank if you're unsure. Then run:

    python -m scripts.eval_tagger labels.csv

It prints accuracy per group and a confusion table, i.e. which labels get
mixed up. This is the "tagging accuracy" metric from the design doc.
"""
import csv
import sys
from collections import Counter
from pathlib import Path

from PIL import Image

from app.tagging import LABELS, ClipOnnxTagger


def evaluate(rows, tagger, base: Path):
    results = {g: Counter() for g in LABELS}
    confusion = {g: Counter() for g in LABELS}
    for row in rows:
        tags = tagger.tag(Image.open(base / row["path"]))
        for group, names in LABELS.items():
            truth = (row.get(group) or "").strip()
            if not truth:
                continue
            if truth not in names:
                raise ValueError(f"{row['path']}: unknown {group} label {truth!r}")
            guess = max(names, key=lambda n: tags[n])
            results[group]["correct" if guess == truth else "wrong"] += 1
            confusion[group][(truth, guess)] += 1
    return results, confusion


def main(argv):
    if not argv:
        print(__doc__)
        return 1
    path = Path(argv[0])
    with open(path, newline="") as f:
        rows = list(csv.DictReader(f))
    results, confusion = evaluate(rows, ClipOnnxTagger(), path.parent)
    for group, counts in results.items():
        total = counts["correct"] + counts["wrong"]
        if not total:
            continue
        print(f"\n{group}: {counts['correct']}/{total} correct ({counts['correct'] / total:.0%})")
        for (truth, guess), n in sorted(confusion[group].items()):
            mark = "" if truth == guess else "  <- mixed up"
            print(f"  labeled {truth:<11} predicted {guess:<11} {n}{mark}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
