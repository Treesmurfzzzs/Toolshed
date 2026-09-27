#!/usr/bin/env python3
"""workspace_manager - Manage persistent workspaces for multi-agent collaboration.

Storage: <toolshed_root>/state/stores/workspace_manager/
  workspaces/              - per-workspace state files
  staging/                 - CRDT staging areas per workspace
"""
import json
import os
import sys
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "_lib"))
sys.path.insert(0, str(Path(__file__).resolve().parents[2].parent))
import toolshed_common as tc
from agents.runtime.toolshed_runtime import dispatch as rt_dispatch

STORE_DIR = tc.toolshed_root() / "state" / "stores" / "workspace_manager"
WORKSPACES_DIR = STORE_DIR / "workspaces"
STAGING_DIR = STORE_DIR / "staging"

VALID_ROLES = {"owner", "editor", "viewer"}
VALID_STATUSES = {"active", "archived"}
MAX_WORKSPACES = 50


def _ensure_store():
    WORKSPACES_DIR.mkdir(parents=True, exist_ok=True)
    STAGING_DIR.mkdir(parents=True, exist_ok=True)


def _workspace_file(workspace_id: str) -> Path:
    return WORKSPACES_DIR / f"{workspace_id}.json"


def _staging_file(workspace_id: str) -> Path:
    return STAGING_DIR / f"{workspace_id}.json"


def _load_workspace(workspace_id: str) -> Optional[Dict]:
    path = _workspace_file(workspace_id)
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def _save_workspace(workspace_id: str, data: Dict):
    path = _workspace_file(workspace_id)
    with tc.file_lock(path):
        tc.atomic_write(path, json.dumps(data, indent=2, sort_keys=True))


def _load_staging(workspace_id: str) -> Dict:
    path = _staging_file(workspace_id)
    if not path.exists():
        return {"data": {}, "version": 0, "users": {}}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {"data": {}, "version": 0, "users": {}}


def _save_staging(workspace_id: str, data: Dict):
    path = _staging_file(workspace_id)
    with tc.file_lock(path):
        tc.atomic_write(path, json.dumps(data, indent=2, sort_keys=True))


def _merge_crdt(local: Dict, remote: Dict) -> Dict:
    """Simple last-writer-wins CRDT merge."""
    merged = dict(local)
    for k, v in remote.items():
        if k not in merged or isinstance(v, dict) and isinstance(merged.get(k), dict):
            merged[k] = _merge_crdt(merged.get(k, {}), v) if isinstance(v, dict) else v
        else:
            merged[k] = v
    return merged


def _publish_workspace_event(workspace_id: str, event_type: str, data: Dict):
    try:
        from agents.runtime.toolshed_runtime import dispatch as rt_dispatch
        rt_dispatch("agent_message_bus", {
            "operation": "publish",
            "topic": f"workspace.{workspace_id}.events",
            "payload": {"event": event_type, "workspace_id": workspace_id, "data": data, "timestamp": time.time()}
        })   # as the calling actor (TOOLSHED_ACTOR); a made-up actor has no role and is always denied
    except Exception:
        pass


def _verify_source(source_id: str) -> bool:
    sources = rt_dispatch("source_manager", {"operation": "get_source", "source_id": source_id})
    return sources.get("status") == "ok"


def _verify_agent(agent_id: str) -> bool:
    agents = rt_dispatch("agent_orchestrator", {"operation": "get_status", "agent_id": agent_id})
    return agents.get("status") == "ok"


def run(req):
    _ensure_store()
    op = req.get("operation")
    if op not in ("create", "open", "save", "fork", "close", "list",
                   "add_source", "remove_source", "invite_user", "remove_user",
                   "get_staging", "update_staging", "get_staging_users"):
        return tc.err(tc.ERR_INVALID_INPUT, f"unknown operation {op!r}")

    actor = os.environ.get("TOOLSHED_ACTOR") or "unattributed"

    if op == "create":
        name = req.get("name")
        if not name or len(name) > 100:
            return tc.err(tc.ERR_INVALID_INPUT, "name required, max 100 chars")
        
        workspace_id = req.get("workspace_id") or f"ws-{uuid.uuid4().hex[:8]}"
        if _workspace_file(workspace_id).exists():
            return tc.err(tc.ERR_CONFLICT, f"workspace_id {workspace_id} already exists")
        
        source_ids = req.get("source_ids", [])
        for sid in source_ids:
            if not _verify_source(sid):
                return tc.err(tc.ERR_NOT_FOUND, f"source {sid} not found")
        
        agent_ids = req.get("agent_ids", [])
        for aid in agent_ids:
            if not _verify_agent(aid):
                return tc.err(tc.ERR_NOT_FOUND, f"agent {aid} not found")
        
        workspaces = list(WORKSPACES_DIR.glob("*.json"))
        if len(workspaces) >= 50:
            return tc.err(tc.ERR_QUOTA_EXCEEDED, f"max 50 workspaces")
        
        now = time.time()
        workspace = {
            "workspace_id": workspace_id,
            "name": name,
            "description": req.get("description", ""),
            "source_ids": source_ids,
            "agent_ids": req.get("agent_ids", []),
            "chat_ids": [],
            "status": "active",
            "owner": actor,
            "users": {actor: {"role": "owner", "joined_at": time.time()}},
            "created_at": now,
            "updated_at": now,
        }
        _save_workspace(workspace_id, workspace)
        
        # Create empty staging
        _save_staging(workspace_id, {"data": {}, "version": 0, "users": {}})
        
        _publish_workspace_event(workspace_id, "created", {"name": name, "owner": actor})
        return tc.ok(workspace_id=workspace_id, name=name, created_at=now, owner=actor)

    if op == "list":
        filt = req.get("filter", {})
        workspaces = []
        for f in WORKSPACES_DIR.glob("*.json"):
            ws = _load_workspace(f.stem)
            if not ws:
                continue
            if filt.get("owner") and ws.get("owner") != filt["owner"]:
                continue
            if filt.get("name") and filt["name"] not in ws.get("name", ""):
                continue
            workspaces.append({
                "workspace_id": ws["workspace_id"],
                "name": ws["name"],
                "owner": ws["owner"],
                "created_at": ws["created_at"],
                "updated_at": ws["updated_at"],
                "source_count": len(ws.get("source_ids", [])),
                "agent_count": len(ws.get("agent_ids", [])),
                "status": ws.get("status", "active"),
            })
        return tc.ok(workspaces=sorted(workspaces, key=lambda x: x["updated_at"], reverse=True))

    workspace_id = req.get("workspace_id")
    if not workspace_id:
        return tc.err(tc.ERR_INVALID_INPUT, "workspace_id required")
    
    workspace = _load_workspace(workspace_id)
    if not workspace:
        return tc.err(tc.ERR_NOT_FOUND, f"workspace {workspace_id!r} not found")
    
    user_role = workspace.get("users", {}).get(actor, {}).get("role", "viewer")

    if op == "open":
        view = dict(workspace)
        view["workspace_status"] = view.pop("status", None)
        return tc.ok(**view)

    if op == "save":
        if user_role not in ("owner", "editor"):
            return tc.err(tc.ERR_PERMISSION_DENIED, "insufficient role")
        workspace["updated_at"] = time.time()
        _save_workspace(workspace_id, workspace)
        return tc.ok(workspace_id=workspace_id, saved_at=workspace["updated_at"])

    if op == "fork":
        if user_role == "viewer":
            return tc.err(tc.ERR_PERMISSION_DENIED, "insufficient role")
        new_id = req.get("workspace_id") or f"ws-{uuid.uuid4().hex[:8]}"
        if _workspace_file(new_id).exists():
            return tc.err(tc.ERR_CONFLICT, f"workspace_id {new_id} already exists")
        
        new_ws = dict(workspace)
        new_ws["workspace_id"] = new_id
        new_ws["name"] = req.get("name") or f"{workspace['name']} (fork)"
        new_ws["owner"] = actor
        new_ws["users"] = {actor: {"role": "owner", "joined_at": time.time()}}
        new_ws["created_at"] = time.time()
        new_ws["updated_at"] = time.time()
        new_ws["status"] = "active"
        
        _save_workspace(new_id, new_ws)
        # Fork staging
        staging = _load_staging(workspace_id)
        _save_staging(new_id, dict(staging))
        
        _publish_workspace_event(new_id, "forked", {"from_workspace": workspace_id})
        return tc.ok(workspace_id=new_id, name=new_ws["name"], forked_from=workspace_id)

    if op == "close":
        if user_role != "owner":
            return tc.err(tc.ERR_PERMISSION_DENIED, "only owner can close workspace")
        workspace["status"] = "archived"
        workspace["updated_at"] = time.time()
        _save_workspace(workspace_id, workspace)
        _publish_workspace_event(workspace_id, "closed", {})
        return tc.ok(workspace_id=workspace_id, workspace_status="archived")

    if op == "add_source":
        if user_role not in ("owner", "editor"):
            return tc.err(tc.ERR_PERMISSION_DENIED, "insufficient role")
        source_id = req.get("source_id")
        if not source_id or not _verify_source(source_id):
            return tc.err(tc.ERR_NOT_FOUND, f"source {source_id!r} not found")
        if source_id not in workspace["source_ids"]:
            workspace["source_ids"].append(source_id)
            workspace["updated_at"] = time.time()
            _save_workspace(workspace_id, workspace)
        return tc.ok(workspace_id=workspace_id, source_id=source_id, added=True)

    if op == "remove_source":
        if user_role not in ("owner", "editor"):
            return tc.err(tc.ERR_PERMISSION_DENIED, "insufficient role")
        source_id = req.get("source_id")
        if source_id in workspace["source_ids"]:
            workspace["source_ids"].remove(source_id)
            workspace["updated_at"] = time.time()
            _save_workspace(workspace_id, workspace)
        return tc.ok(workspace_id=workspace_id, source_id=source_id, removed=True)

    if op == "invite_user":
        if user_role != "owner":
            return tc.err(tc.ERR_PERMISSION_DENIED, "only owner can invite users")
        user = req.get("user")
        role = req.get("role", "editor")
        if not user:
            return tc.err(tc.ERR_INVALID_INPUT, "user required")
        if role not in VALID_ROLES:
            return tc.err(tc.ERR_INVALID_INPUT, f"role must be one of {sorted(VALID_ROLES)}")
        if user in workspace["users"]:
            return tc.err(tc.ERR_CONFLICT, f"user {user} already in workspace")
        workspace["users"][user] = {"role": role, "joined_at": time.time()}
        workspace["updated_at"] = time.time()
        _save_workspace(workspace_id, workspace)
        _publish_workspace_event(workspace_id, "user_invited", {"user": user, "role": role})
        return tc.ok(workspace_id=workspace_id, user=user, role=role)

    if op == "remove_user":
        if user_role != "owner":
            return tc.err(tc.ERR_PERMISSION_DENIED, "only owner can remove users")
        user = req.get("user")
        if not user or user == workspace["owner"]:
            return tc.err(tc.ERR_INVALID_INPUT, "cannot remove owner")
        if user not in workspace["users"]:
            return tc.err(tc.ERR_NOT_FOUND, f"user {user} not in workspace")
        del workspace["users"][user]
        workspace["updated_at"] = time.time()
        _save_workspace(workspace_id, workspace)
        _publish_workspace_event(workspace_id, "user_removed", {"user": user})
        return tc.ok(workspace_id=workspace_id, user=user, removed=True)

    if op == "get_staging":
        staging = _load_staging(workspace_id)
        return tc.ok(workspace_id=workspace_id, staging_data=staging.get("data", {}), version=staging.get("version", 0))

    if op == "update_staging":
        if user_role == "viewer":
            return tc.err(tc.ERR_PERMISSION_DENIED, "insufficient role")
        staging_data = req.get("staging_data")
        if not staging_data:
            return tc.err(tc.ERR_INVALID_INPUT, "staging_data required")
        staging = _load_staging(workspace_id)
        merged = _merge_crdt(staging.get("data", {}), staging_data)
        staging["data"] = merged
        staging["version"] += 1
        staging["users"][actor] = time.time()
        _save_staging(workspace_id, staging)
        _publish_workspace_event(workspace_id, "staging_updated", {"by": actor, "keys": list(staging_data.keys())})
        return tc.ok(workspace_id=workspace_id, staging_data=merged, version=staging["version"])

    if op == "get_staging_users":
        staging = _load_staging(workspace_id)
        users = [{"user": u, "last_active": t} for u, t in staging.get("users", {}).items()]
        return tc.ok(workspace_id=workspace_id, users=users)

    return tc.err(tc.ERR_NOT_IMPLEMENTED, f"operation {op} not implemented")


if __name__ == "__main__":
    tc.emit_and_exit(run(tc.read_stdin_or_arg()))