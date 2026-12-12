"""Request-local recognition and expiring, actor-bound masking corrections."""

from dataclasses import replace

from .codex_privacy import MAX_PROMPT_BYTES, contextual_values, source_entities
from .errors import GatewayError
from .financial_spans import bid_operands
from .person_context import discover
from .protection import TOKEN


def namespace(scope, policy, actor=None):
    return f"assist-memory/{actor or scope.actor}/{scope.policy}/{policy.digest}"


class Context:
    """Collect evidence before masking so a later field can protect an earlier one."""

    def __init__(self, policy, vault, scope, sources, ner):
        self.policy = policy
        self.inferred = {}
        self.learned = set()
        self.ner = ner
        if not policy.context_memory and not ner:
            return
        seen = set()
        total = 0
        for text in sources:
            total += len(text.encode("utf-8"))
            if total > MAX_PROMPT_BYTES:
                raise GatewayError(413, "assist_request_too_large")
            # Count every occurrence toward the limit. Request-local evidence
            # from identical source text is independent of its message index.
            if text in seen:
                continue
            seen.add(text)
            visible = TOKEN.sub(lambda m: " " * len(m[0]), text)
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
        terms = set(policy.private_terms) | self.learned
        if policy.context_memory:
            terms.update(vault.assistant_terms(scope, namespace(scope, policy)))
        self.policy = replace(policy, private_terms=tuple(sorted(terms)))

    def spans(self, text, cloud, *, reviewed=False):
        spans = self.policy.spans(text, cloud, reviewed=reviewed)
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
