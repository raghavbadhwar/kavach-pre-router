"""Run the installed Codex CLI with an approved, typed document projection."""

import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
from tempfile import TemporaryDirectory, TemporaryFile

from . import documents, qualification
from .codex_privacy import CODEX_PROMPTS, PROMPT_INSTRUCTIONS, DisclosurePolicy
from .codex_relay import CodexRelay
from .errors import GatewayError
from .policy import ReviewRequired, TASKS
from .review import Wire, json_bytes
from .security import assert_active, require_capability
from .task_result import answer_from_facts, answer_matches


DOCUMENT_SUMMARY = "/internal/v1/document-summary"
CODEX_SUMMARY = DOCUMENT_SUMMARY + "/codex"
CODEX_ROUTES = {CODEX_SUMMARY, CODEX_PROMPTS}
BWRAP = "/usr/bin/bwrap"
_AUTH_LIMIT = 128 * 1024
_ANSWER_LIMIT = 16 * 1024
_BASE_URLS = {
    "apikey": "https://api.openai.com/v1",
    "chatgpt": "https://chatgpt.com/backend-api/codex",
}
_CONFIG = (
    'approval_policy="never"', 'cli_auth_credentials_store="file"', 'web_search="disabled"',
    'project_doc_max_bytes=0', 'check_for_update_on_startup=false', 'analytics.enabled=false',
    'feedback.enabled=false', 'features.shell_tool=false', 'features.unified_exec=false',
    'features.hooks=false', 'features.plugins=false', 'features.apps=false',
    'features.browser_use=false', 'features.computer_use=false', 'features.artifact=false',
    'features.code_mode=false', 'features.code_mode_host=false', 'features.multi_agent=false',
    'features.auth_elicitation=false',
    'features.api_key_model_discovery=false', 'features.enable_request_compression=false',
    'model_provider="kavach"', 'model_providers.kavach.name="Kavach"',
    'model_providers.kavach.wire_api="responses"', 'model_providers.kavach.env_key="KAVACH_CODEX_SESSION"',
    'model_providers.kavach.supports_websockets=false', 'model_providers.kavach.request_max_retries=0',
    'model_providers.kavach.stream_max_retries=0',
)


def project(scope, source, vault, policy):
    try:
        text = documents.qualification_input(source, scope.domain)
        fields = json.loads(qualification.task_text(text, scope, vault, policy))
    except ReviewRequired:
        raise GatewayError(422, "document_summary_held") from None
    return {field: fields[field] for field in TASKS[scope.domain, scope.task]}


def proposal_wire(scope, operation):
    if operation.get("path") == CODEX_PROMPTS:
        prompt = operation["masked_prompt"]
        instructions = PROMPT_INSTRUCTIONS
    else:
        prompt = json_bytes({
            "task_id": operation["task_id"], "facts": operation["projection"],
        }).decode("utf-8")
        instructions = qualification.task_instruction(scope.task)
    return Wire("application/json", json_bytes({
        "model": operation["model"], "instructions": instructions,
        "input": [{"type": "message", "role": "user", "content": [{"type": "input_text", "text": prompt}]}],
        "stream": True, "store": False, "tools": [], "parallel_tool_calls": False,
    }))


def summary(scope, facts, verification):
    return {"answer": answer_from_facts(scope.task, facts),
            "kavach_verification": {"task": scope.task, "state": verification}}


def _open_regular(path):
    fd = os.open(path, os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW | os.O_NONBLOCK)
    stream = os.fdopen(fd, "rb")
    if not stat.S_ISREG(os.fstat(fd).st_mode):
        stream.close()
        raise ValueError
    return stream


def _identity(stream):
    info = os.fstat(stream.fileno())
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


class CodexSummary:
    """Enable only under explicit operator configuration on an isolated Linux host."""

    @classmethod
    def from_env(cls):
        model = os.getenv("KAVACH_CODEX_MODEL")
        executable = os.getenv("KAVACH_CODEX_EXECUTABLE")
        auth_file = os.getenv("KAVACH_CODEX_AUTH_FILE")
        if all(value is None for value in (model, executable, auth_file)):
            return None
        try:
            if (not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]{0,100}", model or "")
                    or not executable or not auth_file or not os.access(BWRAP, os.X_OK)
                    or not Path(executable).is_absolute() or not Path(auth_file).is_absolute()):
                raise ValueError
            disclosure = DisclosurePolicy.load(os.getenv("KAVACH_CODEX_DISCLOSURE_FILE"))
            return cls(model, Path(executable).resolve(strict=True), Path(auth_file), disclosure)
        except (OSError, ValueError, RecursionError):
            raise RuntimeError("Check the Codex executable, login, model, disclosure policy and Bubblewrap.") from None

    def __init__(self, model, executable, auth_file, disclosure=DisclosurePolicy()):
        self.model = model
        self.executable = executable
        self.auth_file = auth_file
        self.disclosure = disclosure
        with _open_regular(executable) as stream:
            if not os.access(executable, os.X_OK):
                raise ValueError
            self.executable_identity = _identity(stream)
            binary_digest = hashlib.file_digest(stream, "sha256").hexdigest()
            if self.executable_identity != _identity(stream):
                raise ValueError
        auth, mode, _ = self._auth()
        self.auth_digest = hashlib.sha256(auth).hexdigest()
        fingerprint = hashlib.sha256(json_bytes([
            model, binary_digest, self.auth_digest, disclosure.digest,
            *(hashlib.sha256(Path(__file__).with_name(module).read_bytes()).hexdigest()
              for module in ("codex_summary.py", "codex_relay.py", "codex_privacy.py",
                             "protection.py", "person_context.py", "structural_packs.py")),
        ])).hexdigest()
        self.url = _BASE_URLS[mode] + "/responses"
        self.destination = self.url + "#codex-cli-" + fingerprint

    def _auth(self):
        with _open_regular(self.auth_file) as stream:
            info = os.fstat(stream.fileno())
            if info.st_uid != os.geteuid() or info.st_mode & 0o077:
                raise ValueError
            raw = stream.read(_AUTH_LIMIT + 1)
        if len(raw) > _AUTH_LIMIT:
            raise ValueError
        auth = json.loads(raw)
        if not isinstance(auth, dict):
            raise ValueError
        mode = auth.get("auth_mode")
        if mode is None and isinstance(auth.get("OPENAI_API_KEY"), str):
            mode = "apikey"
        headers = {"Content-Type": "application/json", "Accept": "text/event-stream", "Originator": "codex_cli_rs"}
        if mode == "apikey":
            token = auth.get("OPENAI_API_KEY")
        elif mode == "chatgpt" and isinstance(tokens := auth.get("tokens"), dict):
            token = tokens.get("access_token")
            account = tokens.get("account_id")
            if not isinstance(account, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", account):
                raise ValueError
            headers["ChatGPT-Account-Id"] = account
        else:
            raise ValueError
        if not isinstance(token, str) or not re.fullmatch(r"[!-~]{1,16384}", token):
            raise ValueError
        headers["Authorization"] = "Bearer " + token
        return raw, mode, headers

    def run(self, scope, wire, facts):
        result, _ = self.complete(scope, wire)
        expected = answer_from_facts(scope.task, facts)
        state = "model_confirmed" if answer_matches(result, expected) else "locally_corrected"
        return summary(scope, facts, state)

    def complete(self, scope, wire):
        """Use native Codex for one request through the policy-bound sender."""
        self.disclosure.assert_current()
        try:
            auth, _, headers = self._auth()
            with _open_regular(self.executable) as binary, TemporaryDirectory(prefix="kavach-codex-") as output:
                if (hashlib.sha256(auth).hexdigest() != self.auth_digest
                        or _identity(binary) != self.executable_identity):
                    raise GatewayError(409, "codex_configuration_changed")
                require_capability(scope, "submit")
                if scope.policy != "CLOUD_ALLOWED":
                    raise GatewayError(403, "external_forbidden")
                relay = CodexRelay(self.url, headers, wire, scope, self.disclosure.assert_current)
                with relay.listen() as origin, TemporaryFile() as arguments:
                    arguments.write(b"--setenv\0KAVACH_CODEX_SESSION\0" + relay.key.encode("ascii") + b"\0")
                    arguments.seek(0)
                    subprocess.run(
                        self._command(binary.fileno(), output, origin, arguments.fileno()),
                        input=relay.prompt.encode("utf-8"),
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                        pass_fds=(binary.fileno(), arguments.fileno()), timeout=35, check=True,
                    )
                if not relay.accepted:
                    raise ValueError
                with _open_regular(Path(output) / "answer") as stream:
                    result = stream.read(_ANSWER_LIMIT + 1)
                if not result.strip() or len(result) > _ANSWER_LIMIT:
                    raise ValueError
                result = result.decode("utf-8")
        except (OSError, ValueError, RecursionError, subprocess.SubprocessError):
            raise GatewayError(502, "codex_summary_failed") from None
        assert_active(scope)
        return result, relay.prompt

    def _command(self, executable, output, origin, arguments):
        config = (*_CONFIG, f'model_providers.kavach.base_url="{origin}/v1"', f'chatgpt_base_url="{origin}"')
        flags = [item for setting in config for item in ("-c", setting)]
        return [
            BWRAP, "--unshare-all", "--share-net", "--die-with-parent", "--new-session",
            "--hostname", "kavach", "--cap-drop", "ALL",
            "--clearenv", "--proc", "/proc", "--dev", "/dev", "--tmpfs", "/tmp",
            "--ro-bind", "/usr/bin", "/usr/bin", "--ro-bind", "/usr/lib", "/usr/lib",
            "--ro-bind-try", "/usr/lib64", "/usr/lib64", "--symlink", "usr/bin", "/bin",
            "--symlink", "usr/lib", "/lib", "--symlink", "usr/lib64", "/lib64",
            "--ro-bind", f"/proc/self/fd/{executable}", "/codex",
            "--bind", output, "/output", "--dir", "/work", "--chdir", "/work",
            "--setenv", "PATH", "/usr/bin", "--setenv", "HOME", "/home",
            "--dir", "/home", "--dir", "/codex-home", "--setenv", "CODEX_HOME", "/codex-home",
            "--args", str(arguments),
            "/codex", "exec", "--model", self.model, "--sandbox", "read-only", "--ephemeral",
            "--ignore-user-config", "--ignore-rules", "--skip-git-repo-check",
            "--output-last-message", "/output/answer", *flags, "-",
        ]
