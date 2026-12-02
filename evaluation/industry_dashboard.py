"""Render comparable fictional industry capture reports as an offline HTML dashboard."""

import argparse
from collections import Counter, defaultdict
from html import escape
import json
import os
from pathlib import Path
import re


INDUSTRIES = {"banking": "Banking", "employee": "Employee", "finance": "Finance", "healthcare": "Healthcare"}
LANGUAGES = {"en": "English", "hi": "Hindi", "mixed": "Mixed"}
HEX_SHA = re.compile(r"[0-9a-f]{64}")
GIT_SHA = re.compile(r"(?:[0-9a-f]{40}|[0-9a-f]{64})")
LABEL = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,95}")
FIXED = ("required_source_occurrences", "expected_dispatches", "expected_holds")
MEASURES = (
    ("Whole-value exposures", "full_value_misses", None, False),
    ("Fragment exposures", "fragment_misses", None, False),
    ("Exact restorations", "exact_restorations", "expected_dispatches", True),
    ("Required facts retained", "facts_retained", "facts_examined", True),
    ("Neutral values masked", "false_masks", "neutral_values_examined", False),
    ("Expected holds honored", "verified_holds", "expected_holds", True),
    ("Blocked legitimate requests", "blocked_legitimate", None, False),
    ("Unexpected dispatches", "unexpected_hold_dispatches", None, False),
)
METRICS = set(FIXED) | {field for _, metric, denominator, _ in MEASURES
                        for field in (metric, denominator) if field}
METRICS |= {"lost_facts", "provider_attempts", "neutral_values_retained"}


def _sha(value, pattern):
    return isinstance(value, str) and pattern.fullmatch(value) is not None


def _count(value):
    return type(value) is int and value >= 0


def _metrics(value):
    if not isinstance(value, dict) or set(value) != METRICS or not all(map(_count, value.values())):
        raise ValueError("Invalid capture metrics.")
    return value


def _validated(report):
    if (not isinstance(report, dict) or type(report.get("schema_version")) is not int
            or report["schema_version"] != 1 or report.get("fictional_fixtures") is not True
            or report.get("profile") != "structural" or type(report.get("signed_application_scope")) is not bool
            or not _sha(report.get("corpus_sha256"), HEX_SHA)
            or not _sha(report.get("candidate_commit"), GIT_SHA)
            or not _sha(report.get("gateway_source_sha256"), HEX_SHA)
            or not _count(report.get("simulated_external_requests"))):
        raise ValueError("Expected a version 1 fictional structural capture report.")
    results = report.get("results")
    if (not isinstance(results, list) or not results or not _count(report.get("case_count"))
            or report["case_count"] != len(results)):
        raise ValueError("Capture case count does not match the results.")
    totals = Counter()
    cases = {}
    for case in results:
        if not isinstance(case, dict) or not all(isinstance(case.get(field), str) for field in (
                "id", "industry", "language", "entity_class", "intended")):
            raise ValueError("Invalid capture case metadata.")
        key, industry, language, entity, intended = (
            case[field] for field in ("id", "industry", "language", "entity_class", "intended"))
        if (not LABEL.fullmatch(key) or not LABEL.fullmatch(entity) or key in cases
                or industry not in INDUSTRIES or language not in LANGUAGES or intended not in {"dispatch", "hold"}):
            raise ValueError("Invalid capture case metadata.")
        metrics = _metrics(case.get("metrics"))
        dispatch = intended == "dispatch"
        if (metrics["expected_dispatches"] != int(dispatch) or metrics["expected_holds"] != int(not dispatch)
                or metrics["facts_retained"] + metrics["lost_facts"] != metrics["facts_examined"]
                or metrics["neutral_values_retained"] + metrics["false_masks"] != metrics["neutral_values_examined"]
                or metrics["exact_restorations"] > metrics["expected_dispatches"]
                or metrics["verified_holds"] > metrics["expected_holds"]
                or metrics["blocked_legitimate"] > metrics["expected_dispatches"]
                or metrics["unexpected_hold_dispatches"] > metrics["expected_holds"]
                or not (dispatch and metrics["provider_attempts"])
                and (metrics["facts_examined"] or metrics["neutral_values_examined"])):
            raise ValueError("Inconsistent capture case denominators.")
        cases[key] = ((industry, language, entity, intended), metrics)
        totals.update(metrics)
    if totals != _metrics(report.get("metrics")):
        raise ValueError("Capture metrics do not match the case totals.")
    return cases


def _matched_cases(baseline, candidate):
    first = _validated(baseline)
    second = _validated(candidate)
    if (baseline["corpus_sha256"] != candidate["corpus_sha256"] or first.keys() != second.keys()):
        raise ValueError("Capture reports must cover the same fictional corpus and cases.")
    groups = defaultdict(list)
    for key, (labels, before) in first.items():
        next_labels, after = second[key]
        if labels != next_labels or any(before[metric] != after[metric] for metric in FIXED):
            raise ValueError("Capture case metadata or expected denominators differ.")
        before_assessed = labels[3] == "dispatch" and before["provider_attempts"] > 0
        after_assessed = labels[3] == "dispatch" and after["provider_attempts"] > 0
        if before_assessed and after_assessed and any(
                before[key] != after[key] for key in ("facts_examined", "neutral_values_examined")):
            raise ValueError("Capture case annotation denominators differ.")
        groups[labels[:2]].append((before, after))
    return groups


def _comparison(rows, metric, denominator, higher_is_better):
    before = sum(left[metric] for left, _ in rows)
    after = sum(right[metric] for _, right in rows)
    if denominator:
        left_count = sum(left[denominator] for left, _ in rows)
        right_count = sum(right[denominator] for _, right in rows)
        matched = all(left[denominator] == right[denominator] for left, right in rows)
        if denominator in {"facts_examined", "neutral_values_examined"}:
            matched &= all(bool(left["provider_attempts"]) == bool(right["provider_attempts"])
                           for left, right in rows if left["expected_dispatches"])
        left_label, right_label = f"{before:,}/{left_count:,}", f"{after:,}/{right_count:,}"
        if not matched:
            return left_label, right_label, '<span class="coverage">Coverage changed</span>'
        if not left_count:
            return left_label, right_label, '<span class="subtle">No eligible cases</span>'
    else:
        left_label, right_label = f"{before:,}", f"{after:,}"
    change = after - before
    if change == 0:
        delta = '<span class="subtle">0</span>'
    else:
        better = (change > 0) == higher_is_better
        status = "improved" if better else "worse"
        delta = f'<span class="{status}">{change:+,} · {status.capitalize()}</span>'
    return left_label, right_label, delta


def _table(rows):
    comparisons = []
    for title, metric, denominator, higher_is_better in MEASURES:
        before, after, delta = _comparison(rows, metric, denominator, higher_is_better)
        comparisons.append(f'<tr><th scope="row">{escape(title)}</th><td>{before}</td><td>{after}</td><td>{delta}</td></tr>')
    return (
        '<div class="scroll"><table><thead><tr><th scope="col">Measure</th><th scope="col">Baseline</th>'
        '<th scope="col">Candidate</th><th scope="col">Change</th></tr></thead><tbody>'
        + "".join(comparisons) + "</tbody></table></div>"
    )


def render(baseline, candidate):
    """Validate a comparison and return an HTML document without per-case records."""
    groups = _matched_cases(baseline, candidate)
    rows = [pair for group in groups.values() for pair in group]
    sections = []
    for (industry, language), group_rows in sorted(groups.items()):
        title = f"{INDUSTRIES[industry]} · {LANGUAGES[language]}"
        sections.append(f'<details><summary>{escape(title)} <span>{len(group_rows):,} cases</span></summary>'
                        + _table(group_rows) + "</details>")
    provenance = "".join(
        f'<div><dt>{label} commit</dt><dd><code>{escape(report["candidate_commit"])}</code></dd>'
        f'<dt>{label} source SHA-256</dt><dd><code>{escape(report["gateway_source_sha256"])}</code></dd>'
        f'<dt>{label} application scope</dt><dd>{"Signed" if report["signed_application_scope"] else "Legacy"}</dd>'
        f'<dt>{label} simulated external requests</dt><dd>{report["simulated_external_requests"]:,}</dd></div>'
        for label, report in (("Baseline", baseline), ("Candidate", candidate))
    )
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>Kavach industry accuracy comparison</title>
<style>
:root {{ color-scheme: light; font: 16px system-ui, sans-serif; background: #f4f6f8; color: #182730; }}
* {{ box-sizing: border-box; }}
body {{ margin: 0; }}
main {{ width: min(76rem, 100%); margin: auto; padding: clamp(1rem, 4vw, 3rem); }}
header {{ padding-bottom: 1rem; border-bottom: 2px solid #23354a; }}
h1 {{ font-size: clamp(1.7rem, 5vw, 2.8rem); margin: .2rem 0 .6rem; }}
h2 {{ margin: 2rem 0 .7rem; }}
p {{ max-width: 78ch; line-height: 1.5; }}
.scroll {{ overflow-x: auto; }}
table {{ width: 100%; border-collapse: collapse; background: #fff; }}
th,td {{ padding: .65rem .8rem; border-bottom: 1px solid #d9e0e7; text-align: left; }}
thead {{ background: #243849; color: #fff; }}
td {{ font-variant-numeric: tabular-nums; }}
.subtle {{ color: #4e5d69; }}
.improved {{ color: #065844; font-weight: 600; }}
.worse {{ color: #8c2330; font-weight: 600; }}
.coverage {{ color: #584517; font-weight: 600; }}
details {{ background: #fff; margin: .6rem 0; border: 1px solid #d9e0e7; }}
summary {{ padding: .7rem .85rem; cursor: pointer; font-weight: 600; }}
summary span {{ color: #4e5d69; font-weight: 400; margin-left: .45rem; }}
summary:focus-visible {{ outline: 3px solid #1563a4; outline-offset: 2px; }}
dl {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(min(24rem, 100%), 1fr)); gap: 1rem; }}
dt {{ margin-top: .55rem; color: #344d62; font-weight: 600; }}
dd {{ margin: .2rem 0; overflow-wrap: anywhere; }}
code {{ overflow-wrap: anywhere; }}
</style>
</head>
<body>
<main>
<header>
<h1>Kavach industry accuracy comparison</h1>
<p>{len(rows):,} fictional cases tested in the structural gateway. Exposure counts include captured body, headers, and path.</p>
</header>
<section aria-labelledby="overall">
<h2 id="overall">All cases</h2>
{_table(rows)}
<p>Fact retention and neutral masking are measured only on expected dispatches that reached the provider. A coverage change suppresses the delta.</p>
</section>
<section aria-labelledby="breakdown">
<h2 id="breakdown">Industry and language</h2>
{''.join(sections)}
</section>
<section aria-labelledby="evidence">
<h2 id="evidence">Evidence</h2>
<p>Corpus SHA-256 <code>{escape(candidate["corpus_sha256"])}</code></p>
<dl>{provenance}</dl>
</section>
</main>
</body>
</html>
"""


def _unique(pairs):
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError("Capture report contains duplicate JSON fields.")
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", required=True, type=Path)
    parser.add_argument("--candidate", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path, help="New owner-only HTML report.")
    args = parser.parse_args()
    try:
        with args.baseline.open(encoding="utf-8") as source:
            baseline = json.load(source, object_pairs_hook=_unique)
        with args.candidate.open(encoding="utf-8") as source:
            candidate = json.load(source, object_pairs_hook=_unique)
        report = render(baseline, candidate)
        with os.fdopen(os.open(args.output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600),
                       "w", encoding="utf-8") as destination:
            destination.write(report)
    except OSError:
        parser.exit(2, "Could not read the capture reports or create a new HTML output.\n")
    except (ValueError, RecursionError) as error:
        parser.exit(2, f"{error}\n")


if __name__ == "__main__":
    main()
