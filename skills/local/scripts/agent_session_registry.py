#!/usr/bin/env python3
"""agent_session_registry - which AI agent sessions (Claude Code, opencode, custom)
are active on this machine, what they can do and how busy they are.
See skills/local/agent_session_registry.md.

Expiry is lazy (no reaper process): a session whose TTL has passed reads as
"offline", and is purged a day after that. Writes are read-modify-write under
one file lock, so concurrent heartbeats can't lose each other's updates.
A session's state is reported as `agent_status` - `status` is the envelope key."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "_lib"))
import toolshed_common as tc
import agent_bus as ab

OPS = ("register", "heartbeat", "deregister", "list", "get", "update_capabilities", "update_status")
TYPES = ("claude_code", "opencode", "custom")
STATUSES = ("idle", "busy", "degraded", "offline")
MAX_AGENTS = 100
MAX_CAPABILITIES = 50
MAX_METADATA_BYTES = 16 * 1024
PURGE_AFTER_SEC = 86400


def _ttl(req, default=300):
    try:
        return max(60, min(int(req.get("ttl_sec") or default), 3600))
    except (TypeError, ValueError):
        return default


def _capabilities(value):
    if not isinstance(value, list) or len(value) > MAX_CAPABILITIES or \
            not all(isinstance(c, str) and c.strip() for c in value):
        return f"capabilities must be a list of up to {MAX_CAPABILITIES} non-empty strings"
    return None


def _public(session, at=None):
    view = ab.session_view(session, at)
    view["agent_status"] = view.pop("status")
    return view


def run(req):
    op, agent_id = req.get("operation"), req.get("agent_id")
    if op not in OPS:
        return tc.err(tc.ERR_INVALID_INPUT, f"unknown operation {op!r}; use {', '.join(OPS)}")
    if op == "list":
        return _list(req.get("filter") or {})
    if not isinstance(agent_id, str) or not ab.AGENT_ID.match(agent_id):
        return tc.err(tc.ERR_INVALID_INPUT, "agent_id must match [a-z][a-z0-9._-]{0,63}")
    if op == "get":
        session = ab.load(ab.sessions_path(), {}).get(agent_id)
        if not session:
            return tc.err(tc.ERR_INVALID_INPUT, f"agent {agent_id!r} is not registered")
        return tc.ok(**_public(session))
    try:
        with tc.file_lock(ab.sessions_path()):
            return _change(op, agent_id, req)
    except tc.LockTimeout as e:
        return tc.err(tc.ERR_TIMEOUT, f"{e}; nothing was changed, retry")


def _list(flt):
    at = ab.now()
    agents = [_public(s, at) for s in ab.load(ab.sessions_path(), {}).values()]
    if flt.get("agent_type"):
        agents = [a for a in agents if a["agent_type"] == flt["agent_type"]]
    if flt.get("status"):
        agents = [a for a in agents if a["agent_status"] == flt["status"]]
    if flt.get("capability"):
        agents = [a for a in agents if flt["capability"] in (a.get("capabilities") or [])]
    return tc.ok(agents=sorted(agents, key=lambda a: a["agent_id"]))


def _change(op, agent_id, req):
    at = ab.now()
    sessions = {k: v for k, v in ab.load(ab.sessions_path(), {}).items()
                if v.get("expires_at", 0) + PURGE_AFTER_SEC > at}
    current = sessions.get(agent_id)
    alive = current is not None and ab.session_view(current, at)["status"] != "offline"

    if op == "register":
        agent_type = req.get("agent_type")
        if agent_type not in TYPES:
            return tc.err(tc.ERR_INVALID_INPUT, f"agent_type must be one of {', '.join(TYPES)}")
        if alive and current["agent_type"] != agent_type:
            return tc.err(tc.ERR_INVALID_INPUT,
                          f"agent_id {agent_id!r} is already registered as {current['agent_type']}")
        capabilities, metadata = req.get("capabilities") or [], req.get("metadata") or {}
        error = _capabilities(capabilities)
        if error or not isinstance(metadata, dict) or ab.json_size(metadata) > MAX_METADATA_BYTES:
            return tc.err(tc.ERR_INVALID_INPUT, error or "metadata must be an object of at most 16 KB")
        live = sum(ab.session_view(s, at)["status"] != "offline" for s in sessions.values())
        if not alive and live >= MAX_AGENTS:
            return tc.err(tc.ERR_INVALID_INPUT, f"registry is full ({MAX_AGENTS} live agents)")
        ttl = _ttl(req)
        sessions[agent_id] = {"agent_id": agent_id, "agent_type": agent_type, "status": "idle",
                              "capabilities": capabilities, "metadata": metadata, "ttl_sec": ttl,
                              "registered_at": current["registered_at"] if alive else at,
                              "last_heartbeat": at, "expires_at": at + ttl, "registered_by": ab.actor()}
        ab.save(ab.sessions_path(), sessions)
        ab.notify("agent.lifecycle", {"event": "agent.online", "agent_id": agent_id, "agent_type": agent_type})
        s = sessions[agent_id]
        return tc.ok(agent_id=agent_id, registered_at=s["registered_at"], expires_at=s["expires_at"],
                     capabilities=s["capabilities"], metadata=s["metadata"])

    if current is None:
        return tc.err(tc.ERR_INVALID_INPUT, f"agent {agent_id!r} is not registered")

    if op == "deregister":
        del sessions[agent_id]
        ab.save(ab.sessions_path(), sessions)
        ab.notify("agent.lifecycle", {"event": "agent.offline", "agent_id": agent_id, "reason": "deregistered"})
        return tc.ok(agent_id=agent_id)

    if not alive and op != "heartbeat":
        return tc.err(tc.ERR_INVALID_INPUT, f"agent {agent_id!r} has expired; send a heartbeat or register again")
    if op == "update_status":
        if req.get("status") not in STATUSES:
            return tc.err(tc.ERR_INVALID_INPUT, f"status must be one of {', '.join(STATUSES)}")
        current["status"] = req["status"]
    elif op == "update_capabilities":
        error = _capabilities(req.get("capabilities"))
        if error:
            return tc.err(tc.ERR_INVALID_INPUT, error)
        current["capabilities"] = req["capabilities"]
    elif not alive:  # a heartbeat after expiry brings the session back
        current["status"] = "idle"
        ab.notify("agent.lifecycle", {"event": "agent.online", "agent_id": agent_id,
                                      "agent_type": current["agent_type"]})
    ttl = _ttl(req, current.get("ttl_sec", 300))
    current.update(last_heartbeat=at, expires_at=at + ttl, ttl_sec=ttl)
    ab.save(ab.sessions_path(), sessions)
    return tc.ok(agent_id=agent_id, updated_at=at, expires_at=current["expires_at"],
                 agent_status=current["status"])


if __name__ == "__main__":
    tc.emit_and_exit(run(tc.read_stdin_or_arg()))
