#!/usr/bin/env python3
"""token_budget_manager - track and manage token usage across sessions.

Storage: <toolshed_root>/state/stores/token_budget/<session_id>.json
"""
import json
import os
import re
import sys
import time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "_lib"))
import toolshed_common as tc

SESSION_RE = re.compile(r"^[a-z][a-z0-9._-]{0,63}$")
MAX_BUDGET = 1000000
MAX_HISTORY = 1000

STORE_DIR = tc.toolshed_root() / "state" / "stores" / "token_budget"


def _ensure_store():
    STORE_DIR.mkdir(parents=True, exist_ok=True)


def _session_file(session_id):
    return STORE_DIR / f"{session_id}.json"


def _load(session_id):
    path = _session_file(session_id)
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None


def _save(session_id, data):
    path = _session_file(session_id)
    with tc.file_lock(path):
        tc.atomic_write(path, json.dumps(data, indent=2, sort_keys=True))


def _publish_alert(session_id, alert_type, data):
    try:
        from agent_message_bus import run as mbus_run
        mbus_run({
            "operation": "publish",
            "topic": "token_budget.alerts",
            "payload": {
                "session_id": session_id,
                "alert_type": alert_type,
                "data": data,
                "timestamp": time.time(),
            },
            "by": "token_budget_manager",
        })
    except Exception:
        pass


def run(req):
    _ensure_store()
    op = req.get("operation")
    if op not in ("set_budget", "get_usage", "record_usage", "check_budget", "reset", "history"):
        return tc.err(tc.ERR_INVALID_INPUT, f"unknown operation {op!r}")

    session_id = req.get("session_id")
    if not session_id or not SESSION_RE.match(session_id):
        return tc.err(tc.ERR_INVALID_INPUT, "session_id required, format: [a-z][a-z0-9._-]{0,63}")

    if op == "set_budget":
        budget = req.get("budget_tokens")
        if not isinstance(budget, int) or budget <= 0 or budget > MAX_BUDGET:
            return tc.err(tc.ERR_INVALID_INPUT, f"budget_tokens must be 1-{MAX_BUDGET}")
        warn = req.get("warning_threshold", 0.8)
        crit = req.get("critical_threshold", 0.95)
        if not (0.0 <= warn < crit <= 1.0):
            return tc.err(tc.ERR_INVALID_INPUT, "thresholds must satisfy 0 <= warning < critical <= 1")
        data = {
            "session_id": session_id,
            "budget_tokens": budget,
            "tokens_used": 0,
            "warning_threshold": warn,
            "critical_threshold": crit,
            "history": [],
            "created_at": time.time(),
            "updated_at": time.time(),
        }
        _save(session_id, data)
        return tc.ok(session_id=session_id, budget_tokens=budget, tokens_used=0, tokens_remaining=budget, usage_percent=0.0, budget_status="ok")

    session = _load(session_id)
    if not session:
        return tc.err(tc.ERR_NOT_FOUND, f"session {session_id!r} not found")

    if op == "get_usage":
        used = session["tokens_used"]
        budget = session["budget_tokens"]
        pct = used / max(budget, 1)
        status = "ok"
        if pct >= session["critical_threshold"]:
            status = "critical"
        elif pct >= session["warning_threshold"]:
            status = "warning"
        return tc.ok(
            session_id=session_id,
            budget_tokens=budget,
            tokens_used=used,
            tokens_remaining=max(0, budget - used),
            usage_percent=round(pct, 3),
            status=status,
        )

    if op == "record_usage":
        tokens = req.get("tokens_used")
        if not isinstance(tokens, int) or tokens < 0:
            return tc.err(tc.ERR_INVALID_INPUT, "tokens_used must be non-negative integer")
        skill = req.get("skill_name", "unknown")
        meta = req.get("metadata", {})
        session["tokens_used"] += tokens
        session["history"].append({
            "timestamp": time.time(),
            "tokens": tokens,
            "skill": skill,
            "metadata": meta,
        })
        if len(session["history"]) > MAX_HISTORY:
            session["history"] = session["history"][-MAX_HISTORY:]
        session["updated_at"] = time.time()
        _save(session_id, session)

        used = session["tokens_used"]
        budget = session["budget_tokens"]
        pct = used / max(budget, 1)
        status = "ok"
        alert = None
        if pct >= session["critical_threshold"]:
            status = "critical"
            alert = f"CRITICAL: {pct:.1%} of budget used"
            _publish_alert(session_id, "critical", {"usage_percent": pct})
        elif pct >= session["warning_threshold"]:
            status = "warning"
            alert = f"WARNING: {pct:.1%} of budget used"
            _publish_alert(session_id, "warning", {"usage_percent": pct})
        return tc.ok(
            session_id=session_id,
            budget_tokens=budget,
            tokens_used=used,
            tokens_remaining=max(0, budget - used),
            usage_percent=round(pct, 3),
            status=status,
            alert=alert,
        )

    if op == "check_budget":
        used = session["tokens_used"]
        budget = session["budget_tokens"]
        pct = used / max(budget, 1)
        status = "ok"
        if pct >= session["critical_threshold"]:
            status = "critical"
        elif pct >= session["warning_threshold"]:
            status = "warning"
        return tc.ok(
            session_id=session_id,
            budget_tokens=budget,
            tokens_used=used,
            tokens_remaining=max(0, budget - used),
            usage_percent=round(pct, 3),
            status=status,
        )

    if op == "reset":
        session["tokens_used"] = 0
        session["history"] = []
        session["updated_at"] = time.time()
        _save(session_id, session)
        return tc.ok(session_id=session_id, budget_tokens=session["budget_tokens"], tokens_used=0)

    if op == "history":
        limit = min(max(int(req.get("limit", 20)), 1), 100)
        offset = max(int(req.get("offset", 0)), 0)
        hist = session.get("history", [])
        hist = hist[offset:offset+limit]
        return tc.ok(history=hist)

    return tc.err(tc.ERR_NOT_IMPLEMENTED, f"operation {op} not implemented")


if __name__ == "__main__":
    tc.emit_and_exit(run(tc.read_stdin_or_arg()))