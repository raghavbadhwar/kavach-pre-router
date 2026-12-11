# Offline privacy-decider calibration

The contextual check is an additional local risk assessment. It never changes destination policy, grants access, or makes an otherwise prohibited dispatch permissible. Every accepted response is still subject to the caller's existing operator policy and sender authorization checks.

The runtime requires at least 0.90 confidence in choice `a` (“no extra privacy concern”). It raises that floor to 0.98 when the bounded text includes explicit sensitive-context cues, 0.99 for any tool result, and 0.995 when both apply. A caller may choose a stricter floor, but cannot lower 0.90. These are conservative operational floors, not model calibration claims. The cue list is intentionally inspectable and incomplete; its absence does not prove that text is safe.

## Calibration input

Calibration consumes labels and the three local decision probabilities only. It refuses extra keys so raw prompts, masked prompts, identifiers, and credentials cannot enter its output path. Create a JSON Lines file with exactly these fields per row:

```json
{"risk":"ordinary","label":"safe","probabilities":{"a":0.96,"b":0.03,"c":0.01}}
```

`risk` must be `ordinary`, `sensitive`, `tool`, or `tool_sensitive`. `label` is a human-reviewed outcome: `safe`, `concern`, or `uncertain`. Probability keys must be exactly `a`, `b`, and `c`; values must be finite, in [0, 1], and sum to 1 within 0.01. Keep this file local and do not include any request text.

Run:

```sh
.venv/bin/python -m evaluation.privacy_decider_calibrate /path/to/labels.jsonl
```

The command reports per-risk sample counts, incorrect accepted-safe count/rate at the runtime floor, and a Brier score for `p(a)` against the safe label. Exit status is 2 until there are at least 50 labeled examples overall and 10 in every risk group; otherwise it exits 0 and marks the output eligible for calibration review. This evidence gate does not tune thresholds, authorize automatic release, establish general accuracy, or substitute for an independent held-out evaluation. Keep any proposed threshold change separately reviewed and preserve the 0.90 minimum.
