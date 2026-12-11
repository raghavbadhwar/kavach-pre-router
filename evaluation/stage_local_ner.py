"""Download the pinned optional NER artifacts for later offline use."""
import argparse
import hashlib
import os
from pathlib import Path
import tempfile
from urllib.request import urlopen

REVISION = "8e892123e8b7c2c0c2bd1dcb598b7d244c4e53aa"
BASE = f"https://huggingface.co/Xenova/bert-base-NER/resolve/{REVISION}/"
ASSETS = {
    "model_quantized.onnx": ("onnx/model_quantized.onnx", "caaee70a5518ec7f9e46e5308fcc9263a8c227703a9ce46cf61c69a552349648", 110_000_000),
    "tokenizer.json": ("tokenizer.json", "343989712a36cd8b253efeaf8baf6a08b9d2583f78e395e83832e8ee9f8d8ee1", 3_000_000),
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    args.directory.mkdir(parents=True, exist_ok=True)
    for name, (remote, expected, limit) in ASSETS.items():
        fd, temporary = tempfile.mkstemp(dir=args.directory, prefix=".ner-")
        try:
            digest = hashlib.sha256()
            size = 0
            with os.fdopen(fd, "wb") as output, urlopen(BASE + remote, timeout=120) as source:
                while chunk := source.read(1024 * 1024):
                    size += len(chunk)
                    if size > limit:
                        raise ValueError("asset too large")
                    digest.update(chunk)
                    output.write(chunk)
            if digest.hexdigest() != expected:
                raise ValueError("asset digest mismatch")
            os.replace(temporary, args.directory / name)
            print(f"Verified {name}: {expected}")
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)


if __name__ == "__main__":
    main()
