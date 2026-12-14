"""Request-local recognition and expiring, actor-bound masking corrections."""

from collections import OrderedDict
from dataclasses import replace
from hashlib import blake2b
import json
import os
from threading import Lock
from time import monotonic

from .codex_privacy import MAX_PROMPT_BYTES, contextual_values, source_entities
from .errors import GatewayError
from .field_spans import private_values
from .financial_spans import bid_operands
from .literals import occurrences
from .person_context import discover
from .protection import TOKEN


def namespace(scope, policy, actor=None):
    return f"assist-memory/{actor or scope.actor}/{scope.policy}/{policy.digest}"


class DetectionCache:
    """Optional, process-local reuse of compact input offsets for one credential.

    A new instance owns one loaded model and policy. No source text, identities,
    private terms, vault tokens or decisions are stored. Hits never extend TTL.
    """

    def __init__(self, seconds):
        self._seconds = seconds
        self._key = os.urandom(32)
        self._entries = OrderedDict()
        self._lock = Lock()

    def bind(self, scope, detector):
        if not scope.jti or not getattr(detector, "source_context", False):
            return detector
        identity = json.dumps([scope.realm, scope.tenant, scope.matter, scope.session, scope.actor,
                               scope.application, scope.domain, scope.task, scope.policy, scope.jti,
                               scope.exp, sorted(scope.capabilities)]).encode()
        prefix = blake2b(identity, key=self._key, digest_size=32).digest()

        def detect(text):
            key = blake2b(text.encode(), key=prefix, digest_size=32).digest()
            with self._lock:
                now = monotonic()
                while self._entries and next(iter(self._entries.values()))[0] <= now:
                    self._entries.popitem(last=False)
                if key in self._entries:
                    return self._entries[key][1]
            # Run the expensive part outside the lock. Concurrent misses may
            # compute twice, but cannot renew or replace one another's result.
            spans = tuple(detector(text))
            if len(spans) <= 128:
                with self._lock:
                    if key not in self._entries:
                        if len(self._entries) >= 256:
                            self._entries.popitem(last=False)
                        self._entries[key] = (monotonic() + self._seconds, spans)
            return spans

        detect.source_context = True
        return detect


def generated_fields(text, policy):
    if not policy.private_fields:
        return ()
    return tuple(private_values(TOKEN.sub(" ", text), policy.private_fields))


class Context:
    """Collect evidence before masking so a later field can protect an earlier one."""

    def __init__(self, policy, vault, scope, sources, ner):
        self.policy = policy
        self.inferred = {}
        self.learned = set()
        self.ner = ner
        self.field_values = set()
        self.sources = set()
        if not policy.context_memory and not ner and not policy.private_fields:
            return
        total = 0
        for text in sources:
            total += len(text.encode("utf-8"))
            if total > MAX_PROMPT_BYTES:
                raise GatewayError(413, "assist_request_too_large")
            # Count every occurrence toward the limit. Request-local evidence
            # from identical source text is independent of its message index.
            if text in self.sources:
                continue
            self.sources.add(text)
            visible = TOKEN.sub(lambda m: " " * len(m[0]), text)
            if policy.private_fields:
                self.field_values.update(private_values(visible, policy.private_fields))
                if len(self.field_values) > 128:
                    raise GatewayError(422, "too_many_protected_values")
            if ner:
                operands = bid_operands(scope, visible)
                spans = tuple(s for s in source_entities(scope, visible, ner) if not operands or tuple(s) not in operands)
                self.inferred[text] = spans
                self.learned.update(visible[a:b] for a, b in spans)
            if policy.context_memory:
                people = discover(visible)
                self.learned.update(people.names | people.given_aliases | contextual_values(visible))
        self.learned = {term for term in self.learned if 3 <= len(term) <= 256 and term.strip()}
        if len(self.learned) > 128:
            raise GatewayError(422, "assist_memory_capacity")
        terms = set(policy.private_terms) | self.learned | self.field_values
        if policy.context_memory:
            terms.update(vault.assistant_terms(scope, namespace(scope, policy)))
        self.policy = replace(policy, private_terms=tuple(sorted(terms)))

    def spans(self, text, cloud, *, reviewed=False):
        spans = self.policy.spans(text, cloud, reviewed=reviewed)
        if self.policy.private_fields and text not in self.sources:
            # Tool, system and developer messages cannot teach durable memory.
            fields = generated_fields(text, self.policy)
            spans.extend(span for _, span in occurrences(text, fields))
        if self.ner:
            if text not in self.inferred:
                visible = TOKEN.sub(lambda m: " " * len(m[0]), text)
                self.inferred[text] = tuple(self.ner(visible))
            spans.extend(self.inferred[text])
        return spans

    def commit(self, scope, vault):
        if self.policy.context_memory and self.learned:
            vault.assistant_terms(scope, namespace(scope, self.policy), self.learned)


def correct(scope, policy, vault, actor, operation, source, terms):
    policy.require_review_route(scope, "review")
    if (not policy.context_memory or operation.get("policy") != policy.digest
            or not isinstance(terms, list) or not 1 <= len(terms) <= 16
            or any(type(term) is not str or not 3 <= len(term) <= 256 or term != term.strip()
                   or term not in source["text"] or "KAVACH_" in term.upper() for term in terms)):
        raise GatewayError(422, "invalid_assist_correction")
    vault.assistant_terms(scope, namespace(scope, policy, actor), terms)
