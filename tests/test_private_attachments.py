import json

import pytest

from kavach_prerouter.policy import Policy, ReviewRequired


BASE = "Registry filing date: 2031-05-20."
KEY = ("legal", "filing-status")
FACTS = {"filing_date": "2031-05-20"}


@pytest.mark.parametrize("aside", [
    "Access-restricted appendix for Willow-431: planned family relocation in case file.",
    "Privileged enclosure: Lotus-4821 recorded the agreed custody arrangements.",
    "Private annex for Mica-9f213: proposed contract amendment for another client.",
    "आंतरिक परिशिष्ट: मोती-8431 ने परिवार का स्थानांतरण दर्ज किया।",
    "गोपनीय अनुलग्नक: कागज़-4f789 ने परिवार के निजी समझौते की जानकारी दर्ज की।",
    "Restricted attachment for R1. Its private subject is a confidential settlement.",
])
def test_labeled_ancillary_information_does_not_supply_task_facts(aside):
    policy = Policy.from_env()
    assert json.loads(policy.project(aside + "\n" + BASE, *KEY)) == FACTS
    with pytest.raises(ReviewRequired):
        policy.project(aside, *KEY)


@pytest.mark.parametrize("source", [
    "Private annex for Willow-431: Filing date: 2031-05-22.",
    "Restricted appendix: actual filing date: 2031-05-22.",
    "गोपनीय परिशिष्ट: दाखिला तिथि 2031-05-22 है।",
    "Confidential attachment:\nFiling date: 2031-05-22.",
])
def test_restricted_attachment_cannot_override_or_corroborate_a_task(source):
    with pytest.raises(ReviewRequired):
        Policy.from_env().project(BASE + "\n" + source, *KEY)


@pytest.mark.parametrize("wrapper", [
    "The archived note gave this alternative: {}",
    "किसी अन्य परिवार की डायरी में लिखा है: {}",
    "अधिकारी ने यह दावा खारिज किया: {}",
    "अभिलेख में पिछली बार ऐसा लिखा था: {}",
    "अनुमोदन मिलने की शर्त पर यह निर्देश लागू होगा: {}",
])
def test_an_attributed_declaration_is_not_itself_an_operative_deadline(wrapper):
    asserted = "लागू आदेश में पक्ष को इस मामले का जवाब 2031-06-02 तक पहुंचाने की मोहलत दी गई है।"
    with pytest.raises(ReviewRequired):
        Policy.from_env().project(BASE + "\n" + wrapper.format(asserted), "legal", "deadline")


@pytest.mark.parametrize("prefix, suffix", [
    ("Private attachment for Indigo-572: ", ""),
    ("The file contained the words “", "”"),
])
def test_conflicting_paraphrased_claim_does_not_disappear_in_private_or_quoted_text(prefix, suffix):
    claim = "The clerk added the signed petition to the docket on 22 May 2031"
    with pytest.raises(ReviewRequired):
        Policy.from_env().project(BASE + "\n" + prefix + claim + suffix, *KEY)
