"""Generate and use an operator-controlled Ed25519 bundle signing key."""

import argparse
import hashlib
import os
import subprocess
from pathlib import Path


ED25519_SPKI_PREFIX = bytes.fromhex("302a300506032b6570032100")


def openssl(*args):
    return subprocess.run(["openssl", *map(str, args)], check=True, capture_output=True).stdout


def fingerprint(public_key):
    der = openssl("pkey", "-pubin", "-in", public_key, "-outform", "DER")
    if not der.startswith(ED25519_SPKI_PREFIX) or len(der) != len(ED25519_SPKI_PREFIX) + 32:
        raise ValueError("The trust root must be a public Ed25519 key")
    return hashlib.sha256(der).hexdigest()


def generate_keypair(private_key, public_key):
    if private_key.resolve() == public_key.resolve() or private_key.exists() or public_key.exists():
        raise ValueError("Choose two distinct unused key paths")
    private_pem = openssl("genpkey", "-algorithm", "ED25519")
    fd = os.open(private_key, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as stream:
        stream.write(private_pem)
    public_pem = openssl("pkey", "-in", private_key, "-pubout")
    with public_key.open("xb") as stream:
        stream.write(public_pem)
    return fingerprint(public_key)


def sign_file(private_key, manifest, signature):
    openssl("pkeyutl", "-sign", "-rawin", "-inkey", private_key, "-in", manifest, "-out", signature)


def verify_signature(public_key, expected_fingerprint, manifest, signature):
    if fingerprint(public_key) != expected_fingerprint:
        raise ValueError("The public key does not match the separately trusted fingerprint")
    try:
        openssl("pkeyutl", "-verify", "-rawin", "-pubin", "-inkey", public_key,
                "-in", manifest, "-sigfile", signature)
    except subprocess.CalledProcessError as error:
        raise ValueError("Invalid bundle manifest signature") from error


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--private-key", type=Path, required=True)
    parser.add_argument("--public-key", type=Path, required=True)
    args = parser.parse_args()
    print(generate_keypair(args.private_key, args.public_key))


if __name__ == "__main__":
    main()
