"""Run the released MaskFlow SDK locally on four invented text fixtures."""
import json
import platform
from importlib.metadata import version

import maskflow
from maskflow_pack_india.checksums import gstin_is_valid, verhoeff_is_valid


def synthetic_identifiers():
    # These are parser fixtures only. Checksum generation uses the same upstream package.
    aadhaar_prefix = "23456789012"
    aadhaar = next(aadhaar_prefix + str(n) for n in range(10)
                   if verhoeff_is_valid(aadhaar_prefix + str(n)))
    pan = "ZZZPZ4571Q"
    gstin_prefix = "07" + pan + "1Z"
    gstin = next(gstin_prefix + c for c in "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
                 if gstin_is_valid(gstin_prefix + c))
    return {"AADHAAR": " ".join(aadhaar[i:i+4] for i in range(0, 12, 4)),
            "PAN": pan, "GSTIN": gstin}


def run():
    checks = []
    for entity, value in synthetic_identifiers().items():
        text = f"Training {entity}: {value}."
        with maskflow.session(patterns_only=True) as session:
            masked = session.mask(text)
            expected = f"Training {entity}: <{entity}_1>."
            if masked != expected or value in masked or session.unmask(masked) != text:
                raise AssertionError(f"{entity} masking or restoration did not match")
            checks.append({"entity": entity, "masked": masked, "exact_restoration": True})
    control = "The tender covers twelve chairs and three desks."
    with maskflow.session(patterns_only=True) as session:
        if session.mask(control) != control:
            raise AssertionError("Neutral control changed")
    packages = ("maskflow-sdk", "maskflow-core", "maskflow-pack-india", "maskflow-pack-intl")
    return {"mode": "local patterns-only SDK", "python": platform.python_version(),
            "versions": {p: version(p) for p in packages},
            "checks": checks, "neutral_control_unchanged": True}


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
