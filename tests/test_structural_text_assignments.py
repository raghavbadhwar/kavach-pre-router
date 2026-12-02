import pytest

from kavach_prerouter.errors import GatewayError
from kavach_prerouter.security import TOKEN, Scope, Vault
from kavach_prerouter.structural_packs import protected_field, required_values, validated_value


@pytest.mark.parametrize(("text", "values"), [
    ("Taxpayer ID on this source invoice is TAX-SYNT-763195. Payment posts tomorrow.", {"TAX-SYNT-763195"}),
    ("The employee identification number is HR-WARE-2302759; return address is unchanged.", {"HR-WARE-2302759"}),
    ("Bank account number 001200894561 must be removed from the export.", {"001200894561"}),
    ("पर्ची पर बैंक खाता नंबर 00928374651 दर्ज है। प्रक्रिया कल शुरू होगी।", {"00928374651"}),
    ("मेडिकल रिकॉर्ड संख्या MX-SYN-322409 है।", {"MX-SYN-322409"}),
    ("कार्यालय सूची में कर्मचारी पहचान संख्या SAMP-74-A है।", {"SAMP-74-A"}),
    ("रोगी का नाम रेवा तरंगपर्ण है। रिपोर्ट शाम को मिलेगी।", {"रेवा तरंगपर्ण"}),
    ("The taxpayer name is Alba Overmere. The report is one page.", {"Alba Overmere"}),
    ("In the form, Alba Overmere uses the alias Violetmere. Violetmere called.", {"Alba Overmere", "Violetmere"}),
    ("Alba Overmere uses the name Violetmere at the desk.", {"Alba Overmere", "Violetmere"}),
    ('Alba Overmere uses the alias "Blue Willow" for reconciliation.', {"Alba Overmere", "Blue Willow"}),
    ("सूरज छायापंख uses the alias Quartzfen. Quartzfen called.", {"सूरज छायापंख", "Quartzfen"}),
    ("Alba Overmere का alias तरंगिका है।", {"Alba Overmere", "तरंगिका"}),
    ("पर्ची में उसका उपनाम तरंगिका है।", {"तरंगिका"}),
    ('| **Employee ID** | "HR-3201" |', {"HR-3201"}),
    ("Bank account number: 000193847562.", {"000193847562"}),
    ("कर्मचारी आईडी : ID-20365।", {"ID-20365"}),
])
def test_explicit_assignments_capture_complete_raw_values(text, values):
    assert required_values(text) == values


@pytest.mark.parametrize("text", [
    "Employee ID is HR-8209 4432.",
    "Bank account number is 2345.",
    "Bank account number 00120 0894561 must be removed.",
    "Bank account number: TAX-0294.",
    "Taxpayer ID is TIN-SYN 31234.",
    "करदाता पहचान संख्या TEMP-725 अगर दर्ज है।",
    "मेडिकल रिकॉर्ड संख्या MRN-१२९८ है।",
    "कर्मचारी का पता बाग़ की सड़क है।",
    'Person alias is "Harborfen.',
    "Person alias is Blue Willow.",
    "Patient name is I. Reedfen.",
])
def test_explicit_ambiguous_assignments_fail_closed(text):
    with pytest.raises(GatewayError, match="unverified_protected_value"):
        required_values(text)


@pytest.mark.parametrize("text", [
    "Employee ID is required on each approved invoice.",
    "The tax identification number is a required field.",
    "Bank account numbers are optional in this report maintained by the tax team.",
    "BANK-510 is the maintenance ticket for the training branch.",
    "Use TICKET-78314 for the batch job. It opens on Friday.",
    "PAYROLL-651 फ़ाइल स्थानांतरण का टिकट है।",
    "An internal shell uses the alias xref in diagnostics.",
    "Isha Redgrove arrived for a meeting.",
])
def test_operational_controls_do_not_create_assignments(text):
    assert required_values(text) == frozenset()


def test_new_typed_fields_preserve_exact_values_and_reject_invalid_shapes():
    kind = protected_field("bank_account_number")
    assert validated_value("001302789654", kind) == "001302789654"
    taxpayer = protected_field("taxpayer_id")
    assert validated_value("TAX-WAVE-86013", taxpayer) == "TAX-WAVE-86013"
    with pytest.raises(GatewayError, match="unverified_protected_value"):
        validated_value("NAME-ONLY", taxpayer)


def test_bound_assignments_repeat_and_roundtrip_without_masking_task_facts(tmp_path):
    vault = Vault(tmp_path / "vault.sqlite", b"Q" * 32)
    scope = Scope("fictional", "assignment", "session")
    source = ("Employee ID is HR-QL-61425. Previous authorization used HR-QL-61425.\n"
              "करदाता पहचान संख्या TAX-TRN-47113 दर्ज है। Operational ticket BATCH-269 stays open. "
              "Alba Overmere uses the alias Violetmere at the desk. Violetmere called. Complete in two business days.")
    protected = vault.mask(scope, source)
    released = TOKEN.sub("", protected)
    assert not any(piece in released for piece in ("HR-QL", "61425", "TAX-TRN", "47113", "Violetmere", "Overmere"))
    assert all(fact in released for fact in ("BATCH-269", "at the desk", "two business days"))
    assert vault.restore(scope, protected) == source
