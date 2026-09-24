#!/usr/bin/env python3
"""audit_logger - append-only audit trail; log or query entries.
Storage: <toolshed_root>/logs/audit.log.jsonl (JSON lines, append-only).
Shared append/query logic lives in toolshed_common so other skills
(sandbox_exec, permission_guard, session_dispatch) can log directly."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "_lib"))
import toolshed_common as tc


def run(req):
    operation = req.get("operation")
    if operation not in ("log", "query"):
        return tc.err(tc.ERR_INVALID_INPUT, f"unknown operation: {operation!r}")

    if operation == "log":
        entry = req.get("entry")
        if not entry:
            return tc.err(tc.ERR_INVALID_INPUT, "entry is required for log")
        path = tc.audit_log(entry)
        return tc.ok(log_id=str(path), entries=None)

    filt = req.get("filter") or {}
    entries = tc.audit_query(actor=filt.get("actor"), machine=filt.get("machine"),
                              since=filt.get("since"), limit=filt.get("limit", 200))
    return tc.ok(log_id=None, entries=entries)


if __name__ == "__main__":
    tc.emit_and_exit(run(tc.read_stdin_or_arg()))
