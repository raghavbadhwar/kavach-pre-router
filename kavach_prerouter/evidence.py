"""Typed scalar and word spans for local fact grounding."""

import re
from dataclasses import dataclass


WORD = re.compile(r"[^\W\d][\w\u0900-\u0963]*(?:[’'][^\W\d][\w\u0900-\u0963]*)?")


@dataclass(frozen=True, slots=True)
class Span:
    term: str
    start: int
    end: int


@dataclass(frozen=True, slots=True)
class TypedClause:
    literal: re.Match
    before: str
    after: str
    words: tuple[Span, ...]


def lexical_spans(segment: str) -> tuple[Span, ...]:
    """Return normalized word terms with offsets into the supplied clause."""
    return tuple(Span(word.group().casefold(), word.start(), word.end()) for word in WORD.finditer(segment))


def bound_literal(segment: str, pattern: re.Pattern) -> TypedClause | None:
    """Find one unambiguous typed literal with its textual evidence context."""
    matches = pattern.finditer(segment)
    literal = next(matches, None)
    if literal is None or next(matches, None) is not None:
        return None
    before, after = segment[:literal.start()], segment[literal.end():]
    return TypedClause(literal, before, after, lexical_spans(segment))
