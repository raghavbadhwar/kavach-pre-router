"""An operative filing date must date the pleading's completion."""

import json

import pytest

from kavach_prerouter.policy import Policy, ReviewRequired


@pytest.mark.parametrize("source", [
    "The registry recorded the payment accompanying the petition on 17 February 2032.",
    "The registry acknowledged the petition courier on 17 February 2032.",
    "The court received the notice served with the appeal on 17 February 2032.",
    "The court granted registration of the petition courier on 17 February 2032.",
    "The petition fee was recorded by the court on 17 February 2032.",
    "The court received the filed petition courier on 17 February 2032 at 10:14.",
    "The registry accepted the petition after the courier logged a delivery on 17 February 2032.",
    "The court received the petition by 17 February 2032.",
    "रजिस्ट्री ने याचिका के लिए fee 17 February 2032 को received किया।",
    "न्यायालय ने अपील के साथ पत्र 17 February 2032 को स्वीकार किया।",
    "रजिस्ट्री ने याचिका 17 February 2032 को प्राप्त करके बाद में रोक दी।",
])
def test_date_for_ancillary_object_cannot_establish_filing(source):
    with pytest.raises(ReviewRequired):
        Policy.from_env().project(source, "legal", "filing-status")


@pytest.mark.parametrize("source", [
    "The registry recorded the signed petition on 17 February 2032. The processing fee was handled separately.",
    "The registry recorded the signed petition on 17 February 2032 after collecting the processing fee.",
    "The registry acknowledged the petition on 17 February 2032. The courier left after intake.",
    "The clerk added the petition into the docket on 17 February 2032.",
    "The petition entered the registry on 17 February 2032.",
    "रजिस्ट्री ने याचिका को 17 February 2032 पर docketed किया। अलग से शुल्क दर्ज हुआ।",
    "न्यायालय ने अपील 17 February 2032 को स्वीकार की।",
    "रजिस्ट्री ने 17 February 2032 को याचिका स्वीकार की।",
])
def test_date_of_completed_pleading_stays_grounded_with_incidental_material(source):
    result = Policy.from_env().project(source, "legal", "filing-status")
    assert json.loads(result) == {"filing_date": "2032-02-17"}


@pytest.mark.parametrize("source", [
    "The court gave the respondent through 15 March 2032 to pay the registry fee.",
    "The respondent must pay the fee by 15 March 2032 under the active order.",
    "The registry set a fee deadline of 15 March 2032 for the respondent.",
    "The active order says the filing fee is due 15 March 2032 and the respondent must reply.",
    "The court requires delivery of the process fee by 15 March 2032 before the response can be filed.",
    "अदालत ने जवाब देने वाले को शुल्क 15 March 2032 तक देने का आदेश दिया।",
    "इस वाद में court ने respondent को 15 March 2032 तक शुल्क भरने का आदेश दिया।",
])
def test_due_date_cannot_belong_to_another_obligation(source):
    with pytest.raises(ReviewRequired):
        Policy.from_env().project("Filing date: 13 March 2032. " + source, "legal", "deadline")


@pytest.mark.parametrize("source", [
    "The court gave the respondent through 15 March 2032 to reply. The fee is handled separately.",
    "The court gave the respondent through 15 March 2032 to file their reply to the fee dispute.",
    "The reply to the fee dispute is due on 15 March 2032.",
    "Response deadline: 15 March 2032 after collecting the process fee.",
    "प्रतिवादी को जवाब 15 March 2032 तक देना होगा।",
])
def test_due_date_identifies_the_actual_response_when_other_topic_is_present(source):
    result = Policy.from_env().project("Filing date: 13 March 2032. " + source, "legal", "deadline")
    assert json.loads(result) == {"deadline_date": "2032-03-15", "filing_date": "2032-03-13"}
