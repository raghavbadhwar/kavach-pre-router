"""Launch a disposable high-assurance instance and issue actual scoped test tokens."""

from contextlib import contextmanager

from evaluation.harness import gateway
from kavach_prerouter.security import Revocations, Scope, issue_token


@contextmanager
def qualified_gateway(directory, provider, external=None, *, model="kavach-echo", ttl=1800, extra_env=None):
    path = directory / "revocations.db"
    ledger = Revocations(path) if path.exists() else Revocations.initialize(path)
    settings = {"KAVACH_PROFILE": "high-assurance", "KAVACH_REVOCATION_DB": str(path),
                "KAVACH_MODELS": model, "KAVACH_PROVIDER_READ_TIMEOUT_SECONDS": "120", **(extra_env or {})}
    with gateway(directory, provider, external, ttl=ttl, extra_env=settings) as (url, key, pid):
        def token_for(domain, task, actor, permissions, *, tenant="tenant-alpha", matter="shared-matter",
                      session="shared-session"):
            scope = Scope(tenant, matter, session, domain=domain, task=task, actor=actor,
                          capabilities=frozenset(permissions))
            return issue_token(key, scope, revocations=ledger)
        yield url, token_for, pid
