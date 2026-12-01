"""Evaluate an offline multilingual NLI second opinion on public synthetic notes."""

import argparse
from collections import Counter
import hashlib
import json
import math
import os
from pathlib import Path
from time import perf_counter_ns

from kavach_prerouter.policy import Policy, ReviewRequired

from .nli_fixtures import CUES, FAMILIES


MODEL = "MoritzLaurer/mDeBERTa-v3-base-mnli-xnli"
REVISION = "8adb042d524ecd5c26d3e3ba0e3fbcf7e2d0864c"
ASSETS = {
    "model_quantized.onnx": (338679133, "27c39e884c14b03cf46cfc5485971b6db70ff330220d93dfe729c63fde43af0e"),
    "tokenizer.json": (16331396, "3aca3ce69a0a35aeb144a52c4f1d41c4246b8785f8f398315cc8fb6b24057810"),
    "config.json": (1066, "4e4430c95100d613df80fa01276f231931e1b535557cf62fbb3cc50323e50cca"),
    "README.md": (6514, "c6cc8ca44d55e6ff3dd75672c8fcc41c22ca18b551aa52fb5d611d720a5f966b"),
}
LABELS = ("entailment", "neutral", "contradiction")
PROBABILITIES = (0.50, 0.75, 0.90, 0.95)
MAX_TOKENS = 160


def verify_assets(directory):
    for name, (size, checksum) in ASSETS.items():
        path = directory / name
        if path.is_symlink() or path.stat().st_size != size:
            raise ValueError(f"Unexpected model asset size for {name}.")
        with path.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != checksum:
                raise ValueError(f"Model asset digest mismatch for {name}.")
    config = json.loads((directory / "config.json").read_bytes())
    if config["id2label"] != {str(index): label for index, label in enumerate(LABELS)}:
        raise ValueError("Unexpected NLI output order.")


class LocalNLI:
    def __init__(self, directory):
        for name in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
            os.environ[name] = "1"
        os.environ["TOKENIZERS_PARALLELISM"] = "false"

        import numpy
        import onnxruntime
        import tokenizers

        verify_assets(directory)
        self.np = numpy
        self.runtime = {"onnxruntime": onnxruntime.__version__, "numpy": numpy.__version__,
                        "tokenizers": tokenizers.__version__, "execution_provider": "CPUExecutionProvider",
                        "model_threads": 1, "tokenizer_parallelism": False}
        onnxruntime.disable_telemetry_events()
        settings = onnxruntime.SessionOptions()
        settings.intra_op_num_threads = settings.inter_op_num_threads = 1
        settings.execution_mode = onnxruntime.ExecutionMode.ORT_SEQUENTIAL
        self.session = onnxruntime.InferenceSession(
            str(directory / "model_quantized.onnx"), sess_options=settings, providers=["CPUExecutionProvider"],
        )
        self.tokenizer = tokenizers.Tokenizer.from_file(str(directory / "tokenizer.json"))
        self.input_types = {item.name: item.type for item in self.session.get_inputs()}
        if (not {"input_ids", "attention_mask"} <= self.input_types.keys()
                or self.input_types.keys() - {"input_ids", "attention_mask", "token_type_ids"}
                or set(self.input_types.values()) - {"tensor(int64)", "tensor(int32)"}):
            raise ValueError("Unexpected NLI input signature.")

    def infer(self, premise, hypothesis):
        start = perf_counter_ns()
        joined = self.tokenizer.encode(premise, hypothesis)
        if len(joined.ids) > MAX_TOKENS:
            raise ValueError("Fixture exceeds the complete-source inference token limit.")
        values = {"input_ids": joined.ids, "attention_mask": joined.attention_mask, "token_type_ids": joined.type_ids}
        inputs = {name: self.np.asarray([values[name]], dtype=self.np.int64 if dtype == "tensor(int64)" else self.np.int32)
                  for name, dtype in self.input_types.items()}
        prepared = perf_counter_ns()
        [logits] = self.session.run(None, inputs)
        evaluated = perf_counter_ns()
        if logits.shape != (1, 3) or not self.np.isfinite(logits).all():
            raise ValueError("Invalid NLI scores.")
        shifted = logits[0].astype(self.np.float64) - float(logits.max())
        exp = self.np.exp(shifted)
        probabilities = dict(zip(LABELS, (exp / exp.sum()).tolist(), strict=True))
        predicted = max(probabilities, key=probabilities.get)
        return {"probability": probabilities, "logits": logits[0].tolist(), "argmax": predicted,
                "tokens": len(joined.ids), "model_ms": (evaluated - prepared) / 1e6,
                "scored_ms": (perf_counter_ns() - start) / 1e6}


def matched_pairs():
    for family in FAMILIES:
        if family.clause.count(family.literal) != 1 or family.hypothesis.count(family.literal) != 1:
            raise ValueError("Each family needs one identical literal in source and hypothesis.")
        for category, template in CUES[family.language].items():
            clause = template.format(family.clause)
            source = f"{family.context}\n{clause}".strip()
            typed_clause = clause.replace(family.literal, family.slot, 1)
            typed_source = f"{family.context}\n{typed_clause}".strip()
            yield family, category, source, typed_source, family.hypothesis.replace(family.literal, family.slot, 1)


def policy_observation(policy, family, text):
    start = perf_counter_ns()
    try:
        projection = json.loads(policy.project(text, family.domain, family.task))
        outcome = "exact" if projection.get(family.field) == family.value else "wrong"
    except ReviewRequired:
        outcome = "held"
    return {"outcome": outcome, "elapsed_ms": (perf_counter_ns() - start) / 1e6}


def summaries(rows, variant):
    output = {}
    for threshold in ("argmax", *PROBABILITIES):
        def predicts(row):
            record = row[variant]
            return record["argmax"] == "entailment" and (
                threshold == "argmax" or record["probability"]["entailment"] >= threshold
            )

        counts = Counter()
        strata = {}
        for row in rows:
            positive = row["category"] == "affirmed"
            exact = row["deterministic"]["outcome"] == "exact"
            model = predicts(row)
            entries = {
                "positives": positive, "negatives": not positive,
                "entail_true": model and positive, "entail_false": model and not positive,
                "deterministic_true": exact and positive, "deterministic_false": exact and not positive,
                "deterministic_wrong": row["deterministic"]["outcome"] == "wrong",
                "intersection_true": model and exact and positive, "intersection_false": model and exact and not positive,
                "model_only_true": model and not exact and positive, "model_only_false": model and not exact and not positive,
            }
            counts.update(entries)
            for field in ("language", "domain", "category"):
                strata.setdefault(field, {}).setdefault(row[field], Counter()).update(entries)
        output[str(threshold)] = {"overall": counts, "strata": strata}
    return output


def latency(samples):
    values = sorted(samples)
    return {name: round(values[math.ceil(fraction * len(values)) - 1], 3)
            for name, fraction in (("p50", 0.5), ("p95", 0.95), ("max", 1))}


def run(directory, mode):
    started = perf_counter_ns()
    local = LocalNLI(directory)
    setup = (perf_counter_ns() - started) / 1e6
    policy = Policy.from_env()
    variants = ("typed", "literal") if mode == "both" else (mode,)
    for family in FAMILIES[:3]:
        local.infer(family.clause, family.hypothesis)
    rows = []
    for family, category, source, typed_source, typed_hypothesis in matched_pairs():
        row = {"domain": family.domain, "language": family.language, "task": family.task,
               "field": family.field, "category": category, "deterministic": policy_observation(policy, family, source)}
        if "typed" in variants:
            row["typed"] = local.infer(typed_source, typed_hypothesis)
        if "literal" in variants:
            row["literal"] = local.infer(source, family.hypothesis)
        rows.append(row)
    return {
        "model": MODEL, "revision": REVISION, "license_model_card": "MIT", "asset_hashes": ASSETS,
        "runtime": local.runtime, "setup_ms": round(setup, 3), "thresholds": PROBABILITIES,
        "deterministic_policy": policy.version, "families": len(FAMILIES), "notes": len(rows),
        "latency_ms": {variant: {phase: latency(row[variant][phase] for row in rows)
                                for phase in ("model_ms", "scored_ms")} for variant in variants},
        "summary": {variant: summaries(rows, variant) for variant in variants}, "rows": rows,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--asset-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--mode", choices=("typed", "literal", "both"), default="both")
    args = parser.parse_args()
    with args.output.open("x", encoding="utf-8") as output:
        json.dump(run(args.asset_dir, args.mode), output, indent=2)
        output.write("\n")


if __name__ == "__main__":
    main()
