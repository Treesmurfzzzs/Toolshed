#!/usr/bin/env python3
"""workflow_template_manager - manage reusable workflow templates.

Storage: <toolshed_root>/state/stores/workflow_template_manager/templates/<template_id>.json
"""
import json
import os
import re
import sys
import time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "_lib"))
sys.path.insert(0, str(Path(__file__).resolve().parents[2].parent))
import toolshed_common as tc
from agents.runtime.toolshed_runtime import dispatch as rt_dispatch

TEMPLATE_ID_RE = re.compile(r"^[a-z][a-z0-9._-]{0,63}$")
PARAM_NAME_RE = re.compile(r"^[a-z][a-z0-9_]{0,31}$")
MAX_TEMPLATES = 100
MAX_PARAMS = 50

STORE_DIR = tc.toolshed_root() / "state" / "stores" / "workflow_template_manager"
TEMPLATES_DIR = STORE_DIR / "templates"


def _ensure_store():
    TEMPLATES_DIR.mkdir(parents=True, exist_ok=True)


def _template_file(template_id):
    return TEMPLATES_DIR / f"{template_id}.json"


def _load(template_id):
    path = _template_file(template_id)
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None


def _save(template_id, data):
    path = _template_file(template_id)
    with tc.file_lock(path):
        tc.atomic_write(path, json.dumps(data, indent=2, sort_keys=True))


def _interpolate(obj, params):
    """Recursively replace {{param}} in strings."""
    if isinstance(obj, str):
        for k, v in params.items():
            obj = obj.replace(f"{{{{{k}}}}}", json.dumps(v) if isinstance(v, (dict, list)) else str(v))
        return obj
    if isinstance(obj, dict):
        return {k: _interpolate(v, params) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_interpolate(v, params) for v in obj]
    return obj


def _evaluate_condition(condition, params):
    """Evaluate simple condition: {{param}} == "value", {{param}} > 5, etc."""
    if not condition:
        return True
    # Replace parameters
    for k, v in params.items():
        condition = condition.replace(f"{{{{{k}}}}}", json.dumps(v) if isinstance(v, (dict, list)) else str(v))
    # Simple evaluation - only allow comparison operators
    try:
        # Only allow safe comparisons
        allowed = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_=<>!&|()\"' ")
        if not all(c in allowed for c in condition):
            return False
        return eval(condition, {"__builtins__": {}}, {})
    except Exception:
        return False


def _validate_params(definition, params):
    param_defs = definition.get("parameters", [])
    errors = []
    provided = set(params.keys())
    for p in param_defs:
        name = p["name"]
        ptype = p.get("type", "string")
        required = p.get("required", False)
        enum = p.get("enum")
        if required and name not in provided:
            errors.append(f"missing required parameter: {name}")
            continue
        if name not in provided:
            continue
        value = params[name]
        # Type check
        type_map = {"string": str, "integer": int, "number": (int, float), "boolean": bool, "array": list, "object": dict}
        expected = type_map.get(ptype)
        if expected and not isinstance(value, expected):
            errors.append(f"parameter {name}: expected {ptype}, got {type(value).__name__}")
        if enum and value not in enum:
            errors.append(f"parameter {name}: value not in allowed enum")
    return errors


def run(req):
    _ensure_store()
    op = req.get("operation")
    if op not in ("create", "get", "list", "update", "delete", "instantiate", "validate", "export", "import"):
        return tc.err(tc.ERR_INVALID_INPUT, f"unknown operation {op!r}")

    actor = os.environ.get("TOOLSHED_ACTOR", "unattributed")

    if op == "create":
        definition = req.get("definition")
        if not definition or not isinstance(definition, dict):
            return tc.err(tc.ERR_INVALID_INPUT, "definition object required")
        template_id = req.get("template_id") or definition.get("name", "").lower().replace(" ", "-")
        if not template_id or not TEMPLATE_ID_RE.match(template_id):
            return tc.err(tc.ERR_INVALID_INPUT, "template_id required, format: [a-z][a-z0-9._-]{0,63}")
        if _template_file(template_id).exists():
            return tc.err(tc.ERR_CONFLICT, f"template {template_id} already exists")
        
        # Validate parameters
        params = definition.get("parameters", [])
        if len(params) > MAX_PARAMS:
            return tc.err(tc.ERR_QUOTA_EXCEEDED, f"max {MAX_PARAMS} parameters")
        param_names = set()
        for p in params:
            if not PARAM_NAME_RE.match(p.get("name", "")):
                return tc.err(tc.ERR_INVALID_INPUT, f"invalid parameter name: {p.get('name')}")
            if p["name"] in param_names:
                return tc.err(tc.ERR_INVALID_INPUT, f"duplicate parameter name: {p['name']}")
            param_names.add(p["name"])
            if p.get("type") not in ("string", "integer", "number", "boolean", "array", "object"):
                return tc.err(tc.ERR_INVALID_INPUT, f"invalid parameter type: {p.get('type')}")

        # Validate workflow definition
        workflow = definition.get("workflow")
        if not workflow or not isinstance(workflow, dict):
            return tc.err(tc.ERR_INVALID_INPUT, "workflow definition required")
        if not workflow.get("steps"):
            return tc.err(tc.ERR_INVALID_INPUT, "workflow must have steps")

        # Count templates
        if len(list(TEMPLATES_DIR.glob("*.json"))) >= MAX_TEMPLATES:
            return tc.err(tc.ERR_QUOTA_EXCEEDED, f"max {MAX_TEMPLATES} templates")

        now = time.time()
        template = {
            "template_id": template_id,
            "name": req.get("name", template_id),
            "description": req.get("description", ""),
            "version": req.get("version", "1.0.0"),
            "definition": definition,
            "metadata": req.get("metadata", {}),
            "created_by": actor,
            "created_at": now,
            "updated_at": now,
        }
        _save(template_id, template)
        return tc.ok(template_id=template_id, name=template["name"], version=template["version"], created_at=now, updated_at=now)

    if op == "list":
        filt = req.get("filter", {})
        templates = []
        for f in TEMPLATES_DIR.glob("*.json"):
            t = _load(f.stem)
            if not t:
                continue
            if filt.get("tag") and filt["tag"] not in t.get("metadata", {}).get("tags", []):
                continue
            if filt.get("category") and t.get("metadata", {}).get("category") != filt["category"]:
                continue
            if filt.get("author") and t.get("created_by") != filt["author"]:
                continue
            templates.append({
                "template_id": t["template_id"],
                "name": t["name"],
                "version": t["version"],
                "description": t["description"],
                "tags": t.get("metadata", {}).get("tags", []),
                "category": t.get("metadata", {}).get("category"),
                "created_at": t["created_at"],
                "updated_at": t["updated_at"],
            })
        return tc.ok(templates=sorted(templates, key=lambda x: x["updated_at"], reverse=True))

    template_id = req.get("template_id")
    if not template_id or not TEMPLATE_ID_RE.match(template_id):
        return tc.err(tc.ERR_INVALID_INPUT, "template_id required")

    template = _load(template_id)
    if not template:
        return tc.err(tc.ERR_NOT_FOUND, f"template {template_id!r} not found")

    if op == "get":
        return tc.ok(template_id=template["template_id"], name=template["name"], version=template["version"],
                     definition=template["definition"], metadata=template["metadata"],
                     created_at=template["created_at"], updated_at=template["updated_at"])

    if op == "update":
        definition = req.get("definition")
        if not definition:
            return tc.err(tc.ERR_INVALID_INPUT, "definition required")
        # Validate same as create
        params = definition.get("parameters", [])
        if len(params) > MAX_PARAMS:
            return tc.err(tc.ERR_QUOTA_EXCEEDED, f"max {MAX_PARAMS} parameters")
        template["definition"] = definition
        template["name"] = req.get("name", template["name"])
        template["description"] = req.get("description", template["description"])
        template["version"] = req.get("version", template["version"])
        template["metadata"] = req.get("metadata", template["metadata"])
        template["updated_at"] = time.time()
        _save(template_id, template)
        return tc.ok(template_id=template_id, name=template["name"], version=template["version"], updated_at=template["updated_at"])

    if op == "delete":
        _template_file(template_id).unlink(missing_ok=True)
        return tc.ok(template_id=template_id)

    if op == "validate":
        params = req.get("parameters", {})
        errors = _validate_params(template["definition"], params)
        return tc.ok(valid=len(errors) == 0, errors=errors)

    if op == "instantiate":
        params = req.get("parameters", {})
        errors = _validate_params(template["definition"], params)
        if errors:
            return tc.err(tc.ERR_INVALID_INPUT, "; ".join(errors))
        # Apply defaults
        for p in template["definition"].get("parameters", []):
            if p["name"] not in params and "default" in p:
                params[p["name"]] = p["default"]
        # Interpolate workflow
        workflow_def = _interpolate(template["definition"]["workflow"], params)
        # Evaluate conditions - filter steps
        steps = workflow_def.get("steps", [])
        filtered_steps = []
        for step in steps:
            cond = step.get("condition")
            if cond and not _evaluate_condition(cond, params):
                continue
            filtered_steps.append(step)
        workflow_def["steps"] = filtered_steps
        # Create workflow via agent_workflow_coordinator
        wf_id = req.get("workflow_id") or f"{template_id}-{int(time.time())}"
        create_result = rt_dispatch("agent_workflow_coordinator", {
            "operation": "create",
            "workflow_id": wf_id,
            "definition": workflow_def,
        }, actor=actor)
        if create_result.get("status") != "ok":
            return create_result
        start_result = rt_dispatch("agent_workflow_coordinator", {
            "operation": "start",
            "workflow_id": wf_id,
            "input": req.get("input", {}),
        }, actor=actor)
        return tc.ok(workflow_id=wf_id, instantiated_definition=workflow_def, create_result=create_result, start_result=start_result)

    if op == "export":
        fmt = req.get("format", "json")
        content = json.dumps(template, indent=2) if fmt == "json" else None
        if fmt == "yaml":
            try:
                import yaml
                content = yaml.dump(template, sort_keys=True)
            except ImportError:
                return tc.err(tc.ERR_NOT_IMPLEMENTED, "PyYAML required for yaml export")
        return tc.ok(content=content)

    if op == "import":
        content = req.get("content")
        if not content:
            return tc.err(tc.ERR_INVALID_INPUT, "content required")
        fmt = req.get("format", "json")
        try:
            imported = json.loads(content) if fmt == "json" else yaml.safe_load(content)
        except Exception as e:
            return tc.err(tc.ERR_INVALID_INPUT, f"invalid content: {e}")
        # Validate and save
        tid = imported.get("template_id")
        if not tid:
            return tc.err(tc.ERR_INVALID_INPUT, "imported template missing template_id")
        _save(tid, imported)
        return tc.ok(template_id=tid)

    return tc.err(tc.ERR_NOT_IMPLEMENTED, f"operation {op} not implemented")


if __name__ == "__main__":
    tc.emit_and_exit(run(tc.read_stdin_or_arg()))