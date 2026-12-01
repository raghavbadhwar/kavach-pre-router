"""Compose task roles from independent lexical traits and typed source values."""

import re

from .evidence import TypedClause, bound_literal


MONTH = frozenset(("month", "माह", "महीने", "महीना"))
MONTHLY = frozenset(("monthly", "मासिक", "प्रतिमाह"))
REPEAT = frozenset(("per", "each", "every", "a", "प्रति", "हर", "की", "का"))
STANDARD_PERIOD = frozenset(("ordinary", "typical", "normal", "standard", "सामान्य", "औसत"))
EARNINGS = frozenset(("income", "salary", "pay", "payroll", "wage", "wages", "earnings", "compensation",
                       "वेतन", "आय", "आमदनी", "कमाई", "पगार", "तनख्वाह", "तनख़्वाह", "मजदूरी", "मज़दूरी"))
INFLOW = frozenset(("gets", "receives", "earns", "earned", "credits", "credited", "takes", "nets",
                    "paid", "hits", "lands", "deposited", "posted", "मिलता", "मिलती", "आता", "आते", "पाता", "जमा"))
DEBT = frozenset(("loan", "mortgage", "debt", "installment", "instalment", "installments", "instalments",
                  "repayment", "repayments", "payment", "payments", "refinancing", "debit", "debits", "emi",
                  "ऋण", "उधार", "कर्ज", "कर्ज़", "किस्त", "भुगतान", "ईएमआई"))
OUTFLOW = frozenset(("pay", "pays", "paid", "repay", "repays", "debit", "debited", "debits", "toward",
                     "amortize", "remit", "outflow", "कटते", "कटता", "कटती", "चुकाने", "चुकाता", "देना"))
CURRENT = frozenset(("present", "current", "currently", "existing", "outstanding", "old", "already", "standing",
                     "active", "ongoing", "continuing", "अभी", "चल", "मौजूदा", "चालू", "वर्तमान",
                     "पुराना", "पुराने", "पुरानी"))
PROPOSAL = frozenset(("offer", "offered", "quote", "quoted", "refinancing", "proposed", "requested", "request",
                      "new", "additional", "प्रस्ताव", "प्रस्तावित", "नई", "नयी", "नया", "नये", "नए", "अतिरिक्त"))
APPLICATION = frozenset(("application", "आवेदन", "अर्जी"))
DOCUMENT_RELATION = frozenset(("under", "per", "in", "within", "according", "pursuant", "on"))
OBLIGATION_FUTURE = frozenset(("will", "shall", "लगना", "देय", "लगेगी", "जाएगी", "जाएगा"))
DECLARED = frozenset(("is", "are", "was", "were", "totals", "equals", "comes", "added", "figure", "amount",
                      "amounts", "है", "हैं", "था", "दर्ज", "तय", "कुल", "राशि"))
PAY_MODIFIER = frozenset(("net", "gross", "salary", "wage", "wages", "take", "home", "वेतन", "शुद्ध"))
WAGE_DISBURSEMENT = re.compile(
    r"\b(?:employer|payroll department|payroll office)\s+(?:pays|sends|disburses)\b",
    re.IGNORECASE,
)

JUDICIAL = frozenset(("registry", "docket", "court", "tribunal", "रजिस्ट्री", "अदालत", "न्यायालय", "अधिकरण"))
PLEADING = frozenset(("petition", "filing", "appeal", "pleading", "submission", "motion", "application",
                      "याचिका", "प्रार्थनापत्र", "दाखिला", "अपील", "अर्जी"))
ENTERED = frozenset(("added", "received", "accepted", "lodged", "filed", "entered", "recorded", "registered",
                     "acknowledged", "stamped", "docketed", "दाखिल", "दायर", "स्वीकार", "प्राप्त", "दर्ज"))
PAST_HINDI = frozenset(("किया", "की", "गया", "गई", "हुआ", "हुई", "लिया", "थी", "था", "दी", "दिया",
                        "चढ़ाई", "चढ़ाया", "पहुंची", "पहुँची"))
FUTURE = frozenset(("will", "shall", "would", "expected", "planned", "targeted", "करेंगे", "करेगी", "करेगा",
                    "होगा", "होगी", "जाएगा", "जाएगी"))
RESPONSE = frozenset(("respond", "response", "answer", "reply", "objection", "objects", "respondent",
                       "उत्तर", "जवाब", "आपत्ति", "प्रत्युत्तर", "प्रतिवाद"))
LIMIT = frozenset(("deadline", "cutoff", "expiry", "expires", "due", "limit", "मोहलत", "अंतिम", "आखिरी",
                    "समयसीमा", "अवधि"))
FINAL = frozenset(("final", "latest", "last", "अंतिम", "आखिरी"))
DATE_NOUN = frozenset(("date", "day", "तारीख", "तिथि", "दिनांक", "दिन"))
OBLIGATION = frozenset(("must", "shall", "ordered", "requires", "required", "gave", "gives", "directs",
                         "directed", "allowed", "आदेश", "अनिवार्य", "होगा", "होगी", "चाहिए", "देनी", "देना"))
OPERATIVE_STATE = frozenset(("active", "operative", "current", "effective", "binding", "लागू", "प्रभावी"))
INSTRUMENT = frozenset(("order", "direction", "आदेश", "निर्देश"))
BOUND = frozenset(("by", "through", "before", "until", "तक"))
METADATA = frozenset(("identifier", "code", "number", "example", "training", "sample", "reference", "hypothetical",
                       "template", "envelope", "cover", "demo", "label", "illustration", "printed", "timestamp",
                       "rejected", "rejection", "नमूना", "उदाहरण", "पहचान", "लिफाफा", "संदर्भ", "अस्वीकृत"))
SIDE_ISSUE = frozenset(("because", "whereas", "although", "rather", "despite", "while", "which", "where", "who",
                        "whose", "compared", "versus", "unless", "except", "केवल", "बजाय"))
UNATTESTED_STATE = frozenset(("may", "might", "could", "assume", "assuming", "suppose", "tentatively",
                             "speculative", "failed", "withdrawn", "संभावित", "कल्पित", "मानकर", "मानें"))
DEONTIC_CHANGE = frozenset(("extend", "extension", "extended", "stay", "stayed", "postponed", "extendable",
                            "waiver", "waived", "स्थगित", "बढ़ाने", "बढ़ाई", "छूट"))
ASCII_WORD = re.compile(r"[a-z]", re.IGNORECASE)
OTHER_INCOME_MEASURE = re.compile(
    r"\b(?:income|salary|wages?|payroll)\s+(?:tax(?:es)?|fees?|deductions?|levy|refund|arrears)\b"
    r"|(?:income|salary|payroll|आय|वेतन|तनख़?्वाह|मज़?दूरी)\s+(?:पर\s+)?(?:कर|शुल्क|कटौती)(?![\w\u0900-\u0963])"
    r"|(?:आय|वेतन|तनख़?्वाह|मज़?दूरी)\s+(?:पर\s+)?(?:tax(?:es)?|fees?|deductions?)\b",
    re.IGNORECASE,
)
_FILING_SUBJECT = r"(?:(?:the|इसका|यह)\s+)?(?:filing|दाखिला|प्रस्तुति)"
_FILING_PAST_EN = r"(?:occurred|was (?:completed|registered)|took place)"
_FILING_PAST_HI = r"(?:हुआ|हुई|हो गई)"
_AFFIRMED_FILING_EVENT = re.compile(
    rf"{_FILING_SUBJECT}\s+{_FILING_PAST_EN}\s+(?:on\s+)?\x02"
    rf"|(?:on\s+)?\x02\s*,?\s+{_FILING_SUBJECT}\s+{_FILING_PAST_EN}"
    rf"|{_FILING_SUBJECT}\s+\x02\s+(?:को\s+)?{_FILING_PAST_HI}"
    rf"|\x02\s+को\s+{_FILING_SUBJECT}\s+{_FILING_PAST_HI}",
    re.IGNORECASE,
)


def _banking_role(
    terms: set[str], *, labeled: bool, wage_source: bool, other_income_measure: bool, application_document: bool,
) -> str | None:
    cadence = bool(terms & MONTHLY or terms & MONTH and terms & (REPEAT | STANDARD_PERIOD))
    if not cadence:
        return None
    roles = []
    income = terms & EARNINGS
    if (income and not other_income_measure and (income != {"pay"} or terms & PAY_MODIFIER)
            and (labeled or wage_source or terms & (INFLOW | DECLARED))):
        roles.append("monthly_income")
    if terms & DEBT and (labeled or terms & (OUTFLOW | DECLARED)):
        # A filed application can describe a future debit. A modifier of the
        # application does not turn that proposed obligation into existing debt.
        application_debit = bool(application_document and terms & OBLIGATION_FUTURE)
        if terms & CURRENT and not application_debit:
            roles.append("existing_payment")
        if terms & PROPOSAL or application_debit:
            roles.append("proposed_payment")
    return roles[0] if len(roles) == 1 else None


def _legal_role(terms: set[str]) -> str | None:
    entered = terms & ENTERED
    complete = bool(entered) and (any(ASCII_WORD.match(term) for term in entered) or bool(terms & PAST_HINDI))
    filing = bool(complete and terms & JUDICIAL and terms & PLEADING and not terms & FUTURE)
    limits = bool(terms & LIMIT or terms & FINAL and terms & DATE_NOUN)
    authority = bool(terms & JUDICIAL or terms & OPERATIVE_STATE and terms & INSTRUMENT)
    due = bool(terms & RESPONSE and (limits or authority and terms & OBLIGATION and terms & BOUND))
    if filing == due or terms & DEONTIC_CHANGE:
        return None
    return "filing_date" if filing else "deadline_date"


def bind_concepts(segment: str, domain: str, literal: re.Pattern) -> tuple[str, TypedClause] | None:
    """Require one nearby scalar and one role rather than projecting on vocabulary alone."""
    clause = bound_literal(segment, literal)
    if clause is None or not 2 <= len(clause.words) <= 32:
        return None
    if any(word.term in METADATA or word.term in SIDE_ISSUE for word in clause.words):
        return None
    # Only the words nearest the scalar supply a positive role. Metadata and
    # subordinate clauses are still checked across the entire source clause.
    leading = [word for word in clause.words if word.end <= clause.literal.start()]
    trailing = [word for word in clause.words if word.start >= clause.literal.end()]
    terms = {word.term.removesuffix("'s").removesuffix("’s") for word in (*leading[-14:], *trailing[:14])}
    if terms & UNATTESTED_STATE:
        return None
    if domain == "banking":
        if not (clause.literal["currency_in"] or clause.literal["currency_out"]):
            return None
        role = _banking_role(
            terms, labeled=clause.before.rstrip().endswith((":", "=", "：")),
            wage_source=bool(WAGE_DISBURSEMENT.search(clause.before)),
            other_income_measure=bool(OTHER_INCOME_MEASURE.search(segment)),
            application_document=bool(
                terms & APPLICATION or leading and leading[0].term in DOCUMENT_RELATION
                and any(word.term in APPLICATION for word in leading[:7])
            ),
        )
    else:
        role = _legal_role(terms)
        if role is None and _AFFIRMED_FILING_EVENT.fullmatch(clause.before + "\x02" + clause.after):
            role = "filing_date"
    return (role, clause) if role else None
