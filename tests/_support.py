"""Shared fixture: every test runs against a throwaway copy of the Toolshed tree.

Imported first by every test module. It copies the code into a temp folder,
points TOOLSHED_ROOT and Claude Code's skills/settings paths at it, writes a
known baseline config, and only then imports the runtime - so tests never
touch the real logs/, state/, config/ or ~/.claude.
"""
import atexit
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[1]
TMP = Path(tempfile.mkdtemp(prefix="toolshed-test-"))
ROOT = TMP / "toolshed"
SANDBOX = TMP / "sandbox"
OUTSIDE = TMP / "outside"
ACTOR = "Tester"          # member of local-operator in the baseline permissions
INFRA_ACTOR = "ops"       # member of infra-operator, restricted to target box-a

for name in ("agents", "config", "deploy", "hooks", "launcher", "plugins", "skills"):
    shutil.copytree(REPO / name, ROOT / name, ignore=shutil.ignore_patterns("__pycache__"))
shutil.copy2(REPO / "toolshed.py", ROOT / "toolshed.py")
SANDBOX.mkdir()
OUTSIDE.mkdir()
(OUTSIDE / "secret.txt").write_text("outside the sandbox", encoding="utf-8")
atexit.register(shutil.rmtree, TMP, ignore_errors=True)

os.environ["TOOLSHED_ROOT"] = str(ROOT)
os.environ["CLAUDE_SKILLS_DIR"] = str(TMP / "claude" / "skills")
os.environ["CLAUDE_SETTINGS_FILE"] = str(TMP / "claude" / "settings.json")
os.environ.pop("TOOLSHED_ACTOR", None)

BASELINE = {
    "permissions.yaml": f"""
roles:
  - name: local-operator
    members: [{ACTOR}]
    allowed_skills: [filesystem_ops, terminal_exec, process_manager, system_profile, session_dispatch,
                     sandbox_exec, audit_logger, restricted_exec, shared_store, app_packager]
    allowed_targets: []
  - name: infra-operator
    members: [{INFRA_ACTOR}]
    allowed_skills: [remote_shell, remote_monitor]
    allowed_targets: [box-a]
""",
    "machines.yaml": """
machines:
  - name: box-a
    host: 10.0.0.5
    user: ops
    port: 2222
    auth: ssh_key
    identity_file: ~/.ssh/test_key
  - name: box-pw
    host: 10.0.0.6
    user: ops
    auth: password
""",
    "hypervisors.yaml": """
hypervisors:
  - name: kvm-local
    type: kvm
  - name: kvm-via
    type: kvm
    endpoint: qemu:///system
    via: box-a
""",
    "clusters.yaml": """
clusters:
  - name: k8s-via
    scheduler: kubernetes
    via: box-a
""",
    "local.yaml": f"""
local:
  sandbox_roots:
    - {SANDBOX.as_posix()}
  max_file_size_mb: 1
  max_exec_timeout: 30
  denylist_patterns:
    - "rm -rf"
  offload_duration_threshold_sec: 60
""",
}
for _name, _text in BASELINE.items():
    (ROOT / "config" / _name).write_text(_text, encoding="utf-8")

sys.path.insert(0, str(ROOT / "agents" / "runtime"))
sys.path.insert(0, str(ROOT / "deploy"))
sys.path.insert(0, str(ROOT))  # plugins package
import toolshed_runtime as rt  # noqa: E402

tc = rt.tc


def set_config(test, filename, text):
    """Replace config/<filename> for one test; restored on cleanup. text=None deletes it."""
    path = ROOT / "config" / filename
    original = path.read_text(encoding="utf-8") if path.exists() else None

    def restore():
        if original is None:
            path.unlink(missing_ok=True)
        else:
            path.write_text(original, encoding="utf-8")

    test.addCleanup(restore)
    if text is None:
        path.unlink(missing_ok=True)
    else:
        path.write_text(text, encoding="utf-8")


def reset_logs():
    shutil.rmtree(ROOT / "logs", ignore_errors=True)


def audit_entries():
    path = ROOT / "logs" / "audit.log.jsonl"
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def events():
    path = ROOT / "logs" / "events.jsonl"
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def block_module(test, name):
    """Make `import name` raise ImportError for the rest of the test."""
    patcher = mock.patch.dict(sys.modules, {name: None})
    patcher.start()
    test.addCleanup(patcher.stop)


_scripts = {}


def script(name):
    """Import skills/<category>/scripts/<name>.py from the test copy."""
    if name not in _scripts:
        path = rt.discover_skills()[name]["script_path"]
        spec = importlib.util.spec_from_file_location(f"toolshed_skill_{name}", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        _scripts[name] = module
    return _scripts[name]


def cli(*args, stdin=None):
    """Run the test copy's toolshed.py; returns CompletedProcess."""
    return subprocess.run([sys.executable, str(ROOT / "toolshed.py"), *args], input=stdin,
                          capture_output=True, text=True, encoding="utf-8", timeout=120,
                          creationflags=rt.NO_WINDOW)
