"""Compare GLiNER intra-op settings on identical text. Offline detector timing only."""
import argparse
import json
from pathlib import Path
from statistics import median
from time import perf_counter_ns
from unittest.mock import patch

from kavach_prerouter import gliner_ner
from kavach_prerouter.local_ner import MODELS, load_ner


def benchmark(assets, page):
    texts = [r["row"]["source_text"] for r in json.loads(page.read_bytes())["rows"]]
    if not texts or gliner_ner._intra_threads() != 2:
        raise ValueError("Supply a nonempty English page and two available CPUs")
    models = []
    for threads in (1, 2):
        with patch.object(gliner_ner, "_intra_threads", return_value=threads):
            models.append(load_ner(assets, MODELS["gliner"]))
        models[-1](texts[0])
    samples = ([], [])
    for i, text in enumerate(texts):
        results = []
        for j in (i % 2, 1 - i % 2):
            start = perf_counter_ns()
            results.append(models[j](text))
            samples[j].append((perf_counter_ns() - start) / 1e6)
        if results[0] != results[1]:
            raise RuntimeError(f"Entity predictions differ on row {i}")
    return dict(equal_rows=len(texts), timings=[
        dict(threads=i, median_ms=median(times), p95_ms=sorted(times)[(95 * len(times) - 1) // 100])
        for i, times in enumerate(samples, 1)])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("assets", type=Path)
    parser.add_argument("page", type=Path)
    args = parser.parse_args()
    print(json.dumps(benchmark(args.assets, args.page), indent=2))
