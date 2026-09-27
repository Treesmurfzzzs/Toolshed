"""Shared helpers for Toolshed skill scripts. Stdlib only. Uses PyYAML for
config parsing when installed; otherwise falls back to a minimal parser
that handles the flat key:value / single-level list shape used by this
project's simpler config templates (local.yaml, audit_policy.yaml). Configs
shaped as {list_key: [{name: ..., ...}, ...]} (machines/hypervisors/
clusters/permissions .yaml) require real PyYAML - get_entry() says so
plainly rather than guessing at a fragile parse.
"""
import json
import os
import shlex
import subprocess
import sys
import threading
import time
from contextlib import contextmanager
from pathlib import Path

ERR_INVALID_INPUT = "ERR_INVALID_INPUT"
ERR_PERMISSION_DENIED = "ERR_PERMISSION_DENIED"
ERR_TIMEOUT = "ERR_TIMEOUT"
ERR_NOT_IMPLEMENTED = "ERR_NOT_IMPLEMENTED"
# The contract has exactly the four codes above. Finer-grained names some skills use
# are aliases, so a "not found" or "conflict" still reaches callers as ERR_INVALID_INPUT
# (with the detail in the message) instead of crashing the skill with AttributeError.
ERR_NOT_FOUND = ERR_CONFLICT = ERR_QUOTA_EXCEEDED = ERR_PRECONDITION_FAILED = ERR_INVALID_INPUT
ERR_INTERNAL = "ERR_INTERNAL"   # what the runtime reports for a crashed skill


def toolshed_root():
    # skills/_lib/toolshed_common.py -> parents[2] is the toolshed root.
    return Path(os.environ.get("TOOLSHED_ROOT", Path(__file__).resolve().parents[2]))


def _yaml_scalar(val):
    val = val.strip()
    if val[:1] not in ("'", '"') and " #" in val:
        val = val.split(" #", 1)[0].rstrip()
    if val.startswith("[") and val.endswith("]"):
        return [_yaml_scalar(v) for v in val[1:-1].split(",") if v.strip()]
    if len(val) >= 2 and val[0] == val[-1] and val[0] in "'\"":
        return val[1:-1]
    if val.lstrip("-").isdigit():
        return int(val)
    if val in ("true", "false"):
        return val == "true"
    return None if val in ("", "~", "null") else val


def _minimal_yaml_parse(text):
    """Nested maps, block lists and [flow, lists] of scalars - the shape of
    local.yaml / safety.yaml / audit_policy.yaml. Not lists of maps."""
    root = {}
    stack = [(-1, root)]  # (indent of the owning key, container)
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        indent = len(raw) - len(raw.lstrip(" "))
        while indent <= stack[-1][0]:
            stack.pop()
        owner, container = stack[-1]
        if isinstance(container, tuple):  # "key:" awaiting its first child
            parent, key = container
            container = parent[key] = [] if line.startswith("-") else {}
            stack[-1] = (owner, container)
        if line.startswith("-"):
            if isinstance(container, list):
                container.append(_yaml_scalar(line[1:]))
            continue
        key, sep, val = line.partition(":")
        if not sep or not isinstance(container, dict):
            continue
        key = key.strip()
        if val.strip():
            container[key] = _yaml_scalar(val)
        else:
            container[key] = None
            stack.append((indent, (container, key)))
    return root


def load_yaml(path):
    path = Path(path)
    if not path.exists():
        return None
    text = path.read_text(encoding="utf-8")
    try:
        import yaml  # type: ignore
        return yaml.safe_load(text) or {}
    except ImportError:
        return _minimal_yaml_parse(text)


def load_config_section(filename, section=None):
    data = load_yaml(toolshed_root() / "config" / filename)
    if data is None:
        return {}
    return data.get(section, data) if section and isinstance(data, dict) else data


def get_entry(filename, list_key, name):
    """Look up {name: ...} in a config file shaped {list_key: [{...}, ...]}.
    Requires real PyYAML - the minimal parser can't handle list-of-maps."""
    path = toolshed_root() / "config" / filename
    if not path.exists():
        return None, f"config file not found: {filename}"
    try:
        import yaml  # type: ignore
    except ImportError:
        return None, f"PyYAML required to read structured entries from {filename}"
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    for entry in data.get(list_key, []):
        if entry.get("name") == name:
            return entry, None
    return None, f"{name!r} not found in {filename}"


def _ssh_options(machine):
    """Non-interactive options shared by ssh and scp. Key auth only: BatchMode
    makes a missing key fail fast instead of waiting on a password prompt."""
    opts = ["-o", "BatchMode=yes", "-o", "ConnectTimeout=10",
            # first contact records the host key in Toolshed's own file (never
            # the user's ~/.ssh/known_hosts); a *changed* key is still refused
            "-o", "StrictHostKeyChecking=accept-new",
            "-o", f"UserKnownHostsFile={(toolshed_root() / 'state' / 'known_hosts').as_posix()}"]
    if machine.get("identity_file"):
        opts += ["-o", "IdentitiesOnly=yes", "-i", str(Path(machine["identity_file"]).expanduser())]
    return opts


def ssh_target(machine):
    host, user = machine.get("host"), machine.get("user")
    return f"{user}@{host}" if user else host


def machine_auth_error(machine):
    """None if Toolshed can reach this machine non-interactively, else why not."""
    if not machine.get("host"):
        return "machine has no host in machines.yaml"
    if machine.get("auth", "ssh_key") != "ssh_key":
        return f"auth {machine.get('auth')!r} not supported; Toolshed uses key auth only (auth: ssh_key)"
    return None


def ssh_args(machine, remote_command):
    (toolshed_root() / "state").mkdir(parents=True, exist_ok=True)
    port = ["-p", str(machine["port"])] if machine.get("port") else []
    return ["ssh"] + _ssh_options(machine) + port + [ssh_target(machine), remote_command]


def scp_args(machine, source, dest):
    """source/dest: a local path, or ("remote", path) for the machine side."""
    (toolshed_root() / "state").mkdir(parents=True, exist_ok=True)
    port = ["-P", str(machine["port"])] if machine.get("port") else []

    def spec(p):
        return f"{ssh_target(machine)}:{p[1]}" if isinstance(p, tuple) else p
    return ["scp", "-q"] + _ssh_options(machine) + port + [spec(source), spec(dest)]


def run_backend(entry, args, timeout=None, input_text=None):
    """Run a backend CLI (virsh, kubectl, ...) for a hypervisors/clusters.yaml
    entry: locally, or - when the entry has `via: <machines.yaml name>` - on
    that machine over SSH (stdin is forwarded). `via` is a transport chosen in
    config; the permission check is on the hypervisor/cluster itself."""
    via = entry.get("via")
    if not via:
        return run_cmd(args, timeout=timeout, input_text=input_text)
    machine, error = get_entry("machines.yaml", "machines", via)
    error = error or machine_auth_error(machine)
    if error:
        return "", f"via {via!r}: {error}", 127
    return run_cmd(ssh_args(machine, shlex.join(args)), timeout=timeout, input_text=input_text)


def backend_missing(entry, tool):
    """Why `tool` can't be run for this entry, or None."""
    if entry.get("via"):
        return None if which("ssh") else "ssh client not found on this machine"
    return None if which(tool) else f"{tool} CLI not found on this machine (install it, or set via: <machine>)"


def run_cmd(args, timeout=None, input_text=None, cwd=None):
    try:
        proc = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace",
                              timeout=timeout, input=input_text, cwd=cwd,
                              stdin=None if input_text is not None else subprocess.DEVNULL)
        return proc.stdout, proc.stderr, proc.returncode
    except FileNotFoundError:
        return "", f"command not found: {args[0]}", 127
    except subprocess.TimeoutExpired:
        return "", "timed out", -1


def which(cmd):
    from shutil import which as _which
    return _which(cmd) is not None


def ok(**fields):
    # A skill's own "status" field would overwrite the envelope and make a success read as a
    # failure. Keep it, under "state" (or "status_value" if "state" is taken). Name it better at source.
    if "status" in fields:
        fields["state" if "state" not in fields else "status_value"] = fields.pop("status")
    return {"status": "ok", **fields}


def err(code, message):
    return {"status": "error", "error_code": code, "message": message}


# --- concurrency + containment ------------------------------------------
# Ported from the 13th State Hierarchy's quaestors/protocol.py, where they
# were measured under concurrent load on Windows: unlocked appends from
# several writers lost records, and a lock that only caught FileExistsError
# silently failed ~5% of the time (a just-unlinked lock file on Windows is
# delete-pending and raises PermissionError instead).

class LockTimeout(Exception):
    pass


def atomic_write(path, text):
    """Publish a file in one step so concurrent readers never see it torn."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")  # unique per writer thread
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


@contextmanager
def file_lock(path, timeout=10.0, stale_after=60.0):
    """Exclusive lock for read-modify-write or append, with stale-lock recovery."""
    lock = Path(path).with_name(f"{Path(path).name}.lock")
    lock.parent.mkdir(parents=True, exist_ok=True)
    deadline = time.monotonic() + timeout
    while True:
        try:
            fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, str(os.getpid()).encode())
            os.close(fd)
            break
        except (FileExistsError, PermissionError):
            try:
                if time.time() - lock.stat().st_mtime > stale_after:
                    lock.unlink(missing_ok=True)
                    continue
            except OSError:
                pass
            if time.monotonic() > deadline:
                raise LockTimeout(f"could not lock {path} within {timeout}s") from None
            time.sleep(0.02)
    try:
        yield
    finally:
        try:
            lock.unlink(missing_ok=True)
        except OSError:
            pass  # reclaimed by the stale-lock path


def contained(path, roots):
    """Resolve path; return it if it sits inside one of roots, else None.
    resolve() collapses .., absolute paths and symlink escapes, so the check
    is on the canonical location rather than on the string."""
    target = Path(path).expanduser().resolve()
    for root in roots:
        base = Path(root).expanduser().resolve()
        if target == base or base in target.parents:
            return target
    return None


def is_path_like(argument):
    """Could this argv entry name a filesystem location? Flags are not paths;
    for --flag=value the value is checked instead. `D:name` counts: on
    Windows it is relative to D:'s own current directory, on any drive."""
    if not argument:
        return False
    if argument.startswith("-"):
        return "=" in argument and is_path_like(argument.split("=", 1)[1])
    return "/" in argument or "\\" in argument or argument.startswith("..") or os.path.isabs(argument) \
        or argument.startswith("~") or (len(argument) >= 2 and argument[1] == ":" and argument[0].isalpha())


def audit_log(entry):
    log_path = toolshed_root() / "logs" / "audit.log.jsonl"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    entry = dict(entry)
    entry.setdefault("timestamp", time.time())
    line = json.dumps(entry) + "\n"
    try:
        with file_lock(log_path, timeout=5.0):
            with open(log_path, "a", encoding="utf-8") as f:
                f.write(line)
    except LockTimeout:
        # Never lose an audit record to contention: fall back to its own file.
        spill = log_path.parent / "audit-spill"
        spill.mkdir(exist_ok=True)
        atomic_write(spill / f"{time.time_ns():019d}-{os.getpid()}.json", line)
    return log_path


def audit_query(actor=None, machine=None, since=None, limit=200):
    log_path = toolshed_root() / "logs" / "audit.log.jsonl"
    if not log_path.exists():
        return []
    out = []
    with open(log_path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                e = json.loads(line)
            except json.JSONDecodeError:
                continue
            if actor and e.get("actor") != actor:
                continue
            if machine and e.get("machine") != machine:
                continue
            if since and e.get("timestamp", 0) < since:
                continue
            out.append(e)
    return out[-limit:]


def read_stdin_or_arg():
    raw = sys.argv[1] if len(sys.argv) > 1 else sys.stdin.read()
    return json.loads(raw)


def emit_and_exit(result):
    print(json.dumps(result))
    sys.exit(0 if result.get("status") == "ok" else 1)
