#!/usr/bin/env python3
"""remote_context_sync - synchronize context across machines via SSH.

Storage: <toolshed_root>/state/stores/remote_context_sync/bundles/
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "_lib"))
import toolshed_common as tc

MACHINE_RE = re.compile(r"^[a-z][a-z0-9._-]{0,63}$")
BUNDLE_RE = re.compile(r"^[a-z][a-z0-9._-]{0,63}$")
VALID_INCLUDE = {"knowledge", "sessions", "workflows", "tokens", "all"}

STORE_DIR = tc.toolshed_root() / "state" / "stores" / "remote_context_sync"
BUNDLES_DIR = STORE_DIR / "bundles"


def _ensure_store():
    BUNDLES_DIR.mkdir(parents=True, exist_ok=True)


def _bundle_path(bundle_name):
    return BUNDLES_DIR / f"{bundle_name}.tar.gz"


def _manifest_path(bundle_name):
    return BUNDLES_DIR / f"{bundle_name}.manifest.json"


def _load_manifest(bundle_name):
    path = _manifest_path(bundle_name)
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None


def _save_manifest(bundle_name, manifest):
    path = _manifest_path(bundle_name)
    with tc.file_lock(path):
        tc.atomic_write(path, json.dumps(manifest, indent=2, sort_keys=True))


def _collect_local_data(include, filter_dict):
    data = {}
    root = tc.toolshed_root()
    state_dir = root / "state" / "stores"

    if "all" in include or "knowledge" in include:
        ks_dir = state_dir / "agent_knowledge_share"
        if ks_dir.exists():
            items = {}
            for f in ks_dir.glob("*.json"):
                if f.name.startswith("_"):
                    continue
                try:
                    items[f.stem] = json.loads(f.read_text(encoding="utf-8"))
                except Exception:
                    pass
            data["knowledge"] = items

    if "all" in include or "sessions" in include:
        sr_file = state_dir / "agent_session_registry" / "sessions.json"
        if sr_file.exists():
            try:
                data["sessions"] = json.loads(sr_file.read_text(encoding="utf-8"))
            except Exception:
                pass

    if "all" in include or "workflows" in include:
        wf_dir = state_dir / "agent_workflow_coordinator" / "workflows"
        if wf_dir.exists():
            items = {}
            for f in wf_dir.glob("*.json"):
                try:
                    items[f.stem] = json.loads(f.read_text(encoding="utf-8"))
                except Exception:
                    pass
            data["workflows"] = items

    if "all" in include or "tokens" in include:
        tb_dir = state_dir / "token_budget"
        if tb_dir.exists():
            items = {}
            for f in tb_dir.glob("*.json"):
                try:
                    items[f.stem] = json.loads(f.read_text(encoding="utf-8"))
                except Exception:
                    pass
            data["tokens"] = items

    return data


def _create_bundle(bundle_name, data):
    manifest = {
        "bundle_name": bundle_name,
        "created_at": time.time(),
        "created_by": os.environ.get("TOOLSHED_ACTOR", "unattributed"),
        "machine": os.environ.get("COMPUTERNAME", "unknown"),
        "items": list(data.keys()),
        "size": 0,
    }
    with tempfile.TemporaryDirectory() as tmp:
        data_file = Path(tmp) / "data.json"
        data_file.write_text(json.dumps(data, indent=2), encoding="utf-8")
        manifest_file = Path(tmp) / "manifest.json"
        manifest_file.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        bundle_file = _bundle_path(bundle_name)
        with tarfile.open(bundle_file, "w:gz") as tar:
            tar.add(data_file, arcname="data.json")
            tar.add(manifest_file, arcname="manifest.json")
        manifest["size"] = bundle_file.stat().st_size
    _save_manifest(bundle_name, manifest)
    return manifest


def _extract_bundle(bundle_name, target_dir):
    bundle_file = _bundle_path(bundle_name)
    with tarfile.open(bundle_file, "r:gz") as tar:
        tar.extractall(target_dir)
    data_file = Path(target_dir) / "data.json"
    if data_file.exists():
        return json.loads(data_file.read_text(encoding="utf-8"))
    return {}


def _apply_data(data):
    root = tc.toolshed_root()
    state_dir = root / "state" / "stores"

    if "knowledge" in data:
        ks_dir = state_dir / "agent_knowledge_share"
        ks_dir.mkdir(parents=True, exist_ok=True)
        for ns, ns_data in data["knowledge"].items():
            ns_file = ks_dir / f"{ns}.json"
            with tc.file_lock(ns_file):
                tc.atomic_write(ns_file, json.dumps(ns_data, indent=2, sort_keys=True))

    if "sessions" in data:
        sr_file = state_dir / "agent_session_registry" / "sessions.json"
        sr_file.parent.mkdir(parents=True, exist_ok=True)
        with tc.file_lock(sr_file):
            tc.atomic_write(sr_file, json.dumps(data["sessions"], indent=2, sort_keys=True))

    if "workflows" in data:
        wf_dir = state_dir / "agent_workflow_coordinator" / "workflows"
        wf_dir.mkdir(parents=True, exist_ok=True)
        for wf_id, wf_data in data["workflows"].items():
            wf_file = wf_dir / f"{wf_id}.json"
            with tc.file_lock(wf_file):
                tc.atomic_write(wf_file, json.dumps(wf_data, indent=2, sort_keys=True))

    if "tokens" in data:
        tb_dir = state_dir / "token_budget"
        tb_dir.mkdir(parents=True, exist_ok=True)
        for sess_id, sess_data in data["tokens"].items():
            sess_file = tb_dir / f"{sess_id}.json"
            with tc.file_lock(sess_file):
                tc.atomic_write(sess_file, json.dumps(sess_data, indent=2, sort_keys=True))


def _ssh_put(machine, local_path, remote_path):
    """Upload file via scp."""
    from agents.runtime.toolshed_runtime import config_entries
    machines = config_entries("machines.yaml", "machines") or []
    machine_config = next((m for m in machines if m.get("name") == machine), None)
    if not machine_config:
        return False, f"machine {machine} not configured"
    host = machine_config.get("host")
    user = machine_config.get("user", os.environ.get("USERNAME", "user"))
    key = machine_config.get("identity_file")
    cmd = ["scp"]
    if key:
        cmd += ["-i", key]
    cmd += ["-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=no"]
    cmd += [str(local_path), f"{user}@{host}:{remote_path}"]
    result = subprocess.run(cmd, capture_output=True, timeout=60)
    return result.returncode == 0, result.stderr.decode() if result.stderr else ""


def _ssh_get(machine, remote_path, local_path):
    """Download file via scp."""
    from agents.runtime.toolshed_runtime import config_entries
    machines = config_entries("machines.yaml", "machines") or []
    machine_config = next((m for m in machines if m.get("name") == machine), None)
    if not machine_config:
        return False, f"machine {machine} not configured"
    host = machine_config.get("host")
    user = machine_config.get("user", os.environ.get("USERNAME", "user"))
    key = machine_config.get("identity_file")
    cmd = ["scp"]
    if key:
        cmd += ["-i", key]
    cmd += ["-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=no"]
    cmd += [f"{user}@{host}:{remote_path}", str(local_path)]
    result = subprocess.run(cmd, capture_output=True, timeout=60)
    return result.returncode == 0, result.stderr.decode() if result.stderr else ""


def _ssh_exec(machine, command):
    """Execute command via ssh."""
    from agents.runtime.toolshed_runtime import config_entries
    machines = config_entries("machines.yaml", "machines") or []
    machine_config = next((m for m in machines if m.get("name") == machine), None)
    if not machine_config:
        return False, "", f"machine {machine} not configured"
    host = machine_config.get("host")
    user = machine_config.get("user", os.environ.get("USERNAME", "user"))
    key = machine_config.get("identity_file")
    cmd = ["ssh"]
    if key:
        cmd += ["-i", key]
    cmd += ["-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=no"]
    cmd += [f"{user}@{host}", command]
    result = subprocess.run(cmd, capture_output=True, timeout=60)
    return result.returncode == 0, result.stdout.decode(), result.stderr.decode()


def run(req):
    _ensure_store()
    op = req.get("operation")
    if op not in ("push", "pull", "status", "list_bundles"):
        return tc.err(tc.ERR_INVALID_INPUT, f"unknown operation {op!r}")

    machine = req.get("machine")
    if not machine or not MACHINE_RE.match(machine):
        return tc.err(tc.ERR_INVALID_INPUT, "machine required")

    bundle_name = req.get("bundle_name", f"sync-{int(time.time())}")
    if not BUNDLE_RE.match(bundle_name):
        return tc.err(tc.ERR_INVALID_INPUT, "bundle_name format: [a-z][a-z0-9._-]{0,63}")

    include = req.get("include", ["all"])
    if not isinstance(include, list) or not all(i in VALID_INCLUDE for i in include):
        return tc.err(tc.ERR_INVALID_INPUT, f"include must be subset of {sorted(VALID_INCLUDE)}")

    filter_dict = req.get("filter", {})
    compress = req.get("compress", True)

    if op == "push":
        data = _collect_local_data(include, filter_dict)
        manifest = _create_bundle(bundle_name, data)
        local_bundle = _bundle_path(bundle_name)
        remote_bundle = f"~/toolshed_sync/{bundle_name}.tar.gz"
        remote_manifest = f"~/toolshed_sync/{bundle_name}.manifest.json"

        ok, err = _ssh_put(machine, local_bundle, remote_bundle)
        if not ok:
            return tc.err(tc.ERR_TIMEOUT, f"scp upload failed: {err}")

        manifest_json = json.dumps(manifest)
        with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False) as f:
            f.write(manifest_json)
            manifest_local = f.name
        ok, err = _ssh_put(machine, manifest_local, remote_manifest)
        os.unlink(manifest_local)
        if not ok:
            return tc.err(tc.ERR_TIMEOUT, f"scp manifest upload failed: {err}")

        return tc.ok(bundle_name=bundle_name, machine=machine, direction="upload", synced_items=list(data.keys()), bytes_transferred=manifest["size"], duration_ms=0)

    elif op == "pull":
        remote_bundle = f"~/toolshed_sync/{bundle_name}.tar.gz"
        remote_manifest = f"~/toolshed_sync/{bundle_name}.manifest.json"
        local_bundle = _bundle_path(bundle_name)

        ok, err = _ssh_get(machine, remote_bundle, local_bundle)
        if not ok:
            return tc.err(tc.ERR_TIMEOUT, f"scp download failed: {err}")

        ok, err = _ssh_get(machine, remote_manifest, _manifest_path(bundle_name))
        if not ok:
            return tc.err(tc.ERR_TIMEOUT, f"scp manifest download failed: {err}")

        with tempfile.TemporaryDirectory() as tmp:
            data = _extract_bundle(bundle_name, tmp)
            _apply_data(data)

        manifest = _load_manifest(bundle_name)
        return tc.ok(bundle_name=bundle_name, machine=machine, direction="download", synced_items=manifest.get("items", []), bytes_transferred=manifest.get("size", 0), duration_ms=0)

    elif op == "list_bundles":
        bundles = []
        for mf in BUNDLES_DIR.glob("*.manifest.json"):
            name = mf.stem.replace(".manifest", "")
            manifest = _load_manifest(name)
            if manifest:
                bundles.append({
                    "name": name,
                    "created_at": manifest.get("created_at"),
                    "size": manifest.get("size"),
                    "items": manifest.get("items"),
                })
        return tc.ok(bundles=sorted(bundles, key=lambda x: x["created_at"], reverse=True))

    elif op == "status":
        local_manifest = _load_manifest(bundle_name)
        remote_exists = False
        remote_size = 0
        if local_manifest:
            ok, stdout, _ = _ssh_exec(machine, f"ls -la ~/toolshed_sync/{bundle_name}.tar.gz 2>/dev/null | awk '{{print $5}}'")
            if ok and stdout.strip().isdigit():
                remote_exists = True
                remote_size = int(stdout.strip())
        return tc.ok(
            bundle_name=bundle_name,
            machine=machine,
            local=local_manifest,
            remote={"exists": remote_exists, "size": remote_size},
            pending_changes=local_manifest and remote_exists and local_manifest.get("size") != remote_size,
        )

    return tc.err(tc.ERR_NOT_IMPLEMENTED, f"operation {op} not implemented")


if __name__ == "__main__":
    tc.emit_and_exit(run(tc.read_stdin_or_arg()))