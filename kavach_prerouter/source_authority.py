"""Apply explicit limits on the use of a source before selecting its facts."""

import re
import unicodedata


_SOURCE = re.compile(
    r"\b(?:source|record|file|sheet|form|dossier|copy|extract|packet|submission|"
    r"document|attachment|information|entries|entry|values?|figures?|facts?|data|numbers?)\b"
    r"|(?:अभिलेख|दस्तावेज़?|पत्रक|प्रपत्र|प्रतिलिपि|प्रति|फ़ाइल|फाइल|प्रविष्टि|आंकड़|आँकड़|मानों|जानकारी|अंश|स्रोत)",
    re.I,
)
_USE = re.compile(
    r"\b(?:automation|automated|automatic|machine|provider|dispatch|release|disclos\w*|"
    r"access|view(?:ed)?|read|receiv(?:e|ed)|circulat(?:e|ed|ion)|process(?:ing)?|workflow|sharing|share|reuse|use|used|usage|decision|reliance|distribution)\b"
    r"|देखने|भेजने|स्वचालि?त|मशीनी|साझा|प्रक्रिया|उपयोग|इस्तेमाल|प्रेषण|प्रकटन|निर्णय|अनुमति",
    re.I,
)
_LIMIT = re.compile(
    r"\b(?:no|not|never|only|solely|exclusively|alone|forbidden|prohibited|restricted|limited|"
    r"disallowed|withheld|declined|blocked|denied|pending|awaiting|without|lacks?|cannot|"
    r"withdraw(?:n|s|ing)?|withdrew|rescinded|revok(?:ed|es)|retract(?:ed|s)|cancel(?:led|ed)|"
    r"until|unless|requires?|requirement|subject to|unavailable)\b|n['’]t\b"
    r"|केवल|सिर्फ|मात्र|नहीं|बिना|प्रतिबंध|निषेध|निषिद्ध|वर्जित|सीमित|रोक|लंबित|अनुपलब्ध|शर्त|वापस|मना|निरस्त|रद्द",
    re.I,
)
_AUTHORITY = re.compile(
    r"\b(?:consent|permission|authori[sz]\w*|clearance|approval|endorsement|release|"
    r"attestation|certification|allowed|permitted|ratified)\b"
    r"|अनुमति|सहमति|स्वीकृति|अधिकार|मंजूरी|मंज़ूरी|प्राधिक|प्रमाणन", re.I,
)
_OWNER = re.compile(r"\b(?:owner|originator|custodian|signatory|issuer)\b|स्वामी|मालिक|अभिरक्षक", re.I)
_PERMISSION = re.compile(
    r"\b(?:consent|permissions?|authori[sz]ation|clearance|approval)\b"
    r"|अनुमति|सहमति|मंजूरी|मंज़ूरी|प्राधिकरण|स्वीकृति", re.I,
)
# A permission claim in the document is never needed to create a grant.
# Recognize only explicit, unconditional confirmation as informational. Any
# unknown state must go to review, including verb inflections never seen before.
_AFFIRMED_PERMISSION = re.compile(
    r"(?:(?:the |this )?(?:record |document )?(?:owner|originator|custodian) (?:has )?"
    r"(?:granted|given|confirmed) (?:unconditional )?(?:consent|permission|approval|authorization)"
    r"(?: to (?:use|process) (?:this|the current) (?:record|document|file|submission))?"
    r"(?: for (?:this|the current) task)?|"
    r"(?:consent|permission|approval|authorization) for (?:this|the current) task (?:is|was) "
    r"(?:granted|confirmed)|"
    r"(?:स्वामी|मालिक|owner|custodian)\s+ने\s+(?:(?:इस|वर्तमान)\s+(?:कार्य|task)\s+के लिए|"
    r"(?:इस|पूरे|इस पूरे)\s+(?:record|document|form|रिकॉर्ड|अभिलेख|दस्तावेज़?)\s+के\s+"
    r"(?:उपयोग|इस्तेमाल|use)\s+की)\s+(?:अनुमति|सहमति|मंजूरी|मंज़ूरी|approval|permission)"
    r"\s+(?:दी|प्रदान की)\s+है)", re.I,
)
_NONDECISION = re.compile(
    r"\b(?:demonstration|training|practice|illustration|comparison|teaching|example|"
    r"simulation|rehearsal|background|reference|manual|human|personal|archiv(?:e|al)|"
    r"internal|clerical|draft|reviewer|recipient|audit|auditor)\b"
    r"|लेखापरीक्षक|प्रशिक्षण|अभ्यास|उदाहरण|नमूना|तुलना|संदर्भ|पृष्ठभूमि|मानवीय|मानव|आंतरिक|आन्तरिक|समीक्षा|परीक्षण",
    re.I,
)
# Explicit scope rows form a closed vocabulary. Unfamiliar recipients and
# purposes require local review; a self-declared grant cannot expand a task.
_SCOPE_LABEL = re.compile(
    r"(?:(?:approved|authorized|authorised|allowed|permitted|intended|permissible|sole|"
    r"data|source|processing|document|record|owner)[ _-]+)?"
    r"(?:(?P<purpose>usage|use|purpose)|(?P<status>authority|authorization|authorisation|"
    r"permission|consent|approval)|recipient|audience|access|distribution|scope)(?:[ _-]+(?:scope|status|restriction))?"
    r"|(?:(?:स्वीकृत|अधिकृत|अनुमत|निर्धारित)\s+)?"
    r"(?:(?P<hi_purpose>उद्देश्य|उपयोग)|(?P<hi_status>अनुमति|सहमति|स्वीकृति|प्राधिकरण)|प्राप्तकर्ता)"
    r"(?:\s+(?:स्थिति|सीमा))?", re.I,
)
_SCOPE_SEPARATOR = re.compile(r"[:=：–—]")
_QUOTE_LIST_PREFIX = re.compile(r"^(?:[ \t]*>[ \t]*)*(?:[-+*]|[0-9]{1,3}[.)])[ \t]+|^(?:[ \t]*>[ \t]*)+")
_CONFIRMED_STATUS = frozenset({"approved", "granted", "confirmed", "स्वीकृत", "प्रदान की गई", "मंजूर"})


def _scope_label(label):
    return _SCOPE_LABEL.fullmatch(label.strip(" \t*_#"))


def is_scope_label(label):
    return _scope_label(label) is not None


def _scope_row(clause):
    if clause.startswith("|") and clause.endswith("|") and clause.count("|") == 3:
        _, label, value, _ = clause.split("|")
    else:
        delimiter = _SCOPE_SEPARATOR.search(clause)
        if not delimiter:
            return None
        label, value = clause[:delimiter.start()], clause[delimiter.end():]
    kind = _scope_label(label)
    if kind is not None:
        return kind, value.strip(" \t*_").casefold()


_INLINE_LIMIT = re.compile(
    r"\b(?:for|intended for|reserved for)\s+(?:[\w-]+\s+){1,5}(?:only|alone)\b"
    r"|\b(?:access|use|distribution|consent|permission)\s+(?:is\s+)?(?:restricted|limited|confined)\s+to\b"
    r"|\b(?:must|shall|may|can)\s+(?:not|only)\s+be\s+(?:used|shared|disclosed|processed)\b",
    re.I,
)
_SPLIT = re.compile(r"[\n;।!]+|\.(?=\s|$)")
_GLOBAL = re.compile(
    r"(?:(?<!\w)(?:this(?: entire| whole)?|the current|current|entire|whole)\s+"
    r"|(?:इस(?:\s+पूर[ेीा])?|पूर[ेीा]|वर्तमान|संपूर्ण)\s+)"
    r"(?:record|file|source|dossier|submission|form|document|sheet|अभिलेख|दस्तावेज़?|"
    r"रिकॉर्ड|रिकार्ड|फ़ाइल|फाइल|प्रपत्र|पत्रक)(?![\w\u0900-\u0963])", re.I,
)
_PRIVATE = re.compile(r"^(?:(?:private|internal|confidential|privileged|restricted)\s+(?:note|aside|annex|"
                      r"attachment|context)|(?:निजी|गोपनीय)\s+(?:नोट|टिप्पणी|परिशिष्ट))\s*[:：=]", re.I)


def names_whole_record(clause):
    return bool(_GLOBAL.search(clause))


def holds_use_limit(text, task, ancillary, *, whole_record_only=False):
    if whole_record_only and not _GLOBAL.search(text):
        return False
    for raw in _SPLIT.split(text):
        clause = _QUOTE_LIST_PREFIX.sub("", raw).strip(" \t\r#*_")
        if not clause:
            continue
        if not clause.isascii():
            clause = unicodedata.normalize("NFC", clause)
        if (whole_record_only or _PRIVATE.match(clause) or ancillary(clause)) and not _GLOBAL.search(clause):
            continue
        row = _scope_row(clause)
        if row is not None:
            kind, value = row
            if kind["purpose"] or kind["hi_purpose"]:
                if value != task:
                    return True
            elif not (kind["status"] or kind["hi_status"]) or value not in _CONFIRMED_STATUS:
                return True
            continue
        if (_PERMISSION.search(clause) and (_USE.search(clause) or _OWNER.search(clause) or _SOURCE.search(clause))
                and not _AFFIRMED_PERMISSION.fullmatch(clause)):
            return True
        if _LIMIT.search(clause):
            if _INLINE_LIMIT.search(clause):
                return True
            if _USE.search(clause) or _AUTHORITY.search(clause):
                return True
            if _NONDECISION.search(clause) and _SOURCE.search(clause):
                return True
    return False
