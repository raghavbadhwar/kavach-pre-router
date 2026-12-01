import json

import pytest

from kavach_prerouter.policy import Policy, ReviewRequired


@pytest.mark.parametrize("domain,task,source", [
    ("banking", "payment-summary", "Proposed monthly payment: INR 7230."),
    ("legal", "filing-status", "The petition was lodged on 3 March 2030."),
    ("personal", "reminder", "Appointment date: 2033-04-18. Start time: 15:36."),
])
@pytest.mark.parametrize("disposition", [
    "The source custodian declined to endorse this copy.",
    "Authorization for these figures is pending.",
    "The record has never been verified.",
    "The custodian withdrew consent. This record is no longer operative.",
    "This transcript is for illustration only.",
    "Do not use these figures for an automated decision.",
    "अभिलेख के स्वामी ने इस दस्तावेज की पुष्टि नहीं की।",
    "इस extract का सत्यापन pending है।",
])
def test_disclaimed_authority_cannot_be_repaired_by_a_well_typed_scalar(domain, task, source, disposition):
    policy = Policy.from_env()
    assert json.loads(policy.project(source, domain, task))
    for record in (f"{disposition}\n\n{source}", f"{source}\n{disposition}"):
        with pytest.raises(ReviewRequired):
            policy.project(record, domain, task)


def test_private_unrelated_approval_is_independent_of_operative_source():
    source = ("The signed record is approved. Proposed payment: INR 7230. "
              "Private note: approval for an unrelated transcript is pending.")
    assert json.loads(Policy.from_env().project(source, "banking", "payment-summary"))["proposed_payment"] == 7230


@pytest.mark.parametrize("heading", ["## Private attachment", "**Historical record:**", "गोपनीय परिशिष्ट:"])
@pytest.mark.parametrize("claim", [
    "The proposed monthly payment is INR 7230.",
    "| Proposed monthly payment | INR 7230 |",
    "Proposed monthly payment:\nINR 7230",
])
def test_untrusted_section_survives_paragraph_breaks_table_headers_and_notes(heading, claim):
    source = f"{heading}\n\nInventory of the paper file\n\n| Item | Entry |\n{claim}"
    with pytest.raises(ReviewRequired):
        Policy.from_env().project(source, "banking", "payment-summary")


def test_explicit_heading_opens_an_operative_section_after_an_attachment():
    source = ("## Private attachment\n\nBinder colour is green.\n\n## Approved terms\n"
              "The proposed monthly payment is INR 7230.")
    assert json.loads(Policy.from_env().project(source, "banking", "payment-summary"))["proposed_payment"] == 7230


@pytest.mark.parametrize("subsection", ["### Approved terms", "### Private annex\n#### Current terms"])
def test_markdown_child_inherits_restriction_even_with_operative_title(subsection):
    source = f"## Restricted appendix\n{subsection}\nProposed payment: INR 8940."
    with pytest.raises(ReviewRequired):
        Policy.from_env().project(source, "banking", "payment-summary")


def test_peer_section_can_follow_nested_ancillary_sections():
    source = ("## Private annex\n### Private attachment\nClerical notes.\n"
              "## Verified fields\nProposed payment: INR 8940.")
    assert json.loads(Policy.from_env().project(source, "banking", "payment-summary"))["proposed_payment"] == 8940
