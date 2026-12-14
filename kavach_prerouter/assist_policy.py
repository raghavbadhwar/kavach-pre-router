"""Private, versioned operator policy for the optional conversational gateway."""

from dataclasses import dataclass
import hashlib
import os
from pathlib import Path
import re
import stat

from .errors import GatewayError
from .field_spans import canonical_label
from .json_input import strict_loads
from .literals import occurrences
from .local_ner import COMPACT_FILES, MODELS, Model, identify
from .protection import TOKEN
from .security import SCOPE_LABEL, require_capability

SLOT = "{private}"
TOOL_NAME = re.compile(r"[A-Za-z0-9_-]{1,64}")
_MODEL = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/-]{0,100}")
_FIELD = re.compile(r"[A-Za-z][A-Za-z0-9_-]{0,36}(?: [A-Za-z0-9_-]{1,24}){0,3}")
_KEYS = {"private_fields", "schema_version", "local_model", "applications", "private_terms", "hold_terms",
         "tools", "decider", "cloud", "context_memory", "semantic_aliases", "local_semantic_aliases", "ordered_reply",
         "decider_threshold", "ner", "ner_profile", "detection_cache_seconds"}


def _read(path):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_mode & 0o077 or info.st_uid != os.geteuid():
            raise ValueError
        data = stream.read(65537)
        if len(data) > 65536:
            raise ValueError
        return data


def _strings(values, pattern=None):
    if (type(values) is not list or len(values) > 128
            or any(type(v) is not str or not v.strip() or len(v) > 4096
                   or (pattern and not pattern.fullmatch(v)) for v in values)
            or len(set(values)) != len(values)):
        raise ValueError
    return tuple(values)


def _slots(text, parts):
    """Match literal separators with a linear scan, treating every gap as private."""
    if len(parts) == 1:
        return [] if text == parts[0] else None
    if not text.startswith(parts[0]) or not text.endswith(parts[-1]):
        return None
    spans = []
    start = len(parts[0])
    for separator in parts[1:-1]:
        end = text.find(separator, start)
        if end <= start:
            return None
        spans.append((start, end))
        start = end + len(separator)
    end = len(text) - len(parts[-1])
    if end <= start:
        return None
    spans.append((start, end))
    return [span for span in spans if not TOKEN.fullmatch(text[slice(*span)])]


@dataclass(frozen=True)
class AssistPolicy:
    path: Path
    digest: str
    local_model: str
    applications: tuple
    private_terms: tuple
    hold_terms: tuple
    tools: tuple
    decider: bool
    cloud_apps: tuple
    templates: tuple
    model: str | None
    provider: str | None
    reviewed_text: bool = False
    context_memory: bool = False
    semantic_aliases: bool = False
    ordered_reply: bool = False
    decider_threshold: float = 0.9
    ner: Model | None = None
    file_digest: str = ""
    gliner_dir: str | None = None
    local_semantic_aliases: bool = False
    detection_cache_seconds: int = 0
    private_fields: frozenset[str] = frozenset()

    @classmethod
    def load(cls, path):
        try:
            data = _read(path)
            obj = strict_loads(data.decode("utf-8"))
            if (type(obj) is not dict or obj.keys() - _KEYS
                    or type(obj["schema_version"]) is not int or obj["schema_version"] != 1
                    or not _MODEL.fullmatch(obj["local_model"])
                    or any(type(obj.get(flag, False)) is not bool for flag in
                           ("decider", "context_memory", "semantic_aliases", "local_semantic_aliases",
                            "ordered_reply", "ner"))):
                raise ValueError
            threshold = obj.get("decider_threshold", 0.9)
            if type(threshold) not in (float, int) or not 0.9 <= threshold <= 1:
                raise ValueError
            labels = _strings(obj.get("private_fields", []), _FIELD)
            fields = frozenset(canonical_label(key) for key in labels)
            if len(fields) != len(labels) or any(not _FIELD.fullmatch(key) for key in fields):
                raise ValueError
            apps = _strings(obj["applications"], SCOPE_LABEL)
            if not apps:
                raise ValueError
            cloud = obj.get("cloud", {})
            if type(cloud) is not dict or "cloud" in obj and set(cloud) - {"reviewed_text"} != {
                "applications", "model", "provider", "templates",
            }:
                raise ValueError
            reviewed = cloud.get("reviewed_text", False)
            if type(reviewed) is not bool:
                raise ValueError
            cloud_apps = _strings(cloud.get("applications", []), SCOPE_LABEL)
            templates = tuple(t.split(SLOT) for t in _strings(cloud.get("templates", [])))
            if cloud and (not cloud_apps or not set(cloud_apps) <= set(apps) or not (templates or reviewed)
                          or not _MODEL.fullmatch(cloud["model"]) or not _MODEL.fullmatch(cloud["provider"])
                          or any("" in parts[1:-1] or len(parts) > 33 for parts in templates)):
                raise ValueError
            file_digest = hashlib.sha256(data).hexdigest()
            digest = file_digest
            ner = None
            if "ner_profile" in obj and obj["ner_profile"] not in MODELS:
                raise ValueError
            if obj.get("ner", False) or "ner_profile" in obj or "KAVACH_ASSIST_NER_DIR" in os.environ:
                ner = identify(os.getenv("KAVACH_ASSIST_NER_DIR"))
                if "ner_profile" in obj and MODELS[obj["ner_profile"]] != ner:
                    raise GatewayError(500, "assist_ner_profile_mismatch")
                identity = ner.weights + ner.tokenizer
                if ner == MODELS["compact"]:
                    identity += "".join(COMPACT_FILES.values())
                digest = hashlib.sha256(data + b"\0" + identity.encode()).hexdigest()
            cache_seconds = obj.get("detection_cache_seconds", 0)
            if (type(cache_seconds) is not int or not 0 <= cache_seconds <= 60
                    or cache_seconds and ner != MODELS["compact"]):
                raise ValueError
            gliner_dir = os.getenv("KAVACH_ASSIST_GLINER_DIR")
            if gliner_dir is not None:
                if not gliner_dir or ner != MODELS["compact"]:
                    raise GatewayError(500, "assist_ner_profile_mismatch")
                model = MODELS["gliner"]
                identity = "selective-v2:" + model.weights + model.tokenizer
                digest = hashlib.sha256((digest + identity).encode()).hexdigest()
            return cls(Path(path), digest, obj["local_model"], apps,
                       _strings(obj.get("private_terms", [])), _strings(obj.get("hold_terms", [])),
                       _strings(obj.get("tools", []), TOOL_NAME), obj.get("decider", False),
                       cloud_apps, templates, cloud.get("model"), cloud.get("provider"), reviewed,
                       private_fields=fields, context_memory=obj.get("context_memory", False),
                       semantic_aliases=obj.get("semantic_aliases", False),
                       detection_cache_seconds=cache_seconds,
                       local_semantic_aliases=obj.get("local_semantic_aliases", False),
                       ordered_reply=obj.get("ordered_reply", False), decider_threshold=threshold,
                       ner=ner, file_digest=file_digest, gliner_dir=gliner_dir)
        except (OSError, TypeError, ValueError, KeyError, RecursionError):
            raise GatewayError(500, "invalid_assist_policy") from None

    def assert_current(self):
        try:
            if hashlib.sha256(_read(self.path)).hexdigest() == self.file_digest:
                return
        except (OSError, ValueError):
            pass
        raise GatewayError(409, "assist_policy_stale")

    def authorize(self, scope, capability="submit"):
        require_capability(scope, capability, domain="privacy", task="assist")
        allowed = self.cloud_apps if scope.policy == "CLOUD_ALLOWED" else self.applications
        if scope.application not in allowed:
            raise GatewayError(403, "assist_application_denied")
        self.assert_current()

    def require_review_route(self, scope, capability="submit"):
        self.authorize(scope, capability)
        if scope.policy != "CLOUD_ALLOWED" or not self.reviewed_text:
            raise GatewayError(403, "assist_review_disabled")

    def check_hold(self, text):
        folded = text.casefold()
        if any(term.casefold() in folded for term in self.hold_terms):
            raise GatewayError(422, "privacy_review_required")

    def spans(self, text, cloud, *, reviewed=False):
        self.check_hold(text)
        spans = []
        if cloud:
            for parts in self.templates:
                spans = _slots(text, parts)
                if spans is not None:
                    break
            else:
                if not (reviewed and self.reviewed_text):
                    raise GatewayError(422, "privacy_review_required")
                spans = []
        spans.extend(span for _, span in occurrences(text, self.private_terms))
        return spans

    def verify_cloud_text(self, masked):
        # Match actual placeholders, so a literal "{private}" cannot substitute for a token.
        if TOKEN.split(masked) not in self.templates:
            raise GatewayError(422, "privacy_review_required")
