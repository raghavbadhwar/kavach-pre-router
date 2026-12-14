"""One-shot operator declarations on the reviewed route."""
import json

import pytest

from tests.test_assist_cloud import MODEL, SUBMIT, connected, prepare
from tests.test_submit_review_cli import Gateway, gateway, launch_data, run_launcher


def upload(api, token, values, *, route=SUBMIT):
    return api.post(route, headers=token, data={
        "model": MODEL, "purpose": "assistants", "prompt": "Keep juniper and copper together.",
        "sensitive_values": json.dumps(values),
    }, files={"file": ("local.txt", "A second JUNIPER and rhubarb. Ship 34 units.", "text/plain")})


def test_declarations_protect_unique_and_repeated_values_in_both_parts(tmp_path, monkeypatch):
    with connected(tmp_path, monkeypatch, reviewed=True) as (api, auth, captures, _, _):
        owner, reviewer = auth(reveal=True), auth(actor="reviewer", reviewer=True)
        held = upload(api, owner, ["juniper", "rhubarb", "copper"])
        path, approval, wire = prepare(api, reviewer, held)
        assert b"Ship 34 units" in wire
        assert all(term not in wire.lower() for term in (b"juniper", b"rhubarb", b"copper", b"local.txt"))
        assert not captures
        assert api.post(path + "/approve", headers=reviewer, json=approval).status_code == 200
        answer = api.post(path + "/assist-dispatch", headers=owner, json=approval)
        assert answer.status_code == 200
        assert len(captures) == 1 and captures[0].content == wire
        content = answer.json()["choices"][0]["message"]["content"]
        assert "juniper and copper" in content and "JUNIPER and rhubarb" in content


@pytest.mark.parametrize("values,status", [
    ("juniper", 400), (["absent"], 422), (["juniper", None], 400), (["\ud800"], 400), ([" "], 400),
    (["together.\n\nA second"], 422), (["a"] * 65, 400),
])
def test_invalid_values_never_create_review(tmp_path, monkeypatch, values, status):
    with connected(tmp_path, monkeypatch, reviewed=True) as (api, auth, captures, _, _):
        result = upload(api, auth(), values)
        assert result.status_code == status and "juniper" not in result.text
        assert not captures


def test_no_automatic_multipart_extension(tmp_path, monkeypatch):
    with connected(tmp_path, monkeypatch, reviewed=True) as (api, auth, captures, _, _):
        response = upload(api, auth(), ["juniper"], route="/internal/v1/assist/document")
        assert response.status_code == 400 and not captures


def test_cli_reads_private_file_only_and_prints_no_phrases(tmp_path):
    launch_data(tmp_path)
    values = tmp_path / "terms.json"
    values.write_text('["juniper"]')
    values.chmod(0o644)
    server, origin = gateway()
    Gateway.status = 202
    Gateway.response = dict(review_id="review_" + "b" * 32, version=1, state="held")
    try:
        args = ("submit", "--gateway", origin, "--sensitive-values-file", str(values))
        assert run_launcher(tmp_path, *args, input_text="juniper").returncode != 0
        assert not Gateway.calls
        values.chmod(0o600)
        alias = tmp_path / "alias.json"
        alias.symlink_to(values)
        assert run_launcher(tmp_path, *args[:-1], str(alias), input_text="juniper").returncode != 0
        assert not Gateway.calls
        result = run_launcher(tmp_path, *args, input_text="juniper")
        assert result.returncode == 0 and "juniper" not in result.stdout + result.stderr
        assert json.loads(Gateway.calls[-1][-1])["sensitive_values"] == ["juniper"]
        source = tmp_path / "source.txt"
        source.write_text("juniper")
        result = run_launcher(tmp_path, *args, "--file", str(source), "Help")
        assert result.returncode == 0 and "juniper" not in result.stdout + result.stderr
        assert b'name="sensitive_values"\r\n\r\n["juniper"]' in Gateway.calls[-1][-1]
    finally:
        server.shutdown()
        server.server_close()


def test_all_overlapping_literal_occurrences_are_protected():
    from kavach_prerouter.codex_privacy import declaration_spans

    assert declaration_spans(["ABABA", "aba"], ["aBa"]) == [[(0, 3), (2, 5)], [(0, 3)]]
