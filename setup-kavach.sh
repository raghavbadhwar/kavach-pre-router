#!/usr/bin/env bash
set -euo pipefail

ROOT=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
DATA_DIR=${KAVACH_DATA_DIR:-"$ROOT/kavach-data/assist"}
PYTHON=${KAVACH_PYTHON:-python3.12}
INSTALL=1
MANAGED=1
umask 077
POLICY=ONPREM_ONLY
DRAFTS_ONLY=0
AGENT=
AGENT_CONFIG=
NER_ASSETS=
GLINER_ASSETS=
HYBRID=0
WITH_NER=0
NER_PROFILE=standard
while (($#)); do
  case "$1" in
    --data-dir) [[ $# -ge 2 ]] || { echo "Missing value for --data-dir" >&2; exit 2; }; DATA_DIR=$2; shift 2 ;;
    --python) [[ $# -ge 2 ]] || { echo "Missing value for --python" >&2; exit 2; }; PYTHON=$2; shift 2 ;;
    --no-install) INSTALL=0; MANAGED=0; shift ;;
    --external-local) MANAGED=0; shift ;;
    --cloud) POLICY=CLOUD_ALLOWED; MANAGED=0; shift ;;
    --drafts-only) DRAFTS_ONLY=1; shift ;;
    --agent) [[ $# -ge 2 ]] || { echo "Missing value for --agent" >&2; exit 2; }; AGENT=$2; shift 2 ;;
    --agent-config) [[ $# -ge 2 ]] || { echo "Missing value for --agent-config" >&2; exit 2; }; AGENT_CONFIG=$2; shift 2 ;;
    --ner-assets) [[ $# -ge 2 && -n "$2" ]] || { echo "Missing value for --ner-assets" >&2; exit 2; }; NER_ASSETS=$2; shift 2 ;;
    --gliner-assets) [[ $# -ge 2 && -n "$2" ]] || { echo "Missing value for --gliner-assets" >&2; exit 2; }; GLINER_ASSETS=$2; shift 2 ;;
    --with-ner|--with-gliner|--with-compact-ner|--with-hybrid-ner)
      if ((WITH_NER)); then echo "Select one local detector." >&2; exit 2; fi
      WITH_NER=1
      case "$1" in
        --with-gliner) NER_PROFILE=gliner ;;
        --with-compact-ner) NER_PROFILE=compact ;;
        --with-hybrid-ner) NER_PROFILE=compact; HYBRID=1 ;;
      esac
      shift ;;
    -h|--help) echo "Usage: setup-kavach.sh [--data-dir DIR] [--python PYTHON3.12] [--no-install] [--external-local] [--cloud [--drafts-only]] [--agent codex|claude|hermes [--agent-config PATH]] [--ner-assets DIR [--gliner-assets DIR] | --with-ner | --with-compact-ner | --with-gliner | --with-hybrid-ner]"; exit 0 ;;
    *) echo "Unknown option: $1" >&2; exit 2 ;;
  esac
done
if ((DRAFTS_ONLY)) && [[ "$POLICY" != CLOUD_ALLOWED || -z ${KAVACH_OPENROUTER_MODEL:-} || -z ${KAVACH_OPENROUTER_PROVIDER:-} ]]; then
  echo "--drafts-only requires --cloud, KAVACH_OPENROUTER_PROVIDER and KAVACH_OPENROUTER_MODEL." >&2
  exit 2
fi
if [[ -n "$AGENT_CONFIG" && -z "$AGENT" ]]; then
  echo "--agent-config requires --agent so the host format is explicit." >&2
  exit 2
fi
if [[ -n "$AGENT" && ! "$AGENT" =~ ^(codex|claude|hermes)$ ]]; then
  echo "Choose --agent codex, claude, or hermes." >&2
  exit 2
fi
if ((WITH_NER && !INSTALL)); then
  echo "For downloads omit --no-install. For staged detectors use --ner-assets DIR and optional --gliner-assets DIR." >&2
  exit 2
fi
if ((HYBRID)); then
  GLINER_ASSETS=${GLINER_ASSETS:-"$DATA_DIR/gliner-ner-assets"}
elif [[ -n "$GLINER_ASSETS" && ( -z "$NER_ASSETS" || $WITH_NER -eq 1 ) ]]; then
  echo "Pair --gliner-assets with a staged compact --ner-assets directory or --with-hybrid-ner." >&2
  exit 2
fi
if ((WITH_NER)) && [[ -z "$NER_ASSETS" ]]; then
  NER_ASSETS="$DATA_DIR/ner-assets"
  if [[ $NER_PROFILE != standard ]]; then NER_ASSETS="$DATA_DIR/$NER_PROFILE-ner-assets"; fi
fi
if [[ "$NER_ASSETS$GLINER_ASSETS" == *$'\n'* || "$NER_ASSETS$GLINER_ASSETS" == *$'\r'* ]]; then
  echo "Use single-line model paths." >&2
  exit 2
fi
if [[ -n "$GLINER_ASSETS" && $(realpath -m -- "$NER_ASSETS") == "$(realpath -m -- "$GLINER_ASSETS")" ]]; then
  echo "The two models require separate directories." >&2
  exit 2
fi
[[ $(uname -s) == Linux ]] || { echo "Kavach setup requires Linux." >&2; exit 1; }
NEW_DATA_DIR=0
[[ -d "$DATA_DIR" ]] || NEW_DATA_DIR=1
DATA_DIR=$(mkdir -p -- "$DATA_DIR" && cd -- "$DATA_DIR" && pwd -P)
if ((NEW_DATA_DIR)); then chmod 700 "$DATA_DIR"; fi
[[ $(stat -c '%a' "$DATA_DIR") == 700 ]] || {
  echo "Data directory must be private (mode 700): $DATA_DIR" >&2
  exit 1
}
exec 9<"$DATA_DIR"
flock -n 9 || { echo "Setup is already running for this directory." >&2; exit 1; }
VENV="$DATA_DIR/.venv"
if ((INSTALL)); then
  command -v "$PYTHON" >/dev/null || { echo "Python 3.12 is required (use --python)."; exit 1; }
  "$PYTHON" -c 'import sys; assert sys.version_info[:2] == (3, 12), "Python 3.12 required"'
  if [[ ! -x "$VENV/bin/python" ]]; then "$PYTHON" -m venv "$VENV"; fi
  [[ $("$VENV/bin/python" -c 'import sys; print("%d.%d" % sys.version_info[:2])') == 3.12 ]] || { echo "Existing data venv is not Python 3.12." >&2; exit 1; }
  PIP_ARGS=(--require-hashes -r "$ROOT/requirements.lock")
  if [[ -n ${KAVACH_WHEELHOUSE:-} ]]; then PIP_ARGS=(--no-index --find-links "$KAVACH_WHEELHOUSE" "${PIP_ARGS[@]}"); fi
  "$VENV/bin/python" -m pip install "${PIP_ARGS[@]}"
else
  if [[ ! -x "$VENV/bin/python" ]]; then VENV=${KAVACH_VENV:-"${VIRTUAL_ENV:-}"}; fi
  [[ -n "$VENV" && -x "$VENV/bin/python" ]] || { echo "--no-install requires KAVACH_VENV or an active virtualenv." >&2; exit 1; }
fi
PY="$VENV/bin/python"
OP=("$PY" -m kavach_prerouter.operator)
export PYTHONPATH="$ROOT"
export PYTHONSAFEPATH=1

if [[ -n "$NER_ASSETS" || $WITH_NER -eq 1 ]]; then
  if ((INSTALL)); then
    NER_PIP_ARGS=(--require-hashes -r "$ROOT/evaluation/local-ner-requirements.lock")
    if [[ -n ${KAVACH_WHEELHOUSE:-} ]]; then
      NER_PIP_ARGS=(--no-index --find-links "$KAVACH_WHEELHOUSE" "${NER_PIP_ARGS[@]}")
    fi
    "$PY" -m pip install "${NER_PIP_ARGS[@]}"
  fi
  if ((WITH_NER)) && [[ -z ${KAVACH_WHEELHOUSE:-} ]]; then
    "$PY" -m evaluation.stage_local_ner "$NER_ASSETS" --profile "$NER_PROFILE"
    if ((HYBRID)); then "$PY" -m evaluation.stage_local_ner "$GLINER_ASSETS" --profile gliner; fi
  fi
  [[ -d "$NER_ASSETS" ]] || { echo "--ner-assets must name an existing directory." >&2; exit 1; }
  NER_ASSETS=$(realpath -- "$NER_ASSETS")
  if [[ -n "$GLINER_ASSETS" ]]; then
    [[ -d "$GLINER_ASSETS" ]] || { echo "--gliner-assets must name an existing directory." >&2; exit 1; }
    GLINER_ASSETS=$(realpath -- "$GLINER_ASSETS")
    NER_PROFILE=compact
  fi
  if ((INSTALL)) || [[ -n "$GLINER_ASSETS" ]]; then
    "$PY" - "$NER_ASSETS" "$GLINER_ASSETS" "$WITH_NER" "$NER_PROFILE" <<'PYNER'
import sys
from kavach_prerouter.local_ner import MODELS, load_ner
primary, secondary, managed, profile = sys.argv[1:]
load_ner(primary, MODELS[profile] if managed == "1" or secondary else None)
if secondary:
    load_ner(secondary, MODELS["gliner"])
PYNER
  fi
fi

if ((MANAGED)); then
  [[ $(uname -m) == x86_64 ]] || { echo "Use --external-local outside Linux x86_64." >&2; exit 1; }
  ACTION=stage
  if [[ -n ${KAVACH_WHEELHOUSE:-} ]]; then ACTION=verify; fi
  "$PY" -m evaluation.qualification.model "$ACTION" --asset-dir "$DATA_DIR/assets" >/dev/null
fi
POLICY_FILE="$DATA_DIR/policy.json"
if ((DRAFTS_ONLY)); then
  # Only seed a new directory. Repeats must match the exact public policy.
  "$PY" - "$POLICY_FILE" <<'PYDRAFT'
import json, os, sys
from pathlib import Path
from kavach_prerouter.connected_provider import valid_route
from kavach_prerouter.drafts import templates
from kavach_prerouter.local_transport import read_private

path = Path(sys.argv[1])
provider, model = os.environ["KAVACH_OPENROUTER_PROVIDER"], os.environ["KAVACH_OPENROUTER_MODEL"]
if not valid_route(provider, model) or max(len(provider), len(model)) > 101:
    raise SystemExit("Invalid OpenRouter provider or model.")
cloud = dict(applications=["personal"], model=model, provider=provider, templates=templates())
policy = dict(schema_version=1, local_model="kavach-local", applications=["personal"], cloud=cloud)
data = (json.dumps(policy, indent=2) + "\n").encode()
try:
    with path.open("xb") as stream:
        stream.write(data)
except FileExistsError:
    try:
        if read_private(path, 65536) != data:
            raise ValueError
    except (ValueError, OSError):
        raise SystemExit("Policy differs. Keep it and use a new private --data-dir for --drafts-only.")
PYDRAFT
fi
for key in signing-key storage-key; do
  file="$DATA_DIR/$key"
  if [[ ! -e "$file" ]]; then "${OP[@]}" keygen --output "$file" >/dev/null; fi
  [[ -f "$file" && ! -L "$file" ]] || { echo "Invalid key file: $key" >&2; exit 1; }
  chmod 600 "$file"
done
REVOCATIONS="$DATA_DIR/revocations.sqlite"
if [[ ! -e "$REVOCATIONS" ]]; then "${OP[@]}" init-ledger --revocations "$REVOCATIONS" >/dev/null; fi
[[ -f "$REVOCATIONS" && ! -L "$REVOCATIONS" ]] || { echo "Invalid revocation ledger." >&2; exit 1; }
chmod 600 "$REVOCATIONS"
if [[ ! -e "$POLICY_FILE" ]]; then
  # Short typed references help the bundled CPU model copy identifiers. This
  # setting has no effect on a later switch to a cloud-scoped credential.
  LOCAL_OPTIONS=
  if ((MANAGED)); then LOCAL_OPTIONS=',"local_semantic_aliases":true'; fi
  printf '{"schema_version":1,"local_model":"kavach-local","applications":["personal"]%s}\n' "$LOCAL_OPTIONS" > "$POLICY_FILE"
fi
[[ -f "$POLICY_FILE" && ! -L "$POLICY_FILE" ]] || { echo "Invalid policy file." >&2; exit 1; }
chmod 600 "$POLICY_FILE"

revoke_file() {
  local tokenfile=$1 id
  [[ -f "$tokenfile" ]] || return 0
  id=$("$PY" - "$tokenfile" <<'PY'
import base64, json, pathlib, sys
try:
    payload = pathlib.Path(sys.argv[1]).read_text().strip().split('.')[1]
    payload += '=' * (-len(payload) % 4)
    print(json.loads(base64.urlsafe_b64decode(payload))['jti'])
except Exception:
    raise SystemExit(1)
PY
  ) || { echo "Cannot safely rotate an existing credential." >&2; exit 1; }
  "${OP[@]}" revoke --revocations "$REVOCATIONS" --credential-id "$id" >/dev/null
}
STAGING=$(mktemp -d "$DATA_DIR/.rotate.XXXXXXXX")
trap 'rm -rf -- "$STAGING"' EXIT
issue() {
  local actor=$1 caps=(); shift
  while (($#)); do caps+=(--capability "$1"); shift; done
  "${OP[@]}" issue --tenant local --matter default --session default --domain privacy --task assist \
    --application personal --actor "$actor" --policy "$POLICY" --ttl 900 \
    "${caps[@]}" --signing-key "$DATA_DIR/signing-key" --revocations "$REVOCATIONS" --output "$STAGING/$actor.token" >/dev/null
}
issue human submit reveal
issue agent submit
for actor in human agent; do
  revoke_file "$DATA_DIR/$actor.token"
  mv -T -- "$STAGING/$actor.token" "$DATA_DIR/$actor.token"
done

cat > "$STAGING/kavach" <<'LAUNCHER'
#!/usr/bin/env bash
set -euo pipefail
DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
ROOT=$(cat "$DIR/repository.path")
PY="$DIR/.venv/bin/python"
if [[ ! -x "$PY" ]]; then
  # A host launching MCP may have no shell environment from setup.
  PY="${KAVACH_VENV:-$(cat "$DIR/venv.path")}/bin/python"
  [[ -x "$PY" ]] || { echo "Setup environment missing. Run setup-kavach.sh again." >&2; exit 1; }
fi
export PYTHONPATH="$ROOT"
export PYTHONSAFEPATH=1
case "${1:-serve}" in
  ask) shift; exec "$PY" -m kavach_prerouter.client ask --token-file "$DIR/human.token" "$@" ;;
  draft) shift; exec "$PY" -m kavach_prerouter.drafts --token-file "$DIR/agent.token" "$@" ;;
  mcp|pipe|receipt-key) ACTION="$1"; shift; exec "$PY" -m kavach_prerouter.client "$ACTION" --token-file "$DIR/agent.token" "$@" ;;
  connect) shift; exec "$PY" -m kavach_prerouter.connect "$DIR/agent.token" "$@" ;;
  submit) shift; exec "$PY" -m kavach_prerouter.reviewer submit --token-file "$DIR/human.token" "$@" ;;
  review)
    shift
    exec "$PY" -m kavach_prerouter.reviewer "$@"
    ;;
  dispatch)
    shift
    [[ $# -ge 1 ]] || { echo "dispatch requires a review identifier." >&2; exit 2; }
    REVIEW_ID=$1
    shift
    GATEWAY_ARGS=()
    REVIEW_ARGS=()
    while (($#)); do
      case "$1" in
        --gateway) [[ $# -ge 2 ]] || { echo "--gateway needs a value." >&2; exit 2; }; GATEWAY_ARGS+=(--gateway "$2"); shift 2 ;;
        --gateway=*) GATEWAY_ARGS+=(--gateway "${1#*=}"); shift ;;
        *) REVIEW_ARGS+=("$1"); shift ;;
      esac
    done
    exec "$PY" -m kavach_prerouter.reviewer "${GATEWAY_ARGS[@]}" --token-file "$DIR/human.token" "$REVIEW_ID" assist-dispatch "${REVIEW_ARGS[@]}"
    ;;
  serve) shift || : ;;
  *) echo 'Usage: kavach [serve [args] | ask [args] | draft KIND [args] | mcp [args] | pipe [args] | receipt-key [args] | connect [--gateway ORIGIN] -- COMMAND [args] | submit [args] | review [args] | dispatch REVIEW_ID [args]]' >&2; exit 2 ;;
esac
export KAVACH_PROFILE=high-assurance
export KAVACH_GATEWAY_SIGNING_KEY_FILE="$DIR/signing-key"
export KAVACH_STORAGE_KEY_FILE="$DIR/storage-key"
export KAVACH_REVOCATION_DB="$DIR/revocations.sqlite"
export KAVACH_DB="$DIR/vault.sqlite"
export KAVACH_REVIEW_DB="$DIR/reviews.sqlite"
export KAVACH_ASSIST_POLICY_FILE="$DIR/policy.json"
if [[ -f "$DIR/ner-assets.path" ]]; then
  mapfile -t models < "$DIR/ner-assets.path"
  (( ${#models[@]} == 1 || ${#models[@]} == 2 )) || { echo "Invalid detector selection." >&2; exit 1; }
  export KAVACH_ASSIST_NER_DIR="${models[0]}"
  if (( ${#models[@]} == 2 )); then export KAVACH_ASSIST_GLINER_DIR="${models[1]}"; fi
fi
if [[ -e "$DIR/managed" ]]; then
  export KAVACH_MANAGED_ASSETS="$DIR/assets"
  exec "$PY" -m kavach_prerouter.local_runtime "$@"
fi
exec "$PY" -m kavach_prerouter "$@"
LAUNCHER
if [[ -n "$NER_ASSETS" ]]; then
  # Keep the pair together when replacing an existing detector selection.
  printf '%s\n' "$NER_ASSETS" > "$STAGING/ner-assets.path"
  if [[ -n "$GLINER_ASSETS" ]]; then printf '%s\n' "$GLINER_ASSETS" >> "$STAGING/ner-assets.path"; fi
elif [[ -f "$DATA_DIR/ner-assets.path" ]]; then
  cp -- "$DATA_DIR/ner-assets.path" "$STAGING/ner-assets.path"
fi
if ((MANAGED)); then
  touch "$DATA_DIR/managed"
elif ((INSTALL)); then
  rm -f -- "$DATA_DIR/managed"
fi
chmod 700 "$STAGING/kavach"
printf '%s\n' "$ROOT" > "$STAGING/repository.path"
realpath -e -- "$VENV" > "$STAGING/venv.path"
mv -T -- "$STAGING/venv.path" "$DATA_DIR/venv.path"
mv -T -- "$STAGING/repository.path" "$DATA_DIR/repository.path"
mv -T -- "$STAGING/kavach" "$DATA_DIR/kavach"
if [[ -f "$STAGING/ner-assets.path" ]]; then
  mv -T -- "$STAGING/ner-assets.path" "$DATA_DIR/ner-assets.path"
  chmod 600 "$DATA_DIR/ner-assets.path"
fi
if [[ -n "$AGENT" ]]; then
  "$PY" - "$AGENT" "$AGENT_CONFIG" "$DATA_DIR/kavach" "$DATA_DIR" <<'PY'
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import tomllib

agent, explicit, launcher, data_dir = sys.argv[1:]
launcher = str(Path(launcher).resolve())
data_dir = Path(data_dir).resolve()
entry = {"command": launcher, "args": ["mcp"]}
if explicit:
    target = Path(explicit).expanduser()
elif agent == "codex":
    target = Path.home() / ".codex" / "config.toml"
elif agent == "claude":
    target = Path.home() / ".claude.json"
else:
    target = data_dir / "agent-configs" / "hermes-mcp.json"

if target.is_symlink():
    raise SystemExit("Refusing to replace a symbolic-link agent configuration.")
target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
existing = target.read_text(encoding="utf-8") if target.exists() else ""
if agent == "codex":
    parsed = tomllib.loads(existing) if existing.strip() else {}
    servers = parsed.get("mcp_servers", {})
    if not isinstance(servers, dict):
        raise SystemExit("Codex config has an invalid mcp_servers section.")
    current = servers.get("kavach")
    if current is not None and current != entry:
        raise SystemExit("Codex already has a different MCP server named kavach.")
    if current == entry:
        raise SystemExit(0)
    suffix = "" if not existing or existing.endswith("\n") else "\n"
    output = existing + suffix + '[mcp_servers.kavach]\ncommand = ' + json.dumps(launcher) + '\nargs = ["mcp"]\n'
else:
    try:
        parsed = json.loads(existing) if existing.strip() else {}
    except json.JSONDecodeError:
        raise SystemExit("Agent config is not valid JSON.") from None
    if not isinstance(parsed, dict):
        raise SystemExit("Agent config root must be a JSON object.")
    key = "mcpServers"
    servers = parsed.setdefault(key, {})
    if not isinstance(servers, dict):
        raise SystemExit("Agent config has an invalid mcpServers section.")
    current = servers.get("kavach")
    if current is not None and current != entry:
        raise SystemExit("Agent already has a different MCP server named kavach.")
    if current == entry:
        raise SystemExit(0)
    servers["kavach"] = entry
    output = json.dumps(parsed, indent=2, ensure_ascii=False) + "\n"

if target.exists():
    backup = target.with_name(target.name + ".bak")
    index = 1
    while backup.exists():
        backup = target.with_name(target.name + f".bak.{index}")
        index += 1
    shutil.copy2(target, backup)

fd, temporary = tempfile.mkstemp(prefix="." + target.name + ".", dir=target.parent)
try:
    mode = (target.stat().st_mode & 0o777) if target.exists() else 0o600
    os.fchmod(fd, mode)
    with os.fdopen(fd, "w", encoding="utf-8") as stream:
        stream.write(output)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, target)
finally:
    if os.path.exists(temporary):
        os.unlink(temporary)
PY
fi
echo "Kavach setup complete. Run: $DATA_DIR/kavach serve"
