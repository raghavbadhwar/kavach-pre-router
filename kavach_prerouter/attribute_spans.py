"""English profile declarations and contextual references in source coordinates."""
import re

# A field may be quoted JSON, a Markdown pair or a line in a personal record.
# Exclude generic keys such as "state", "language" and "role" in running prose.
_FIELD = re.compile(
    r"""\b(?:job[ _-]?title|job[ _-]?type|race[/ _-]ethnicity|home[ _-]?(?:country|city|county)|"""
    r"""gender[ _-]?identity|ethnic[ _-]?origin|nationality|"""
    r"""marital[ _-]?status|occupation|employment[ _-]?status|religious[ _-]?affiliation)\b"""
    r"""["'*]{0,2}[ \t]*+[:=][*]{0,2}[ \t]*+["']?"""
    r"""(?P<value>[a-z][a-z'’-]{0,31}(?:[ \t]+(?!(?:and|but|is|for|with|in|at)\b)[a-z][a-z'’-]{0,31}){0,8})""",
    re.I,
)
_LANGUAGE = re.compile(
    r"""(?i:\bpreferred[ _-]?languages?\b)["'*]{0,2}[ \t]*+[:=][*]{0,2}[ \t]*+["']?"""
    r"(?P<value>[a-zA-Z]{2,25}(?: and [A-Z][a-z]{1,24})?)\b"
)
# Bounded title case after a reference to an individual, not every role in a job advert.
_TITLE = re.compile(
    r"(?i:\b(?:dear|hello|hi|regards|your|our|their|his|her|as|i am|she is|he is|"
    r"report to|prepared by|contacting|assigned to|position of|working as|works as)\b,?"
    r"(?: (?:a|an|the|new|experienced))? )"
    r"(?P<value>(?:[A-Z][\w-]{1,25} ){0,4}(?:Administrator|Adviser|Advisor|Agent|Analyst|Architect|"
    r"Assistant|Associate|Consultant|Coordinator|Designer|Developer|Director|Engineer|Executive|"
    r"Facilitator|Liaison|Manager|Officer|Operator|Orchestrator|Planner|Producer|Representative|"
    r"Scientist|Specialist|Strategist|Supervisor|Technician))\b"
)
_HONORIFIC = re.compile(r"\b(?:Ms|Mr|Mrs|Mx|Dr|Prof)\.(?=[ \t]*[A-Z,])|\bMiss(?= [A-Z]|,)")
_AGE = re.compile(
    r"\b(?:age(?:d| group)?|dob|date of birth)\b[*\x22]{0,2}[ \t]*+(?:is\b|of\b|as\b|[:,=|])?"
    r"\*{0,2}[ \t]*+(?P<value>\d{1,2}/\d{2}(?![\d/])|\d{1,3}(?: years?(?: old)?)?\b(?![/-]\d))"
    r"|\b(?P<years>\d{1,3})(?= age group\b| years? (?:kids|children|boys|girls)\b)", re.I,
)
_IDENTITY = re.compile(
    r"\b(?:(?:cisgender|transgender|transsexual|transexual|intersex|two[- ]spirit|"
    r"gender[- ](?:fluid|variant|nonconforming)|agender|bigender|multigender|omnigender|"
    r"non[- ]binary)(?: (?:person|man|woman|male|female))?|"
    r"(?:male to female|female to male)(?: transsexual (?:man|woman))?)\b"
    r"(?! (?:connectors?|plugs?|sockets?|adapters?|threads?)\b)", re.I,
)
_RACE = re.compile(
    r"\b(?:identif(?:y|ies|ying) as(?: the)?|race(?:[ /]ethnicity)?(?: is| of)?|ethnicity(?: is| of)?)"
    r"[ :|\t]+(?P<value>white|black|asian|hispanic|latino|multiracial)\b"
    r"|\b(?P<adj>white|black|asian|hispanic|latino|multiracial)(?= (?:race|ethnicity|participants?|male|female)\b)",
    re.I,
)
# County suffixes and postal delimiters make these location spans more specific
# than bare acronyms or capitalized words.
_COUNTY = re.compile(
    r"(?i:\b(?:in|at|from|of|within|near|county|location)[: *|\t]+)"
    r"(?P<value>(?:[A-Z][a-z'’-]{1,25} ){1,3}County)\b"
)
_REGION = re.compile(
    r"(?i:\b(?:country|city|county|nationality|residence)\b)"
    r"""["'*]{0,2}[ \t]*+[:=][*]{0,2}[ \t]*+["']?"""
    r"(?P<value>[A-Z](?:[^\W\d_]|['’-]){1,27}(?: [A-Z](?:[^\W\d_]|['’-]){1,27}){0,3})\b"
)
_POSTAL = re.compile(
    r"(?i:\b(?:in|at|from|of|near|to|address|city|lives|located|based)[: *|\t]+|,[ \t]+)"
    r"(?:[A-Z][a-z'’-]{1,25} ){0,2}[A-Z][a-z'’-]{1,25},[ \t]+"
    r"(?P<value>[A-Z]{2}(?:,[ \t]+(?:USA|United States|Canada))?)"
    r"(?=[ \t]*(?:\d{5}|[.,|\n]|$))"
)


def spans(text):
    """Yield half-open spans without rewriting the source or changing offsets."""
    for pattern in (_FIELD, _LANGUAGE, _TITLE, _AGE, _RACE, _POSTAL, _COUNTY, _REGION):
        for match in pattern.finditer(text):
            yield match.span(match.lastgroup)
    for pattern in (_HONORIFIC, _IDENTITY):
        for match in pattern.finditer(text):
            yield match.span()
