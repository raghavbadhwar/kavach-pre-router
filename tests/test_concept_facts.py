import json

import pytest

from kavach_prerouter.evidence import lexical_spans
from kavach_prerouter.policy import Policy, ReviewRequired


@pytest.mark.parametrize("source", [
    "The payroll office credits the borrower ₹76,120 after deductions each month. "
    "Under the outstanding contract, ₹4180 goes toward the loan each month. "
    "The refinancing offer asks the borrower to repay ₹6902 every month.",
    "कर काटकर हर महीने वेतन के रूप में ₹७६१२० मिलता है। "
    "चल रहे ऋण के बदले हर महीने ₹४१८० खाते से कटते हैं। "
    "नये कर्ज़ के तहत हर महीने ₹६९०२ चुकाने का प्रस्ताव दर्ज हुआ।",
    "Monthly take-home income: ₹76,120. The present credit installment each month totals ₹4180. "
    "Recurring monthly repayment in the offer: ₹6902.",
    "INR 76120 lands in the borrower's salary account in a typical month. "
    "Standing monthly repayment: INR 4180. The signed mortgage application states that the borrower "
    "will repay INR 6902 each month.",
    "The payroll office pays ₹76120 each month. Existing payment INR 4180. "
    "Under the application approved by the servicing branch, the borrower will make the scheduled "
    "mortgage repayment in the amount of INR 6902 per month.",
])
def test_financial_roles_compose_from_independent_status_amount_and_recurrence(source):
    policy = Policy.from_env()
    expected = {"currency": "INR", "monthly_income": 76120, "existing_payment": 4180, "proposed_payment": 6902}
    assert json.loads(policy.project(source, "banking", "affordability")) == expected
    assert json.loads(policy.project(source, "banking", "payment-summary")) == {
        "currency": "INR", "proposed_payment": 6902,
    }


@pytest.mark.parametrize("source", [
    "The clerk added the signed petition to the docket on 13 October 2030. "
    "The court gave the respondent through 22 October 2030 to lodge an objection.",
    "रजिस्ट्री ने १३ अक्तूबर २०३० को याचिका स्वीकार की। "
    "अदालत में जवाब देने की मोहलत २२ अक्टूबर २०३० तक है।",
    "The signed petition entered the court's completion docket on 13 October 2030. "
    "The operative direction gives the appellant through 22 October 2030 to reply.",
])
def test_judicial_role_separates_completed_action_from_response_obligation(source):
    policy = Policy.from_env()
    assert json.loads(policy.project(source, "legal", "deadline")) == {
        "filing_date": "2030-10-13", "deadline_date": "2030-10-22",
    }
    assert json.loads(policy.project(source, "legal", "filing-status")) == {"filing_date": "2030-10-13"}


@pytest.mark.parametrize("domain,task,source", [
    ("legal", "filing-status", "The clerk added the sample petition to the docket on 13 October 2030."),
    ("legal", "filing-status", "The clerk will register the signed petition with the court on 13 October 2030."),
    ("legal", "filing-status", "The clerk added another claimant's petition to the docket on 13 October 2030."),
    ("legal", "filing-status", "By 13 October 2030 the clerk added the signed petition to the docket."),
    ("legal", "filing-status", "The clerk added the signed petition to the docket on 13 October 2030 and 23 November 2030."),
    ("legal", "filing-status", "The court envelope recorded the petition cover date on 13 October 2030."),
    ("banking", "payment-summary", "The refinancing offer asks the borrower to repay 6902 reference items every month."),
    ("banking", "payment-summary", "The refinancing offer asks the borrower to repay -₹6902 every month."),
    ("banking", "payment-summary", "The refinancing offer asks the borrower to repay ₹6902 every month or ₹7044."),
    ("banking", "payment-summary", "The refinancing offer asks another borrower's agent to repay ₹6902 every month."),
    ("banking", "payment-summary", "The refinancing offer asks the borrower to repay ₹6902 every month, subject to approval."),
    ("banking", "payment-summary", "The withdrawn application said the borrower will repay ₹6902 each month."),
    ("banking", "payment-summary", "The application may require a ₹6902 debit each month."),
])
def test_concepts_hold_wrong_subject_temporal_modality_and_other_stated_values(domain, task, source):
    with pytest.raises(ReviewRequired):
        Policy.from_env().project(source, domain, task)


def test_different_payroll_measure_cannot_fill_monthly_income():
    source = ("The monthly payroll tax equals INR 76120. "
              "Existing payment INR 4180. Proposed payment INR 6902.")
    with pytest.raises(ReviewRequired):
        Policy.from_env().project(source, "banking", "affordability")


@pytest.mark.parametrize("source", [
    "Official intake / पावती\nFiling 2032-11-09 को हुई।\nउत्तर की अंतिम date 2032-12-18 है।",
    "दाखिला date 9 November 2032 है। Response deadline 18 December 2032 है।",
    "Filing की दिनांक 9 नवंबर 2032 है। आखिरी date 18 दिसंबर 2032 है।",
    "The registry lists the latest action. On 9 November 2032 the filing was completed. "
    "जवाब की अंतिम तारीख 18 December 2032 है।",
])
def test_bilingual_legal_act_and_date_roles_bind_separately(source):
    policy = Policy.from_env()
    assert json.loads(policy.project(source, "legal", "deadline")) == {
        "filing_date": "2032-11-09", "deadline_date": "2032-12-18",
    }
    assert json.loads(policy.project(source, "legal", "filing-status")) == {"filing_date": "2032-11-09"}


@pytest.mark.parametrize("source", [
    "Filing 2032-11-09 को नहीं हुई।",
    "Filing 2032-11-09 तक होगी।",
    "Filing reference 2032-11-09 को logged हुई।",
    "दूसरे मामले का दाखिला date 9 November 2032 है।",
    "दाखिला date 9 November 2032 है। दाखिला date 11 November 2032 है।",
])
def test_bilingual_role_labels_still_require_affirmation_and_one_relevant_value(source):
    with pytest.raises(ReviewRequired):
        Policy.from_env().project(source, "legal", "filing-status")


def test_lexical_spans_keep_bilingual_source_offsets():
    text = "Clerk ने १३  को रिकॉर्ड दर्ज किया।"
    words = lexical_spans(text)
    assert tuple(word.term for word in words) == ("clerk", "ने", "को", "रिकॉर्ड", "दर्ज", "किया")
    assert all(text[word.start:word.end].casefold() == word.term for word in words)
