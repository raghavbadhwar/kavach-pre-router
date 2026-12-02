"""Strict JSON decoding for caller-provided inputs."""

import json

MAX_JSON_BYTES = 2_000_000


def _unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate JSON key")
    return result


def _reject_constant(_):
    raise ValueError("invalid JSON constant")


def strict_loads(value, *, parse_int=int, parse_float=float):
    return json.loads(value, object_pairs_hook=_unique, parse_constant=_reject_constant,
                      parse_int=parse_int, parse_float=parse_float)
