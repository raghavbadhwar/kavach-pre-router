"""Compare exactly matched, ordered offline pages, even when the set of holds changes."""
import argparse
from collections import Counter
import json
from pathlib import Path
import re


def checked(page):
    flags, totals = page["outcomes"], Counter(page["totals"])
    if (not isinstance(flags, list) or not flags or len(flags) != totals["inputs"]
            or any(type(n) is not int or n < 0 for n in totals.values())
            or any(not isinstance(row, str) or not re.fullmatch("H+|[FPM]+", row) for row in flags)):
        raise ValueError("Invalid per-case outcomes")
    summary = Counter("".join(flags))
    for status, label in zip("FPMH", ("full", "partial", "missed", "held_labels")):
        if summary[status] != totals[label]:
            raise ValueError("Mismatched label totals")
    if (totals["source_holds"] + totals["guard_holds"] + totals["previews"] != totals["inputs"]
            or sum("H" not in row for row in flags) != totals["previews"]
            or sum(set(row) == {"F"} for row in flags) != totals["complete"]):
        raise ValueError("Mismatched preview totals")
    return flags


def pair(old, new):
    if old.get("sha256") != new.get("sha256") or not re.fullmatch("[a-f0-9]{64}", old.get("sha256", "")):
        raise ValueError("Different or unidentified source pages")
    before, after = checked(old), checked(new)
    result = Counter()
    for a, b in zip(before, after, strict=True):
        if len(a) != len(b):
            raise ValueError("Changed labels")
        result["inputs"] += 1
        clean_a, clean_b = set(a) == {"F"}, set(b) == {"F"}
        result["gained_clean"] += int(clean_b and not clean_a)
        result["lost_clean"] += int(clean_a and not clean_b)
        if "H" in a or "H" in b:
            result["newly_available"] += int("H" not in b)
            result["newly_held"] += int("H" not in a)
            continue
        result["paired_previews"] += 1
        result["paired_labels"] += len(a)
        result["before_full"] += a.count("F")
        result["after_full"] += b.count("F")
        result["before_complete"] += int(clean_a)
        result["after_complete"] += int(clean_b)
        for x, y in zip(a, b):
            result["newly_protected"] += int(x != "F" and y == "F")
            result["no_longer_full"] += int(x == "F" and y != "F")
    if not result["paired_previews"]:
        raise ValueError("No shared previews")
    return result


def compare(old, new):
    if old["profile"] not in ("compact", "hybrid") or old["profile"] != new["profile"] or not new["pages"]:
        raise ValueError("Missing pages or incompatible profiles")
    total, pages = Counter(), {}
    for a, b in zip(old["pages"], new["pages"], strict=True):
        if b["sha256"] in pages:
            raise ValueError("Reused page")
        report = pair(a, b)
        pages[b["sha256"]] = report
        total.update(report)
    return dict(profile=old["profile"], pages=pages, totals=total)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("candidate", type=Path)
    args = parser.parse_args()
    print(json.dumps(compare(json.loads(args.baseline.read_bytes()), json.loads(args.candidate.read_bytes())), indent=2))
