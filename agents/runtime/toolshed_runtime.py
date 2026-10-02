"""Toolshed agent runtime (Phase 6).

Every skill call goes through dispatch(), which applies the shared decision
flow from agents/*.md:

  1. validate   - skill exists, payload is a JSON object
  2. authorize  - permission_guard(actor, skill, target); fail closed
  3. route      - safety_agent rule: untrusted terminal_exec -> sandbox_exec
  4. execute    - run the skill script; retry transient errors (ERR_TIMEOUT)
                  only for read-only calls, so retries are always idempotent
  5. record     - audit entry, event (logs/events.jsonl), state registry
  6. return     - the skill's own JSON result plus a `_meta` block

Skill scripts run as subprocesses with the payload on stdin, so a crash in
one skill can't take down the caller and every skill keeps working as a
standalone CLI. Stdlib only.
"""
import getpass
import importlib
import importlib.util
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(os.environ.get("TOOLSHED_ROOT", Path(__file__).resolve().parents[2])).resolve()
os.environ.setdefault("TOOLSHED_ROOT", str(ROOT))
SKILLS_DIR = ROOT / "skills"
LOG_DIR = ROOT / "logs"
sys.path.insert(0, str(SKILLS_DIR / "_lib"))
import toolshed_common as tc  # noqa: E402

AGENTS = {
    "local_agent": {"escalates_to": "safety_agent",
                    "summary": "Files, shell commands, processes, system info and terminal handoff on this machine."},
    "remote_agent": {"escalates_to": "hypervisor_agent",
                     "summary": "SSH commands, remote files, remote monitoring and remote services."},
    "hypervisor_agent": {"escalates_to": "cluster_agent",
                         "summary": "VM inventory, lifecycle, snapshots and console access."},
    "cluster_agent": {"escalates_to": "safety_agent",
                      "summary": "Node discovery, job dispatch, cluster health and config sync."},
    "safety_agent": {"escalates_to": None,
                     "summary": "Permission checks, audit trail and sandboxed execution. Default deny."},
}
CATEGORY_ORDER = ["local", "remote", "hypervisor", "cluster", "safety"]

# Retries are only safe for calls that change nothing: whole skills that never
# write, or the read operations of skills that also write (publish/put/register
# must never be replayed). See is_read_only().
READ_ONLY_SKILLS = {"system_profile", "remote_monitor", "vm_remote_access",
                     "cluster_node_discovery", "cluster_health_monitor", "restricted_exec",
                     "windows_event_log", "context_summarizer", "context_compressor", "health_check"}
# Read operations of skills that also write. Deliberately absent: restore, import, embed,
# chunk (write or call paid APIs), and every model_gateway call except list_models.
READ_ONLY_OPS = {"read", "list", "stat", "status", "list_vms", "host_stats", "query",
                  "metrics", "tail_log", "watch_process", "get", "search", "history",
                  "list_topics", "list_subscriptions", "get_log", "list_logs",
                  "check_budget", "list_bundles", "paste", "list_namespaces", "events", "diff",
                  "validate", "logs", "check", "doctor", "validate_config", "list_sources",
                  "get_source", "list_models", "estimate_cost", "get_status", "list_agents",
                  "get_agent_context", "get_staging", "get_staging_users", "list_templates", "preview",
                  "list_sessions", "list_ideas", "get_idea", "get_review", "get_deployment",
                  "get_session", "list_reviews", "get_review", "list_sessions", "list_ideas", "get_idea", "get_review", "get_deployment",
                  "list_sessions", "list_ideas", "get_idea", "get_review", "get_deployment",
                  "get_session", "list_reviews", "get_review",
                  "list_sessions", "list_ideas", "get_idea", "get_review", "get_deployment",
                  "get_session", "list_reviews", "get_review",
                  "list_sessions", "list_ideas", "get_idea", "get_review", "get_deployment"}
TRANSIENT_ERRORS = {tc.ERR_TIMEOUT}
NO_WINDOW = 0x08000000 if os.name == "nt" else 0  # CREATE_NO_WINDOW: no console flash

TARGET_CONFIG = {"machine": ("machines.yaml", "machines"), "hypervisor": ("hypervisors.yaml", "hypervisors"),
                 "cluster": ("clusters.yaml", "clusters")}

# Ready-to-run examples for the launcher and generated Claude Code skills.
# <sandbox>/<machine>/<hypervisor>/<cluster> are filled from config.
EXAMPLES = {
    "filesystem_ops": {"operation": "list", "path": "<sandbox>"},  # filled from local.yaml
    "terminal_exec": {"command": "echo Hello from Toolshed"},
    "process_manager": {"operation": "list"},
    "system_profile": {"fields": ["cpu", "mem", "disk", "uptime"]},
    "session_dispatch": {"command": "echo Hello from a Toolshed terminal",
                         "explicit_request": "terminal", "intent": "Toolshed demo"},
    "remote_shell": {"machine": "<machine>", "command": "uptime"},
    "remote_filesystem": {"machine": "<machine>", "operation": "list", "path": "/tmp"},
    "remote_monitor": {"machine": "<machine>", "mode": "metrics"},
    "remote_service_manager": {"machine": "<machine>", "service": "toolshed-demo", "action": "status"},
    "hypervisor_manager": {"hypervisor": "<hypervisor>", "operation": "list_vms"},
    "vm_lifecycle": {"hypervisor": "<hypervisor>", "vm_name": "web-01", "operation": "start"},
    "vm_remote_access": {"hypervisor": "<hypervisor>", "vm_name": "web-01", "access_type": "vnc"},
    "cluster_node_discovery": {"cluster": "<cluster>", "method": "config"},
    "cluster_job_dispatch": {"cluster": "<cluster>",
                             "job_spec": {"image": "busybox", "command": "echo hello"}},
    "cluster_health_monitor": {"cluster": "<cluster>", "scope": "all"},
    "cluster_sync": {"cluster": "<cluster>", "config_key": "log_level", "value": "info"},
    "sandbox_exec": {"command": "echo sandboxed", "timeout_sec": 10},
    "permission_guard": {"actor": "<you>", "action": "system_profile", "target": "local"},
    "audit_logger": {"operation": "query", "filter": {"limit": 20}},
    "restricted_exec": {"argv": ["ls"]},
    "shared_store": {"operation": "put", "namespace": "default", "key": "hello", "value": "from Toolshed"},
    "app_packager": {"entry": "C:/path/to/your_app/main.py", "name": "MyApp", "version": "0.1.0",
                     "extra_files": ["README.md"]},
    "windows_service_manager": {"operation": "status", "name": "Spooler"},
    "windows_event_log": {"operation": "query", "log": "System", "level": ["error", "warning"], "since_hours": 24,
                          "max_events": 20},
    "scheduled_task_manager": {"operation": "create", "name": "daily-profile", "skill": "system_profile",
                                "payload": {"fields": ["cpu", "mem", "disk"]}, "trigger": {"type": "daily", "at": "09:00"}},
    "agent_message_bus": {"operation": "publish", "topic": "agent.coordination", "payload": {"action": "sync", "data": {}}},
    "agent_session_registry": {"operation": "register", "agent_id": "claude-code-1", "agent_type": "claude_code", "capabilities": ["terminal_exec", "filesystem_ops"]},
    "agent_workflow_coordinator": {"operation": "create", "workflow_id": "demo-flow", "definition": {"name": "Demo", "steps": [{"id": "step1", "name": "Analyze", "skill": "system_profile", "payload": {"fields": ["cpu"]}}]}},
    "agent_knowledge_share": {"operation": "put", "namespace": "project.toolshed", "key": "pattern-1", "value": {"content": "Use session_dispatch for long-running tasks", "tags": ["pattern", "best-practice"]}},
    "context_summarizer": {"operation": "summarize", "content": "Long conversation text...", "max_length": 500, "focus": "all", "style": "bullet"},
    "context_compressor": {"operation": "compress", "content": "Repeated content...", "method": "hybrid", "compression_level": 2},
    "token_budget_manager": {"operation": "set_budget", "session_id": "session-1", "budget_tokens": 100000, "warning_threshold": 0.8},
    "remote_context_sync": {"operation": "push", "machine": "<machine>", "bundle_name": "sync-1", "include": ["all"]},
    "file_watcher": {"operation": "watch", "path": "<sandbox>/src", "recursive": True, "events": ["modify", "create"], "debounce_ms": 500},
    "clipboard_manager": {"operation": "copy", "namespace": "project:toolshed", "key": "snippet-1", "content": "print('hello')", "content_type": "code"},
    "environment_capture": {"operation": "capture", "name": "dev-env", "include": ["env", "cwd", "tools", "processes"]},
    "workflow_template_manager": {"operation": "create", "template_id": "refactor-template", "definition": {"name": "Refactor", "parameters": [{"name": "module", "type": "string"}], "workflow": {"name": "Refactor {{module}}", "steps": [{"id": "analyze", "name": "Analyze", "skill": "system_profile", "payload": {"fields": ["cpu"]}}]}}},
    "pipeline_executor": {"operation": "run", "pipeline_id": "data-pipeline", "definition": {"name": "Data Pipeline", "steps": [{"id": "extract", "name": "Extract", "type": "skill", "skill": "system_profile"}, {"id": "transform", "name": "Transform", "type": "transform", "transform": "input", "depends_on": ["extract"]}]}},
    "workflow_deployer": {"operation": "package", "deployment_id": "deploy-1", "source": {"type": "template", "template_id": "refactor-template"}, "target": {"type": "executable", "name": "refactor-tool", "version": "1.0.0"}},
    "health_check": {"operation": "check"},
    "source_manager": {"operation": "ingest_file", "path": "<sandbox>/README.md"},
    "model_gateway": {"operation": "list_models"},
    "agent_orchestrator": {"operation": "spawn_agent", "persona": "researcher", "tools": ["source_manager.search"]},
    "workspace_manager": {"operation": "create", "name": "Research Project", "source_ids": ["src-1"]},
    "studio_producer": {"operation": "generate", "template_id": "podcast", "parameters": {"topic": "AI Agents"}, "workspace_id": "ws-1"},
    "think_tank": {"operation": "create_session", "session_name": "Frontier AI Lab", "session_topic": "Next-gen AI Systems", "required_personas": ["researcher", "coder", "critic", "security", "architect"], "min_critiques": 2, "max_iterations": 3},
}


# ---------------------------------------------------------------- discovery

def python_exe():
    """Console python for child processes (pythonw has no usable stdout)."""
    exe = Path(sys.executable)
    if exe.name.lower() == "pythonw.exe":
        console = exe.with_name("python.exe")
        if console.exists():
            return str(console)
    return str(exe)


def current_actor():
    return os.environ.get("TOOLSHED_ACTOR") or getpass.getuser()


def _frontmatter(text):
    m = re.match(r"^---\s*\n(.*?)\n---\s*\n", text, re.S)
    meta = {}
    if m:
        for line in m.group(1).splitlines():
            key, _, val = line.partition(":")
            if key.strip():
                meta[key.strip()] = val.strip()
    return meta


def _section(text, heading):
    m = re.search(rf"^## {re.escape(heading)}\s*\n(.*?)(?=^## |\Z)", text, re.S | re.M)
    return m.group(1).strip() if m else ""


def discover_skills():
    """Skill registry built from the skill .md specs (single source of truth)."""
    skills = {}
    for cat in CATEGORY_ORDER:
        for md in sorted((SKILLS_DIR / cat).glob("*.md")):
            text = md.read_text(encoding="utf-8")
            meta = _frontmatter(text)
            name = meta.get("name", md.stem)
            skills[name] = {
                "name": name,
                "category": meta.get("category", cat),
                "agent": meta.get("agent", ""),
                "md_path": md,
                "script_path": md.parent / "scripts" / f"{name}.py",
                "purpose": _section(text, "Purpose"),
                "input_contract": _section(text, "Input Contract"),
                "output_contract": _section(text, "Output Contract"),
                "text": text,
            }
    return skills


_PARAM = re.compile(r"^- (\w+) \(([^)]*)\)")


def contract_params(skill):
    """[(name, spec, required)] parsed from a skill's Input Contract."""
    out = []
    for line in skill["input_contract"].splitlines():
        m = _PARAM.match(line.strip())
        if m:
            spec = m.group(2)
            required = bool(re.search(r"\brequired\b(?!\s+(for|unless))", spec))
            out.append((m.group(1), spec, required))
    return out


def example_payload(skill):
    if skill["name"] in EXAMPLES:
        example = json.loads(json.dumps(EXAMPLES[skill["name"]]))
        if skill["name"] == "permission_guard":
            example["actor"] = current_actor()
        if example.get("path") == "<sandbox>":
            example["path"] = (sandbox_roots() or ["~"])[0].replace("\\", "/")
        for key, (filename, list_key) in TARGET_CONFIG.items():
            if example.get(key) == f"<{key}>":  # first configured entry, else a named placeholder
                example[key] = (config_entries(filename, list_key) or [f"example-{key}"])[0]
        return example
    payload = {}
    for name, spec, required in contract_params(skill):
        if not required:
            continue
        enum = re.search(r"enum:\s*([\w|]+)", spec)
        if enum:
            payload[name] = enum.group(1).split("|")[0]
        elif "bool" in spec:
            payload[name] = False
        elif re.search(r"\bint\b", spec):
            payload[name] = 0
        elif "map" in spec or "object" in spec:
            payload[name] = {}
        elif "list" in spec:
            payload[name] = []
        else:
            payload[name] = ""
    return payload


def agent_md(agent):
    path = ROOT / "agents" / f"{agent}.md"
    return path.read_text(encoding="utf-8") if path.exists() else ""


# ---------------------------------------------------------------- execution

def _run_script(script, payload, timeout=None, actor=None):
    script = Path(script)
    if not script.exists():
        return tc.err(tc.ERR_NOT_IMPLEMENTED, f"skill script not found: {script}")
    env = dict(os.environ, TOOLSHED_ROOT=str(ROOT), PYTHONIOENCODING="utf-8")
    if actor:
        env["TOOLSHED_ACTOR"] = actor  # lets skills attribute writes (shared_store)
    try:
        proc = subprocess.run([python_exe(), str(script)], input=json.dumps(payload),
                              capture_output=True, text=True, encoding="utf-8", errors="replace",
                              timeout=timeout, env=env, cwd=str(ROOT), creationflags=NO_WINDOW)
    except subprocess.TimeoutExpired:
        return tc.err(tc.ERR_TIMEOUT, f"skill did not finish within {timeout}s")
    for line in reversed((proc.stdout or "").strip().splitlines()):
        try:
            result = json.loads(line)
            if isinstance(result, dict):
                return result
        except json.JSONDecodeError:
            continue
    detail = (proc.stderr or proc.stdout or "skill produced no output").strip()
    return tc.err("ERR_INTERNAL", detail[-2000:])


def is_read_only(skill, payload):
    """True if this call changes nothing, so a timeout may be retried."""
    return (skill in READ_ONLY_SKILLS or payload.get("operation") in READ_ONLY_OPS
            or payload.get("mode") in READ_ONLY_OPS)


def _target_of(payload):
    for key in ("machine", "hypervisor", "cluster"):
        if payload.get(key):
            return str(payload[key])
    return "local"


def _emit(event, data):
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    with open(LOG_DIR / "events.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps({"event": event, "timestamp": time.time(), **data}) + "\n")


def _update_registry(skill, payload, result):
    """Write-through state registry (orchestration/state_registry.md)."""
    if result.get("status") != "ok":
        return
    key = state = None
    if skill == "vm_lifecycle":
        key, state = f"vm:{payload.get('hypervisor')}/{result.get('vm_id')}", result.get("state")
    elif skill == "process_manager" and result.get("pid"):
        key, state = f"process:{result['pid']}", result.get("state")
    elif skill == "cluster_job_dispatch":
        key, state = f"job:{payload.get('cluster')}/{result.get('job_id')}", result.get("job_status")
    elif skill == "session_dispatch" and result.get("mode") == "background_process":
        key, state = f"session:{result['details'].get('pid')}", "running"
    if not key:
        return
    path = LOG_DIR / "state_registry.json"
    try:
        with tc.file_lock(path):  # concurrent dispatches must not lose updates
            try:
                registry = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
            except json.JSONDecodeError:
                registry = {}
            registry[key] = {"state": state, "owner": skill, "updated_at": time.time()}
            tc.atomic_write(path, json.dumps(registry, indent=2))
    except tc.LockTimeout:
        _emit("registry.lock_timeout", {"key": key, "state": state})


def _finish(result, meta, started):
    meta["duration_ms"] = int((time.time() - started) * 1000)
    outcome = "ok" if result.get("status") == "ok" else result.get("error_code", "error")
    tc.audit_log({"actor": meta["actor"], "action": meta["skill"], "agent": meta["agent"],
                  "machine": meta["target"], "outcome": outcome,
                  "decision": meta.get("decision"), "attempts": meta.get("attempts", 0)})
    _emit("dispatch.completed", {**meta, "outcome": outcome})
    result["_meta"] = meta
    return result


def dispatch(skill, payload=None, actor=None, untrusted=False):
    """Run one skill through its owning agent. Always returns a JSON-able dict."""
    started = time.time()
    actor = actor or current_actor()
    payload = {} if payload is None else payload
    if not isinstance(payload, dict):
        return tc.err(tc.ERR_INVALID_INPUT, "payload must be a JSON object")

    skills = discover_skills()
    if skill not in skills:
        return tc.err(tc.ERR_INVALID_INPUT, f"unknown skill {skill!r}; run `toolshed.py list`")
    agent = skills[skill]["agent"]
    meta = {"skill": skill, "agent": agent, "actor": actor, "target": _target_of(payload), "attempts": 0}
    _emit("dispatch.requested", meta)

    # 2. authorize - every skill except the guard itself
    if skill != "permission_guard":
        perm = _run_script(skills["permission_guard"]["script_path"],
                           {"actor": actor, "action": skill, "target": meta["target"]}, timeout=60)
        if perm.get("status") != "ok" or perm.get("decision") != "allow":
            meta.update(decision="deny", escalated_to="safety_agent")
            reason = perm.get("reason") or perm.get("message") or "permission check failed"
            return _finish(tc.err(tc.ERR_PERMISSION_DENIED, reason), meta, started)
        meta["decision"] = "allow"

    # 3. route - untrusted shell goes to real isolation (Docker) when it's
    # reachable, otherwise to restricted_exec (allowlisted argv, no shell),
    # never to an unsandboxed shell.
    routed = skill
    if untrusted and skill == "terminal_exec":
        if docker_usable():
            routed = "sandbox_exec"
            payload = {"command": payload.get("command", ""), "timeout_sec": payload.get("timeout_sec", 30)}
        else:
            routed = "restricted_exec"
            payload = {"command": payload.get("command", ""), "cwd": payload.get("cwd"),
                       "timeout_sec": min(int(payload.get("timeout_sec") or 30), 120)}
        meta["routed_via"] = routed

    # 4. execute (+ idempotent-only retries)
    attempts = 3 if is_read_only(routed, payload) else 1
    timeout = int(payload["timeout_sec"]) + 60 if isinstance(payload.get("timeout_sec"), int) else 900
    result = {}
    for i in range(attempts):
        meta["attempts"] = i + 1
        result = _run_script(skills[routed]["script_path"], payload, timeout, actor=actor)
        if result.get("error_code") in TRANSIENT_ERRORS and i < attempts - 1:
            time.sleep(0.5 * 2 ** i)
            continue
        break

    if result.get("status") != "ok" and result.get("error_code") != tc.ERR_INVALID_INPUT:
        meta["escalated_to"] = AGENTS.get(agent, {}).get("escalates_to")

    # 5/6. record + return
    _update_registry(routed, payload, result)
    return _finish(result, meta, started)


# ---------------------------------------------------------------- environment

def docker_usable():
    if not shutil.which("docker"):
        return False
    try:
        return subprocess.run(["docker", "info"], capture_output=True, timeout=5,
                              creationflags=NO_WINDOW).returncode == 0
    except (subprocess.TimeoutExpired, OSError):
        return False


def _has_module(name):
    importlib.invalidate_caches()
    return importlib.util.find_spec(name) is not None


def config_entries(filename, list_key):
    """Names in a list-of-maps config file, or None if it can't be read."""
    path = ROOT / "config" / filename
    if not path.exists() or not _has_module("yaml"):
        return None
    import yaml  # type: ignore
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError:
        return None
    return [e.get("name") for e in data.get(list_key, []) or [] if isinstance(e, dict)]


def actor_roles(actor=None):
    """Roles in permissions.yaml the actor belongs to, or None if unreadable."""
    actor = (actor or current_actor()).lower()
    path = ROOT / "config" / "permissions.yaml"
    if not path.exists() or not _has_module("yaml"):
        return None
    import yaml  # type: ignore
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError:
        return None
    roles = []
    for role in data.get("roles", []) or []:
        members = [str(m).lower() for m in (role.get("members") or [])]
        if str(role.get("name", "")).lower() == actor or actor in members:
            roles.append(role.get("name"))
    return roles


def sandbox_roots():
    cfg = tc.load_config_section("local.yaml", "local")
    return [str(Path(r).expanduser()) for r in (cfg.get("sandbox_roots") or [])]


def fix_environment():
    """The only repair `check --fix` makes: create missing sandbox folders."""
    created = []
    for root in sandbox_roots():
        path = Path(root)
        if not path.exists():
            path.mkdir(parents=True)
            created.append(str(path))
    return created


def environment_report():
    """[{key, label, ok, detail, level}] - level is 'required' or 'optional'."""
    checks = []

    def add(key, label, ok, detail, level="required"):
        checks.append({"key": key, "label": label, "ok": ok, "detail": detail, "level": level})

    add("python", "Python 3.10+", sys.version_info >= (3, 10),
        f"Python {platform.python_version()} at {python_exe()}")
    add("pyyaml", "PyYAML", _has_module("yaml"),
        "needed by permission_guard and machine/hypervisor/cluster config")
    roles = actor_roles()
    add("permissions", "Permission role", bool(roles),
        f"'{current_actor()}' is in: {', '.join(roles)}" if roles else
        (f"'{current_actor()}' is not in any role in config/permissions.yaml" if roles is not None
         else "install PyYAML to read config/permissions.yaml"))
    roots = sandbox_roots()
    missing = [r for r in roots if not Path(r).exists()]
    add("sandbox", "Sandbox folder", bool(roots) and not missing,
        "missing: " + ", ".join(missing) + " (`toolshed.py check --fix` creates it)" if missing
        else ", ".join(roots) or "no sandbox_roots in local.yaml")
    add("psutil", "psutil", _has_module("psutil"),
        "richer system_profile (CPU %, memory, network on Windows)", "optional")
    add("pyinstaller", "PyInstaller", _has_module("PyInstaller"), "needed by app_packager", "optional")
    for tool, why in (("ssh", "remote skills"), ("scp", "remote_filesystem"), ("virsh", "KVM hypervisor skills"),
                      ("virt-clone", "vm_lifecycle clone"), ("kubectl", "cluster skills"),
                      ("docker", "isolated sandbox_exec")):
        found = shutil.which(tool)
        add(f"tool:{tool}", tool, bool(found), found or f"not on PATH - needed for {why}", "optional")
    return checks
