"""English profile declarations and contextual references in source coordinates."""
import re

# A field may be quoted JSON, a Markdown pair or a line in a personal record.
# Exclude generic keys such as "state", "language" and "role" in running prose.
_FIELD = re.compile(
    r"""\b(?:job[ _-]?(?:title|type|area)|race[/ _-]ethnicity|home[ _-]?(?:country|city|county)|"""
    r"""gender[ _-]?identity|ethnic[ _-]?origin|nationality|"""
    r"""marital[ _-]?status|occupation|employment[ _-]?status|religious[ _-]?affiliation)\b"""
    r"""["'*]{0,2}[ \t]*+[:=][*]{0,2}[ \t]*+["']?"""
    r"""(?P<value>[a-z][a-z'’-]{0,31}(?:[ \t]+(?!(?:and|but|is|for|with|in|at)\b)[a-z][a-z'’-]{0,31}){0,8})""",
    re.I,
)
_LANGUAGE = re.compile(
    r"""(?i:\b(?:home|primary|preferred|first)[ _-]?languages?\b)["'*]{0,2}[ \t]*+[:=][*]{0,2}[ \t]*+["']?"""
    r"(?P<value>[a-zA-Z]{2,25}(?: and [A-Z][a-z]{1,24})?)\b"
)
# Bounded title case after a reference to an individual, not every role in a job advert.
_TITLE = re.compile(
    r"(?i:\b(?:dear|hello|hi|regards|your|our|their|his|her|as|i am|she is|he is|"
    r"reports? to|promoted to|appointed as|my role is|prepared by|contacting|"
    r"assigned to|position of|working as|works as)\b,?"
    r"(?: (?:a|an|the|new|experienced))? )"
    r"(?P<value>(?:[A-Z][\w-]{1,25} ){0,4}(?:Administrator|Adviser|Advisor|Agent|Analyst|Architect|"
    r"Assistant|Associate|Consultant|Coordinator|Designer|Developer|Director|Engineer|Executive|"
    r"Facilitator|Liaison|Manager|Officer|Operator|Orchestrator|Planner|Producer|Representative|"
    r"Scientist|Specialist|Strategist|Supervisor|Technician))\b"
)
# Lowercase prose needs a stronger personal cue than title case.
_ROLE = re.compile(
    r"\b(?:works? as|worked as|employed as|my role is|promoted to|appointed as|"
    r"(?:my|his|her|their) (?:profession|job title|position) is) (?:an? |the )?"
    r"(?P<role>(?:(?:senior|junior|lead|principal|chief|registered|clinical|financial|"
    r"sales|software|security|data|project|product|operations|research|marketing|medical) ){0,3}"
    r"(?:engineer|analyst|scientist|manager|consultant|director|officer|specialist|"
    r"developer|architect|physician|nurse|accountant|attorney|lawyer|teacher|professor|"
    r"coordinator|supervisor|designer|technician|administrator|surgeon|pharmacist))\b", re.I,
)
# A scheduling cue keeps quantities, durations and ordinary decimals visible.
_SCHEDULE = re.compile(
    r"\b(?:at|until|scheduled for|appointment(?: time)?[:=]|arrival time[:=]|departure time[:=]) +"
    r"(?P<clock>(?:0?[1-9]|1[0-2])(?:[:.][0-5]\d)?[ \t]*[ap](?:\.m\b\.?|m\b)|"
    r"(?:[01]\d|2[0-3])[0-5]\d[ \t]+(?:hrs|hours)\b|noon\b|midnight\b)", re.I,
)
_SPOKEN_TIME = re.compile(
    r"\b(?:at|until|scheduled for|appointment[:=]|arrival time[:=]|departure time[:=]) +"
    r"(?P<clock>(?:half past|(?:a )?quarter (?:past|to)) "
    r"(?:one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)\b(?: [ap]m\b)?)"
    r"(?! (?:hundred|thousand|million|billion)\b)", re.I,
)
_HONORIFIC = re.compile(r"\b(?:Ms|Mr|Mrs|Mx|Dr|Prof)\.(?=[ \t]*[A-Z,])|\bMiss(?= [A-Z]|,)")
_AGE = re.compile(
    r"\b(?:age(?:d| group)?|dob|date of birth)\b[*\x22]{0,2}[ \t]*+(?:is\b|of\b|as\b|[:,=|–—-])?"
    r"\*{0,2}[ \t]*+[(]?(?P<value>\d{1,2}/\d{2}(?![\d/])|\d{1,3}(?: years?(?: old)?)?\b(?![/-]\d))"
    r"|\b(?P<years>\d{1,3}(?: years?)?)(?= (?:age group|old|patient|applicant)\b)|\b(?P<duration>\d{1,3} years?)(?= (?:kids|children|boys|girls|and up|of age)\b)", re.I,
)
_PERSON_AGE = re.compile(
    r"\b(?:(?:my|her|our|their|his) (?:child|son|daughter|baby)|the (?:patient|applicant|child))"
    r" (?:turned|is now|is) (?P<age>\d{1,3}(?: years? old)?)"
    r"(?=[.,;!?)\n]|$| (?:today|tomorrow|and|this year|next month)\b)"
    r"|\b(?:he is|she is|he's|she's|i am|i'm|the patient is|are you (?:over|under)) "
    r"(?P<age_in_years>\d{1,3} years?)(?=[.,;!?)\n]|$| (?:today|old|and)\b)"
    r"|\b(?P<years>\d{1,3}-year-old)(?= (?:patient|boy|girl|child|son|daughter|man|woman|applicant)\b)", re.I,
)
_IDENTITY = re.compile(
    r"\b(?:(?:cisgender|transgender|transsexual|transexual|intersex|two[- ]spirit|"
    r"gender[- ](?:fluid|variant|nonconforming)|agender|bigender|multigender|omnigender|genderflux|androgynous|"
    r"non[- ]binary)(?: (?:person|man|woman|male|female))?|"
    r"(?:(?:male to female|female to male) )?(?:trans|cis|t\*) (?:man|woman|male|female)|"
    r"(?:male to female|female to male)(?: (?:transsexual|transgender) (?:man|woman))?)\b"
    r"(?! (?:connectors?|plugs?|sockets?|adapters?|threads?)\b)", re.I,
)
_RACE = re.compile(
    r"\b(?:identif(?:y|ies|ying) as(?: the)?|race(?:[ /]ethnicity)?(?: is| of)?|ethnicity(?: is| of)?)"
    r"[ :|\t]+(?P<value>white|black|asian|hispanic|latino|multiracial)\b"
    r"|\b(?P<adj>white|black|asian|hispanic|latino|multiracial)(?= (?:race|ethnicity|ethnicities|participants?|male|female|individuals?|patients?)\b)",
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


_EYES = re.compile(
    r"\b(?:eye[- ]colou?r|eyes? (?:are|of))[: =-]+(?P<color>amber|blue|brown|gr[ae]y|green|hazel|black)\b"
    r"|\b(?P<adj>amber|blue|brown|gr[ae]y|green|hazel|black)(?= eyes?\b|[- ]eyed\b)", re.I,
)
_STATURE = re.compile(
    r"\b(?:[1-9]\d{1,2} ?(?:cm|centimet(?:er|re)s?)|[012]\.\d{1,2} ?m)\b"
    r"""|\b[2-8]['′] ?(?:1[01]|[0-9])["″]|\b[2-8] (?:feet|foot|ft) (?:1[01]|[0-9]) (?:inch(?:es)?|in)\b""", re.I,
)
_PHYSICAL = re.compile(
    r"\b(?:height|tall|stature|patient|child(?:ren)?|biometric\w*|physique|bod(?:y|ies)|eyes?|weighs?|weight)\b", re.I,
)
_EMPLOYMENT = re.compile(
    r"\b(?:i am|i'm|she is|he is|they are|employment status|works?|working|employed|has been|was|is)"
    r"[ :=-]+(?:(?:currently|a|an|recently|as|of) ){0,2}(?P<value>full[- ]time|part[- ]time|retired|laid off|"
    r"unemployed|self[- ]employed|on leave|freelance|contractor)\b", re.I,
)
_BLOOD = re.compile(
    r"(?i:\b(?:blood(?: (?:group|type))?|type of blood)\b"
    r"(?: of [^:;!?\n]{1,48}? (?:is|was)(?: determined to be)?)?[: =-]+(?:is )?)"
    r"(?P<value>(?:AB|A|B|O)(?:[+−-]| (?:positive|negative)))(?!\w)",
)
_BLOOD_SYMBOL = re.compile(r"(?<!\w)(?:AB|A|B|O)[+−-](?![\w+-])")
_TRANSFUSION = re.compile(r"\b(?:plasma|transfusions?|blood (?:type|group|donor|recipient)|platelets?|rhesus|red cells?|Rh factor)\b", re.I)
_DEPARTMENT = re.compile(
    r"(?i:\b(?:assigned to|position in|member of|joined|transferred to|promoted within|works? for|from|in|our|their|your|team) +(?:the )?)"
    r"(?P<value>[A-Z][a-z]{2,24}(?: [A-Z][a-z]{2,24})?)(?= (?:team|department|unit|sector|field|division)\b)"
)


_AFFILIATION = re.compile(
    r"(?i:\b(?:employment in|role in|speciali[sz]es in|field of study[:=]|member of team|on team|works? in|working in|employee in|department[:=]|"
    r"your (?:expertise|experience|performance|contributions?) in) +(?:the )?)"
    r"(?P<value>[A-Z][a-z]{2,24}(?: [A-Z][a-z]{2,24})?)\b"
)
# Partnership names often lack an Inc./LLP suffix. Require an affiliation
# or transaction cue, three name components and a conjunction.
_PARTNERSHIP = re.compile(
    r"(?i:\b(?:at|from|by|for|with|employed by|between|firm|company|vendor|supplier|client|choosing|contractor)[: =]+)"
    r"(?P<value>[A-Z][a-zA-Z'’-]{1,31}, [A-Z][a-zA-Z'’-]{1,31},? (?:and|&) [A-Z][a-zA-Z'’-]{1,31})\b"
    r"(?<!'s)(?<!’s)"
)
_CALENDAR = re.compile(
    r"\b(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun), [0-3]?\d (?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec) \d{4}\b"
)
_EDUCATION = re.compile(
    r"\b(?:education(?:al)? (?:level|attainment)|highest qualification)[: =-]+(?:(?:of|is) )?"
    r"(?P<value>(?:less than )?\d{1,2}(?:st|nd|rd|th)(?: to \d{1,2}th)? grade(?:, no diploma)?|"
    r"(?:undergraduate|graduate|postgraduate|college|university|secondary|high school)(?: level)?)\b", re.I,
)


def spans(text):
    """Yield half-open spans without rewriting the source or changing offsets."""
    for match in _STATURE.finditer(text):
        if _PHYSICAL.search(text, max(0, match.start() - 60), match.end() + 25):
            yield match.span()
    blood = {m.span("value") for m in _BLOOD.finditer(text)}
    yield from sorted(blood)
    for match in _BLOOD_SYMBOL.finditer(text):
        if match.span() not in blood and _TRANSFUSION.search(text, max(0, match.start()-64), match.end()+64):
            yield match.span()
    for pattern in (_FIELD, _LANGUAGE, _TITLE, _ROLE, _SCHEDULE, _SPOKEN_TIME, _AGE, _PERSON_AGE,
                    _RACE, _POSTAL, _COUNTY, _REGION,
                    _EYES, _EMPLOYMENT, _DEPARTMENT, _AFFILIATION, _PARTNERSHIP, _EDUCATION):
        for match in pattern.finditer(text):
            yield match.span(match.lastgroup)
    for pattern in (_HONORIFIC, _IDENTITY, _CALENDAR):
        for match in pattern.finditer(text):
            yield match.span()
