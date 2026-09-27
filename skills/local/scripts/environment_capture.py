#!/usr/bin/env python3
"""environment_capture - capture and restore environment state.

Storage: <toolshed_root>/state/stores/environment_capture/<snapshot_id>.json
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
import toolshed_common as tc

SNAPSHOT_RE = re.compile(r"^[a-z][a-z0-9._-]{0,63}$")
VALID_INCLUDE = {"env", "cwd", "processes", "network", "tools", "python_packages", "node_packages"}
SENSITIVE_KEYS = {"password", "secret", "token", "key", "api_key", "apikey", "auth", "credential"}

STORE_DIR = tc.toolshed_root() / "state" / "stores" / "environment_capture"
MAX_SNAPSHOTS = 100


def _ensure_store():
    STORE_DIR.mkdir(parents=True, exist_ok=True)


def _snapshot_file(snapshot_id):
    return STORE_DIR / f"{snapshot_id}.json"


def _load(snapshot_id):
    path = _snapshot_file(snapshot_id)
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None


def _save(snapshot_id, data):
    path = _snapshot_file(snapshot_id)
    with tc.file_lock(path):
        tc.atomic_write(path, json.dumps(data, indent=2, sort_keys=True))


def _capture_env(filter_prefix):
    env = {}
    for k, v in os.environ.items():
        if filter_prefix and not k.startswith(filter_prefix):
            continue
        # Redact sensitive
        redacted = False
        for sensitive in SENSITIVE_KEYS:
            if sensitive in k.lower():
                redacted = True
                break
        env[k] = "***REDACTED***" if redacted else v
    return env


def _capture_cwd():
    return os.getcwd()


def _capture_processes(filter_name):
    processes = []
    try:
        if os.name == "nt":
            cmd = ["powershell", "-Command", "Get-Process | Select-Object Id, ProcessName, CPU, Path | ConvertTo-Json"]
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
            if result.returncode == 0:
                procs = json.loads(result.stdout)
                if not isinstance(procs, list):
                    procs = [procs]
                for p in procs:
                    if filter_name and filter_name.lower() not in p.get("ProcessName", "").lower():
                        continue
                    processes.append({
                        "pid": p.get("Id"),
                        "name": p.get("ProcessName"),
                        "cpu_percent": p.get("CPU"),
                        "path": p.get("Path"),
                    })
        else:
            result = subprocess.run(["ps", "aux"], capture_output=True, text=True, timeout=10)
            for line in result.stdout.strip().split("\n")[1:]:
                parts = line.split(None, 10)
                if len(parts) >= 11:
                    if filter_name and filter_name not in parts[10]:
                        continue
                    processes.append({
                        "pid": int(parts[1]),
                        "cpu_percent": float(parts[2]),
                        "mem_percent": float(parts[3]),
                        "command": parts[10],
                    })
    except Exception:
        pass
    return processes


def _capture_network(filter_port):
    network = []
    try:
        if os.name == "nt":
            cmd = ["powershell", "-Command", "Get-NetTCPConnection -State Listen | Select-Object LocalAddress, LocalPort, OwningProcess | ConvertTo-Json"]
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
            if result.returncode == 0:
                conns = json.loads(result.stdout)
                if not isinstance(conns, list):
                    conns = [conns]
                for c in conns:
                    port = c.get("LocalPort")
                    if filter_port and port != filter_port:
                        continue
                    network.append({
                        "address": c.get("LocalAddress"),
                        "port": port,
                        "pid": c.get("OwningProcess"),
                    })
        else:
            result = subprocess.run(["ss", "-tlnp"], capture_output=True, text=True, timeout=10)
            for line in result.stdout.strip().split("\n")[1:]:
                parts = line.split()
                if len(parts) >= 5:
                    addr_port = parts[3]
                    if ":" in addr_port:
                        addr, port = addr_port.rsplit(":", 1)
                        port = int(port)
                        if filter_port and port != filter_port:
                            continue
                        network.append({"address": addr, "port": port})
    except Exception:
        pass
    return network


def _capture_tools():
    tools = {}
    for tool in ["python", "python3", "node", "npm", "git", "docker", "kubectl", "ssh", "code"]:
        try:
            result = subprocess.run([tool, "--version"], capture_output=True, text=True, timeout=5)
            if result.returncode == 0:
                tools[tool] = result.stdout.strip().split("\n")[0]
        except Exception:
            pass
    return tools


def _capture_python_packages():
    pkgs = {}
    try:
        result = subprocess.run([sys.executable, "-m", "pip", "list", "--format=json"], capture_output=True, text=True, timeout=15)
        if result.returncode == 0:
            for p in json.loads(result.stdout):
                pkgs[p["name"]] = p["version"]
    except Exception:
        pass
    return pkgs


def _capture_node_packages():
    pkgs = {}
    try:
        result = subprocess.run(["npm", "list", "-g", "--json", "--depth=0"], capture_output=True, text=True, timeout=15)
        if result.returncode == 0:
            data = json.loads(result.stdout)
            for name, info in data.get("dependencies", {}).items():
                pkgs[name] = info.get("version")
    except Exception:
        pass
    return pkgs


def run(req):
    _ensure_store()
    op = req.get("operation")
    if op not in ("capture", "restore", "diff", "list", "export", "import"):
        return tc.err(tc.ERR_INVALID_INPUT, f"unknown operation {op!r}")

    if op == "capture":
        name = req.get("name", f"snapshot-{int(time.time())}")
        include = req.get("include", list(VALID_INCLUDE))
        if not isinstance(include, list) or not all(i in VALID_INCLUDE for i in include):
            return tc.err(tc.ERR_INVALID_INPUT, f"include must be subset of {sorted(VALID_INCLUDE)}")
        filter_dict = req.get("filter", {})
        env_prefix = filter_dict.get("env_prefix")
        process_name = filter_dict.get("process_name")
        port = filter_dict.get("port")

        snapshot_id = req.get("snapshot_id") or f"snap-{int(time.time()*1000)}"
        if not SNAPSHOT_RE.match(snapshot_id):
            return tc.err(tc.ERR_INVALID_INPUT, "snapshot_id format: [a-z][a-z0-9._-]{0,63}")

        captured = {"env": {}, "cwd": "", "processes": [], "network": [], "tools": {}, "python_packages": {}, "node_packages": {}}
        if "env" in include:
            captured["env"] = _capture_env(env_prefix)
        if "cwd" in include:
            captured["cwd"] = _capture_cwd()
        if "processes" in include:
            captured["processes"] = _capture_processes(process_name)
        if "network" in include:
            captured["network"] = _capture_network(port)
        if "tools" in include:
            captured["tools"] = _capture_tools()
        if "python_packages" in include:
            captured["python_packages"] = _capture_python_packages()
        if "node_packages" in include:
            captured["node_packages"] = _capture_node_packages()

        data = {
            "snapshot_id": snapshot_id,
            "name": name,
            "created_at": time.time(),
            "created_by": os.environ.get("TOOLSHED_ACTOR", "unattributed"),
            "include": include,
            "filter": filter_dict,
            "captured": captured,
        }
        _save(snapshot_id, data)

        # Enforce max snapshots
        snapshots = []
        for f in STORE_DIR.glob("*.json"):
            snapshots.append((f.stat().st_mtime, f))
        snapshots.sort()
        while len(snapshots) > MAX_SNAPSHOTS:
            snapshots[0][1].unlink()
            snapshots.pop(0)

        return tc.ok(snapshot_id=snapshot_id, name=name, created_at=data["created_at"], captured=captured)

    snapshot_id = req.get("snapshot_id")
    if not snapshot_id:
        # Use latest
        latest = None
        latest_time = 0
        for f in STORE_DIR.glob("*.json"):
            mtime = f.stat().st_mtime
            if mtime > latest_time:
                latest_time = mtime
                latest = f.stem
        snapshot_id = latest
    if not snapshot_id or not SNAPSHOT_RE.match(snapshot_id):
        return tc.err(tc.ERR_INVALID_INPUT, "snapshot_id required")

    snapshot = _load(snapshot_id)
    if not snapshot:
        return tc.err(tc.ERR_NOT_FOUND, f"snapshot {snapshot_id!r} not found")

    if op == "restore":
        captured = snapshot.get("captured", {})
        # Restore env vars (non-redacted only)
        if "env" in captured:
            for k, v in captured["env"].items():
                if v != "***REDACTED***":
                    os.environ[k] = v
        # Restore cwd
        if "cwd" in captured and captured["cwd"]:
            try:
                os.chdir(captured["cwd"])
            except Exception:
                pass
        # Cannot restore processes/network
        return tc.ok(snapshot_id=snapshot_id, restored=["env", "cwd"], skipped=["processes", "network"])

    elif op == "diff":
        other_id = req.get("other_snapshot_id")
        if not other_id:
            return tc.err(tc.ERR_INVALID_INPUT, "other_snapshot_id required for diff")
        other = _load(other_id)
        if not other:
            return tc.err(tc.ERR_NOT_FOUND, f"other snapshot {other_id!r} not found")
        diff = {}
        for key in ["env", "cwd", "tools", "python_packages", "node_packages"]:
            a = snapshot.get("captured", {}).get(key, {})
            b = other.get("captured", {}).get(key, {})
            if isinstance(a, dict) and isinstance(b, dict):
                all_keys = set(a) | set(b)
                diff[key] = {
                    "added": {k: b[k] for k in all_keys if k in b and k not in a},
                    "removed": {k: a[k] for k in all_keys if k in a and k not in b},
                    "changed": {k: {"old": a[k], "new": b[k]} for k in all_keys if k in a and k in b and a[k] != b[k]},
                }
        return tc.ok(diff=diff)

    elif op == "export":
        format = req.get("format", "json")
        path = req.get("path")
        if not path:
            return tc.err(tc.ERR_INVALID_INPUT, "path required for export")
        roots = tc.load_config_section("local.yaml", "local").get("sandbox_roots", [])
        contained = tc.contained(path, roots)
        if not contained:
            return tc.err(tc.ERR_PERMISSION_DENIED, "path outside sandbox")
        if format == "json":
            contained.write_text(json.dumps(snapshot, indent=2), encoding="utf-8")
        elif format == "yaml":
            try:
                import yaml
                contained.write_text(yaml.dump(snapshot, sort_keys=True), encoding="utf-8")
            except ImportError:
                return tc.err(tc.ERR_NOT_IMPLEMENTED, "PyYAML required for yaml export")
        elif format == "shell":
            lines = ["#!/bin/bash", "# Environment snapshot export", ""]
            for k, v in snapshot.get("captured", {}).get("env", {}).items():
                if v != "***REDACTED***":
                    lines.append(f'export {k}="{v}"')
            contained.write_text("\n".join(lines), encoding="utf-8")
        else:
            return tc.err(tc.ERR_INVALID_INPUT, "format must be json|yaml|shell")
        return tc.ok(snapshot_id=snapshot_id, export_path=str(contained))

    elif op == "import":
        path = req.get("path")
        if not path:
            return tc.err(tc.ERR_INVALID_INPUT, "path required for import")
        roots = tc.load_config_section("local.yaml", "local").get("sandbox_roots", [])
        contained = tc.contained(path, roots)
        if not contained or not contained.exists():
            return tc.err(tc.ERR_INVALID_INPUT, "import file not found or outside sandbox")
        try:
            imported = json.loads(contained.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return tc.err(tc.ERR_INVALID_INPUT, "invalid json in import file")
        snapshot_id = imported.get("snapshot_id") or f"import-{int(time.time()*1000)}"
        _save(snapshot_id, imported)
        return tc.ok(snapshot_id=snapshot_id, imported=True)

    elif op == "list":
        snapshots = []
        for f in STORE_DIR.glob("*.json"):
            try:
                data = json.loads(f.read_text(encoding="utf-8"))
                snapshots.append({
                    "snapshot_id": data.get("snapshot_id"),
                    "name": data.get("name"),
                    "created_at": data.get("created_at"),
                    "size": f.stat().st_size,
                    "include": data.get("include"),
                })
            except Exception:
                pass
        snapshots.sort(key=lambda x: x["created_at"], reverse=True)
        return tc.ok(snapshots=snapshots)

    return tc.err(tc.ERR_NOT_IMPLEMENTED, f"operation {op} not implemented")


if __name__ == "__main__":
    tc.emit_and_exit(run(tc.read_stdin_or_arg()))