"""Fit a compact English classifier from the pinned synthetic training file."""
import argparse
from array import array
from pathlib import Path

from evaluation.train_identifiers import records
from kavach_prerouter.context_detector import SIZE, features


def train(directory):
    import numpy as np
    from scipy.sparse import csr_matrix
    from sklearn.linear_model import SGDClassifier

    indexes, labels = array("i"), bytearray()
    for i, (text, spans) in enumerate(records(directory, "train", set(), 22000)):
        if i == 20000:
            cut = len(labels)
        private = bytearray(len(text))
        for s in spans:
            start, end = s["start"], s["end"]
            private[start:end] = bytes([1]) * (end - start)
        for (start, end), row in features(text):
            indexes.extend(row)
            labels.append(int(any(private[start:end])))
    y = np.frombuffer(labels, dtype=np.uint8)
    stride = len(indexes) // len(labels)
    x = csr_matrix((np.ones(len(indexes), dtype=np.float32), np.frombuffer(indexes, dtype=np.int32),
                    np.arange(0, len(indexes)+1, stride, dtype=np.int32)), shape=(len(labels), SIZE))
    model = SGDClassifier(loss="log_loss", fit_intercept=False, random_state=42, max_iter=15,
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
    args.output.write_bytes(train(args.directory))
