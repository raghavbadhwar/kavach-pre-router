"""Compare full Python and optional native calls. Pass a compiled shared library path."""
import argparse
import json
import platform
import statistics
import time

from evaluation.native.prototype import Validator
from kavach_prerouter.document_worker import validate_text


def run(fn, data, rounds, count):
    def exercise():
        for text in data:
            try:
                fn(text)
            except ValueError:
                pass
    exercise()
    result = []
    for _ in range(rounds):
        start = time.perf_counter_ns()
        for _ in range(count):
            exercise()
        result.append((time.perf_counter_ns() - start) / (count * len(data)))
    return round(statistics.median(result), 1)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('library')
    parser.add_argument('--rounds', type=int, default=7)
    args = parser.parse_args()
    validator = Validator(args.library)
    if validator.native is None:
        parser.error('Unable to load native library')
    cases = {
        'short-ascii': (["Contact person@example.invalid."], 20000),
        'large-ascii': (["Contact person@example.invalid. " * 256], 2000),
        'short-mixed': (["Contact person@example.invalid.", "Bonjour André.", "invalid\x00text"], 10000),
        'large-mixed': (["Contact person@example.invalid. " * 256,
                         "Contact André. " * 512,
                         "Contact person@example.invalid. " * 255 + "\x00"], 1000),
    }
    out = {}
    for name, (data, count) in cases.items():
        baseline = run(validate_text, data, args.rounds, count)
        native = run(validator.validate, data, args.rounds, count)
        out[name] = {'python_median_ns_per_call': baseline, 'native_median_ns_per_call': native,
                     'native_over_python': round(native / baseline, 3),
                     'bytes_utf8': [len(item.encode()) for item in data]}
    print(json.dumps({'python': platform.python_version(), 'platform': platform.platform(),
                      'rounds': args.rounds, 'results': out}, indent=2))


if __name__ == '__main__':
    main()
