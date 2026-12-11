"""Offline, text-free calibration summary for local privacy-decider outputs."""

import argparse
import json
import math
import sys
from collections import defaultdict
from pathlib import Path


RISK_LEVELS = ("ordinary", "sensitive", "tool", "tool_sensitive")
LABELS = {"safe", "concern", "uncertain"}
THRESHOLDS = {"ordinary": 0.9, "sensitive": 0.98, "tool": 0.99, "tool_sensitive": 0.995}
MIN_OVERALL = 50
MIN_PER_RISK = 10


def read_rows(path):
    rows = []
    with Path(path).open(encoding="utf-8") as source:
        for line_number, line in enumerate(source, 1):
            try:
                row = json.loads(line)
                if not isinstance(row, dict) or set(row) != {"risk", "label", "probabilities"}:
                    raise ValueError
                if row["risk"] not in RISK_LEVELS or row["label"] not in LABELS:
                    raise ValueError
                probabilities = row["probabilities"]
                if not isinstance(probabilities, dict) or set(probabilities) != {"a", "b", "c"}:
                    raise ValueError
                if any(type(value) not in (int, float) or not math.isfinite(value) or not 0 <= value <= 1
                       for value in probabilities.values()):
                    raise ValueError
                if abs(sum(probabilities.values()) - 1) > 0.01:
                    raise ValueError
                rows.append({"risk": row["risk"], "label": row["label"], "p_safe": probabilities["a"]})
            except (ValueError, TypeError, KeyError, json.JSONDecodeError):
                raise ValueError(f"invalid calibration row at line {line_number}") from None
    return rows


def summarize(rows, min_overall=MIN_OVERALL, min_per_risk=MIN_PER_RISK):
    groups = defaultdict(list)
    for row in rows:
        groups[row["risk"]].append(row)
    enough = len(rows) >= min_overall and all(len(groups[risk]) >= min_per_risk for risk in RISK_LEVELS)
    output = {"count": len(rows), "minimumOverall": min_overall, "minimumPerRisk": min_per_risk,
              "eligibleForCalibrationReview": enough, "riskGroups": {}}
    for risk in RISK_LEVELS:
        group = groups[risk]
        threshold = THRESHOLDS[risk]
        accepted = [row for row in group if row["p_safe"] >= threshold]
        wrong = sum(row["label"] != "safe" for row in accepted)
        brier = (sum((row["p_safe"] - (row["label"] == "safe")) ** 2 for row in group) / len(group)
                 if group else None)
        output["riskGroups"][risk] = {
            "count": len(group), "threshold": threshold, "acceptedSafeCount": len(accepted),
            "incorrectAcceptedSafe": wrong,
            "incorrectAcceptedSafeRate": wrong / len(accepted) if accepted else None,
            "safeProbabilityBrier": brier,
        }
    return output


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", help="JSONL with risk, label, and a/b/c probabilities; no text fields")
    parser.add_argument("--min-overall", type=int, default=MIN_OVERALL)
    parser.add_argument("--min-per-risk", type=int, default=MIN_PER_RISK)
    args = parser.parse_args(argv)
    if args.min_overall < 1 or args.min_per_risk < 1:
        parser.error("minimum sample counts must be positive")
    try:
        result = summarize(read_rows(args.input), args.min_overall, args.min_per_risk)
    except (OSError, ValueError) as error:
        print(str(error), file=sys.stderr)
        return 2
    print(json.dumps(result, sort_keys=True, indent=2, allow_nan=False))
    return 0 if result["eligibleForCalibrationReview"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
