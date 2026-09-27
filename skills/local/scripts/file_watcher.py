#!/usr/bin/env python3
"""file_watcher - watch files and directories for changes.

Storage: <toolshed_root>/state/stores/file_watcher/events.json
"""
import json
import os
import re
import sys
import threading
import time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "_lib"))
import toolshed_common as tc

WATCH_ID_RE = re.compile(r"^[a-z][a-z0-9._-]{0,63}$")
MAX_WATCHES = 50
MAX_EVENTS = 10000
VALID_EVENTS = {"create", "modify", "delete", "rename"}

STORE_DIR = tc.toolshed_root() / "state" / "stores" / "file_watcher"
EVENTS_FILE = STORE_DIR / "events.json"
WATCHES_FILE = STORE_DIR / "watches.json"

_watchers = {}
_events_lock = threading.Lock()


def _ensure_store():
    STORE_DIR.mkdir(parents=True, exist_ok=True)
    if not EVENTS_FILE.exists():
        tc.atomic_write(EVENTS_FILE, json.dumps([], indent=2))
    if not WATCHES_FILE.exists():
        tc.atomic_write(WATCHES_FILE, json.dumps({}, indent=2))


def _load_watches():
    try:
        return json.loads(WATCHES_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save_watches(watches):
    with tc.file_lock(WATCHES_FILE):
        tc.atomic_write(WATCHES_FILE, json.dumps(watches, indent=2, sort_keys=True))


def _add_event(watch_id, path, event_type, is_directory):
    event = {
        "watch_id": watch_id,
        "path": str(path),
        "event_type": event_type,
        "timestamp": time.time(),
        "is_directory": is_directory,
    }
    with _events_lock:
        try:
            events = json.loads(EVENTS_FILE.read_text(encoding="utf-8"))
        except Exception:
            events = []
        events.append(event)
        if len(events) > MAX_EVENTS:
            events = events[-MAX_EVENTS:]
        tc.atomic_write(EVENTS_FILE, json.dumps(events, indent=2))
    # Publish to message bus
    try:
        from agent_message_bus import run as mbus_run
        mbus_run({
            "operation": "publish",
            "topic": "file.changes",
            "payload": event,
            "by": "file_watcher",
        })
    except Exception:
        pass


def _watch_worker(watch_id, path, recursive, events_set, debounce_ms):
    """Background worker - uses polling fallback for portability."""
    last_mtime = {}
    last_check = time.time()
    path = Path(path)
    
    def scan():
        nonlocal last_mtime, last_check
        try:
            for p in (path.rglob("*") if recursive else path.iterdir()):
                try:
                    stat = p.stat()
                    mt = stat.st_mtime
                    if p not in last_mtime:
                        if mt > last_check:
                            _add_event(watch_id, p, "create", p.is_dir())
                    elif mt != last_mtime[p]:
                        _add_event(watch_id, p, "modify", p.is_dir())
                    last_mtime[p] = mt
                except Exception:
                    pass
            # Check for deleted
            for p in list(last_mtime.keys()):
                if not p.exists():
                    _add_event(watch_id, p, "delete", False)
                    del last_mtime[p]
            last_check = time.time()
        except Exception:
            pass

    # Initial scan
    scan()
    
    while watch_id in _watchers:
        time.sleep(debounce_ms / 1000.0)
        if watch_id not in _watchers:
            break
        scan()


def run(req):
    _ensure_store()
    op = req.get("operation")
    if op not in ("watch", "unwatch", "list", "events"):
        return tc.err(tc.ERR_INVALID_INPUT, f"unknown operation {op!r}")

    if op == "watch":
        path = req.get("path")
        if not path:
            return tc.err(tc.ERR_INVALID_INPUT, "path required")
        roots = tc.load_config_section("local.yaml", "local").get("sandbox_roots", [])
        contained = tc.contained(path, roots)
        if not contained:
            return tc.err(tc.ERR_PERMISSION_DENIED, "path outside sandbox")
        if not contained.exists():
            return tc.err(tc.ERR_INVALID_INPUT, "path does not exist")

        recursive = req.get("recursive", True)
        events_list = req.get("events", ["modify", "create", "delete"])
        if not all(e in VALID_EVENTS for e in events_list):
            return tc.err(tc.ERR_INVALID_INPUT, f"events must be subset of {sorted(VALID_EVENTS)}")
        events_set = set(events_list)
        filter_glob = req.get("filter")
        if filter_glob and not isinstance(filter_glob, str):
            return tc.err(tc.ERR_INVALID_INPUT, "filter must be string")
        debounce_ms = min(max(int(req.get("debounce_ms", 500)), 0), 10000)

        watches = _load_watches()
        if len(watches) >= MAX_WATCHES:
            return tc.err(tc.ERR_QUOTA_EXCEEDED, f"max {MAX_WATCHES} concurrent watches")

        watch_id = req.get("watch_id") or f"watch-{int(time.time()*1000)}"
        if not WATCH_ID_RE.match(watch_id):
            return tc.err(tc.ERR_INVALID_INPUT, "watch_id format: [a-z][a-z0-9._-]{0,63}")
        if watch_id in watches:
            return tc.err(tc.ERR_CONFLICT, f"watch_id {watch_id} already exists")

        watches[watch_id] = {
            "watch_id": watch_id,
            "path": str(contained),
            "recursive": recursive,
            "events": list(events_set),
            "filter": filter_glob,
            "debounce_ms": debounce_ms,
            "created_at": time.time(),
        }
        _save_watches(watches)

        # Start watcher thread
        thread = threading.Thread(target=_watch_worker, args=(watch_id, contained, recursive, events_set, debounce_ms), daemon=True)
        _watchers[watch_id] = thread
        thread.start()

        return tc.ok(watch_id=watch_id, path=str(contained), recursive=recursive, events=list(events_set), filter=filter_glob)

    elif op == "unwatch":
        watch_id = req.get("watch_id")
        if not watch_id:
            return tc.err(tc.ERR_INVALID_INPUT, "watch_id required")
        watches = _load_watches()
        if watch_id not in watches:
            return tc.err(tc.ERR_NOT_FOUND, f"watch {watch_id} not found")
        del watches[watch_id]
        _save_watches(watches)
        # Signal thread to stop
        if watch_id in _watchers:
            del _watchers[watch_id]
        return tc.ok(watch_id=watch_id)

    elif op == "list":
        watches = _load_watches()
        return tc.ok(watches=sorted(watches.values(), key=lambda x: x["created_at"], reverse=True))

    elif op == "events":
        limit = min(max(int(req.get("limit", 100)), 1), 1000)
        offset = max(int(req.get("offset", 0)), 0)
        since = req.get("since")
        watch_id = req.get("watch_id")
        try:
            events = json.loads(EVENTS_FILE.read_text(encoding="utf-8"))
        except Exception:
            events = []
        if watch_id:
            events = [e for e in events if e["watch_id"] == watch_id]
        if since:
            events = [e for e in events if e["timestamp"] >= since]
        events.sort(key=lambda e: e["timestamp"], reverse=True)
        return tc.ok(events=events[offset:offset+limit])

    return tc.err(tc.ERR_NOT_IMPLEMENTED, f"operation {op} not implemented")


if __name__ == "__main__":
    tc.emit_and_exit(run(tc.read_stdin_or_arg()))