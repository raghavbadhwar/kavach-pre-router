"""Reconstruct the fixed synthetic V8 pages from staged data. No downloads."""
import argparse
import hashlib
from itertools import islice
import json
from pathlib import Path

from evaluation.train_identifiers import records

GROUPS = ("dev", "validation", "test1", "test2")
RESERVE = ("reserve1", "reserve2", "reserve3", "reserve4")
AUDIT = ("audit1", "audit2")
MANIFEST = Path(__file__).with_suffix(".json")


def nvidia(data, start):
    # Indices in the validated, deduplicated test split. Training uses train only.
    selected = islice(records(data, "test", set(), start+2000), start, None)
    for index, (text, spans) in enumerate(selected):
        labels = [dict(start=s["start"], end=s["end"], value=s["text"], label=s["label"]) for s in spans]
        yield dict(row_idx=index, truncated_cells=[], row=dict(source_text=text, language="en", privacy_mask=labels))


def build(data, output, *, confirmation=False, audit=False):
    expected = json.loads(MANIFEST.read_bytes())
    output.mkdir(mode=0o700, exist_ok=False)
    skip = 4000 if audit else 2000 if confirmation else 0
    groups = AUDIT if audit else RESERVE if confirmation else GROUPS
    nv = nvidia(data, 5800+skip)
    seen = set()
    for index, name in enumerate(groups):
        offset = 6000 + skip + 500 * index
        ai = []
        for i in range(offset, offset+500, 100):
            ai.extend(json.loads((data / f"ai{i}.json").read_bytes())["rows"])
        for source, rows in (("ai", ai), ("nv", list(islice(nv, 500)))):
            raw = json.dumps(dict(rows=rows)).encode()
            page = f"{name}-{source}"
            if len(rows) != 500 or hashlib.sha256(raw).hexdigest() != expected[page]:
                raise ValueError(f"Different or incomplete sample for {page}")
            for entry in rows:
                text = entry["row"]["source_text"]
                if text in seen:
                    raise ValueError("Duplicate evaluation text")
                seen.add(text)
            (output / f"{page}.json").write_bytes(raw)
    return dict(distinct=len(seen), manifest=expected)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("data", type=Path)
    parser.add_argument("output", type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--audit", action="store_true", help="Build the two post-repair pairs")
    mode.add_argument("--confirmation", action="store_true", help="Build the four additional confirmation pairs")
    args = parser.parse_args()
    print(json.dumps(build(args.data, args.output, confirmation=args.confirmation, audit=args.audit), indent=2))
