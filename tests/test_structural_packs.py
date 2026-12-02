import pytest

from kavach_prerouter.errors import GatewayError
from kavach_prerouter.security import TOKEN, Scope, Vault
from kavach_prerouter.structural_packs import (
    MAX_PROTECTED_SPANS,
    PACK_VERSIONS,
    exact_spans,
    operational_name_spans,
    protected_field,
    required_values,
    validated_value,
)


@pytest.mark.parametrize(("field", "label", "document"), [
    ("lab_record_code", "lab_record_code", "Lab record code: LAB-2CF81."),
    ("lab_record_code", "प्रयोगशाला रिकॉर्ड कोड", "प्रयोगशाला रिकॉर्ड कोड：LAB-2CF81।"),
    ("lab_record_code", "lab record कोड", "- **Lab record कोड:** LAB-2CF81;"),
    ("member_id", "सदस्य आईडी", "सदस्य आईडी = «LAB-2CF81» के लिए।"),
    ("member_id", "member आईडी", '`member आईडी`: "LAB-2CF81".'),
    ("member_id", "health_plan_member_id", '{"health_plan_member_id":"LAB-2CF81"}'),
    ("employee_id", "कर्मचारी आईडी", "कर्मचारी आईडी: LAB-2CF81, काम की सूचना।"),
    ("employee_id", "employee आईडी", "Employee आईडी: LAB-2CF81"),
    ("employee_id", "employee_id", "| **Employee ID** | LAB-2CF81 |"),
    ("payroll_id", "वेतन आईडी", "वेतन आईडी: LAB-2CF81"),
    ("payroll_id", "payroll आईडी", '{"Payroll आईडी":"LAB-2CF81"}'),
    ("patient_id", "रोगी आईडी", "रोगी आईडी：LAB-2CF81।"),
    ("patient_id", "patient आईडी", "Patient आईडी: LAB-2CF81. Follow-up: 7 days."),
    ("medical_record_number", "medical_record_number", "| MRN | LAB-2CF81 |"),
    ("health_claim_id", "स्वास्थ्य बीमा दावा आईडी", 'स्वास्थ्य बीमा दावा आईडी = "LAB-2CF81"।'),
    ("employee_pension_id", "universal_account_number", '{"UAN":"LAB-2CF81"}'),
    ("employee_insurance_id", "esic बीमा नंबर", "ESIC बीमा नंबर: LAB-2CF81."),
])
def test_supported_declarations_retain_the_exact_id(field, label, document):
    assert protected_field(label) == field
    assert required_values(document) == {"LAB-2CF81"}
    assert required_values("Nearby unrelated reference LAB-2CF82.") == set()


@pytest.mark.parametrize("source", [
    "Member ID:",
    "Employee ID: EMP",
    "Employee ID: EMP-03 17",
    "Employee ID: EMP-0317]tail",
    "Payroll ID: PAY-0321-",
    "Lab record code: LAB-9988¥S",
    "Lab record code: LAB-१२३४",
    'Member ID: "MEM-0317',
    'Member ID: "MEM-0317"tail',
])
def test_invalid_or_incomplete_declarations_fail_closed(source):
    with pytest.raises(GatewayError) as caught:
        required_values(source)
    assert (caught.value.status, caught.value.code) == (422, "unverified_protected_value")


def test_case_sensitive_values_and_pack_versions():
    assert PACK_VERSIONS == {"common": 5, "india-financial": 5, "healthcare": 6, "employee": 6}
    assert protected_field("  EMPLOYEE_ID  ") == "employee_id"
    assert protected_field("neutral_employee_id") is None
    assert protected_field("claim_id") is None
    assert protected_field("patient_visit_id") is None
    assert validated_value("Ab.001_LAB/02") == "Ab.001_LAB/02"
    for value in (" LAB-1234", "LAB-1234 ", 1234, "A" * 49):
        with pytest.raises(GatewayError, match="unverified_protected_value"):
            validated_value(value)


def test_vault_covers_complete_declared_repeated_and_bound_values(tmp_path):
    vault = Vault(tmp_path / "vault.db", b"K" * 32)
    scope = Scope("hospital", "case", "entry")
    original = "Lab record code: LAB-2CF81; copied as LAB-2CF81. Neutral LAB-2CF82. Other private EMP-0317."
    protected = vault.mask(scope, original, required_values={"EMP-0317"})
    assert protected.count("<KAVACH_") == 3
    visible = TOKEN.sub("", protected)
    assert all(value not in visible for value in ("LAB-2CF81", "2CF81", "EMP-0317", "0317"))
    assert "LAB-2CF82" in protected
    assert vault.restore(scope, protected) == original
    assert vault.mask(scope, original, required_values={"EMP-0317"}) == protected


def test_overlapping_ranges_reduce_to_one_exact_reversible_value(tmp_path):
    vault = Vault(tmp_path / "vault.db", b"M" * 32)
    scope = Scope("office", "case", "entry")
    source = "A-018-K9"
    transformed = vault.mask(scope, source, required_values={"A-018", "018-K9"})
    assert transformed.startswith("<KAVACH_") and transformed.count("<KAVACH_") == 1
    assert vault.restore(scope, transformed) == source


def test_repeated_protection_work_is_bounded():
    with pytest.raises(GatewayError, match="too_many_protected_values"):
        exact_spans("A" * (MAX_PROTECTED_SPANS + 4), {"AAAA"})


def test_calendar_month_exception_is_local_to_typed_fields(tmp_path):
    vault = Vault(tmp_path / "vault.db", b"C" * 32)
    scope = Scope("clinic", "renewal", "visit")
    source = ("Renewal month November. The billing month is October. "
              "Person name: November. April Andrews has sent the renewal.")
    masked = vault.mask(scope, source)
    assert masked.startswith("Renewal month November. The billing month is October.")
    assert "Person name: November" not in masked and "April Andrews" not in masked
    assert vault.restore(scope, masked) == source
    assert "November" not in vault.mask(scope, "Renewal month November.", required_values={"November"})
    assert "November" not in vault.mask(scope, "Renewal month\n\nNovember.")
    assert "November" not in vault.mask(scope, "Patient renewal month November.")



def test_named_month_assignments_preserve_dates_without_exempting_private_fields(tmp_path):
    vault = Vault(tmp_path / "vault.db", b"T" * 32)
    scope = Scope("office", "audit", "calendar")
    visible = "Review month: October. Archive month is December."
    source = visible + " Birth month: November. Person name: October Jones."
    masked = vault.mask(scope, source)
    assert masked.startswith(visible)
    assert "November" not in masked and "October Jones" not in masked
    assert "December" not in vault.mask(scope, "Borrower month: December.")
    assert vault.restore(scope, masked) == source


@pytest.mark.parametrize("source", [
    "Run month: July 2046. Batch code RQ-3312 retained.",
    "Archive month is November 2034\r\nThe reconciliation is complete.",
])
def test_typed_month_with_year_remains_visible(tmp_path, source):
    vault = Vault(tmp_path / "calendar.db", b"Y" * 32)
    scope = Scope("office", "audit", "calendar")
    assert vault.mask(scope, source) == source
    assert "November" not in vault.mask(scope, "Borrower month: November 2034.")
    assert "November" not in vault.mask(scope, "Archive month: November 2034.", required_values={"November"})


@pytest.mark.parametrize(("source", "expected"), [
    ("  Tax reconciliation | Status: queued.", {"Tax"}),
    ("Review row complete.\r\nLedger status：in progress", {"Ledger"}),
    ("Tax reconciliation is underway. Ledger status will be checked.", set()),
    ("The ledger status: private context.", set()),
    ("Customer name: Ledger Stormfen.", set()),
])
def test_operational_exceptions_require_a_literal_field_delimiter_at_line_start(source, expected):
    assert {source[start:end] for start, end in operational_name_spans(source)} == expected


def test_bound_name_has_priority_over_public_header_exception(tmp_path):
    vault = Vault(tmp_path / "labels.db", b"L" * 32)
    scope = Scope("team", "ledger", "review")
    header = "Tax reconciliation | pending review.\nLedger status: reviewed."
    assert vault.mask(scope, header) == header
    source = header + "\nCustomer name: Ledger\nClient name: Tax"
    masked = vault.mask(scope, source)
    assert "Tax" not in masked and "Ledger" not in masked
    assert vault.restore(scope, masked) == source
