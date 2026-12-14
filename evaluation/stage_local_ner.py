"""Download the pinned optional NER artifacts for later offline use."""
import argparse
import hashlib
import os
from pathlib import Path
import sys
import tempfile
from urllib.request import urlopen

# Preserve the original direct-script invocation as well as python -m.
if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from kavach_prerouter.local_ner import MODELS


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--profile", choices=MODELS, default="standard")
    args = parser.parse_args()
    model = MODELS[args.profile]
    base = f"https://huggingface.co/{model.repository}/resolve/{model.revision}/"
    assets = {
        "model_quantized.onnx": (model.remote, model.weights, 200_000_000),
        "tokenizer.json": ("tokenizer.json", model.tokenizer, 9_000_000),
    }
    args.directory.mkdir(parents=True, exist_ok=True)
    for name, (remote, expected, limit) in assets.items():
        target = args.directory / name
        if target.is_file() and not target.is_symlink() and target.stat().st_size <= limit:
            with target.open("rb") as stream:
                if hashlib.file_digest(stream, "sha256").hexdigest() == expected:
                    print(f"Verified existing {name}: {expected}")
                    continue
        fd, temporary = tempfile.mkstemp(dir=args.directory, prefix=".ner-")
        try:
            digest = hashlib.sha256()
            size = 0
            with os.fdopen(fd, "wb") as output, urlopen(base + remote, timeout=120) as source:
                while chunk := source.read(1024 * 1024):
                    size += len(chunk)
                    if size > limit:
                        raise ValueError("asset too large")
                    digest.update(chunk)
                    output.write(chunk)
            if digest.hexdigest() != expected:
                raise ValueError("asset digest mismatch")
            os.replace(temporary, target)
            print(f"Verified {name}: {expected}")
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)


if __name__ == "__main__":
    main()
