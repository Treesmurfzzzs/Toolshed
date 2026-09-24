#!/usr/bin/env python3
"""shared_store - a namespaced key/value scratchpad several agents can share.

Imported from the 13th State Hierarchy's jointly-owned Quaestor store
(quaestors/tools.py `Store`): readers never lock (and can never see a torn
file, because writers publish atomically); only read-modify-write takes the
lock, so two writers can't interleave into a lost update. Every entry records
who wrote it. Use it when several Claude sessions, subagents or scheduled
tasks need to leave each other notes, claims or results on this machine.

Storage: <toolshed_root>/state/stores/<namespace>.json
"""
import json, os, re, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "_lib"))
import toolshed_common as tc

NAME = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")


def _file(namespace):
    return tc.toolshed_root() / "state" / "stores" / f"{namespace}.json"


def _load(path):
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}
    return data if isinstance(data, dict) else {}


def run(req):
    op = req.get("operation")
    namespace = req.get("namespace") or "default"
    if op not in ("put", "get", "list", "drop"):
        return tc.err(tc.ERR_INVALID_INPUT, f"unknown operation {op!r}; use put, get, list or drop")
    if not NAME.match(namespace):
        return tc.err(tc.ERR_INVALID_INPUT, "namespace must be 1-64 letters, digits, dot, dash or underscore")
    path = _file(namespace)
    by = req.get("by") or os.environ.get("TOOLSHED_ACTOR") or "unattributed"

    if op == "list":  # no lock: atomic publication means a complete snapshot
        data = _load(path)
        return tc.ok(namespace=namespace, entries=[{"key": k, "by": v.get("by"), "updated_at": v.get("updated_at")}
                                                  for k, v in sorted(data.items())])
    key = req.get("key")
    if not key or not isinstance(key, str):
        return tc.err(tc.ERR_INVALID_INPUT, "key is required")
    if op == "get":
        entry = _load(path).get(key)
        if entry is None:
            return tc.err(tc.ERR_INVALID_INPUT, f"no entry {key!r} in namespace {namespace!r}")
        return tc.ok(namespace=namespace, key=key, **entry)

    try:
        with tc.file_lock(path):
            data = _load(path)
            if op == "put":
                if "value" not in req:
                    return tc.err(tc.ERR_INVALID_INPUT, "value is required for put")
                data[key] = {"value": req["value"], "by": by, "updated_at": time.time()}
            elif data.pop(key, None) is None:
                return tc.err(tc.ERR_INVALID_INPUT, f"no entry {key!r} in namespace {namespace!r}")
            tc.atomic_write(path, json.dumps(data, indent=2, sort_keys=True))
    except tc.LockTimeout as e:
        return tc.err(tc.ERR_TIMEOUT, f"{e}; nothing was changed, retry")
    return tc.ok(namespace=namespace, key=key, by=by, operation=op)


if __name__ == "__main__":
    tc.emit_and_exit(run(tc.read_stdin_or_arg()))
