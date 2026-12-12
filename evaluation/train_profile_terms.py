"""Learn recurring profile phrases from the pinned NVIDIA training split."""
import argparse
from collections import Counter
from pathlib import Path
import re

from evaluation.train_identifiers import records

_LABELS = {"occupation", "education_level", "employment_status", "race_ethnicity", "sexuality",
           "gender", "political_view", "religious_belief"}


def learn(directory):
    positive, total = Counter(), Counter()
    texts = []
    for text, spans in records(directory, "train", set(), 22000):
        texts.append(text.lower())
        positive.update({s["text"].lower() for s in spans if s["label"] in _LABELS
                         and re.fullmatch(r"[a-zA-Z][a-zA-Z' -]{3,63}", s["text"])})
    # Count each document once. Exclude ambiguous phrases used mostly in public prose.
    vocabulary = {term for term, n in positive.items() if n >= 5}
    for text in texts:
        words = list(re.finditer("[a-z']+(?:-[a-z]+)*", text))
        found = set()
        for i, word in enumerate(words):
            for last in words[i:i + 10]:
                if last.end() - word.start() > 64:
                    break
                term = text[word.start():last.end()]
                if term in vocabulary:
                    found.add(term)
        total.update(found)
    return sorted(term for term in vocabulary if total[term] >= 5 and positive[term] >= 0.8 * total[term])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    terms = learn(parser.parse_args().directory)
    print('# NVIDIA Nemotron-PII (CC BY 4.0). Regenerate with evaluation.train_profile_terms.')
    print('TERMS = frozenset("""' + '\n'.join(terms) + '""".splitlines())')
