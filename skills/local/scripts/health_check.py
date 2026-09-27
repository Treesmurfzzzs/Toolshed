#!/usr/bin/env python3
"""health_check - System health and dependency verification.

Storage: none (stateless)
"""
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "_lib"))
sys.path.insert(0, str(Path(__file__).resolve().parents[2].parent))
import toolshed_common as tc
from agents.runtime.toolshed_runtime import (
    discover_skills, environment_report, config_entries, actor_roles,
    python_exe, sandbox_roots, READ_ONLY_SKILLS, current_actor
)

VALID_OPS = {"check", "doctor", "validate_config", "test_remote", "test_hypervisor", "test_cluster"}


def _check_python():
    ok = sys.version_info >= (3, 10)
    return {
        "name": "Python version",
        "status": "ok" if ok else "fail",
        "message": f"Python {sys.version.split()[0]} at {python_exe()}",
        "level": "required",
        "fix_hint": "Install Python 3.10+" if not ok else None,
    }


def _check_pyyaml():
    try:
        import yaml
        return {"name": "PyYAML", "status": "ok", "message": f"PyYAML {yaml.__version__}", "level": "required"}
    except ImportError:
        return {"name": "PyYAML", "status": "fail", "message": "PyYAML not installed", "level": "required", "fix_hint": "pip install PyYAML"}


def _check_psutil():
    try:
        import psutil
        return {"name": "psutil", "status": "ok", "message": f"psutil {psutil.__version__}", "level": "optional"}
    except ImportError:
        return {"name": "psutil", "status": "warn", "message": "psutil not installed (enhanced system_profile)", "level": "optional", "fix_hint": "pip install psutil"}


def _check_pyinstaller():
    try:
        import PyInstaller
        return {"name": "PyInstaller", "status": "ok", "message": f"PyInstaller {PyInstaller.__version__}", "level": "optional"}
    except ImportError:
        return {"name": "PyInstaller", "status": "warn", "message": "PyInstaller not installed (app_packager needs it)", "level": "optional", "fix_hint": "pip install PyInstaller"}


def _check_tool(name, why, level="optional"):
    found = shutil.which(name)
    return {
        "name": f"Tool: {name}",
        "status": "ok" if found else ("warn" if level == "optional" else "fail"),
        "message": found or f"not on PATH - needed for {why}",
        "level": level,
        "fix_hint": f"Install {name} and add to PATH" if not found else None,
    }


def _check_configs():
    checks = []
    for fname, list_key in [
        ("machines.yaml", "machines"),
        ("hypervisors.yaml", "hypervisors"),
        ("clusters.yaml", "clusters"),
        ("local.yaml", "local"),
        ("safety.yaml", "safety"),
        ("audit_policy.yaml", "audit_policy"),
    ]:
        path = tc.toolshed_root() / "config" / fname
        if path.exists():
            try:
                import yaml
                data = yaml.safe_load(path.read_text(encoding="utf-8"))
                count = len(data.get(list_key, [])) if data else 0
                checks.append({"name": f"Config: {fname}", "status": "ok", "message": f"{count} {list_key} configured", "level": "required"})
            except Exception as e:
                checks.append({"name": f"Config: {fname}", "status": "fail", "message": f"Parse error: {e}", "level": "required", "fix_hint": f"Fix YAML syntax in {fname}"})
        else:
            checks.append({"name": f"Config: {fname}", "status": "warn", "message": "missing (using defaults)", "level": "optional", "fix_hint": f"Create config/{fname} if needed"})
    return checks


def _check_permissions():
    roles = actor_roles()
    if roles is None:
        return [{"name": "Permissions", "status": "fail", "message": "Could not read permissions.yaml (PyYAML?)", "level": "required", "fix_hint": "pip install PyYAML"}]
    if not roles:
        return [{"name": "Permissions", "status": "fail", "message": f"Actor '{current_actor()}' has no role in permissions.yaml", "level": "required", "fix_hint": f"Add '{current_actor()}' to a role in config/permissions.yaml"}]
    return [{"name": "Permissions", "status": "ok", "message": f"Actor in roles: {', '.join(roles)}", "level": "required"}]


def _check_sandbox():
    roots = sandbox_roots()
    missing = [r for r in roots if not Path(r).exists()]
    if missing:
        return [{"name": "Sandbox folders", "status": "fail", "message": f"Missing: {', '.join(missing)}", "level": "required", "fix_hint": "Run `python toolshed.py check --fix`"}]
    return [{"name": "Sandbox folders", "status": "ok", "message": f"All {len(roots)} roots exist", "level": "required"}]


def _check_skills():
    skills = discover_skills()
    missing_scripts = []
    for name, info in skills.items():
        if not info["script_path"].exists():
            missing_scripts.append(name)
    if missing_scripts:
        return [{"name": "Skill scripts", "status": "fail", "message": f"Missing scripts: {', '.join(missing_scripts)}", "level": "required"}]
    return [{"name": "Skill scripts", "status": "ok", "message": f"All {len(skills)} skills have scripts", "level": "required"}]


def _check_audit_log():
    log_path = tc.toolshed_root() / "logs" / "audit.log.jsonl"
    if not log_path.exists():
        return [{"name": "Audit log", "status": "warn", "message": "No audit log yet (first run)", "level": "optional"}]
    try:
        lines = log_path.read_text(encoding="utf-8").strip().splitlines()
        return [{"name": "Audit log", "status": "ok", "message": f"{len(lines)} entries", "level": "optional"}]
    except Exception as e:
        return [{"name": "Audit log", "status": "fail", "message": f"Corrupt: {e}", "level": "optional"}]


def _check_state_dirs():
    state_dir = tc.toolshed_root() / "state"
    dirs = ["stores", "stores/agent_message_bus", "stores/agent_session_registry",
            "stores/agent_knowledge_share", "stores/agent_workflow_coordinator",
            "stores/token_budget", "stores/clipboard_manager", "stores/file_watcher",
            "stores/environment_capture", "stores/workflow_template_manager",
            "stores/pipeline_executor", "stores/workflow_deployer"]
    missing = [d for d in dirs if not (state_dir / d).exists()]
    if missing:
        return [{"name": "State directories", "status": "warn", "message": f"Some missing (created on first use): {len(missing)}", "level": "optional"}]
    return [{"name": "State directories", "status": "ok", "message": "All present", "level": "optional"}]


def _run_ssh_test(machine):
    try:
        from agents.runtime.toolshed_runtime import config_entries
        machines = config_entries("machines.yaml", "machines") or []
        m = next((x for x in machines if x.get("name") == machine), None)
        if not m:
            return {"name": f"SSH: {machine}", "status": "fail", "message": "Not configured in machines.yaml", "level": "required"}
        host = m.get("host")
        port = m.get("port", 22)
        user = m.get("user", os.environ.get("USERNAME", "user"))
        key = m.get("identity_file")
        cmd = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=5", "-o", "StrictHostKeyChecking=no"]
        if key:
            cmd += ["-i", key]
        cmd += [f"{user}@{host}", "-p", str(port), "echo ok"]
        result = subprocess.run(cmd, capture_output=True, timeout=10)
        if result.returncode == 0:
            return {"name": f"SSH: {machine}", "status": "ok", "message": "Connected", "level": "required"}
        return {"name": f"SSH: {machine}", "status": "fail", "message": result.stderr.decode()[:200], "level": "required"}
    except Exception as e:
        return {"name": f"SSH: {machine}", "status": "fail", "message": str(e), "level": "required"}


def _run_virsh_test(hypervisor):
    try:
        from agents.runtime.toolshed_runtime import config_entries
        hvs = config_entries("hypervisors.yaml", "hypervisors") or []
        hv = next((x for x in hvs if x.get("name") == hypervisor), None)
        if not hv:
            return {"name": f"Virsh: {hypervisor}", "status": "fail", "message": "Not configured", "level": "required"}
        via = hv.get("via")
        endpoint = hv.get("endpoint", "qemu:///system")
        if via:
            # Test via SSH
            ssh_result = _run_ssh_test(via)
            if ssh_result["status"] != "ok":
                return ssh_result
            cmd = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=5"]
            # ... would need to run virsh on remote
            return {"name": f"Virsh: {hypervisor}", "status": "warn", "message": "Configured via SSH (manual test needed)", "level": "required"}
        else:
            if not shutil.which("virsh"):
                return {"name": f"Virsh: {hypervisor}", "status": "fail", "message": "virsh not on PATH", "level": "required"}
            result = subprocess.run(["virsh", "-c", endpoint, "list"], capture_output=True, timeout=10)
            if result.returncode == 0:
                return {"name": f"Virsh: {hypervisor}", "status": "ok", "message": "Connected", "level": "required"}
            return {"name": f"Virsh: {hypervisor}", "status": "fail", "message": result.stderr.decode()[:200], "level": "required"}
    except Exception as e:
        return {"name": f"Virsh: {hypervisor}", "status": "fail", "message": str(e), "level": "required"}


def _run_kubectl_test(cluster):
    try:
        from agents.runtime.toolshed_runtime import config_entries
        clusters = config_entries("clusters.yaml", "clusters") or []
        cl = next((x for x in clusters if x.get("name") == cluster), None)
        if not cl:
            return {"name": f"Kubectl: {cluster}", "status": "fail", "message": "Not configured", "level": "required"}
        if not shutil.which("kubectl"):
            return {"name": f"Kubectl: {cluster}", "status": "fail", "message": "kubectl not on PATH", "level": "required"}
        result = subprocess.run(["kubectl", "get", "nodes"], capture_output=True, timeout=10)
        if result.returncode == 0:
            return {"name": f"Kubectl: {cluster}", "status": "ok", "message": "Cluster reachable", "level": "required"}
        return {"name": f"Kubectl: {cluster}", "status": "fail", "message": result.stderr.decode()[:200], "level": "required"}
    except Exception as e:
        return {"name": f"Kubectl: {cluster}", "status": "fail", "message": str(e), "level": "required"}


def run(req):
    op = req.get("operation")
    if op not in VALID_OPS:
        return tc.err(tc.ERR_INVALID_INPUT, f"unknown operation {op!r}; use {', '.join(sorted(VALID_OPS))}")

    fix = req.get("fix", False)
    verbose = req.get("verbose", False)

    if op == "check":
        checks = []
        checks.append(_check_python())
        checks.append(_check_pyyaml())
        checks.append(_check_psutil())
        checks.append(_check_pyinstaller())
        checks.extend(_check_configs())
        checks.extend(_check_permissions())
        checks.extend(_check_sandbox())
        checks.extend(_check_skills())
        checks.extend(_check_audit_log())
        checks.extend(_check_state_dirs())
        checks.append(_check_tool("ssh", "remote skills"))
        checks.append(_check_tool("scp", "remote_filesystem"))
        checks.append(_check_tool("virsh", "KVM hypervisor skills"))
        checks.append(_check_tool("virt-clone", "vm_lifecycle clone"))
        checks.append(_check_tool("kubectl", "cluster skills"))
        checks.append(_check_tool("docker", "sandbox_exec isolation"))

        fails = [c for c in checks if c["status"] == "fail"]
        warns = [c for c in checks if c["status"] == "warn"]
        status = "unhealthy" if fails else ("degraded" if warns else "healthy")

        return tc.ok(
            health_status=status,
            checks=checks,
            summary=f"{len(checks)} checks, {len(fails)} failed, {len(warns)} warnings",
            fixable=False,
        )

    if op == "doctor":
        # Same checks but with fix hints
        result = run({"operation": "check", "verbose": verbose})
        checks = result["checks"]
        if fix:
            fixed = 0
            for c in checks:
                if c["status"] == "fail" and c.get("fix_hint"):
                    # Attempt sandbox fix
                    if c["name"] == "Sandbox folders":
                        for root in sandbox_roots():
                            Path(root).mkdir(parents=True, exist_ok=True)
                        fixed += 1
            result["checks"] = checks
            result["fixable"] = fixed > 0
            if fixed:
                result["summary"] += f"; {fixed} auto-fixed"
        return result

    if op == "validate_config":
        checks = []
        checks.extend(_check_configs())
        fails = [c for c in checks if c["status"] == "fail"]
        return tc.ok(
            config_status="healthy" if not fails else "unhealthy",
            checks=checks,
            summary=f"{len(checks)} config files, {len(fails)} errors",
            fixable=False,
        )

    if op == "test_remote":
        checks = []
        machines = config_entries("machines.yaml", "machines") or []
        for m in machines:
            checks.append(_run_ssh_test(m["name"]))
        fails = [c for c in checks if c["status"] == "fail"]
        return tc.ok(
            status="healthy" if not fails else "unhealthy",
            checks=checks,
            summary=f"{len(machines)} machines, {len(fails)} unreachable",
            fixable=False,
        )

    if op == "test_hypervisor":
        checks = []
        hvs = config_entries("hypervisors.yaml", "hypervisors") or []
        for hv in hvs:
            checks.append(_run_virsh_test(hv["name"]))
        fails = [c for c in checks if c["status"] == "fail"]
        return tc.ok(
            status="healthy" if not fails else "unhealthy",
            checks=checks,
            summary=f"{len(hvs)} hypervisors, {len(fails)} unreachable",
            fixable=False,
        )

    if op == "test_cluster":
        checks = []
        clusters = config_entries("clusters.yaml", "clusters") or []
        for cl in clusters:
            checks.append(_run_kubectl_test(cl["name"]))
        fails = [c for c in checks if c["status"] == "fail"]
        return tc.ok(
            status="healthy" if not fails else "unhealthy",
            checks=checks,
            summary=f"{len(clusters)} clusters, {len(fails)} unreachable",
            fixable=False,
        )

    return tc.err(tc.ERR_NOT_IMPLEMENTED, f"operation {op} not implemented")


if __name__ == "__main__":
    tc.emit_and_exit(run(tc.read_stdin_or_arg()))