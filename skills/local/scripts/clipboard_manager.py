#!/usr/bin/env python3
"""clipboard_manager - cross-agent clipboard with history and search.

Storage: <toolshed_root>/state/stores/clipboard_manager/<namespace>.json
"""
import json
import os
import re
import sys
import time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "_lib"))
import toolshed_common as tc

NS_RE = re.compile(r"^[a-z][a-z0-9._-]{0,31}$")
KEY_RE = re.compile(r"^[a-z][a-z0-9._-]{0,63}$")
VALID_TYPES = {"text", "code", "path", "json", "markdown"}
MAX_CONTENT = 100000
MAX_META = 1024
MAX_ENTRIES = 1000

STORE_DIR = tc.toolshed_root() / "state" / "stores" / "clipboard_manager"


def _ensure_store():
    STORE_DIR.mkdir(parents=True, exist_ok=True)


def _ns_file(namespace):
    safe_ns = namespace.replace(":", "_").replace("\\", "_").replace("/", "_")
    return STORE_DIR / f"{safe_ns}.json"


def _load(namespace):
    path = _ns_file(namespace)
    if not path.is_file():
        return {"entries": {}}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {"entries": {}}


def _save(namespace, data):
    path = _ns_file(namespace)
    with tc.file_lock(path):
        tc.atomic_write(path, json.dumps(data, indent=2, sort_keys=True))


def _publish_copy(namespace, key, entry):
    try:
        from agent_message_bus import run as mbus_run
        mbus_run({
            "operation": "publish",
            "topic": f"clipboard.{namespace}",
            "payload": {
                "event": "copied",
                "namespace": namespace,
                "key": key,
                "content_type": entry.get("content_type"),
                "metadata": entry.get("metadata"),
                "timestamp": time.time(),
            },
            "by": "clipboard_manager",
        })
    except Exception:
        pass


def run(req):
    _ensure_store()
    op = req.get("operation")
    if op not in ("copy", "paste", "history", "search", "clear", "list_namespaces"):
        return tc.err(tc.ERR_INVALID_INPUT, f"unknown operation {op!r}")

    actor = os.environ.get("TOOLSHED_ACTOR", "unattributed")
    namespace = req.get("namespace", "default")
    if not NS_RE.match(namespace):
        return tc.err(tc.ERR_INVALID_INPUT, "namespace format: [a-z][a-z0-9._-]{0,31}")

    if op == "copy":
        content = req.get("content")
        if content is None:
            return tc.err(tc.ERR_INVALID_INPUT, "content required")
        if not isinstance(content, str):
            return tc.err(tc.ERR_INVALID_INPUT, "content must be string")
        if len(content) > MAX_CONTENT:
            return tc.err(tc.ERR_QUOTA_EXCEEDED, f"content exceeds {MAX_CONTENT} chars")
        key = req.get("key")
        if not key:
            key = f"clip-{int(time.time()*1000)}"
        elif not KEY_RE.match(key):
            return tc.err(tc.ERR_INVALID_INPUT, "key format: [a-z][a-z0-9._-]{0,63}")
        content_type = req.get("content_type", "text")
        if content_type not in VALID_TYPES:
            return tc.err(tc.ERR_INVALID_INPUT, f"content_type must be one of {sorted(VALID_TYPES)}")
        metadata = req.get("metadata", {})
        if not isinstance(metadata, dict):
            return tc.err(tc.ERR_INVALID_INPUT, "metadata must be object")
        if json.dumps(metadata).encode().__len__() > MAX_META:
            return tc.err(tc.ERR_QUOTA_EXCEEDED, f"metadata exceeds {MAX_META} bytes")
        metadata.setdefault("source_agent", actor)
        metadata.setdefault("created_at", time.time())

        data = _load(namespace)
        entries = data.setdefault("entries", {})
        if len(entries) >= MAX_ENTRIES and key not in entries:
            return tc.err(tc.ERR_QUOTA_EXCEEDED, f"namespace at max {MAX_ENTRIES} entries")
        entries[key] = {
            "content": content,
            "content_type": content_type,
            "metadata": metadata,
            "created_at": time.time(),
        }
        _save(namespace, data)
        _publish_copy(namespace, key, entries[key])
        return tc.ok(namespace=namespace, key=key, content_type=content_type, metadata=metadata, created_at=entries[key]["created_at"])

    elif op == "paste":
        key = req.get("key")
        if not key:
            return tc.err(tc.ERR_INVALID_INPUT, "key required")
        if not KEY_RE.match(key):
            return tc.err(tc.ERR_INVALID_INPUT, "key format: [a-z][a-z0-9._-]{0,63}")
        data = _load(namespace)
        entry = data.get("entries", {}).get(key)
        if not entry:
            return tc.err(tc.ERR_NOT_FOUND, f"key {key!r} not found in {namespace}")
        return tc.ok(namespace=namespace, key=key, content=entry["content"], content_type=entry["content_type"], metadata=entry["metadata"], created_at=entry["created_at"])

    elif op == "history":
        limit = min(max(int(req.get("limit", 20)), 1), 100)
        offset = max(int(req.get("offset", 0)), 0)
        data = _load(namespace)
        entries = data.get("entries", {})
        items = []
        for k, v in sorted(entries.items(), key=lambda x: x[1].get("created_at", 0), reverse=True):
            preview = v["content"][:200] + ("..." if len(v["content"]) > 200 else "")
            items.append({
                "key": k,
                "content_preview": preview,
                "content_type": v["content_type"],
                "metadata": v["metadata"],
                "created_at": v["created_at"],
            })
        return tc.ok(history=items[offset:offset+limit])

    elif op == "search":
        query = req.get("query", "")
        tags = req.get("tags", [])
        limit = min(max(int(req.get("limit", 20)), 1), 100)
        offset = max(int(req.get("offset", 0)), 0)
        data = _load(namespace)
        entries = data.get("entries", {})
        results = []
        q_lower = query.lower()
        for k, v in entries.items():
            if q_lower and q_lower not in v["content"].lower():
                continue
            if tags and not all(t in v.get("metadata", {}).get("tags", []) for t in tags):
                continue
            results.append({
                "key": k,
                "content": v["content"],
                "content_type": v["content_type"],
                "metadata": v["metadata"],
                "created_at": v["created_at"],
            })
        results.sort(key=lambda x: x["created_at"], reverse=True)
        return tc.ok(results=results[offset:offset+limit])

    elif op == "clear":
        data = _load(namespace)
        data["entries"] = {}
        _save(namespace, data)
        return tc.ok(namespace=namespace, cleared=True)

    elif op == "list_namespaces":
        namespaces = []
        for f in STORE_DIR.glob("*.json"):
            namespaces.append(f.stem.replace("_", ":"))
        return tc.ok(namespaces=sorted(namespaces))

    return tc.err(tc.ERR_NOT_IMPLEMENTED, f"operation {op} not implemented")


if __name__ == "__main__":
    tc.emit_and_exit(run(tc.read_stdin_or_arg()))