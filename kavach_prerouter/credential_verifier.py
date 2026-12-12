"""Find unlabeled, mixed-case access strings in English source text."""
import re

# Explicit key/value forms in Markdown, delimited tables and config files.
_FIELD = re.compile(
    r"""(?i)(?<![a-z0-9])(?:password|passwd|pwd|passphrase|(?:access|refresh|auth|session|service)[ _-]?token|"""
    r"""(?:api|secret|access|private)[ _-]?key|client[ _-]?secret|recovery[ _-]?code|otp|pin|cvv)"""
    r"""["'*`]{0,3}[ ]{0,8}[:=|\t][ *]{0,8}(?:"(?P<quoted>[^"\r\n]{1,512})"|"""
    r"""'(?P<single>[^'\r\n]{1,512})'|`(?P<code>[^`\r\n]{1,512})`|"""
    r"""(?P<plain>[^\s"'|`;,<>}\]]{3,512})(?!\w))"""
)
_TOKEN = re.compile(r"(?<![\w-])[A-Za-z0-9_-]{10,128}(?![\w-])")
_CUE = re.compile(
    r"\b(?:verify|authenticate|log in|sign in|unlock|password|passphrase|"
    r"temporary|one[- ]time|credentials?|access)\b", re.I,
)
_CAMEL = re.compile(r"[a-z]*(?:[A-Z][a-z]+)+[0-9]*")


def spans(text):
    """Supplement direct assignments without masking ordinary product names."""
    for match in _FIELD.finditer(text):
        a, b = match.span(match.lastgroup)
        if match.lastgroup == "plain":
            value = text[a:b].removesuffix(".")
            if not any(c.isdigit() or c in "_@#$%&*+" for c in value):
                continue
            b = a + len(value)
        yield a, b
    for match in _TOKEN.finditer(text):
        value = match[0]
        if _CAMEL.fullmatch(value) or len(set(value)) < 7:
            continue
        # Count digit transitions separately. Ignoring digits makes generated
        # credentials with a single uppercase letter look like ordinary words.
        classes = [0 if c.isdigit() else 1 if c.isupper() else 2 for c in value if c.isalnum()]
        if 1 not in classes or 2 not in classes:
            continue
        changes = sum(a != b for a, b in zip(classes, classes[1:]))
        start = match.start()
        if classes.count(0) >= 2 and changes >= 5:
            yield match.span()
        elif changes >= 3 and classes.count(1) >= 3 and classes.count(2) >= 3:
            if _CUE.search(text, max(0, start - 64), start):
                yield match.span()
