"""Compose recurring drafts locally from public wording and private JSON or CSV records."""
import argparse
from decimal import Decimal, ROUND_HALF_UP, localcontext
import json
from pathlib import Path
import re
import sys

from .client import RequestError, _read_limited, text_requests
from .errors import GatewayError
from .json_input import MAX_JSON_BYTES, strict_loads

_MARKER = "[details]"
_STYLES = {
    "update": ("Here is your update.", "Please let me know if you have any questions."),
    "reminder": ("This is a friendly reminder.", "Thank you for your attention."),
    "confirmation": ("Please review these details.", "Thank you for your time."),
}
_NUMBER = re.compile(r"(?:0|[1-9][0-9]{0,14})(?:\.[0-9]{1,2})?")
_MAX_TEMPLATE = 1024


def public_instruction(kind):
    if kind not in _STYLES:
        raise ValueError("Unknown draft kind")
    return (f"Write the first and last sentences of a {kind} email. Output only two lines like this:\n"
            f"Here is your {kind}.\nThank you for your time.")


def templates():
    return [public_instruction(kind) for kind in _STYLES]


def _wording(text, *, generated=False):
    # No evaluation or format strings. Only a single whole line can receive data.
    lines = [line.strip() for line in text.strip().splitlines() if line.strip()]
    if generated:
        if len(lines) == 1:
            lines = re.split(r"(?<=[.!?]) +", lines[0])
        if len(lines) == 2:
            lines.insert(1, _MARKER)
    if (len(text.encode("utf-8")) > _MAX_TEMPLATE or len(lines) != 3 or lines[1] != _MARKER
            or any(not re.fullmatch(r"[A-Za-z][A-Za-z ,’'\-]{2,239}[.!?]", line)
                   for line in (lines[0], lines[2]))):
        raise ValueError("Invalid draft structure")
    return lines[0], lines[2]


def _change(values):
    if not isinstance(values, dict) or values.keys() != {"before", "after", "currency"}:
        raise ValueError
    before, after, unit = values["before"], values["after"], values["currency"]
    if (unit not in ("INR", "USD", "EUR", "GBP")
            or not all(isinstance(v, str) and _NUMBER.fullmatch(v) for v in (before, after))):
        raise ValueError
    with localcontext() as ctx:
        ctx.prec = 40
        ctx.rounding = ROUND_HALF_UP
        old, new = Decimal(before), Decimal(after)
        if not old:
            raise ValueError
        difference = new - old
        percent = difference * 100 / old
        rate = f"{percent:+.2f}%" if difference else "0.00%"
        if difference and abs(percent) < Decimal("0.005"):
            rate = "increase under 0.01%" if difference > 0 else "decrease under 0.01%"
        return [f"Previous amount: {unit} {old:,.2f}", f"New amount: {unit} {new:,.2f}",
                f"Change: {unit} {difference:+,.2f} ({rate})"]


def _line(value, limit):
    if (not isinstance(value, str) or not 0 < len(value) <= limit or not value.isprintable()
            or value != value.strip() or _MARKER in value):
        raise ValueError
    return value


def _record(record):
    if not isinstance(record, dict) or record.keys() - {"recipient", "facts", "change"}:
        raise ValueError
    recipient = _line(record.get("recipient"), 160)
    facts = record.get("facts", {})
    if not isinstance(facts, dict) or len(facts) > 32:
        raise ValueError
    lines = []
    for label, value in facts.items():
        if ":" in label or label.casefold() in {"previous amount", "new amount", "change"}:
            raise ValueError
        lines.append(f"{_line(label, 60)}: {_line(value, 500)}")
    if "change" in record:
        lines.extend(_change(record["change"]))
    if not lines:
        raise ValueError
    return recipient, "\n".join(lines)


def _csv_batch(text):
    import csv
    from io import StringIO

    table = csv.reader(StringIO(text, newline=""), strict=True)
    try:
        headers = next(table, [])
        folded = {key.casefold() for key in headers}
        change = {"currency", "before", "after"}
        if ("recipient" not in headers or len(headers) > 36 or len(headers) != len(folded)
                or (change & folded and not change.issubset(headers))):
            raise ValueError
        rows = []
        for values in table:
            if len(rows) >= 1000:
                raise ValueError
            facts = dict(zip(headers, values, strict=True))
            row = {"recipient": facts.pop("recipient"), "facts": facts}
            if "currency" in facts:
                row["change"] = {key: facts.pop(key) for key in change}
            rows.append(row)
        return rows
    except csv.Error:
        raise ValueError from None


def _generate(args, prompt):
    # The model call has no record argument, filename, or conversation history.
    from http.client import HTTPException
    try:
        check = None
        if args.verify_with:
            from .draft_proof import checker
            check = checker(args.verify_with, prompt)
        with text_requests(args.gateway, args.token_file, "kavach-private", agent=True, check_receipt=check) as request:
            return request(prompt)
    except (GatewayError, HTTPException, OSError, ValueError, RecursionError):
        raise RequestError("wording_unavailable") from None


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kind", nargs="?", choices=_STYLES)
    parser.add_argument("--gateway", default="http://127.0.0.1:3916")
    parser.add_argument("--token-file", type=Path, help="Submit-only credential for model requests")
    parser.add_argument("--csv", action="store_true", help="Read CSV with a recipient header, optional currency,before,after and fact columns")
    parser.add_argument("--verify-with", type=Path, metavar="PUBLIC_KEY_FILE",
                        help="Require a signed match to the expected public OpenRouter request and reply")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--templates", action="store_true", help="Print the three public policy templates as JSON")
    mode.add_argument("--prompt", action="store_true", help="Print the fixed public instruction and exit")
    mode.add_argument("--generate", action="store_true", help="Generate reusable wording only, without reading stdin")
    mode.add_argument("--use-assistant", action="store_true", help="Request wording once for the entire batch")
    mode.add_argument("--template", type=Path, help="Read reviewed three-line wording locally")
    args = parser.parse_args(argv)
    if args.verify_with and not (args.generate or args.use_assistant):
        parser.error("--verify-with requires --generate or --use-assistant")
    if args.csv and (args.templates or args.prompt or args.generate):
        parser.error("--csv requires a mode that reads records")
    if args.templates:
        if args.kind:
            parser.error("Use --templates without a draft kind")
        print(json.dumps(templates(), indent=2))
        return 0
    if not args.kind:
        parser.error("Choose a draft kind")
    prompt = public_instruction(args.kind)
    if args.prompt:
        print(prompt)
        return 0
    if (args.generate or args.use_assistant) and args.token_file is None:
        parser.error("Model generation requires --token-file")
    if not args.generate:
        try:
            raw = sys.stdin.buffer.read(MAX_JSON_BYTES + 1)
            if len(raw) > MAX_JSON_BYTES:
                raise ValueError
            batch = _csv_batch(raw.decode("utf-8-sig")) if args.csv else strict_loads(raw.decode("utf-8"))
            rows = batch if isinstance(batch, list) else [batch]
            if not 1 <= len(rows) <= 1000:
                raise ValueError
            records = [_record(row) for row in rows]
        except (ValueError, RecursionError, OSError):
            print("Invalid private records. Check the fields and decimal amounts.", file=sys.stderr)
            return 2
    try:
        if args.template:
            opening, closing = _wording(_read_limited(args.template, _MAX_TEMPLATE).decode("utf-8"))
        elif args.generate or args.use_assistant:
            opening, closing = _wording(_generate(args, prompt), generated=True)
        else:
            opening, closing = _STYLES[args.kind]
    except RequestError:
        if args.verify_with:
            print("No verified wording. Check the pinned public key and route. Dispatch may have occurred.", file=sys.stderr)
        else:
            print("Wording unavailable. Check the gateway and approved template.", file=sys.stderr)
        return 1
    except (ValueError, OSError):
        print("Invalid wording. Expected one opening and one closing sentence.", file=sys.stderr)
        return 2
    if args.generate:
        print(opening, _MARKER, closing, sep="\n")
    else:
        drafts = [f"Dear {name},\n\n{opening}\n\n{facts}\n\n{closing}" for name, facts in records]
        print(json.dumps(drafts, ensure_ascii=False) if isinstance(batch, list) else drafts[0])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
