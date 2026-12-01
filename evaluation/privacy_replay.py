"""Capture the provider-visible request for each bundled fictional privacy case."""

import argparse
import json
import re
from pathlib import Path
from tempfile import TemporaryDirectory

import httpx

from evaluation.harness import gateway
from evaluation.synthetic_provider import fixture_provider
from kavach_prerouter.security import TOKEN, Scope, Vault, issue_token


CORPUS = Path(__file__).with_name("privacy_cases.json")


def coverage(case, sent, vault, scope):
    """Locate replaced source characters from the captured tokens in the ephemeral test vault."""
    end = 0
    covered = bytearray()
    recovered = []
    for token in TOKEN.finditer(sent):
        plain = sent[end:token.start()]
        original = vault.restore(scope, token.group())
        recovered.extend([plain, original])
        covered.extend(bytes(len(plain)))
        covered.extend(b"\x01" * len(original))
        end = token.end()
    recovered.append(sent[end:])
    covered.extend(bytes(len(sent) - end))
    if "".join(recovered) != case["text"]:
        raise ValueError("Captured text could not be aligned to the source")
    scores = {}
    for group in ("protected", "contextual", "controls"):
        scores[group] = []
        for label in case[group]:
            for match in re.finditer(re.escape(label), case["text"]):
                mask = covered[match.start():match.end()]
                state = "fully_masked" if all(mask) else "partly_masked" if any(mask) else "visible"
                scores[group].append({"label": label, "state": state})
    return scores


def replay():
    cases = json.loads(CORPUS.read_text(encoding="utf-8"))
    if not cases or len({case["id"] for case in cases}) != len(cases):
        raise ValueError("Expected unique case IDs in the bundled corpus")
    results = []
    with TemporaryDirectory() as tmp, fixture_provider() as local, fixture_provider() as external:
        with gateway(Path(tmp), local, external) as (url, key, _), httpx.Client(trust_env=False) as client:
            vault = Vault(Path(tmp) / "vault.db", bytes.fromhex((Path(tmp) / "storage.key").read_text().strip()))
            for case in cases:
                original = case["text"]
                labels = case["protected"] + case["contextual"] + case["controls"]
                if not all(value and value in original for value in labels):
                    raise ValueError(f"Missing label in {case['id']}")
                scope = Scope(case["domain"], case["id"], "local-eval")
                auth = issue_token(key, scope)
                count = len(local.requests)
                response = client.post(url + "/v1/chat/completions", json={
                    "model": "kavach-echo", "messages": [{"role": "user", "content": original}],
                }, headers={"Authorization": "Bearer " + auth})
                response.raise_for_status()
                if len(local.requests) != count + 1:
                    raise RuntimeError("Expected one local provider request per case")
                wire = local.requests[-1]["body"].decode("utf-8")
                sent = json.loads(wire)["messages"][0]["content"]
                echo = response.json()["choices"][0]["message"]["content"]
                results.append({
                    "id": case["id"], "domain": case["domain"], "provider_request_utf8": wire,
                    "authorized_response_text": echo, "exact_restoration": echo == original,
                    "coverage": coverage(case, sent, vault, scope),
                })
    return {
        "synthetic_only": True, "corpus": CORPUS.name, "local_requests": len(local.requests),
        "simulated_external_requests": len(external.requests),
        "labeled_occurrences": {name: sum(len(case["coverage"][name]) for case in results)
                                for name in ("protected", "contextual", "controls")},
        "cases": results,
    }


def passes_structural_gates(result):
    return result["simulated_external_requests"] == 0 and all(
        all(label["state"] == "fully_masked" for label in case["coverage"]["protected"])
        and all(label["state"] == "visible" for label in case["coverage"]["controls"])
        and case["exact_restoration"]
        for case in result["cases"]
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    result = replay()
    encoded = json.dumps(result, indent=2, ensure_ascii=False) + "\n"
    if args.output:
        args.output.write_text(encoded, encoding="utf-8")
    else:
        print(encoded, end="")
    if not passes_structural_gates(result):
        raise SystemExit("Structural masking, control, restoration or routing gate failed; see report.")


if __name__ == "__main__":
    main()
