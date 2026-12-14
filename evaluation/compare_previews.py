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
        pages[b["sha256"]] = dict(report)
        total.update(report)
    return dict(profile=old["profile"], pages=pages, totals=total)


def final_comparison(old, new, *, confirmation=False, audit=False):
    """Require the prespecified final pages and score all of them separately."""
    from evaluation.accuracy_sprint import CREDENTIAL_LABELS
    from evaluation.review_coverage import targets
    from evaluation.v8_pages import AUDIT, MANIFEST, RESERVE

    expected = json.loads(MANIFEST.read_bytes())
    groups = AUDIT if audit else RESERVE if confirmation else ("test1", "test2")
    required = [expected[f"{name}-{source}"] for name in groups for source in ("ai", "nv")]
    if [page["sha256"] for page in new["pages"]] != required:
        raise ValueError("Missing, reordered or substituted final pages")
    result = compare(old, new)
    result["passed"] = True
    for key, report in (("baseline", old), ("candidate", new)):
        combined = Counter()
        for page in report["pages"]:
            totals = Counter(page["totals"])
            summary = Counter()
            for name, counts in page["by_label"].items():
                if (set(counts) - {"full", "missed", "partial"}
                        or any(type(n) is not int or n < 0 for n in counts.values())):
                    raise ValueError("Invalid category report")
                summary.update(counts)
                if name in CREDENTIAL_LABELS:
                    summary["credentials"] += sum(counts.values())
                    summary["credential_gaps"] += sum(counts.values()) - counts.get("full", 0)
            if (totals["inputs"] != 500 or totals["exact_restore"] > totals["previews"]
                    or totals["other_chars_hidden"] > totals["other_chars"]
                    or any(summary[name] != totals[name] for name in
                           ("full", "missed", "partial", "credentials", "credential_gaps"))):
                raise ValueError("Mismatched category report")
            gates = targets(totals)
            if gates != page["targets"]:
                raise ValueError("Changed thresholds or target results")
            if key == "candidate":
                result["passed"] &= all(gates.values())
                result["pages"][page["sha256"]]["targets"] = gates
            combined.update(totals)
        combined["labels"] = combined["full"] + combined["missed"] + combined["partial"]
        result[key] = combined
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("candidate", type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--audit", action="store_true", help="Require both post-repair pairs")
    mode.add_argument("--confirmation", action="store_true", help="Require every page in the confirmation set")
    mode.add_argument("--v8-final", action="store_true", help="Verify fixed final sample and enforce every page target")
    args = parser.parse_args()
    old, new = json.loads(args.baseline.read_bytes()), json.loads(args.candidate.read_bytes())
    gated = args.v8_final or args.confirmation or args.audit
    result = final_comparison(old, new, confirmation=args.confirmation, audit=args.audit) if gated else compare(old, new)
    print(json.dumps(result, indent=2))
    if gated and not result["passed"]:
        raise SystemExit(1)
