import asyncio
import json
from types import SimpleNamespace

import httpx
import pytest

from kavach_prerouter import connected_provider as module
from kavach_prerouter.errors import GatewayError


def run(coro):
    return asyncio.run(coro)


@pytest.fixture
def configured(monkeypatch, tmp_path):
    key = tmp_path / "key"
    key.write_text("synthetic-secret\n")
    key.chmod(0o600)
    monkeypatch.setenv("KAVACH_OPENROUTER_KEY_FILE", str(key))
    monkeypatch.setenv("KAVACH_OPENROUTER_PROVIDER", "example-provider")
    monkeypatch.setenv("KAVACH_OPENROUTER_MODEL", "vendor/model")
    return key


def scope(**kwargs):
    values = dict(qualified=True, capabilities={"submit"}, policy="CLOUD_ALLOWED")
    values.update(kwargs)
    return SimpleNamespace(**values)


def payload():
    return {"model": "vendor/model", "messages": [{"role": "user", "content": "synthetic"}]}


def test_configuration(monkeypatch, configured):
    provider = module.ConnectedProvider.from_env()
    assert provider.model == "vendor/model"
    run(provider.aclose())
    configured.chmod(0o644)
    with pytest.raises(GatewayError, match="invalid_connected_provider_configuration"):
        module.ConnectedProvider.from_env()
    configured.chmod(0o600)
    monkeypatch.setenv("KAVACH_OPENROUTER_PROVIDER", "one,two")
    with pytest.raises(GatewayError):
        module.ConnectedProvider.from_env()
    monkeypatch.delenv("KAVACH_OPENROUTER_PROVIDER")
    monkeypatch.delenv("KAVACH_OPENROUTER_KEY_FILE")
    with pytest.raises(GatewayError):
        module.ConnectedProvider.from_env()
    monkeypatch.delenv("KAVACH_OPENROUTER_MODEL")
    assert module.ConnectedProvider.from_env() is None


def test_pinned_request_and_no_cookies(configured, monkeypatch):
    requests = []
    events = []
    def handler(request):
        requests.append(request)
        events.append("send")
        return httpx.Response(200, json={"choices": []}, headers={"set-cookie": "secret=1"})
    async def exercise():
        provider = module.ConnectedProvider.from_env()
        await provider._client.aclose()
        provider._client = httpx.AsyncClient(transport=httpx.MockTransport(handler), trust_env=False)
        provider._client.cookies.jar.set_policy(module._RejectProviderCookies())
        monkeypatch.setattr(module, "assert_active", lambda _: events.append("active"))
        for _ in range(2):
            assert await provider.chat(scope(), payload(), lambda: events.append("policy")) == {"choices": []}
        await provider.aclose()
    run(exercise())
    assert events == ["active", "policy", "send"] * 2
    for request in requests:
        assert str(request.url) == module._URL
        assert request.headers["authorization"] == "Bearer synthetic-secret"
        assert "cookie" not in request.headers
        body = json.loads(request.content)
        assert body["provider"] == {"only": ["example-provider"], "allow_fallbacks": False,
                                    "data_collection": "deny", "zdr": True}
        assert body["store"] is body["stream"] is False


def test_denials_before_send(configured, monkeypatch):
    async def exercise():
        provider = module.ConnectedProvider.from_env()
        monkeypatch.setattr(module, "assert_active", lambda _: None)
        for denied in (scope(qualified=False), scope(capabilities=set()), scope(policy="ONPREM_ONLY")):
            with pytest.raises(GatewayError):
                await provider.chat(denied, payload(), lambda: None)
        for bad in ({**payload(), "model": "other/model"}, {**payload(), "provider": {}}, {}):
            with pytest.raises(GatewayError):
                await provider.chat(scope(), bad, lambda: None)
        with pytest.raises(GatewayError):
            await provider.chat(scope(), payload(), lambda: False)
        await provider.aclose()
    run(exercise())


@pytest.mark.parametrize("status,content", [(301, b'{}'), (200, b'{"a":1,"a":2}'),
                                             (200, b'{"a":NaN}'), (200, b'[]'),
                                             (200, b'x' * (module._MAX_RESPONSE + 1))])
def test_invalid_responses_are_sanitized(configured, monkeypatch, status, content):
    async def exercise():
        provider = module.ConnectedProvider.from_env()
        await provider._client.aclose()
        provider._client = httpx.AsyncClient(transport=httpx.MockTransport(
            lambda _: httpx.Response(status, content=content)))
        monkeypatch.setattr(module, "assert_active", lambda _: None)
        with pytest.raises(GatewayError) as exc:
            await provider.chat(scope(), payload(), lambda: None)
        assert "synthetic-secret" not in str(exc.value)
        await provider.aclose()
    run(exercise())
