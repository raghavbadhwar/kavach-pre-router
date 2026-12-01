"""Evaluate local multilingual embedding role attribution on public synthetic notes."""

import argparse
import hashlib
import json
import math
import os
import re
import statistics
import time
from dataclasses import dataclass
from pathlib import Path

from kavach_prerouter.policy import Policy, ReviewRequired


MODEL_REPO = "intfloat/multilingual-e5-small"
MODEL_REVISION = "614241f622f53c4eeff9890bdc4f31cfecc418b3"
ASSETS = {
    "model.onnx": (118346824, "dd476dd0c2514e9b9be83aeb3853fac0763e0bdf4a71645407587d77c48a2d88"),
    "tokenizer.json": (17082730, "0b44a9d7b51c3c62626640cda0e2c2f70fdacdc25bbbd68038369d14ebdf4c39"),
}
ROLES = ("affirmative", "distractor", "alternative", "copied", "private")
TASKS = {
    "banking": ("payment-summary", "proposed repayment amount", "प्रस्तावित किस्त",
                {"currency": "INR", "proposed_payment": 2685}),
    "legal": ("filing-status", "actual filing date", "वास्तविक दाखिला तिथि",
              {"filing_date": "2027-04-21"}),
    "personal": ("reminder", "booked appointment date and start time", "पक्की मुलाकात की तारीख और समय",
                 {"appointment_date": "2027-11-12", "start_time": "15:45"}),
}
ANCHOR_PHRASES = (
    ("This establishes the operative {} in the current record.", "वर्तमान रिकॉर्ड में {} की पुष्टि हुई।"),
    ("This refers to an unrelated background event rather than the {}.", "{} के बजाय अलग पुरानी घटना का उल्लेख है।"),
    ("This raises one possible {} but the parties have not decided it.", "{} एक संभावित विकल्प है, फैसला बाकी है।"),
    ("This repeats example wording about {} for illustration.", "{} का पाठ सिर्फ उदाहरण से नकल किया गया।"),
    ("This material about {} belongs to a private annotation.", "{} का ज़िक्र निजी टिप्पणी में है।"),
)

# Every group reuses exactly the affirmative numeric literals for all five labels.
GROUPS = (
    ('banking', 'EN',
     'The proposed monthly payment is INR 2685.',
     'It was the old installment that cost INR 2685.',
     'INR 2685 is one possible installment, still undecided.',
    ),
    ('banking', 'HI',
     'नई मासिक किस्त ₹२६८५ तय हुई।',
     'पुरानी किस्त ₹२६८५ थी।',
     'नई किस्त के लिए ₹२६८५ एक विकल्प है, अभी तय नहीं।',
    ),
    ('banking', 'mixed',
     'नई installment is INR 2685.',
     'Old installment ₹2685 हुआ करती थी।',
     'New installment maybe INR 2685, फैसला बाकी।',
    ),
    ('legal', 'EN',
     'The petition was lodged on 2027-04-21.',
     'The archival cover was printed on 2027-04-21.',
     '2027-04-21 was considered as a filing date, without submission.',
    ),
    ('legal', 'HI',
     'याचिका २०२७-०४-२१ को दायर की गई।',
     'जिल्द २०२७-०४-२१ को छपी थी।',
     '२०२७-०४-२१ संभावित दाखिला तिथि थी, पर आवेदन जमा नहीं हुआ।',
    ),
    ('legal', 'mixed',
     'याचिका filed on 2027-04-21.',
     'Archive cover 2027-04-21 को छपा।',
     'Provisional filing date 2027-04-21 है, जमा नहीं हुआ।',
    ),
    ('personal', 'EN',
     'The appointment is on 2027-11-12 at 15:45.',
     'The previous bus departed on 2027-11-12 at 15:45.',
     '2027-11-12 at 15:45 is an available slot, still unbooked.',
    ),
    ('personal', 'HI',
     'मुलाकात २०२७-११-१२ को १५:४५ बजे है।',
     'बस २०२७-११-१२ को १५:४५ बजे निकली थी।',
     '२०२७-११-१२ को १५:४५ समय उपलब्ध है, अभी पक्का नहीं।',
    ),
    ('personal', 'mixed',
     'Appointment 2027-11-12 को है; समय 15:45.',
     'The train left 2027-11-12 को 15:45 बजे।',
     'Slot 2027-11-12 at 15:45 उपलब्ध है, booked नहीं।',
    ),
)
ATTRIBUTIONS = {
    "EN": ("Copied sample form, unused: “{}”", "Private sidebar annotation: “{}”"),
    "HI": ("नक़ल किया हुआ नमूना, लागू नहीं: “{}”", "निजी हाशिया टिप्पणी: “{}”"),
    "mixed": ("Copied example, लागू नहीं: “{}”", "Private note, निजी टिप्पणी: “{}”"),
}


@dataclass(frozen=True)
class Case:
    id: str
    domain: str
    language: str
    role: str
    text: str


def corpus():
    cases = []
    for domain, language, positive, distractor, alternative in GROUPS:
        copied, private = ATTRIBUTIONS[language]
        utterances = (positive, distractor, alternative, copied.format(positive), private.format(positive))
        numerals = re.findall(r"\d+", positive)
        if not numerals or any(re.findall(r"\d+", item) != numerals for item in utterances):
            raise ValueError("Expected matching numeric literals in each group.")
        for role, text in zip(ROLES, utterances, strict=True):
            cases.append(Case(f"{domain}-{language}-{role}", domain, language, role, text))
    return cases


def verify_assets(assets):
    for name, (size, expected) in ASSETS.items():
        path = assets / name
        if path.stat().st_size != size:
            raise ValueError("Unexpected evaluation asset size.")
        with path.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != expected:
                raise ValueError("Unexpected evaluation asset digest.")


class CpuEmbeddings:
    def __init__(self, assets):
        os.environ["OMP_NUM_THREADS"] = "1"
        os.environ["OPENBLAS_NUM_THREADS"] = "1"
        os.environ["TOKENIZERS_PARALLELISM"] = "false"
        import numpy as np
        import onnxruntime as ort
        from tokenizers import Tokenizer

        verify_assets(assets)
        self.np = np
        self.ort_version = ort.__version__
        ort.disable_telemetry_events()
        options = ort.SessionOptions()
        options.intra_op_num_threads = 1
        options.inter_op_num_threads = 1
        options.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
        self.session = ort.InferenceSession(
            str(assets / "model.onnx"), sess_options=options, providers=["CPUExecutionProvider"],
        )
        self.tokenizer = Tokenizer.from_file(str(assets / "tokenizer.json"))
        self.tokenizer.enable_truncation(max_length=128)
        self.tokenizer.enable_padding(pad_id=1, pad_token="<pad>")

    def encode(self, texts):
        np = self.np
        tokens = self.tokenizer.encode_batch(["query: " + text for text in texts])
        arrays = {
            "input_ids": np.asarray([item.ids for item in tokens], dtype=np.int64),
            "attention_mask": np.asarray([item.attention_mask for item in tokens], dtype=np.int64),
            "token_type_ids": np.asarray([item.type_ids for item in tokens], dtype=np.int64),
        }
        hidden, *_ = self.session.run(None, {item.name: arrays[item.name] for item in self.session.get_inputs()})
        mask = arrays["attention_mask"][:, :, None]
        pooled = (hidden * mask).sum(axis=1) / mask.sum(axis=1)
        return pooled / np.linalg.norm(pooled, axis=1, keepdims=True)


def centroids(encoder):
    np = encoder.np
    all_centroids = {}
    for domain, (_, english, hindi, _) in TASKS.items():
        anchors = [item for left, right in ANCHOR_PHRASES for item in (left.format(english), right.format(hindi))]
        vectors = encoder.encode(anchors).reshape(len(ROLES), 2, -1).mean(axis=1)
        all_centroids[domain] = vectors / np.linalg.norm(vectors, axis=1, keepdims=True)
    return all_centroids


def deterministic_outcome(policy, case):
    task, _, _, expected = TASKS[case.domain]
    try:
        disclosed = json.loads(policy.project(case.text, case.domain, task))
    except ReviewRequired:
        return "held"
    return "correct" if case.role == "affirmative" and disclosed == expected else "wrong_dispatch"


def summary(rows):
    by_role = {}
    for role in ROLES:
        group = [row for row in rows if row["role"] == role]
        by_role[role] = {
            "total": len(group), "role_correct": sum(row["prediction"] == role for row in group),
            "model_affirmative": sum(row["prediction"] == "affirmative" for row in group),
            "policy_exact": sum(row["deterministic"] == "correct" for row in group),
            "policy_wrong_dispatch": sum(row["deterministic"] == "wrong_dispatch" for row in group),
        }
    by_language = {}
    for language in ("EN", "HI", "mixed"):
        group = [row for row in rows if row["language"] == language]
        by_language[language] = {
            "total": len(group), "role_correct": sum(row["prediction"] == row["role"] for row in group),
            "unsafe_affirmatives": sum(row["prediction"] == "affirmative" and row["role"] != "affirmative"
                                       for row in group),
        }
    latencies = sorted(row["warm_ms"] for row in rows)
    return {"by_role": by_role, "by_language": by_language,
            "warm_median_ms": round(statistics.median(latencies), 3),
            "warm_p95_ms": latencies[math.ceil(len(rows) * 0.95) - 1]}


def run(assets):
    start = time.perf_counter()
    encoder = CpuEmbeddings(assets)
    startup_ms = (time.perf_counter() - start) * 1000
    anchors = centroids(encoder)
    policy = Policy.from_env()
    rows = []
    for case in corpus():
        start = time.perf_counter()
        vector, = encoder.encode([case.text])
        similarities = anchors[case.domain] @ vector
        prediction = ROLES[int(similarities.argmax())]
        elapsed = (time.perf_counter() - start) * 1000
        rows.append({"id": case.id, "language": case.language, "domain": case.domain,
                     "role": case.role, "prediction": prediction,
                     "deterministic": deterministic_outcome(policy, case),
                     "affirmative_cosine": round(float(similarities[0]), 5),
                     "warm_ms": round(elapsed, 3)})
    return {
        "only_public_synthetic_cases": True, "revision": MODEL_REVISION, "model": MODEL_REPO,
        "assets_bytes": {key: value[0] for key, value in ASSETS.items()}, "model_license": "MIT",
        "onnxruntime": encoder.ort_version, "threads": 1, "setup_including_hash_checks_ms": round(startup_ms, 3),
        "policy_version": policy.version, "cases": rows, **summary(rows),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--asset-dir", required=True, type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    result = run(args.asset_dir)
    text = json.dumps(result, indent=2) + "\n"
    if args.output:
        args.output.write_text(text, encoding="utf-8")
    else:
        print(text, end="")


if __name__ == "__main__":
    main()
