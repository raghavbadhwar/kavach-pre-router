"""Locate typed values bound to an operative personal appointment."""

from dataclasses import dataclass, field
import re


# These tokens are generated locally after typed literal matching. They are
# forbidden as input characters by the policy's control-character check.
DAY, CLOCK, LENGTH = "\x02", "\x03", "\x04"
EVENT_NAME = r"(?:appointment|consultation|visit|reservation|session|meeting|slot|मुलाकात|अपॉइंटमेंट|भेंट|परामर्श|सत्र|वार्ता|बैठक|कार्यक्रम)"
_CONFIRMED = r"(?:confirmed|agreed|scheduled|fixed|assigned|current)"
SUBJECT = rf"(?:(?:the|my|our|your|this|actual|{_CONFIRMED}|यह|इस|मेरी|मेरा|हमारी|तय)\s+){{0,3}}{EVENT_NAME}"
_SOURCE_EN = (
    r"(?:confirmed|verified|signed|issued|approved|accepted|current|final)\s+"
    r"(?:appointment\s+)?(?:calendar|booking|agenda|confirmation|timetable|schedule|"
    r"invitation|notice|record|reservation)"
)
_SOURCE_HI = (
    r"(?:पुष्ट|पक्की|पक्का|सत्यापित|अंतिम|हस्ताक्षरित|स्वीकृत)\s+"
    r"(?:समय[- ]सारणी|कार्यक्रम|बुकिंग|प्रविष्टि|नियुक्ति[- ]पत्र|सूचना|पर्ची)"
)
_WORD = r"[^\W\d_][^\W\d_\u0900-\u097f]*|[\u0900-\u097f]+"
_NAME = rf"(?:{_WORD})(?:\s+(?:{_WORD})){{0,3}}?"
_ENCOUNTER = (
    rf"(?:{SUBJECT}(?:\s+with\s+{_NAME}|\s+(?:on|in|from)\s+the\s+{_SOURCE_EN})?"
    rf"|{_NAME}\s+के\s+साथ\s+{SUBJECT})"
)
_VENUE = rf"(?:\s*,\s*(?:at|in)\s+(?:the\s+)?(?:(?:{_WORD})\s+){{0,4}}(?:clinic|office|centre|center|site|studio|hall))?"
_STARTS_EN = r"(?:(?:will\s+)?(?:get(?:s)?\s+under\s?way|take(?:s)?\s+place)|(?:will\s+)?(?:starts?|begins?|commences?))"
_EN_STATE = rf"(?:is(?:\s+(?:confirmed|booked|scheduled|set|fixed|arranged|agreed))?|confirmed|booked|scheduled|set|{_STARTS_EN})"
_STARTS_HI = r"(?:शुरू|आरंभ|प्रारंभ)\s+(?:होगी|होगा|है|होती है|होता है|करेंगे)"
_HI_STATE = rf"(?:(?:तय|निश्चित|निर्धारित|पक्की|पक्का)\s+(?:है|हुई|हुआ)|{_STARTS_HI}|(?:होगी|होगा|है))"
_MIXED_START = r"(?:start|begin|commence)\s+(?:होगी|होगा|है|होती है|होता है)"
_AT_CLOCK = rf"(?:(?:at|from|को|पर)\s+)?{CLOCK}(?:\s+(?:local time|बजे|को|पर))?"
_ON_DAY = rf"(?:(?:on|for)\s+)?{DAY}(?:\s+को)?"
_DATE_AND_TIME = rf"{_ON_DAY}(?:\s*,\s*|\s+|(?<={DAY})[Tt](?={CLOCK})){_AT_CLOCK}"
_TIME_AND_DATE = rf"{_AT_CLOCK}\s+(?:on|को)\s+{DAY}(?:\s+को)?"
_DATE_INTRO = rf"(?:on\s+{DAY}\s*,?|{DAY}\s+को)"
_AFFIRMED_STATE = rf"(?:{_EN_STATE}|{_HI_STATE}|{_MIXED_START})"
_START_VERB = rf"(?:{_STARTS_EN}|{_STARTS_HI}|{_MIXED_START})"
_START_CLOCK = rf"(?:{_START_VERB}\s+{_AT_CLOCK}|{_AT_CLOCK}\s+{_START_VERB})"
_LENGTH = (
    rf"(?:\s*,?\s+(?:(?:and\s+)?(?:(?:the\s+)?session\s+)?(?:lasts?|runs?)\s+(?:for\s+)?"
    rf"|for\s+(?:a\s+duration\s+of\s+)?|की\s+अवधि\s+){LENGTH}(?:\s+है)?"
    rf"|\s+with\s+(?:a\s+)?{LENGTH}\s+duration)?"
)
_AFFIRMED_SOURCE = re.compile(
    rf"^(?:(?:according\s+to|per|as\s+(?:noted|stated|confirmed)\s+in)\s+(?:the\s+)?{_SOURCE_EN}\s*[,–—:]"
    rf"|(?:the\s+)?{_SOURCE_EN}\s*(?::|\s(?:confirms?|records?|sets?|lists?|shows?|places?|schedules?)"
    rf"(?:\s+that)?)|{_SOURCE_HI}\s*(?::|,|\s(?:में|के\s+अनुसार))"
    rf"|{SUBJECT}\s+की\s+{_SOURCE_HI}\s+के\s+अनुसार"
    rf"|(?:booking|schedule|agenda)\s+final\s+है\s+और)\s+",
    re.IGNORECASE,
)
_AUTHENTICATED_EVENT = re.compile(
    rf"(?:"
    rf"{_ENCOUNTER}\s+{_AFFIRMED_STATE}\s+(?:{_DATE_AND_TIME}|{_TIME_AND_DATE})"
    rf"|{_DATE_INTRO}\s+{SUBJECT}\s+{_START_CLOCK}"
    rf"|{_AT_CLOCK}\s*,?\s+{SUBJECT}\s+{_ON_DAY}\s+{_START_VERB}"
    rf"|{_TIME_AND_DATE}\s*,?\s+{SUBJECT}\s+{_AFFIRMED_STATE}"
    rf"|{_DATE_AND_TIME}\s*,?\s+{SUBJECT}\s+{_AFFIRMED_STATE}"
    rf"|{_DATE_AND_TIME}\s+is\s+{SUBJECT}(?:\s+slot)?"
    rf"|{_ON_DAY}\s+की\s+{SUBJECT}\s+(?:{_EN_STATE}|{_HI_STATE})\s+{_AT_CLOCK}"
    rf"|{SUBJECT}\s+(?:की\s+)?{_DATE_AND_TIME}\s+{_AFFIRMED_STATE}"
    rf"|{SUBJECT}\s*(?:[:=–—])\s*{_DATE_AND_TIME}"
    rf"|{SUBJECT}\s+{_DATE_AND_TIME}"
    rf"){_LENGTH}{_VENUE}",
    re.IGNORECASE,
)
_EVENT_LENGTH = re.compile(
    rf"(?:{SUBJECT}\s+(?:(?:will\s+)?(?:lasts?|runs?|takes?)(?:\s+for)?|"
    rf"(?:has\s+a\s+)?(?:length|duration)\s+(?:is|of))\s+{LENGTH}"
    rf"|{SUBJECT}\s+{LENGTH}\s+(?:चलेगी|चलेगा)"
    rf"|{SUBJECT}\s+(?:की\s+अवधि|के\s+लिए)\s+{LENGTH}\s+"
    rf"(?:(?:तय|निश्चित|आरक्षित|निर्धारित)\s+)?(?:है|हैं)"
    rf"|{SUBJECT}\s+(?:takes?\s+up|uses?|occupies)\s+(?:an?\s+)?{LENGTH}\s+(?:block|slot)"
    rf"\s+(?:on|in)\s+the\s+(?:agenda|calendar|timetable|schedule)"
    rf"|{SUBJECT}\s+के\s+लिए\s+(?:कैलेंडर|calendar|कार्यक्रम|agenda)\s+(?:पर|में)\s+(?:पूरा\s+)?{LENGTH}\s+"
    rf"(?:खाली\s+रखे\s+गए\s+हैं|का\s+(?:block|slot)\s+(?:रखा|आरक्षित)\s+है)"
    rf"|(?:the\s+)?(?:duration|length)\s+(?:of|for)\s+{SUBJECT}\s+(?:is|equals)\s+{LENGTH}"
    rf"|for\s+{SUBJECT}\s*,\s*{LENGTH}\s+(?:have\s+been|are|were)\s+(?:allocated|reserved|booked)"
    rf"|{LENGTH}\s+(?:have\s+been|are|were)\s+(?:allocated|reserved|booked)\s+for\s+{SUBJECT}"
    rf"|(?:the\s+)?(?:office|clinic)\s+allocated\s+(?:an?\s+)?{LENGTH}\s+slot"
    rf"|(?:the\s+)?slot\s+is\s+reserved\s+for\s+{LENGTH}"
    rf"|{SUBJECT}\s+is\s+{LENGTH}\s+(?:long|in\s+(?:duration|length))"
    rf"|{SUBJECT}\s+{LENGTH}\s+(?:का|की|के|लंबा|लंबी|लम्बा|लम्बी)\s+(?:है|हैं)"
    rf"|{LENGTH}\s+(?:is|was)\s+(?:the\s+)?(?:duration|length)\s+(?:of|for)\s+{SUBJECT})",
    re.IGNORECASE,
)
_CURRENT_RECORD = re.compile(
    r"(?:the\s+)?(?:clerk|coordinator|organis[ez]er|record\s+(?:owner|keeper))\s+"
    r"(?:has\s+)?(?:marked|confirmed|approved|verified)\s+(?:this|the)\s+"
    r"(?:appointment\s+)?(?:entry|record|booking|reservation)\s+(?:as\s+)?(?:current|confirmed|final|operative)"
    r"|(?:लिपिक|आयोजक|अभिलेख\s+के\s+स्वामी)\s+ने\s+(?:इस|यह)\s+"
    r"(?:प्रविष्टि|अभिलेख|बुकिंग)\s+को\s+(?:वर्तमान|पुष्ट|स्वीकृत)\s+(?:बताया|चिह्नित\s+किया|माना)(?:\s+है)?",
    re.IGNORECASE,
)
_ALLOCATION_DIRECTIVE = re.compile(
    rf"(?:allow|reserve|allocate|set\s+aside)\s+{LENGTH}\s+for\s+{SUBJECT}", re.IGNORECASE,
)
_ALLOCATION_CUE = re.compile(r"^(?:allow|reserve|allocate|set\s+aside)\s+(?=[0-9])", re.IGNORECASE)
_DURATION_LABEL = re.compile(
    r"^(?:(?:the\s+)?(?:(?:total|confirmed|planned|scheduled|allocated)\s+)?duration(?:\s+minutes)?"
    r"|(?:कुल|निर्धारित|तय)\s+(?:समय|अवधि)|अवधि|समयावधि)(?=[\s:=])",
    re.IGNORECASE,
)
_STANDALONE_LENGTH = re.compile(
    rf"{_DURATION_LABEL.pattern}\s*(?:[:=]\s*|(?:is|comes\s+to|equals)\s+)?{LENGTH}(?:\s+है)?",
    re.IGNORECASE,
)
_DATE_ROLE = r"(?:(?:की|का|के)\s+)?(?:(?:तय|पुष्ट|पक्की|निर्धारित)\s+)?(?:तारीख|तिथि|दिनांक)"
_APPOINTMENT_DATE_NOUN = re.compile(rf"(?<![\w\u0900-\u0963])नियुक्ति\s+{_DATE_ROLE}")
_EVENT_DATE = re.compile(
    rf"(?:(?:{SUBJECT}\s+(?:(?:{_CONFIRMED}\s+)?date|{_DATE_ROLE})|नियुक्ति\s+{_DATE_ROLE})\s*"
    rf"(?:(?::|=)\s*|(?:(?:has been|is|was)\s+)?(?:(?:set|fixed|confirmed)\s+(?:to|as|for)\s+)?)"
    rf"{DAY}(?:\s+(?:दर्ज\s+)?है)?"
    rf"|{_ENCOUNTER}\s+(?:on\s+{DAY}|{DAY}\s+को)\s+"
    rf"(?:{_HI_STATE}|(?:is\s+)?(?:confirmed|booked|scheduled|fixed|set))"
    rf"|(?:the\s+)?(?:date|day)\s+(?:of|for)\s+{SUBJECT}\s+(?:is|has been set to)\s+{DAY}"
    rf"|{DAY}\s+(?:is|was)\s+{SUBJECT}\s+date)",
    re.IGNORECASE,
)
_EVENT_TIME = re.compile(
    rf"(?:{_ENCOUNTER}\s+{_AFFIRMED_STATE}\s+{_AT_CLOCK}"
    rf"|(?:{_AT_CLOCK}\s+{SUBJECT}|{SUBJECT}\s+{_AT_CLOCK})\s+(?:{_START_VERB}|{_HI_STATE})"
    rf"|अंदर\s+बुलाकर\s+{SUBJECT}\s+{_AT_CLOCK}\s+{_STARTS_HI}"
    rf"|(?:the\s+)?(?:start|beginning)\s+of\s+{SUBJECT}\s+{_AT_CLOCK}"
    rf"|{SUBJECT}\s+की\s+(?:शुरुआत|आरंभ)\s+{_AT_CLOCK}\s+है)",
    re.IGNORECASE,
)
_DURATION_REFERENCE = re.compile(
    r"^(?:it\s+(?:(?:will|shall|may|might)\s+(?:(?:probably|likely|not)\s+)?)?(?:lasts?|runs?)\b"
    r"|its\s+(?:length|duration)\b|plan\s+to\s+spend\b"
    r"|(?:यह|वह|वहाँ|वहां|इसके लिए)\s+[0-9]+\s+(?:मिनट|घंटे|घंटा))",
    re.IGNORECASE,
)
_TIME_REFERENCE = re.compile(
    r"^(?:it\s+(?:(?:will|shall|may|might)\s+(?:(?:probably|likely|not)\s+)?)?"
    r"(?:starts?|begins?)\b|(?:यह|वह)\s+(?:(?:सुबह|शाम|दोपहर)\s+)?[0-9]+:[0-9]{2})",
    re.IGNORECASE,
)
_ANAPHOR_LENGTH = re.compile(
    rf"(?:it\s+(?:will\s+)?(?:lasts?|runs?)(?:\s+for)?\s+{LENGTH}"
    rf"|its\s+(?:length|duration)\s+is\s+{LENGTH}"
    rf"|(?:यह|वह)\s+{LENGTH}\s+(?:चलेगी|चलेगा)"
    rf"|(?:वहाँ|वहां)\s+{LENGTH}\s+का\s+समय\s+लगेगा"
    rf"|इसके\s+लिए\s+{LENGTH}\s+आरक्षित\s+(?:है|हैं)"
    rf"|plan\s+to\s+spend\s+{LENGTH}\s+there)",
    re.IGNORECASE,
)
_ANAPHOR_TIME = re.compile(
    rf"(?:it\s+(?:(?:will\s+)?(?:starts?|begins?))\s+{_AT_CLOCK}"
    rf"|(?:यह|वह)\s+{_AT_CLOCK}\s+{_HI_STATE})",
    re.IGNORECASE,
)
EVENT_MENTION = re.compile(rf"(?<![\w\u0900-\u0963]){EVENT_NAME}(?![\w\u0900-\u0963])", re.IGNORECASE)
_PARTICIPANT_EN = re.compile(
    rf"{EVENT_NAME}\s+with\s+({_NAME})\s+(?=(?:{_AFFIRMED_STATE}|on|at|from|को|पर)\s+|[0-9])",
    re.IGNORECASE,
)
_PARTICIPANT_HI = re.compile(rf"^({_NAME})\s+के\s+साथ\s+{SUBJECT}(?=\s)", re.IGNORECASE)
_POSSESSIVE_SUBJECT = re.compile(
    rf"^({_NAME})(?:['’]s\s+|\s+(?:की|का|के)\s+){SUBJECT}(?![\w\u0900-\u0963])",
    re.IGNORECASE,
)
_DISTINCT = r"(?:separate|distinct|different|unrelated|independent)"
_SEPARATE_EVENTS = re.compile(
    rf"\b{_DISTINCT}\s+(?:events?|appointments?|activit(?:y|ies)|visits?|sessions?|meetings?|consultations?)\b"
    r"|(?:अलग(?:[-– ]+अलग)?|भिन्न|स्वतंत्र|असंबंधित)\s+"
    r"(?:मुलाकात(?:ें|ों)?|भेंट(?:ें|ों)?|सत्र|बैठक(?:ें|ों)?|कार्यक्रम|घटनाएं|घटनाएँ|events?|appointments?)",
    re.IGNORECASE,
)
_SEPARATE_PREDICATE = re.compile(rf"\b(?:are|were)\s+{_DISTINCT}\b", re.IGNORECASE)
_SEPARATE_RELATION = re.compile(
    rf"\b(?:is|was)\s+{_DISTINCT}\s+(?:from|to)\b|से\s+(?:अलग|भिन्न|असंबंधित)\s+है",
    re.IGNORECASE,
)
_DISTINCT_RECORDS = re.compile(
    rf"(?<![\w\u0900-\u0963])(?:both|they|these|those|(?:the|both)\s+(?:entries|events|appointments)"
    rf"|(?:the\s+)?{EVENT_NAME}\s+(?:and|और)\s+(?:the\s+)?{EVENT_NAME})\s+"
    rf"(?:belong|refer)\s+to\s+{_DISTINCT}\s+(?:records|entries)\b",
    re.IGNORECASE,
)
_SAME_EVENT = re.compile(
    rf"(?:both|the two|these|those)\s+(?:entries|records|lines|statements)\s+"
    rf"(?:describe|refer\s+to|concern|record|are\s+for)\s+(?:the\s+)?same\s+{EVENT_NAME}"
    rf"|दोनों\s+(?:प्रविष्टियाँ|प्रविष्टियां|अभिलेख|entries|records)\s+(?:इसी|एक\s+ही)\s+"
    rf"{EVENT_NAME}(?:\s+के\s+लिए)?\s+हैं",
    re.IGNORECASE,
)
_CALENDAR_FIELDS = frozenset(("appointment_date", "start_time"))
_EXPLICIT_LABELS = {
    "appointment_date": re.compile(r"\bdate\b|तिथि|तारीख|दिनांक", re.IGNORECASE),
    "start_time": re.compile(r"\btime\b|समय", re.IGNORECASE),
    "duration_minutes": re.compile(r"\b(?:duration|length)\b|अवधि|समयावधि|कुल समय", re.IGNORECASE),
}
OTHER_EVENT = re.compile(
    rf"\b(?:another|different|other|previous|earlier|unrelated|second|additional)\s+{EVENT_NAME}\b"
    rf"|(?:कोई\s+और|अन्य|दूसरी|दूसरा|पिछली|पिछला|अतिरिक्त)\s+{EVENT_NAME}",
    re.IGNORECASE,
)
_BARE_ROLE = re.compile(
    r"(?:starts?|begins?|lasts?|time|arrival time|entry time|समय|शुरू\s+(?:होगी|होगा|होती है|होता है|है)"
    r"|(?:आरंभ|प्रारंभ)\s+(?:होगी|होगा|होती है|होता है|है)|इसके लिए|समय लगेगा|minute slot|slot is reserved)",
    re.IGNORECASE,
)
_TYPED_ROLE = re.compile(
    r"(?:(?:starting|start|arrival) time|(?:(?:scheduled|allocated|reserved|expected|planned)\s+)?"
    r"(?:duration(?: minutes)?|length)|(?:आरंभ|प्रारंभ|शुरुआत)\s+time|start\s+समय"
    r"|कुल अवधि|अवधि|समयावधि|कुल समय|समय)",
    re.IGNORECASE,
)
_EVENT_SUBJECT = re.compile(SUBJECT, re.IGNORECASE)
_ROLE_PREFIX = re.compile(
    rf"(?:the|(?:the\s+)?(?:{_CONFIRMED}|total)|"
    rf"(?:इसके\s+लिए\s+)?(?:तय|निर्धारित)|{SUBJECT}(?:\s+(?:की|का|के))?)",
    re.IGNORECASE,
)
EVENT_METADATA = re.compile(
    rf"^(?:(?:the|my|our|your|this|personal)\s+){{0,3}}(?:"
    rf"(?:birthday|date of birth|birth date|dob|timestamp|booking date|booking time)\b"
    rf"|(?:{EVENT_NAME})\s+(?:reminder\s+(?:text|message)|form|invitation|record)\b"
    rf"|(?:record|entry|request|form|confirmation)\s+(?:for|of|about)\s+{SUBJECT}\s+"
    rf"(?:(?:was|is)\s+)?(?:entered|created|logged|recorded|updated|sent|received)\s+(?:on|at)\b"
    rf"|जन्म(?:\s+(?:की|का))?\s+(?:तिथि|तारीख|समय))",
    re.IGNORECASE,
)
_AGE_ANNOTATION = re.compile(
    r"(?:(?:the\s+)?(?:record\s+(?:owner|holder)|attendee|participant|patient)(?:['’]s)?\s+)?"
    r"(?:age|उम्र|आयु)\s*(?:[:=]\s*|is\s+)?[0-9]{1,3}\s*"
    r"(?:years?(?:\s+old)?|वर्ष|साल)?(?:\s+है)?",
    re.IGNORECASE,
)
TENTATIVE_EVENT = re.compile(
    r"\b(?:potential|possible|proposed|recommended|likely|await(?:ing|s)?|"
    r"consider(?:ed|ing)?|unbooked|on hold|reported|suggested|requested)\b"
    r"|(?:प्रस्तावित|संभावित|विचाराधीन)"
    r"|(?:पुष्टि|स्वीकृति|confirm(?:ation)?)\s+(?:होना\s+)?(?:अभी\s+)?(?:बाकी|लंबित)",
    re.IGNORECASE,
)
PLANNED_EVENT = re.compile(r"\bplan(?:ned|ning)?\b", re.IGNORECASE)
# Require a clock separator or a meridiem to avoid interpreting an
# independent date component, identifier or duration as the clock.
_CLOCK_LITERAL = re.compile(
    r"(?<![\w:/-])(?:(?:सुबह|शाम|दोपहर)\s+[0-9]{1,2}(?::[0-9]{2})?"
    r"|[0-9]{1,2}(?::[0-9]{2}(?:\s*(?:am|pm|सुबह|शाम|दोपहर)(?!\w))?"
    r"|\s*(?:am|pm|सुबह|शाम|दोपहर)(?!\w)))(?![\w:/-])",
    re.IGNORECASE,
)
_ISO_WITH_CLOCK = re.compile(r"(?<![\w/-])([0-9]{4}-[0-9]{2}-[0-9]{2})[Tt]([0-9]{2}:[0-9]{2})(?![\w/:-])")


def literals_in_event(
    segment: str, date_pattern: re.Pattern, time_pattern: re.Pattern, duration_pattern: re.Pattern,
    *, referred: str | None, current_record: bool = False,
) -> dict[str, re.Match]:
    """Find values in a clause with a complete affirmative event or duration structure."""
    if (referred is None and not EVENT_MENTION.search(segment) and not _DURATION_LABEL.match(segment)
            and not _APPOINTMENT_DATE_NOUN.search(segment)):
        return {}
    literals = [(day.start(), day.end(), DAY, day) for day in date_pattern.finditer(segment)]
    literals.extend((length.start(), length.end(), LENGTH, length)
                    for length in duration_pattern.finditer(segment) if length["unit"])
    for clock in _CLOCK_LITERAL.finditer(segment):
        value = time_pattern.fullmatch(segment, clock.start(), clock.end())
        if value is not None:
            literals.append((clock.start(), clock.end(), CLOCK, value))
    for timestamp in _ISO_WITH_CLOCK.finditer(segment):
        for group, tag, pattern in ((1, DAY, date_pattern), (2, CLOCK, time_pattern)):
            start, end = timestamp.span(group)
            value = pattern.fullmatch(segment, start, end)
            if value is not None:
                literals.append((start, end, tag, value))
    fields = {DAY: "appointment_date", CLOCK: "start_time", LENGTH: "duration_minutes"}
    facts = {}
    pieces, offset = [], 0
    for start, end, tag, value in sorted(literals, key=lambda item: item[0]):
        field = fields[tag]
        if start < offset or field in facts:
            return {}
        pieces.extend((segment[offset:start], tag))
        facts[field] = value
        offset = end
    shape = "".join((*pieces, segment[offset:]))
    attendant = _AFFIRMED_SOURCE.match(shape)
    if attendant:
        shape = shape[attendant.end():]
    if any(phrase.fullmatch(shape) for phrase in (
        _AUTHENTICATED_EVENT, _EVENT_DATE, _EVENT_TIME, _EVENT_LENGTH, _STANDALONE_LENGTH,
    )):
        return facts
    if current_record and _ALLOCATION_DIRECTIVE.fullmatch(shape):
        return facts
    if referred == "duration_minutes" and _ANAPHOR_LENGTH.fullmatch(shape):
        return facts
    if referred == "start_time" and _ANAPHOR_TIME.fullmatch(shape):
        return facts
    return {}


def referred_role(segment: str) -> str | None:
    """Identify a timing clause whose event must be established independently."""
    if _DURATION_REFERENCE.search(segment) or _ALLOCATION_CUE.match(segment):
        return "duration_minutes"
    if _TIME_REFERENCE.search(segment):
        return "start_time"
    return None


def affirmed_heading(heading: str) -> bool:
    return _AFFIRMED_SOURCE.fullmatch(heading + ": ") is not None


def current_record_statement(segment: str) -> bool:
    return _CURRENT_RECORD.fullmatch(segment) is not None


def age_annotation(segment: str) -> bool:
    return _AGE_ANNOTATION.fullmatch(segment) is not None


def separate_events(segment: str) -> bool:
    if _SEPARATE_EVENTS.search(segment) or _DISTINCT_RECORDS.search(segment):
        return True
    if _SEPARATE_PREDICATE.search(segment) and EVENT_MENTION.search(segment):
        return True
    if _SEPARATE_RELATION.search(segment):
        subjects = EVENT_MENTION.finditer(segment)
        return next(subjects, None) is not None and next(subjects, None) is not None
    return False


def explicit_role_label(role: str, label: str) -> bool:
    return _EXPLICIT_LABELS[role].search(label) is not None


@dataclass(slots=True)
class AppointmentEvidence:
    """Evidence within one paragraph of a source's personal record."""

    roles: set[str] = field(default_factory=set)
    labels: set[str] = field(default_factory=set)
    named_roles: dict[str, set[str]] = field(default_factory=dict)
    same_event: bool = False

    def observe(self, segment: str, roles: set[str]) -> None:
        self.roles.update(roles)
        if not roles:
            self.same_event |= _SAME_EVENT.fullmatch(segment) is not None
            return
        source = _AFFIRMED_SOURCE.match(segment)
        body = segment[source.end():] if source else segment
        subject = _POSSESSIVE_SUBJECT.match(body) or _PARTICIPANT_EN.search(body) or _PARTICIPANT_HI.match(body)
        if subject:
            name = " ".join(subject[1].casefold().split())
            self.named_roles.setdefault(name, set()).update(roles)

    def covers(self, required: set[str]) -> bool:
        return required <= self.roles and (
            self.same_event or not self.named_roles
            or any(_CALENDAR_FIELDS <= roles for roles in self.named_roles.values())
        )


def one_appointment(records, required: set[str]) -> bool:
    names = {name for record in records for name in record.named_roles}
    if len(names) > 1:
        return False
    if any(record.covers(required) for record in records):
        return True
    # A field document can separate its labels with blank lines. Do not join
    # multiple narrative events or named claims across those natural boundaries.
    return not names and sum(bool(record.roles - record.labels) for record in records) <= 1


def unbound_role(role: str, prefix: str, *, continued: bool) -> bool:
    """Generic predicates require an event subject or its adjacent context."""
    actor = prefix.strip()
    if _TYPED_ROLE.fullmatch(role):
        return bool(actor and not _ROLE_PREFIX.fullmatch(actor))
    return bool(_BARE_ROLE.fullmatch(role)) and not (
        _EVENT_SUBJECT.fullmatch(actor) or (not actor and continued)
    )
