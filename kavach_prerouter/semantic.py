"""Optional offline proposal generation with exact source grounding."""

import hashlib
import json
import os
import re
import selectors
import signal
import subprocess
import tarfile
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

from .policy import EMAIL, INSTRUCTIONS, MARKER, TASKS, UNCERTAIN, ReviewRequired


_MODEL_NAMES = {"qwen2.5-0.5b", "qwen2.5-1.5b"}
_MAX_SOURCE_BYTES = 4096
_MAX_QUOTE_CHARS = 160
_MAX_RESULT_BYTES = 4096
_MAX_TOKENS = 192
_MAX_SECONDS = 18
_SPECIAL = re.compile(r"<\|(?:im_start|im_end|endoftext)\|>|\x1b")
_DIGIT_SEPARATOR = r"[,.:/-]"
_DESCRIPTIONS = {
    "monthly_income": "monthly take-home income amount",
    "existing_payment": "total monthly payments already owed",
    "proposed_payment": "new proposed monthly installment amount",
    "filing_date": "actual filing or lodging date",
    "deadline_date": "final date the response is due",
    "appointment_date": "calendar date the appointment takes place",
    "start_time": "time of day the appointment starts",
    "duration_minutes": "length of time the appointment lasts",
}


@dataclass(frozen=True, slots=True)
class Proposal:
    field: str
    start: int
    end: int


def _json(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _unique_pairs(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError
    return result


def _validate_source(text):
    try:
        if not isinstance(text, str) or not 1 <= len(text.encode("utf-8")) <= _MAX_SOURCE_BYTES:
            raise ReviewRequired
    except UnicodeError:
        raise ReviewRequired from None
    if (
        INSTRUCTIONS.search(text) or UNCERTAIN.search(EMAIL.sub("", text))
        or MARKER.search(text) or _SPECIAL.search(text) or "?" in text
        or re.search(r"[\u202a-\u202e\u2066-\u2069]", text)
        or any(character < " " and character not in "\n\r\t" for character in text)
    ):
        raise ReviewRequired


def _schema(fields):
    props = {name: {"type": "string", "minLength": 1, "maxLength": _MAX_QUOTE_CHARS} for name in fields}
    return _json({"oneOf": [
        {"type": "object", "properties": props, "required": list(props), "additionalProperties": False},
        {"type": "object", "properties": {"abstain": {"const": True}},
         "required": ["abstain"], "additionalProperties": False},
    ]})


def _prompt(text, fields, crosscheck):
    # The pinned Qwen tokenizer uses ChatML. Source is quoted data in user
    # context and reserved ChatML markers are excluded before this point.
    if crosscheck:
        instructions = (
            "Independently verify which exact source literals prove the listed fields. "
            "Use no inference or arithmetic. If anything is missing or ambiguous, return {\"abstain\":true}."
        )
    else:
        instructions = (
            "Extract a short exact source quotation for each listed field. "
            "Return {\"abstain\":true} if any field is missing, disputed, or unclear."
        )
    instructions += (
        " Keep source spelling and units unchanged. Give the literal itself, not a rewrite. "
        "Do not return private names, account IDs, or irrelevant values. Output one JSON object."
    )
    source = {"fields": {field: _DESCRIPTIONS[field] for field in fields}, "record": text}
    return (
        "<|im_start|>system\n" + instructions + "<|im_end|>\n<|im_start|>user\n"
        + _json(source) + "<|im_end|>\n<|im_start|>assistant\n"
    )


def _whole_source_literal(text, start, end):
    quote = text[start:end]
    if not quote[0].isalnum() and not quote[-1].isalnum():
        return False
    if start and quote[0].isalnum() and text[start - 1].isalnum():
        return False
    if end < len(text) and quote[-1].isalnum() and text[end].isalnum():
        return False
    if quote[0].isdigit() and re.search(rf"\d{_DIGIT_SEPARATOR}$", text[max(0, start - 2):start]):
        return False
    if quote[-1].isdigit() and re.match(rf"{_DIGIT_SEPARATOR}\d", text[end:end + 2]):
        return False
    return True


def _ground(text, fields, raw):
    try:
        candidate = json.loads(raw, object_pairs_hook=_unique_pairs)
    except (TypeError, ValueError, RecursionError):
        raise ReviewRequired from None
    if not isinstance(candidate, dict) or set(candidate) != set(fields):
        raise ReviewRequired
    result = []
    for field in fields:
        quote = candidate[field]
        if (
            not isinstance(quote, str) or quote != quote.strip() or not 1 <= len(quote) <= _MAX_QUOTE_CHARS
            or "\n" in quote or "\r" in quote or MARKER.search(quote) or not any(char.isdigit() for char in quote)
        ):
            raise ReviewRequired
        start = text.find(quote)
        end = start + len(quote)
        if start < 0 or text.find(quote, start + 1) >= 0 or not _whole_source_literal(text, start, end):
            raise ReviewRequired
        result.append(Proposal(field, start, end))
    positions = sorted((span.start, span.end) for span in result)
    if any(end > next_start for (_, end), (next_start, _) in zip(positions, positions[1:])):
        raise ReviewRequired
    return tuple(sorted(result, key=lambda span: span.field))


class OfflineProposals:
    """Require two differently ordered model passes to agree on exact spans."""

    def __init__(self, runtime):
        self.runtime = runtime
        self.identity = runtime.identity
        self.available = threading.BoundedSemaphore(1)

    def propose(self, text, domain, task):
        _validate_source(text)
        if (type(domain) is not str or type(task) is not str or (domain, task) not in TASKS
                or not self.available.acquire(blocking=False)):
            raise ReviewRequired
        try:
            fields = tuple(field for field in TASKS[domain, task] if field != "currency")
            deadline = time.monotonic() + _MAX_SECONDS
            first = _ground(text, fields, self.runtime.generate(_prompt(text, fields, False), _schema(fields), deadline))
            reverse = fields[::-1]
            second = _ground(text, reverse, self.runtime.generate(_prompt(text, reverse, True), _schema(reverse), deadline))
            if first != second:
                raise ReviewRequired
            return first
        finally:
            self.available.release()

    def close(self):
        self.runtime.close()


class SemanticPolicy:
    """Use local suggestions only when the independent policy accepts them."""

    def __init__(self, deterministic, helper):
        self.deterministic = deterministic
        self.helper = helper
        self.enabled = deterministic.enabled
        self.version = hashlib.sha256(_json([
            "kavach-offline-proposals-policy-v1", deterministic.version, helper.identity,
        ]).encode("utf-8")).hexdigest()

    def project(self, text, domain, task):
        try:
            return self.deterministic.project(text, domain, task)
        except ReviewRequired:
            # Scope, empty or disabled policy, and missing deterministic
            # corroboration cannot be made valid by a model answer.
            if (domain, task) not in self.enabled or not hasattr(self.deterministic, "corroborate_hints"):
                raise
        hints = self.helper.propose(text, domain, task)
        return self.deterministic.corroborate_hints(text, domain, task, hints)


@contextmanager
def _private_input(value):
    descriptor = os.memfd_create("kavach-local-inference", os.MFD_CLOEXEC)
    try:
        os.fchmod(descriptor, 0o600)
        with os.fdopen(os.dup(descriptor), "wb") as output:
            output.write(value.encode("utf-8"))
        os.lseek(descriptor, 0, os.SEEK_SET)
        yield descriptor
    finally:
        os.close(descriptor)


def _bounded_stdout(command, environment, descriptors, deadline):
    try:
        with subprocess.Popen(
            command, env=environment, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, pass_fds=descriptors, start_new_session=True,
        ) as process:
            try:
                with selectors.DefaultSelector() as selector:
                    selector.register(process.stdout, selectors.EVENT_READ)
                    captured = bytearray()
                    while True:
                        remaining = deadline - time.monotonic()
                        if remaining <= 0 or not selector.select(remaining):
                            raise ReviewRequired
                        chunk = os.read(process.stdout.fileno(), _MAX_RESULT_BYTES + 1)
                        if not chunk:
                            break
                        captured += chunk
                        if len(captured) > _MAX_RESULT_BYTES:
                            raise ReviewRequired
                if process.wait(timeout=max(0, deadline - time.monotonic())) != 0:
                    raise ReviewRequired
                return captured.decode("utf-8").strip().removesuffix(" [end of text]").rstrip()
            finally:
                if process.poll() is None:
                    try:
                        os.killpg(process.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
    except (OSError, UnicodeError, subprocess.TimeoutExpired):
        raise ReviewRequired from None


class LlamaCompletion:
    """Run the verified local completion binary without a listening socket."""

    @classmethod
    def from_assets(cls, assets, variant):
        from evaluation.qualification.model import verify_assets

        if variant not in _MODEL_NAMES or not hasattr(os, "memfd_create"):
            raise RuntimeError("Unsupported offline semantic runtime.")
        assets = Path(assets).resolve()
        records = verify_assets(assets, variant)
        temp = TemporaryDirectory(prefix="kavach-semantic-runtime-")
        try:
            archive_path = assets / records["runtime"]["artifact"]
            with tarfile.open(archive_path) as archive:
                archive.extractall(temp.name, filter="data")
            binary, = Path(temp.name).glob("*/llama-completion")
            home = Path(temp.name) / "home"
            home.mkdir(mode=0o700)
            model = assets / records["model"]["artifact"]
            identity = hashlib.sha256(_json({
                "contract": "kavach-offline-proposals-v1", "max_source_bytes": _MAX_SOURCE_BYTES,
                "max_tokens": _MAX_TOKENS, "max_seconds": _MAX_SECONDS,
                "asset_sha256": [value["sha256"] for value in records["files"].values()],
            }).encode()).hexdigest()
            return cls(binary, model, home, temp, identity)
        except (OSError, ValueError, tarfile.TarError):
            temp.cleanup()
            raise RuntimeError("Offline semantic assets could not be verified and prepared.") from None

    def __init__(self, binary, model, home, temporary_directory, identity):
        self.binary = binary
        self.model = model
        self._temporary_directory = temporary_directory
        self.identity = identity
        self.environment = {
            "PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "HOME": str(home), "XDG_CONFIG_HOME": str(home),
            "XDG_CACHE_HOME": str(home), "HF_HUB_OFFLINE": "1", "LANG": "C.UTF-8",
        }

    def generate(self, prompt, schema, deadline):
        if time.monotonic() >= deadline:
            raise ReviewRequired
        with _private_input(prompt) as text, _private_input(schema) as grammar:
            command = [
                "/usr/bin/unshare", "--user", "--map-root-user", "--net", "--", str(self.binary),
                "--offline", "--model", str(self.model), "--file", f"/proc/self/fd/{text}",
                "--json-schema-file", f"/proc/self/fd/{grammar}",
                "--threads", "1", "--threads-batch", "1", "--ctx-size", "4096", "--n-gpu-layers", "0",
                "--predict", str(_MAX_TOKENS), "--temp", "0", "--seed", "1729",
                "--no-display-prompt", "--no-conversation", "--simple-io", "--no-warmup", "--no-perf",
                "--color", "off",
            ]
            return _bounded_stdout(command, self.environment, (text, grammar), deadline)

    def close(self):
        self._temporary_directory.cleanup()
