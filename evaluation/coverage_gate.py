"""Compare paired English coverage reports. Exit nonzero below 99% on any set."""
import argparse
import json
from pathlib import Path


def compare(baseline, candidate):
    if not baseline.get("page_sha256") or baseline["page_sha256"] != candidate["page_sha256"]:
        raise ValueError("different or missing source pages")
    old, new = baseline["totals"], candidate["totals"]
    for key in ("processed_rows", "held_rows", "held_labels", "other_chars"):
        if old.get(key, 0) != new.get(key, 0):
            raise ValueError(f"changed denominator for {key}")

    def counts(totals):
        values = [totals.get(key, 0) for key in ("full", "partial", "missed")]
        if any(type(v) is not int or v < 0 for v in values):
            raise ValueError("invalid coverage counts")
        return values[0], sum(values)

    before, n = counts(old)
    after, size = counts(new)
    if not n or n != size:
        raise ValueError("empty or changed label count")
    needed = (99 * n + 99) // 100
    return dict(labels=n, before=before, after=after, required=needed,
                shortfall=max(0, needed - after), passed=after >= needed)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pair", type=Path, nargs=2, action="append", required=True,
                        metavar=("BASELINE", "CANDIDATE"))
    args = parser.parse_args()
    results = [compare(json.loads(a.read_bytes()), json.loads(b.read_bytes())) for a, b in args.pair]
    print(json.dumps(results, indent=2))
    raise SystemExit(0 if all(r["passed"] for r in results) else 1)
