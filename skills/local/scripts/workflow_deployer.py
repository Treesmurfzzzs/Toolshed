#!/usr/bin/env python3
"""workflow_deployer - package and deploy workflows as executables, tasks, APIs.

Storage: <toolshed_root>/state/stores/workflow_deployer/deployments/<deployment_id>.json
Artifacts: D:/toolshed_builds/deployments/<deployment_id>/
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "_lib"))
sys.path.insert(0, str(Path(__file__).resolve().parents[2].parent))
import toolshed_common as tc
from agents.runtime.toolshed_runtime import dispatch as rt_dispatch

DEPLOYMENT_ID_RE = re.compile(r"^[a-z][a-z0-9._-]{0,63}$")
VALID_SOURCE_TYPES = {"template", "pipeline", "workflow"}
VALID_TARGET_TYPES = {"executable", "scheduled_task", "script", "api"}
VALID_ENVS = {"dev", "staging", "prod"}

STORE_DIR = tc.toolshed_root() / "state" / "stores" / "workflow_deployer"
DEPLOYMENTS_DIR = STORE_DIR / "deployments"
BUILDS_DIR = Path(os.environ.get("TOOLSHED_BUILDS", "D:/toolshed_builds")) / "deployments"


def _ensure_store():
    DEPLOYMENTS_DIR.mkdir(parents=True, exist_ok=True)
    BUILDS_DIR.mkdir(parents=True, exist_ok=True)


def _deployment_file(deployment_id):
    return DEPLOYMENTS_DIR / f"{deployment_id}.json"


def _build_dir(deployment_id):
    return BUILDS_DIR / deployment_id


def _load(deployment_id):
    path = _deployment_file(deployment_id)
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None


def _save(deployment_id, data):
    path = _deployment_file(deployment_id)
    with tc.file_lock(path):
        tc.atomic_write(path, json.dumps(data, indent=2, sort_keys=True))


def _get_source_definition(source):
    """Get the workflow/template/pipeline definition."""
    if source["type"] == "template":
        result = rt_dispatch("workflow_template_manager", {
            "operation": "get", "template_id": source["template_id"]
        })
        if result.get("status") == "ok":
            return result["definition"]["workflow"]
    elif source["type"] == "pipeline":
        result = rt_dispatch("pipeline_executor", {
            "operation": "get_log", "pipeline_id": source["pipeline_id"]
        })
        if result.get("status") == "ok":
            return result  # pipeline definition
    elif source["type"] == "workflow":
        result = rt_dispatch("agent_workflow_coordinator", {
            "operation": "get_log", "workflow_id": source["workflow_id"]
        })
        if result.get("status") == "ok":
            return result  # workflow definition
    return None


def _create_executable(deployment_id, definition, target, config):
    """Create standalone executable using app_packager."""
    build_dir = _build_dir(deployment_id)
    build_dir.mkdir(parents=True, exist_ok=True)
    
    # Create entry point script
    entry_script = build_dir / "entry.py"
    entry_content = f'''#!/usr/bin/env python3
"""Deployed workflow: {target['name']} v{target.get('version', '1.0.0')}"""
import json, sys, os, time
sys.path.insert(0, r"{tc.toolshed_root()}")
from agents.runtime.toolshed_runtime import dispatch as rt_dispatch

PIPELINE_DEFINITION = {json.dumps(definition, indent=2)}
DEFAULT_INPUT = {json.dumps(target.get('parameters', {}), indent=2)}

def main():
    import argparse
    parser = argparse.ArgumentParser(description="{target['name']}")
    parser.add_argument("--input", help="JSON input file")
    parser.add_argument("--params", help="JSON params file")
    args = parser.parse_args()
    
    input_data = DEFAULT_INPUT
    if args.input:
        with open(args.input) as f:
            input_data = json.load(f)
    if args.params:
        with open(args.params) as f:
            params = json.load(f)
            # Apply params to input
            input_data.update(params)
    
    # Create and run workflow
    wf_id = f"deployed-{deployment_id}-{int(time.time())}"
    create = rt_dispatch("agent_workflow_coordinator", {{
        "operation": "create",
        "workflow_id": wf_id,
        "definition": PIPELINE_DEFINITION,
    }})
    if create.get("status") != "ok":
        print(f"Create failed: {{create}}", file=sys.stderr)
        return 1
    start = rt_dispatch("agent_workflow_coordinator", {{
        "operation": "start",
        "workflow_id": wf_id,
        "input": input_data,
    }})
    if start.get("status") != "ok":
        print(f"Start failed: {{start}}", file=sys.stderr)
        return 1
    
    # Wait for completion
    while True:
        status = rt_dispatch("agent_workflow_coordinator", {{"operation": "status", "workflow_id": wf_id}})
        if status.get("workflow_status") in ("completed", "failed", "cancelled"):
            print(json.dumps(status, indent=2))
            return 0 if status.get("workflow_status") == "completed" else 1
        time.sleep(2)

if __name__ == "__main__":
    sys.exit(main())
'''
    entry_script.write_text(entry_content, encoding="utf-8")
    
    # Call app_packager
    result = rt_dispatch("app_packager", {
        "entry": str(entry_script),
        "name": target["name"],
        "version": target.get("version", "1.0.0"),
        "extra_files": [],
        "hidden_imports": ["agents.runtime.toolshed_runtime", "toolshed_common"],
    })
    if result.get("status") != "ok":
        return None, result.get("message")
    
    # Copy executable to build dir
    exe_path = Path(result.get("exe_path", ""))
    if exe_path.exists():
        final_exe = build_dir / f"{target['name']}.exe"
        shutil.copy2(exe_path, final_exe)
        return str(final_exe), None
    return None, "executable not created"


def _create_scheduled_task(deployment_id, target, config):
    """Create Windows scheduled task."""
    schedule = target.get("schedule", {})
    trigger = {"type": "once"}
    if schedule.get("cron"):
        # Cron not directly supported, convert to daily/weekly
        trigger = {"type": "daily", "at": "00:00"}
    elif schedule.get("interval_sec"):
        trigger = {"type": "daily", "interval_sec": schedule["interval_sec"]}
    elif schedule.get("at"):
        trigger = {"type": "daily", "at": schedule["at"]}
    
    result = rt_dispatch("scheduled_task_manager", {
        "operation": "create",
        "name": f"toolshed-{target['name']}",
        "skill": "agent_workflow_coordinator",
        "payload": {"operation": "run", "pipeline_id": deployment_id},  # Would need pipeline created
        "trigger": trigger,
    })
    return result.get("task_name"), result.get("message")


def _create_script(deployment_id, definition, target, config):
    """Create standalone Python script."""
    build_dir = _build_dir(deployment_id)
    build_dir.mkdir(parents=True, exist_ok=True)
    
    script_path = build_dir / f"{target['name']}.py"
    script_content = f'''#!/usr/bin/env python3
"""Deployed workflow: {target['name']} v{target.get('version', '1.0.0')}"""
import json, sys, os
sys.path.insert(0, r"{tc.toolshed_root()}")
from agents.runtime.toolshed_runtime import dispatch as rt_dispatch

DEFINITION = {json.dumps(definition, indent=2)}
DEFAULT_INPUT = {json.dumps(target.get('parameters', {}), indent=2)}

if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", help="JSON input file")
    args = parser.parse_args()
    input_data = DEFAULT_INPUT
    if args.input:
        with open(args.input) as f:
            input_data = json.load(f)
    
    wf_id = f"deployed-{deployment_id}-{{int(__import__('time').time())}}"
    create = rt_dispatch("agent_workflow_coordinator", {{
        "operation": "create", "workflow_id": wf_id, "definition": DEFINITION
    }})
    if create.get("status") != "ok":
        print(f"Create failed: {{create}}", file=sys.stderr); sys.exit(1)
    start = rt_dispatch("agent_workflow_coordinator", {{
        "operation": "start", "workflow_id": wf_id, "input": input_data
    }})
    if start.get("status") != "ok":
        print(f"Start failed: {{start}}", file=sys.stderr); sys.exit(1)
    print(json.dumps(start, indent=2))
'''
    script_path.write_text(script_content, encoding="utf-8")
    return str(script_path), None


def run(req):
    _ensure_store()
    op = req.get("operation")
    if op not in ("package", "deploy", "undeploy", "list", "status", "logs", "rollback", "promote"):
        return tc.err(tc.ERR_INVALID_INPUT, f"unknown operation {op!r}")

    actor = os.environ.get("TOOLSHED_ACTOR", "unattributed")

    if op == "package":
        source = req.get("source")
        target = req.get("target")
        config = req.get("config", {})
        if not source or source["type"] not in VALID_SOURCE_TYPES:
            return tc.err(tc.ERR_INVALID_INPUT, f"source.type must be one of {sorted(VALID_SOURCE_TYPES)}")
        if not target or target["type"] not in VALID_TARGET_TYPES:
            return tc.err(tc.ERR_INVALID_INPUT, f"target.type must be one of {sorted(VALID_TARGET_TYPES)}")
        
        deployment_id = req.get("deployment_id") or f"{target['name']}-{int(time.time())}"
        if not DEPLOYMENT_ID_RE.match(deployment_id):
            return tc.err(tc.ERR_INVALID_INPUT, "deployment_id format: [a-z][a-z0-9._-]{0,63}")
        if _deployment_file(deployment_id).exists():
            return tc.err(tc.ERR_CONFLICT, f"deployment {deployment_id} exists")
        
        # Get source definition
        definition = _get_source_definition(source)
        if not definition:
            return tc.err(tc.ERR_NOT_FOUND, f"source not found: {source}")
        
        # Create artifact based on target type
        artifact_path = None
        error = None
        if target["type"] == "executable":
            artifact_path, error = _create_executable(deployment_id, definition, target, config)
        elif target["type"] == "script":
            artifact_path, error = _create_script(deployment_id, definition, target, config)
        elif target["type"] == "scheduled_task":
            artifact_path, error = _create_scheduled_task(deployment_id, target, config)
        else:
            return tc.err(tc.ERR_NOT_IMPLEMENTED, f"target type {target['type']} packaging not implemented")
        
        if error:
            return tc.err(tc.ERR_INTERNAL, error)
        
        deployment = {
            "deployment_id": deployment_id,
            "name": target["name"],
            "type": target["type"],
            "environment": target.get("environment", "dev"),
            "version": target.get("version", "1.0.0"),
            "source": source,
            "target": target,
            "config": config,
            "artifact_path": artifact_path,
            "status": "packaged",
            "created_by": actor,
            "created_at": time.time(),
            "updated_at": time.time(),
        }
        _save(deployment_id, deployment)
        return tc.ok(deployment_id=deployment_id, package_path=artifact_path, version=deployment["version"], created_at=deployment["created_at"])

    if op == "list":
        filt = req.get("filter", {})
        deployments = []
        for f in DEPLOYMENTS_DIR.glob("*.json"):
            d = _load(f.stem)
            if not d:
                continue
            if filt.get("environment") and d.get("environment") != filt["environment"]:
                continue
            if filt.get("type") and d.get("type") != filt["type"]:
                continue
            if filt.get("status") and d.get("status") != filt["status"]:
                continue
            deployments.append({
                "deployment_id": d["deployment_id"],
                "name": d["name"],
                "type": d["type"],
                "environment": d["environment"],
                "version": d["version"],
                "status": d["status"],
                "created_at": d["created_at"],
                "updated_at": d["updated_at"],
            })
        return tc.ok(deployments=sorted(deployments, key=lambda x: x["created_at"], reverse=True))

    deployment_id = req.get("deployment_id")
    if not deployment_id or not DEPLOYMENT_ID_RE.match(deployment_id):
        return tc.err(tc.ERR_INVALID_INPUT, "deployment_id required")
    deployment = _load(deployment_id)
    if not deployment:
        return tc.err(tc.ERR_NOT_FOUND, f"deployment {deployment_id!r} not found")

    if op == "deploy":
        # For now, packaged = deployed for executable/script
        # For scheduled_task, already created
        deployment["status"] = "deployed"
        deployment["deployed_at"] = time.time()
        deployment["updated_at"] = time.time()
        _save(deployment_id, deployment)
        return tc.ok(deployment_id=deployment_id, deployment_status="deployed")

    if op == "undeploy":
        # Clean up scheduled task if exists
        if deployment["target"]["type"] == "scheduled_task":
            rt_dispatch("scheduled_task_manager", {
                "operation": "delete", "name": f"toolshed-{deployment['name']}"
            })
        # Remove artifact
        build_dir = _build_dir(deployment_id)
        if build_dir.exists():
            shutil.rmtree(build_dir, ignore_errors=True)
        deployment["status"] = "undeployed"
        deployment["updated_at"] = time.time()
        _save(deployment_id, deployment)
        return tc.ok(deployment_id=deployment_id, deployment_status="undeployed")

    if op == "status":
        return tc.ok(
            deployment_id=deployment["deployment_id"],
            name=deployment["name"],
            type=deployment["type"],
            environment=deployment["environment"],
            version=deployment["version"],
            status=deployment["status"],
            config=deployment["config"],
            artifact_path=deployment.get("artifact_path"),
            created_at=deployment["created_at"],
            updated_at=deployment["updated_at"],
        )

    if op == "logs":
        # Return deployment audit logs
        logs = []
        try:
            audit_path = tc.toolshed_root() / "logs" / "audit.log.jsonl"
            if audit_path.exists():
                for line in audit_path.read_text(encoding="utf-8").splitlines():
                    e = json.loads(line)
                    if e.get("action") == "workflow_deployer" or deployment_id in str(e):
                        logs.append({"timestamp": e.get("timestamp"), "level": "info", "message": e.get("message", "")})
        except Exception:
            pass
        return tc.ok(logs=logs[-100:])

    if op == "rollback":
        target_version = req.get("target_version")
        if not target_version:
            return tc.err(tc.ERR_INVALID_INPUT, "target_version required for rollback")
        # Find previous version
        deployments = []
        for f in DEPLOYMENTS_DIR.glob("*.json"):
            d = _load(f.stem)
            if d and d.get("name") == deployment["name"] and d.get("version") == target_version:
                deployments.append(d)
        if not deployments:
            return tc.err(tc.ERR_NOT_FOUND, f"version {target_version} not found")
        # Restore that version's artifact
        old = deployments[0]
        deployment["artifact_path"] = old.get("artifact_path")
        deployment["version"] = target_version
        deployment["status"] = "deployed"
        deployment["updated_at"] = time.time()
        _save(deployment_id, deployment)
        return tc.ok(deployment_id=deployment_id, deployment_status="rolled_back", version=target_version)

    if op == "promote":
        target_env = req.get("target_env")
        if not target_env or target_env not in VALID_ENVS:
            return tc.err(tc.ERR_INVALID_INPUT, f"target_env must be one of {sorted(VALID_ENVS)}")
        if target_env == deployment["environment"]:
            return tc.err(tc.ERR_INVALID_INPUT, "already in that environment")
        # Create new deployment in target env
        new_id = f"{deployment['name']}-{target_env}-{int(time.time())}"
        new_deployment = dict(deployment)
        new_deployment["deployment_id"] = new_id
        new_deployment["environment"] = target_env
        new_deployment["status"] = "packaged"
        new_deployment["created_at"] = time.time()
        new_deployment["updated_at"] = time.time()
        _save(new_id, new_deployment)
        return tc.ok(deployment_id=new_id, deployment_status="promoted", environment=target_env)

    return tc.err(tc.ERR_NOT_IMPLEMENTED, f"operation {op} not implemented")


if __name__ == "__main__":
    tc.emit_and_exit(run(tc.read_stdin_or_arg()))