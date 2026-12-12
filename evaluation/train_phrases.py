"""Fit a high-precision phrase verifier from distinct synthetic source documents."""
import argparse
from collections import Counter
from pathlib import Path
import re

from evaluation.train_identifiers import records

LABELS = {"occupation", "education_level", "employment_status", "race_ethnicity",
          "political_view", "religious_belief", "sexuality", "gender"}


def learn(directory):
    positive, total = Counter(), Counter()
    texts = []
    for text, spans in records(directory, "train", set(), 80000):
        texts.append(text.lower())
        positive.update({s["text"].lower() for s in spans if s["label"] in LABELS
                         and re.fullmatch(r"[a-zA-Z][a-zA-Z' -]{3,90}", s["text"])})
    vocabulary = {term for term, count in positive.items() if count >= 4}
    lengths = {}
    for term in vocabulary:
        lengths.setdefault(term.split()[0], set()).add(len(term))
    for text in texts:
        found = set()
        for m in re.finditer(r"[a-z']+(?:-[a-z]+)*", text):
            for length in lengths.get(m[0], ()):
                end = m.start() + length
                if end < len(text) and text[end].isalnum():
                    continue
                phrase = text[m.start():end]
                if phrase in vocabulary:
                    found.add(phrase)
        total.update(found)
    return sorted(p for p in vocabulary if total[p] >= 4 and positive[p] >= 0.9 * total[p])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    terms = learn(parser.parse_args().directory)
    print('# NVIDIA Nemotron-PII (CC BY 4.0). Regenerate with evaluation.train_phrases.')
    print('PHRASES = frozenset("""' + '\n'.join(terms) + '""".splitlines())')
