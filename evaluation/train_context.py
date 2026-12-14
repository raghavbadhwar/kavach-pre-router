"""Fit a compact English classifier from the pinned synthetic training file."""
import argparse
import zlib
from array import array
from concurrent.futures import ProcessPoolExecutor
from itertools import batched, chain
from pathlib import Path

from evaluation.train_identifiers import records
from kavach_prerouter.context_detector import SIZE, features


def augmented(rows):
    """Pair private job descriptions with public business quantities."""
    templates = (
        "I work as a {}. Deliver {} units.",
        "Occupation: {}\nItems received: {}",
        "The applicant is a {} with {} projects.",
        "Job title: {}. Reply within {} days.",
    )
    jobs = sorted({s["text"] for _, spans in rows for s in spans
                   if s["label"] == "occupation" and s["text"].isalpha()})
    for i in range(21000):
        job = jobs[i % len(jobs)]
        template = templates[i % len(templates)]
        start = template.index("{}")
        yield template.format(job, 1 + i // len(jobs)), [{"start": start, "end": start + len(job)}]


def encode(batch):
    indexes, labels = array("i"), bytearray()
    for text, spans in batch:
        private = bytearray(len(text))
        for s in spans:
            start, end = s["start"], s["end"]
            private[start:end] = bytes([1]) * (end - start)
        for (start, end), row in features(text):
            indexes.extend(row)
            labels.append(int(any(private[start:end])))
    return indexes, labels


def train(directory):
    import numpy as np
    from scipy.sparse import csr_matrix
    from sklearn.linear_model import SGDClassifier

    rows = list(records(directory, "train", set(), 82000))
    training = chain(rows[:80000], augmented(rows[:80000]))
    indexes, labels = array("i"), bytearray()
    with ProcessPoolExecutor(max_workers=3) as pool:
        for i, (ids, targets) in enumerate(pool.map(encode, batched(chain(training, rows[80000:]), 500))):
            if i == 202:
                cut = len(labels)
            indexes.extend(ids)
            labels.extend(targets)
            if i % 20 == 0:
                print("encoded", (i + 1) * 500, flush=True)
    y = np.frombuffer(labels, dtype=np.uint8)
    stride = len(indexes) // len(labels)
    x = csr_matrix((np.ones(len(indexes), dtype=np.float32), np.frombuffer(indexes, dtype=np.int32),
                    np.arange(0, len(indexes)+1, stride, dtype=np.int32)), shape=(len(labels), SIZE))
    model = SGDClassifier(loss="log_loss", fit_intercept=False, random_state=42, max_iter=6,
                          tol=None, alpha=0.000001, average=True)
    model.fit(x[:cut], y[:cut])
    weights = np.clip(np.rint(model.coef_[0]*64), -32767, 32767).astype("<i2")
    scores = x[cut:] @ weights
    for threshold in (-192, -128, -64, 0, 64, 128):
        keep = scores >= threshold
        print(threshold, "precision", y[cut:][keep].mean(), "recall", y[cut:][keep].sum()/y[cut:].sum())
    return weights.tobytes()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.write_bytes(zlib.compress(train(args.directory), level=9))
