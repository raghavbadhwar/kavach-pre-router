"""Collect actual destination counts and safe error evidence for the structural compatibility profile."""

import argparse
import base64
import hashlib
import hmac
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import httpx

from evaluation.harness import CONTROL, TENDER, VALUES, gateway
from evaluation.synthetic_provider import fixture_provider
from kavach_prerouter.security import Scope, issue_token


STATE = {"evidence": [{"id": "E1", "status": "exception", "unit": "rupees"}],
         "issueCount": 1, "omitted": 0}


def invalid_policy_token(key, token):
    def b64(value):
        return base64.urlsafe_b64encode(value).rstrip(b"=").decode()
    header, encoded, _ = token.split(".")
    claims = json.loads(base64.urlsafe_b64decode(encoded + "==="))
    claims["policy"] = "UNRECOGNIZED"
    signed = header + "." + b64(json.dumps(claims).encode())
    return signed + "." + b64(hmac.digest(key, signed.encode(), hashlib.sha256))


def collect():
    events = []
    with TemporaryDirectory() as tmp, fixture_provider() as local, fixture_provider() as external:
        with gateway(Path(tmp), local, external) as (url, key, _), httpx.Client(base_url=url, trust_env=False) as api:
            ordinary = Scope("fictional-bank", "test-matter", "test-session")
            token = issue_token(key, ordinary)
            allowed = issue_token(key, Scope("demo", "synthetic", "replay", "CLOUD_ALLOWED", adviser=True, synthetic=True))
            chat = {"model": "kavach-echo", "messages": [{"role": "user", "content": TENDER}]}
            projection = {"backend": "synthetic-external", **STATE}

            def exercise(label, route, payload, bearer, status, expected):
                before = (len(local.requests), len(external.requests))
                result = api.post(route, json=payload, headers={"Authorization": "Bearer " + bearer})
                counts = (len(local.requests) - before[0], len(external.requests) - before[1])
                assert result.status_code in status and counts == expected, (label, result.status_code, counts)
                events.append({"scenario": label, "http_status": result.status_code,
                               "local_calls": counts[0], "simulated_external_calls": counts[1]})
                return result

            route, advice = "/v1/chat/completions", "/internal/v1/advice"
            first = exercise("local_success", route, chat, token, {200}, (1, 0))
            assert first.json()["choices"][0]["message"]["content"] == TENDER
            local.unavailable = True
            exercise("local_outage", route, chat, token, {502, 503}, (1, 0))
            local.unavailable = False
            exercise("invalid_policy", route, chat, invalid_policy_token(key, token), {401, 403}, (0, 0))
            local.redirect = external.url + route
            exercise("redirect", route, chat, token, {502, 503}, (1, 0))
            local.redirect = None
            exercise("missing_permission", advice, projection, token, {403}, (0, 0))
            exercise("expanded_projection", advice, {**projection, "amount": 987}, allowed, {400, 403}, (0, 0))
            exercise("closed_projection", advice, projection, allowed, {200}, (0, 1))
            wire = external.requests[0]["body"].decode()
            assert json.loads(wire)["state"] == STATE
            assert not any(value in wire for value in (*VALUES, CONTROL, TENDER))
        log = (Path(tmp) / "gateway.log").read_text()
        assert not any(value in log for value in (*VALUES, token, allowed, key.hex()))
        audit = [json.loads(line.split("kavach.audit ", 1)[1]) for line in log.splitlines() if "kavach.audit " in line]
    return {"profile": "structural", "scenarios": events, "closed_projection_utf8": wire, "audit_events": audit}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    report = json.dumps(collect(), indent=2) + "\n"
    if args.output:
        args.output.write_text(report)
    else:
        print(report, end="")
