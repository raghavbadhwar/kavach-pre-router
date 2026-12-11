# Experimental ASCII validation accelerator

This is an isolated proof of concept in `evaluation/native`; the gateway does not load it. The Rust function scans ASCII bytes, while its Python adapter falls back to the existing validator for non-ASCII text, a missing library or a fallback result. The FFI function accepts only a valid pointer and length supplied by its adapter; it is not an untrusted-input interface. It uses the Rust standard library only. No Rust toolchain is needed to run the gateway.

Reproduce with a compatible local Rust toolchain (the shared object is written outside the checkout):

```sh
rustc --edition 2021 -O --crate-type cdylib evaluation/native/ascii_validation.rs -o /tmp/libkavach_ascii.so
KAVACH_NATIVE_LIB=/tmp/libkavach_ascii.so PYTHONPATH=. .venv/bin/python -m unittest evaluation.native.test_prototype
PYTHONPATH=. .venv/bin/python evaluation/native/benchmark.py /tmp/libkavach_ascii.so
```

The parity test compares every ASCII and C1 character alone and embedded, seeded random ASCII, PDF and ordinary control rules, Unicode fallback, and missing-library fallback. These tests are evidence for the prototype, not a full security qualification.

On the evaluation host (Linux x86-64, Python 3.12.14, rustc 1.100.1, seven rounds, median wall time), including Python encoding and ctypes overhead:

| Input | Python validator | Native adapter | Native / Python |
| --- | ---: | ---: | ---: |
| 31-byte ASCII | 0.375 µs | 0.814 µs | 2.17 |
| 8,192-byte ASCII | 47.226 µs | 9.695 µs | 0.21 |
| Mixed short ASCII, Unicode and invalid | 0.848 µs | 1.152 µs | 1.36 |
| Mixed approximately 8 KiB ASCII, Unicode and invalid | 243.390 µs | 223.633 µs | 0.92 |

This measures validation only, not complete request latency. Longer ASCII buffers benefit; short buffers regress, and mixed Unicode falls back. Earlier direct full-path profiles showed validation is only one part of masking and reply checks. These numbers alone do not justify adding a compiled distribution and FFI boundary to the gateway. A threshold, production packaging, independent security review, and end-to-end measurement would be required before considering integration.

For this run, the compiler and standard library were staged in `/tmp` from the official Rust distribution for 1.100.1. SHA-256 verification used the official stable manifest: rustc archive `e8e8f0a79da23a7526aea34f2da59e96ea8f51e4ef5e5a3831f71f41e63a495e`, standard library archive `27c6ff8ce7d6a968dc98c74e0c214a92a1e7b61d7c2b027189040bc649a4bdc1`. No compiler or binary is included in the repository.

## Full assist path experiment

The following command measures a process-local monkeypatch of the `codex_privacy.validate_text` reference, using Rust only for ASCII strings of at least 4,096 characters. The gateway remains unchanged. It compares warmed `mask_prompt` and `check_reply` calls, including scoped vault work, with seven alternating control/native rounds of ten CPU-timed samples each. The table reports the median of each set of round medians. Inputs are synthetic English email lines; `check_reply` checks the masked echo and restores it. No provider or network is involved.

```sh
PYTHONPATH=. .venv/bin/python evaluation/native/full_path_benchmark.py /tmp/libkavach_ascii.so
```

| Input bytes | Entities | Mask Python / native | Reply Python / native |
| ---: | --- | ---: | ---: |
| 8,927 | 144 repeated | 16.838 / 16.872 ms | 1.005 / 0.880 ms |
| 8,927 | 144 distinct | 19.037 / 18.735 ms | 2.229 / 2.094 ms |
| 17,855 | 288 repeated | 33.066 / 32.879 ms | 1.400 / 1.293 ms |
| 17,855 | 288 distinct | 36.469 / 36.621 ms | 3.405 / 3.427 ms |

Masking varied from a 1.6% improvement to a 0.4% regression; the differences are small relative to timing variation. Reply checks saved roughly 0.1 ms in three cases and showed no improvement in the fourth. This experiment supports keeping the Python implementation: the measured full-path gain is too small and inconsistent to justify the native packaging and FFI boundary. It does not measure HTTP, model inference, or fresh vault records.
