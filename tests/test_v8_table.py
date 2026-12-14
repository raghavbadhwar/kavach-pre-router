"""Minimize CSVs before local review and bind explicit private cells."""
import csv
import json

import pytest

from kavach_prerouter.errors import GatewayError
from kavach_prerouter.reviewer import _select_csv
from tests.test_assist_cloud import MODEL, SUBMIT, connected, prepare
from tests.test_submit_review_cli import Gateway, gateway, launch_data, run_launcher


def test_selection_removes_unneeded_data_and_preserves_order():
    raw = b'\xef\xbb\xbfID,Item,Notes,Count\r\nJade,"Apples, large","Very\nprivate",32\r\nJade,Pears,Secret,48\r\n'
    selected, terms = _select_csv(raw, ["Count", "Item"], ["ID"], [], "")
    assert selected == b'ID,Item,Count\r\nJade,"Apples, large",32\r\nJade,Pears,48\r\n'
    assert terms == ["Jade"]
    assert _select_csv(raw, [], ["ID"], ["Jade", "Orchid"], "") == (
        b"ID\r\nJade\r\nJade\r\n", ["Jade", "Orchid"]
    )
    assert _select_csv(raw, ["Count"], [], [], "") == (b"Count\r\n32\r\n48\r\n", [])


@pytest.mark.parametrize("raw,shared,masked", [
    ("A,B\nx,y", ["missing"], []), ("A,B\nx,y", [], ["b"]), ("A,B\nx,y", ["A"], ["A"]),
    ("A,B\nx,y", [], ["B", "B"]), ("A,A\nx,y", ["A"], []), ("A,a\nx,y", ["A"], []),
    ("A, B\nx,y", ["A"], []), ("A,\nx,y", ["A"], []), ("A,B", ["A"], []),
    ("A,B\nx", ["A"], []), ("A,B\nx,y,z", ["A"], []), ('A,B\nx,"y', ["A"], []),
    ("A,B\n,4", ["B"], ["A"]), ("A,B\n ,4", ["B"], ["A"]), ("A\nx", [], []),
    ("A\n" + "x"*257, [], ["A"]), ("A\n" + "\n".join(map(str, range(65))), [], ["A"]),
    ("A\n" + "\n".join(("ü"*200)+str(i) for i in range(60)), [], ["A"]),
    ("A,B\nx,\x00", ["A"], []), ("A\n" + "x"*65536, ["A"], []),
])
def test_invalid_or_ambiguous_selection_never_falls_back_to_original(raw, shared, masked):
    with pytest.raises((ValueError, GatewayError, csv.Error)):
        _select_csv(raw.encode(), shared, masked, [], "")


def test_selected_review_masks_escaped_references_and_duplicates_then_restores(tmp_path, monkeypatch):
    prompt = 'Help cafe "alpha" and Juniper review 24 boxes.'
    raw = b'Owner,Count,Notes\r\n"Cafe ""Alpha""",24,discard-me\r\nJuniper,36,none\r\n'
    data, terms = _select_csv(raw, ["Count"], ["Owner"], ["boxes"], prompt)
    assert b"discard-me" not in data
    with connected(tmp_path, monkeypatch, reviewed=True) as (api, auth, captures, _, _):
        owner, reviewer = auth(reveal=True), auth(actor="reviewer", reviewer=True)
        submitted = api.post(
            SUBMIT, headers=owner, data={"model": MODEL, "purpose": "assistants", "prompt": prompt,
                                         "sensitive_values": json.dumps(terms)},
            files={"file": ("document.csv", data, "text/csv")},
        )
        path, approval, wire = prepare(api, reviewer, submitted)
        assert all(v not in wire.lower() for v in (b"cafe", b"alpha", b"juniper", b"boxes", b"notes", b"discard-me"))
        content = json.loads(wire)["messages"][-1]["content"]
        assert ",24\r\n" in content and ",36\r\n" in content and not captures
        assert api.post(path + "/approve", headers=reviewer, json=approval).status_code == 200
        answer = api.post(path + "/assist-dispatch", headers=owner, json=approval)
        assert answer.status_code == 200 and len(captures) == 1 and captures[0].content == wire
        assert answer.json()["choices"][0]["message"]["content"] == "Reply to " + prompt + "\n\n" + data.decode()


def test_launcher_validates_selection_before_upload(tmp_path):
    launch_data(tmp_path)
    source = tmp_path / "confidential.csv"
    source.write_text("Reference,Volume,Comments\nJuniper,42,Unneeded\n")
    other = source.with_suffix(".txt")
    other.write_bytes(source.read_bytes())
    server, origin = gateway()
    Gateway.status = 202
    Gateway.response = dict(review_id="review_" + "b"*32, version=1, state="held")
    try:
        args = ("submit", "--gateway", origin, "--share-column", "Volume", "--mask-column", "Reference")
        for invalid in ((), ("--file", other), ("--file", source, "--share-column", "Missing")):
            r = run_launcher(tmp_path, *args, *invalid, input_text="Check totals")
            assert r.returncode and not Gateway.calls
            assert "Juniper" not in r.stdout+r.stderr
        r = run_launcher(tmp_path, *args, "--file", source, input_text="Check totals")
        assert r.returncode == 0 and len(Gateway.calls) == 1
        assert "Juniper" not in r.stdout+r.stderr and "Unneeded" not in r.stdout+r.stderr
        body = Gateway.calls[0][-1]
        assert b"Reference,Volume\r\nJuniper,42\r\n" in body
        assert b'name="sensitive_values"\r\n\r\n["Juniper"]' in body
        assert all(v not in body for v in (b"Unneeded", b"Comments", b"confidential.csv"))
    finally:
        server.shutdown()
        server.server_close()
