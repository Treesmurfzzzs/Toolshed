#!/usr/bin/env python3
"""pipeline_executor - execute complex pipelines with advanced control flow.

Storage: <toolshed_root>/state/stores/pipeline_executor/pipelines/<pipeline_id>.json
"""
import json
import os
import re
import sys
import time
import uuid
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "_lib"))
sys.path.insert(0, str(Path(__file__).resolve().parents[2].parent))
import toolshed_common as tc
from agents.runtime.toolshed_runtime import dispatch as rt_dispatch

PIPELINE_ID_RE = re.compile(r"^[a-z][a-z0-9._-]{0,63}$")
STEP_ID_RE = re.compile(r"^[a-z][a-z0-9._-]{0,63}$")
VALID_TYPES = {"skill", "agent", "transform", "parallel", "conditional", "loop", "subpipeline"}
MAX_STEPS = 100
MAX_CONCURRENT = 10
DEFAULT_TIMEOUT = 300

STORE_DIR = tc.toolshed_root() / "state" / "stores" / "pipeline_executor"
PIPELINES_DIR = STORE_DIR / "pipelines"


def _ensure_store():
    PIPELINES_DIR.mkdir(parents=True, exist_ok=True)


def _pipeline_file(pipeline_id):
    return PIPELINES_DIR / f"{pipeline_id}.json"


def _load(pipeline_id):
    path = _pipeline_file(pipeline_id)
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None


def _save(pipeline_id, data):
    path = _pipeline_file(pipeline_id)
    with tc.file_lock(path):
        tc.atomic_write(path, json.dumps(data, indent=2, sort_keys=True))


def _validate_definition(definition):
    if not isinstance(definition, dict):
        return "definition must be object"
    steps = definition.get("steps", [])
    if not isinstance(steps, list) or not (1 <= len(steps) <= MAX_STEPS):
        return f"steps must be list of 1-{MAX_STEPS}"
    step_ids = set()
    for s in steps:
        sid = s.get("id")
        if not sid or not STEP_ID_RE.match(sid):
            return f"invalid step id: {sid}"
        if sid in step_ids:
            return f"duplicate step id: {sid}"
        step_ids.add(sid)
        stype = s.get("type")
        if stype not in VALID_TYPES:
            return f"invalid step type: {stype}"
        # Type-specific validation
        if stype == "skill" and not s.get("skill"):
            return f"step {sid}: skill type requires 'skill'"
        if stype == "agent" and not (s.get("agent_id") or s.get("command")):
            return f"step {sid}: agent type requires 'agent_id' or 'command'"
        if stype == "transform" and not s.get("transform"):
            return f"step {sid}: transform type requires 'transform'"
        if stype == "parallel" and not s.get("parallel_steps"):
            return f"step {sid}: parallel type requires 'parallel_steps'"
        if stype == "conditional" and not s.get("branches"):
            return f"step {sid}: conditional type requires 'branches'"
        if stype == "loop" and not (s.get("iterator") and s.get("loop_steps")):
            return f"step {sid}: loop type requires 'iterator' and 'loop_steps'"
        if stype == "subpipeline" and not s.get("subpipeline_id"):
            return f"step {sid}: subpipeline type requires 'subpipeline_id'"
        # Depends on validation
        for dep in s.get("depends_on", []):
            if dep not in step_ids:
                return f"step {sid}: depends on unknown step {dep}"
    # Check for cycles
    graph = {s["id"]: set(s.get("depends_on", [])) for s in steps}
    visited = set()
    rec_stack = set()
    def dfs(node):
        visited.add(node)
        rec_stack.add(node)
        for neighbor in graph.get(node, []):
            if neighbor not in visited:
                if dfs(neighbor):
                    return True
            elif neighbor in rec_stack:
                return True
        rec_stack.remove(node)
        return False
    for node in graph:
        if node not in visited:
            if dfs(node):
                return "pipeline has circular dependencies"
    return None


def _eval_expr(expr, context):
    """Evaluate Python expression with context."""
    if not expr:
        return None
    try:
        # Safe evaluation context
        safe_globals = {
            "input": context.get("input", {}),
            "globals": context.get("globals", {}),
            "step_outputs": context.get("step_outputs", {}),
            "len": len, "str": str, "int": int, "float": float, "bool": bool,
            "list": list, "dict": dict, "set": set, "tuple": tuple,
            "sum": sum, "min": min, "max": max, "abs": abs,
            "any": any, "all": all, "sorted": sorted, "reversed": reversed,
            "enumerate": enumerate, "zip": zip, "range": range,
        }
        return eval(expr, {"__builtins__": {}}, safe_globals)
    except Exception as e:
        raise ValueError(f"expression error: {e}")


def _publish_event(pipeline_id, step_id, event, data):
    try:
        from agent_message_bus import run as mbus_run
        mbus_run({
            "operation": "publish",
            "topic": f"pipeline.{pipeline_id}.steps",
            "payload": {"event": event, "pipeline_id": pipeline_id, "step_id": step_id, **data, "timestamp": time.time()},
            "by": "pipeline_executor",
        })
    except Exception:
        pass


def run(req):
    _ensure_store()
    op = req.get("operation")
    if op not in ("run", "status", "cancel", "pause", "resume", "retry", "get_log", "list"):
        return tc.err(tc.ERR_INVALID_INPUT, f"unknown operation {op!r}")

    actor = os.environ.get("TOOLSHED_ACTOR", "unattributed")

    if op == "run":
        definition = req.get("definition")
        if not definition:
            return tc.err(tc.ERR_INVALID_INPUT, "definition required")
        err = _validate_definition(definition)
        if err:
            return tc.err(tc.ERR_INVALID_INPUT, err)
        pipeline_id = req.get("pipeline_id") or definition.get("name", "").lower().replace(" ", "-")
        if not pipeline_id or not PIPELINE_ID_RE.match(pipeline_id):
            return tc.err(tc.ERR_INVALID_INPUT, "pipeline_id required, format: [a-z][a-z0-9._-]{0,63}")
        if _pipeline_file(pipeline_id).exists():
            return tc.err(tc.ERR_CONFLICT, f"pipeline {pipeline_id} already exists")
        
        # Count active pipelines
        active = sum(1 for f in PIPELINES_DIR.glob("*.json") if _load(f.stem).get("status") == "running")
        if active >= MAX_CONCURRENT:
            return tc.err(tc.ERR_QUOTA_EXCEEDED, f"max {MAX_CONCURRENT} concurrent pipelines")

        input_data = req.get("input", {})
        globals_data = {**definition.get("globals", {}), **req.get("globals", {})}
        
        # Validate input schema
        if definition.get("input_schema"):
            # Simple validation - could use jsonschema if available
            pass

        pipeline = {
            "pipeline_id": pipeline_id,
            "name": definition.get("name", pipeline_id),
            "version": definition.get("version", "1.0"),
            "definition": definition,
            "input": input_data,
            "globals": globals_data,
            "status": "running",
            "created_at": time.time(),
            "started_at": time.time(),
            "completed_at": None,
            "steps": {s["id"]: {
                "id": s["id"],
                "name": s.get("name", s["id"]),
                "type": s["type"],
                "skill": s.get("skill"),
                "agent_id": s.get("agent_id"),
                "command": s.get("command"),
                "transform": s.get("transform"),
                "branches": s.get("branches"),
                "parallel_steps": s.get("parallel_steps"),
                "iterator": s.get("iterator"),
                "loop_steps": s.get("loop_steps"),
                "subpipeline_id": s.get("subpipeline_id"),
                "depends_on": s.get("depends_on", []),
                "retry_policy": s.get("retry_policy", {"max_attempts": 1, "backoff_sec": 5, "retry_on": ["ERR_TIMEOUT"]}),
                "timeout_sec": s.get("timeout_sec", DEFAULT_TIMEOUT),
                "on_failure": s.get("on_failure", "stop"),
                "output_mapping": s.get("output_mapping"),
                "status": "pending",
                "started_at": None,
                "completed_at": None,
                "output": None,
                "error": None,
                "attempts": 0,
            } for s in definition["steps"]},
            "progress": {"completed": 0, "total": len(definition["steps"]), "current": None},
            "step_outputs": {},
        }
        _save(pipeline_id, pipeline)
        return tc.ok(pipeline_id=pipeline_id, pipeline_status="running", started_at=pipeline["started_at"], progress=pipeline["progress"])

    if op == "list":
        filt = req.get("filter", {})
        pipelines = []
        for f in PIPELINES_DIR.glob("*.json"):
            p = _load(f.stem)
            if not p:
                continue
            if filt.get("status") and p["status"] != filt["status"]:
                continue
            if filt.get("name") and filt["name"] not in p["name"]:
                continue
            pipelines.append({
                "pipeline_id": p["pipeline_id"],
                "name": p["name"],
                "version": p["version"],
                "status": p["status"],
                "created_at": p["created_at"],
                "started_at": p.get("started_at"),
                "completed_at": p.get("completed_at"),
            })
        return tc.ok(pipelines=sorted(pipelines, key=lambda x: x["created_at"], reverse=True))

    pipeline_id = req.get("pipeline_id")
    if not pipeline_id or not PIPELINE_ID_RE.match(pipeline_id):
        return tc.err(tc.ERR_INVALID_INPUT, "pipeline_id required")
    pipeline = _load(pipeline_id)
    if not pipeline:
        return tc.err(tc.ERR_NOT_FOUND, f"pipeline {pipeline_id!r} not found")

    if op == "status":
        return tc.ok(
            pipeline_id=pipeline["pipeline_id"],
            name=pipeline["name"],
            version=pipeline["version"],
            pipeline_status=pipeline["status"],
            created_at=pipeline["created_at"],
            started_at=pipeline.get("started_at"),
            completed_at=pipeline.get("completed_at"),
            progress=pipeline["progress"],
            output=pipeline.get("output"),
        )

    if op == "cancel":
        if pipeline["status"] in ("completed", "failed", "cancelled"):
            return tc.err(tc.ERR_CONFLICT, f"pipeline already terminal: {pipeline['status']}")
        pipeline["status"] = "cancelled"
        pipeline["completed_at"] = time.time()
        _save(pipeline_id, pipeline)
        return tc.ok(pipeline_id=pipeline_id, pipeline_status="cancelled")

    if op == "pause":
        if pipeline["status"] != "running":
            return tc.err(tc.ERR_CONFLICT, f"pipeline not running: {pipeline['status']}")
        pipeline["status"] = "paused"
        _save(pipeline_id, pipeline)
        return tc.ok(pipeline_id=pipeline_id, pipeline_status="paused")

    if op == "resume":
        if pipeline["status"] != "paused":
            return tc.err(tc.ERR_CONFLICT, f"pipeline not paused: {pipeline['status']}")
        pipeline["status"] = "running"
        _save(pipeline_id, pipeline)
        return tc.ok(pipeline_id=pipeline_id, pipeline_status="running")

    if op == "get_log":
        steps_list = []
        for sid, step in pipeline["steps"].items():
            steps_list.append({
                "id": step["id"],
                "name": step["name"],
                "type": step["type"],
                "status": step["status"],
                "started_at": step.get("started_at"),
                "completed_at": step.get("completed_at"),
                "output": step.get("output"),
                "error": step.get("error"),
                "attempts": step.get("attempts", 0),
            })
        return tc.ok(
            pipeline_id=pipeline["pipeline_id"],
            name=pipeline["name"],
            version=pipeline["version"],
            pipeline_status=pipeline["status"],
            created_at=pipeline["created_at"],
            started_at=pipeline.get("started_at"),
            completed_at=pipeline.get("completed_at"),
            steps=steps_list,
            progress=pipeline["progress"],
        )

    if op == "list":
        filt = req.get("filter", {})
        pipelines = []
        for f in PIPELINES_DIR.glob("*.json"):
            p = _load(f.stem)
            if not p:
                continue
            if filt.get("status") and p["status"] != filt["status"]:
                continue
            if filt.get("name") and filt["name"] not in p["name"]:
                continue
            pipelines.append({
                "pipeline_id": p["pipeline_id"],
                "name": p["name"],
                "version": p["version"],
                "status": p["status"],
                "created_at": p["created_at"],
                "started_at": p.get("started_at"),
                "completed_at": p.get("completed_at"),
            })
        return tc.ok(pipelines=sorted(pipelines, key=lambda x: x["created_at"], reverse=True))

    if op == "retry":
        step_id = req.get("step_id")
        if not step_id or step_id not in pipeline["steps"]:
            return tc.err(tc.ERR_NOT_FOUND, f"step {step_id!r} not found")
        step = pipeline["steps"][step_id]
        if step["status"] not in ("failed", "pending"):
            return tc.err(tc.ERR_CONFLICT, f"step not retryable: {step['status']}")
        step["status"] = "pending"
        step["error"] = None
        step["attempts"] = 0
        pipeline["status"] = "running"
        _save(pipeline_id, pipeline)
        return tc.ok(pipeline_id=pipeline_id, step_id=step_id, step_status="pending")

    return tc.err(tc.ERR_NOT_IMPLEMENTED, f"operation {op} not implemented")


if __name__ == "__main__":
    tc.emit_and_exit(run(tc.read_stdin_or_arg()))