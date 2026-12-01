import json

import pytest

from kavach_prerouter.policy import Policy, ReviewRequired


def test_banking_roles_keep_evidence_across_tables_and_adjacent_scalar_lines():
    source = (
        "| Account item | Amount |\n|---|---|\n"
        "| Monthly income | INR 72200 |\n| Existing payment | ₹4300 |\n"
        "- **Proposed payment:**\n₹6250\n"
        "Internal note: this is a separate passage of confidential correspondence."
    )
    policy = Policy.from_env()
    facts, evidence, shadow = policy._ground(source, "banking", "affordability")
    assert facts == {"currency": "INR", "monthly_income": 72200, "existing_payment": 4300, "proposed_payment": 6250}
    assert len(shadow) == len(source)
    for field, literal in (("monthly_income", "INR 72200"), ("existing_payment", "₹4300"),
                           ("proposed_payment", "₹6250")):
        offset = source.index(literal)
        assert any(start <= offset < end for start, end in evidence[field])
        assert shadow[offset:offset + len(literal)] == literal
    assert json.loads(policy.project(source, "banking", "payment-summary")) == {
        "currency": "INR", "proposed_payment": 6250,
    }


def test_legal_bilingual_typed_layout_retains_only_requested_date():
    source = "| दाखिला तिथि | २०३०-०२-२८ |\n- Response deadline：\n13 March 2030\n"
    policy = Policy.from_env()
    assert json.loads(policy.project(source, "legal", "deadline")) == {
        "filing_date": "2030-02-28", "deadline_date": "2030-03-13",
    }
    assert json.loads(policy.project(source, "legal", "filing-status")) == {"filing_date": "2030-02-28"}


@pytest.mark.parametrize("header", ["Copied worksheet:", "## Copied worksheet", "**Private annex:**", "गोपनीय परिशिष्ट:"])
@pytest.mark.parametrize("body", [
    "| Field | Value |\n| :--- | ---: |\n| Proposed payment | INR 7310 |",
    "---\n\n| Proposed payment | INR 7310 |",
    "- **Proposed payment:**\nINR 7310",
    "Proposed payment: INR 7310",
])
def test_ancillary_heading_still_scopes_typed_layouts_separated_by_blank_lines(header, body):
    with pytest.raises(ReviewRequired):
        Policy.from_env().project(f"{header}\n\n{body}", "banking", "payment-summary")


def test_distinct_operative_heading_after_attachment_memo_retains_own_values():
    source = "## Private annex\n\nAn unrelated administrative note.\n\nCurrent terms\n| Proposed payment | INR 7310 |"
    assert json.loads(Policy.from_env().project(source, "banking", "payment-summary")) == {
        "currency": "INR", "proposed_payment": 7310,
    }
