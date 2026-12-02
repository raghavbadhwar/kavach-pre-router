import pytest

from kavach_prerouter.errors import GatewayError
from kavach_prerouter.security import TOKEN, Scope, Vault
from kavach_prerouter.structural_packs import calendar_spans, protected_field, required_values, validated_value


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
    ("Account number: 00147-630984-25; update tomorrow.", {"00147-630984-25"}),
    ("Bank account number 06783-219653 must be compared locally.", {"06783-219653"}),
    ("PAN: FQVPD8357N. Hold the paper copy.", {"FQVPD8357N"}),
    ("स्थायी खाता संख्या fqvpd8357n दर्ज है।", {"fqvpd8357n"}),
    ("PAN on the revised control sheet: FQVPD 8357 N. The review is complete.", {"FQVPD 8357 N"}),
    ("पर्ची में PAN FQVPD-8357-N लिखा है। नया फ़ॉर्म आएगा।", {"FQVPD-8357-N"}),
    ("खाता संख्या 0003 2796 1309 है।", {"0003 2796 1309"}),
    ("नये फ़ॉर्म में lab record code LAB-725 395 लिखा है।", {"LAB-725 395"}),
    ("Payroll ID is PAY 842 651. Review after lunch.", {"PAY 842 651"}),
    ("Member ID: HPM 548 649 720.", {"HPM 548 649 720"}),
    ("IFSC: QZXY0481637; verify the printed scan.", {"QZXY0481637"}),
    ("कर्मचारी आईडी : ID-20365।", {"ID-20365"}),
    ('On the transfer, the beneficiary was entered as "Avenne Dirrow". Leave the rate unchanged.', {"Avenne Dirrow"}),
    ("Account signatory\r\n\tEvanne Slatewing\r\nBatch: QTEST-5364", {"Evanne Slatewing"}),
    ("Applicant recorded as → Liora Zepham. The interview went well.", {"Liora Zepham"}),
    ("The patient shown as [नरिलो सेवान] / Check again in two days.", {"नरिलो सेवान"}),
    ("The client goes by Jessa Colven on the file. Review reference TSK-8841.", {"Jessa Colven"}),
    ("The patient uses the name Perren Dovens when calling.", {"Perren Dovens"}),
    ("राशि पाने वाला व्यक्ति — धिरव नवेल\nसमीक्षा नोट तैयार है।", {"धिरव नवेल"}),
    ("खाते के धारक = Selva Jarwell | नई प्रति भेजी गई।", {"Selva Jarwell"}),
    ("पर्ची में मरीज़ का नाम «लिरिव सोमात» दर्ज है।", {"लिरिव सोमात"}),
    ("स्टाफ सदस्य का नाम : निविर केलात\nशिफ्ट कल शुरू होगी।", {"निविर केलात"}),
    ("कार्डधारक इस बातचीत में आलेव विरुद नाम इस्तेमाल करते हैं।", {"आलेव विरुद"}),
    ("कर्मचारी ने अपना प्रचलित नाम सोविर मलान बताया।", {"सोविर मलान"}),
    ("Customer name: Jessa D’Avenne\r\nService fee: ₹540", {"Jessa D’Avenne"}),
    ("Client name: Elver Dirrow\nQueue reference: TS-1234", {"Elver Dirrow"}),
    ("ग्राहक का नाम आरिल नसेव दर्ज है।", {"आरिल नसेव"}),
])
def test_explicit_assignments_capture_complete_raw_values(text, values):
    assert required_values(text) == values


@pytest.mark.parametrize("text", [
    "Employee ID is HR-8209 4432.",
    "Bank account number is 2345.",
    "Bank account number 00120  0894561 must be removed.",
    "Bank account number: TAX-0294.",
    "Account number: 78B4??109\nDocument scan incomplete.",
    "Bank account number: 01634--729110.",
    "Bank account number 06783-219653? against the incomplete copy.",
    "PAN: FQVP?8357N. It could not be read.",
    "Permanent account number: FQVXD8357N.",
    "PAN: FQVPD8357N?\nThe scan has a stray mark.",
    "सूची में PAN FQ?PD-8357-N लिखा है।",
    "लैब रिकॉर्ड कोड LAB-4Q?? है।",
    "फ़ॉर्म पर कर्मचारी आईडी EMP-4Z?5 लिखी है।",
    "Employee ID: EMP-741?0.",
    "IFSC: QZRY1481637.",
    "Employee ID: EMP-2963\nPayroll ID: PAY-95?\nSee the original receipt.",
    "Taxpayer ID is TIN-SYN 31234.",
    "करदाता पहचान संख्या TEMP-725 अगर दर्ज है।",
    "मेडिकल रिकॉर्ड संख्या MRN-१२९८ है।",
    "कर्मचारी का पता बाग़ की सड़क है।",
    'Person alias is "Harborfen.',
    "Person alias is Blue Willow.",
    "Patient name is I. Reedfen.",
    "Applicant recorded as ->",
    "The patient shown as [नरिलो सेवान.",
    'The beneficiary was entered as "Avenne Dirrow"tail.',
    "The client goes by Jessa Colven sometimes.",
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
    "An account signatory can confirm the appointment.",
    "Payroll contact\n  Batch: TSK-8841",
    "The beneficiary is required to keep the new account.",
    "Our helpdesk uses the name DeskBridge in its training materials.",
    "The patient uses the name field for account verification.",
    "The client goes by the standard enrollment procedure.",
    "The pan is cast iron. It is part of the equipment inventory.",
    "PAN is required for any validated invoice.",
    "Payroll ID is optional in this training template. Job label PAY-95?",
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


@pytest.mark.parametrize(("alias", "kind", "source"), [
    ("pan", "permanent_account_number", "fqvpd8357n"),
    ("account_number", "bank_account_number", "012-319841-23"),
    ("ifsc", "ifsc_code", "qzxy0481637"),
    ("client_name", "customer_name", "Wasrin D’Averyn"),
    ("health_plan_member_id", "member_id", "HPM-896X-41275"),
])
def test_structured_aliases_map_to_supported_canonical_types(alias, kind, source):
    assert protected_field(alias) == kind
    assert validated_value(source, kind) == source


@pytest.mark.parametrize("account", ["00147-630984-25", "00147 630984 25", "00147\u00a0630984\u00a025"])
def test_grouped_account_masks_all_digits_and_restores_exact_separators(tmp_path, account):
    vault = Vault(tmp_path / "account.sqlite", b"A" * 32)
    scope = Scope("fictional", "banking", "session")
    source = f"Bank account number: {account}; duplicate {account}. IFSC: QZXY0481637. Queue reference: WZ-321."
    masked = vault.mask(scope, source)
    assert masked.count("<KAVACH_") == 3 and masked.endswith("Queue reference: WZ-321.")
    assert account not in masked and "630984" not in masked and "QZXY0481637" not in masked
    assert vault.restore(scope, masked) == source


@pytest.mark.parametrize(("declaration", "alternate", "public"), [
    ("PAN: FQVPD 8357 N", "fqvpd-8357-n", "RFQVPD-8357-N7"),
    ("Account number: 000327961309", "0003-2796-1309", "90003-2796-13093"),
    ("Payroll ID: PAY-842651", "PAY 842 651", "PAY 842 652"),
    ("Member ID: HPM 548 649 720", "HPM-548649720", "AHPM-548649720-Z"),
])
def test_alternate_id_presentations_preserve_boundaries_and_exact_restore(tmp_path, declaration, alternate, public):
    vault = Vault(tmp_path / "alternates.sqlite", b"A" * 32)
    scope = Scope("fictional", "format", "session")
    source = f"{declaration}. Printed as {alternate}. Public batch {public}."
    masked = vault.mask(scope, source)
    assert masked.count("<KAVACH_") == 2 and f"Printed as {alternate}" not in masked
    assert masked.endswith(f"Public batch {public}.")
    assert vault.restore(scope, masked) == source


@pytest.mark.parametrize(("text", "expected"), [
    ("The interview was moved to Wednesday.", {"Wednesday"}),
    ("The meeting has been postponed until Wednesday. Call again later.", {"Wednesday"}),
    ("Reporting month is Wednesday.", set()),
    ("Applicant name: Wednesday.", set()),
    ("The visit moved to Wednesday's office.", set()),
])
def test_weekday_exclusion_requires_an_explicit_scheduling_clause(text, expected):
    assert {text[start:end] for start, end in calendar_spans(text)} == expected


def test_explicit_role_name_is_reversible_and_scheduled_weekday_retained(tmp_path):
    vault = Vault(tmp_path / "calendar.sqlite", b"W" * 32)
    scope = Scope("fictional", "calendar", "session")
    public = " The interview was moved to Wednesday."
    source = "Applicant recorded as -> Liora Zepham." + public
    protected = vault.mask(scope, source)
    assert protected.endswith(public) and "Liora" not in protected and "Zepham" not in protected
    assert vault.restore(scope, protected) == source
    assert "Wednesday" not in vault.mask(scope, "Applicant name: Wednesday.")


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
