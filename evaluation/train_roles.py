"""Fit English job-boundary likelihoods using only the pinned O*NET 30.0 release."""
import argparse
from collections import Counter
import hashlib
from io import TextIOWrapper
import json
import math
from pathlib import Path
import re
from zipfile import ZipFile

DIGEST = "b7388aadeb3edef2a59fd292ac4e9b72d3e9266c65a136b7b8cc42b23003ce5a"


def column(source, name, index):
    with source.open(f"db_30_0_text/{name}.txt") as data:
        lines = TextIOWrapper(data, encoding="utf-8")
        next(lines)
        for line in lines:
            yield line.split("\t")[index].strip().lower()


def fit(path):
    with path.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != DIGEST:
            raise ValueError("unexpected O*NET release")
    modifiers, endings, tasks = Counter(), Counter(), Counter()
    with ZipFile(path) as source:
        for text in column(source, "Task Statements", 2):
            tasks.update(re.findall("[a-z]+", text))
        titles = set()
        for table in ("Alternate Titles", "Sample of Reported Titles"):
            for title in column(source, table, 1):
                words = tuple(re.findall("[a-z]+", title.partition("(")[0]))
                if 1 <= len(words) <= 8:
                    titles.add(words)
        for words in titles:
            modifiers.update(words[:-1])
            endings[words[-1]] += 1
    # Log likelihood ratios in bits. Treat singleton words as weak evidence.
    scale = [tasks.total() / c.total() for c in (modifiers, endings)]
    model = {}
    for word in sorted(modifiers.keys() | endings.keys()):
        if len(word) >= 3 and modifiers[word] + endings[word] >= 2:
            model[word] = [
                round(math.log2((c[word] + 0.5) * factor / (tasks[word] + 1))) if c[word] else -8
                for c, factor in zip((modifiers, endings), scale)
            ]
    return model


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    args = parser.parse_args()
    print(json.dumps(fit(args.source), separators=(",", ":")))
