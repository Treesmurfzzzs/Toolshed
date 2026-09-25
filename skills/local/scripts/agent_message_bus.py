#!/usr/bin/env python3
"""agent_message_bus - pub/sub message bus for AI agent communication.

Storage: <toolshed_root>/state/stores/agent_message_bus/<topic>.json (messages)
         <toolshed_root>/state/stores/agent_message_bus/_subscriptions.json
"""
import json, os, re, sys, time, uuid
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "_lib"))
import toolshed_common as tc

TOPIC_RE = re.compile(r"^[a-z][a-z0-9._-]{0,63}$")
SUBSCRIBER_RE = re.compile(r"^[a-zA-Z][a-zA-Z0-9._-]{0,63}$")
MAX_MESSAGE_SIZE = 65536
MAX_RETENTION = 1000
MAX_SUBSCRIPTIONS = 50
DEFAULT_TTL = 3600
MAX_TTL = 86400

STORE_DIR = tc.toolshed_root() / "state" / "stores" / "agent_message_bus"
SUB_FILE = STORE_DIR / "_subscriptions.json"


def _ensure_store():
    STORE_DIR.mkdir(parents=True, exist_ok=True)
    if not SUB_FILE.exists():
        tc.atomic_write(SUB_FILE, json.dumps({}, indent=2))


def _topic_file(topic):
    return STORE_DIR / f"{topic}.json"


def _load_json(path):
    if not path.is_file():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}


def _save_json(path, data):
    with tc.file_lock(path):
        tc.atomic_write(path, json.dumps(data, indent=2, sort_keys=True))


def _purge_expired(topic_data, now):
    """Remove expired messages, enforce retention limit."""
    valid = [m for m in topic_data.get("messages", []) if m.get("expires_at", 0) > now]
    if len(valid) > MAX_RETENTION:
        valid = valid[-MAX_RETENTION:]
    topic_data["messages"] = valid
    topic_data["message_count"] = len(valid)
    topic_data["last_message_at"] = valid[-1]["timestamp"] if valid else None


def _validate_filter(filt):
    if not filt or not isinstance(filt, dict):
        return True
    for key, val in filt.items():
        if not re.match(r"^\$(\.[a-zA-Z_][a-zA-Z0-9_]*)+$", key):
            return False
        if not isinstance(val, (str, int, float, bool, type(None))):
            return False
    return True


def _match_filter(message, filt):
    if not filt:
        return True
    for path, expected in filt.items():
        parts = path.split(".")[1:]
        current = message
        try:
            for p in parts:
                if p.endswith("[*]"):
                    current = current[p[:-3]]
                    if not isinstance(current, list):
                        return False
                    return any(_match_filter(item, {".*": expected}) for item in current)
                current = current[p]
        except (KeyError, TypeError, IndexError):
            return False
        if current != expected:
            return False
    return True


def run(req):
    _ensure_store()
    op = req.get("operation")
    if op not in ("publish", "subscribe", "unsubscribe", "list_topics", "list_subscriptions", "history"):
        return tc.err(tc.ERR_INVALID_INPUT, f"unknown operation {op!r}")

    publisher_id = os.environ.get("TOOLSHED_ACTOR") or "unattributed"

    if op == "publish":
        topic = req.get("topic")
        payload = req.get("payload")
        ttl = req.get("ttl_sec", DEFAULT_TTL)
        ack = req.get("ack", False)
        if not topic or not TOPIC_RE.match(topic):
            return tc.err(tc.ERR_INVALID_INPUT, "topic required, format: [a-z][a-z0-9._-]{0,63}")
        if payload is None:
            return tc.err(tc.ERR_INVALID_INPUT, "payload required for publish")
        payload_bytes = json.dumps(payload, separators=(",", ":")).encode("utf-8")
        if len(payload_bytes) > MAX_MESSAGE_SIZE:
            return tc.err(tc.ERR_INVALID_INPUT, f"payload exceeds {MAX_MESSAGE_SIZE} bytes")
        ttl = max(1, min(int(ttl), MAX_TTL))
        message_id = str(uuid.uuid4())
        now = time.time()
        topic_path = _topic_file(topic)
        with tc.file_lock(topic_path):
            topic_data = _load_json(topic_path)
            if not isinstance(topic_data, dict):
                topic_data = {"messages": [], "subscriptions": {}}
            message = {
                "message_id": message_id,
                "topic": topic,
                "payload": payload,
                "publisher_id": publisher_id,
                "timestamp": now,
                "expires_at": now + ttl,
                "acknowledged_by": [],
            }
            topic_data.setdefault("messages", []).append(message)
            _purge_expired(topic_data, now)
            tc.atomic_write(topic_path, json.dumps(topic_data, indent=2, sort_keys=True))
        with tc.file_lock(SUB_FILE):
            subs = _load_json(SUB_FILE)
            topic_subs = subs.get(topic, {})
        delivered_to = []
        for sub_id, sub in topic_subs.items():
            if _match_filter(message, sub.get("filter")):
                delivered_to.append(sub_id)
                if ack:
                    with tc.file_lock(topic_path):
                        topic_data = _load_json(topic_path)
                        for m in topic_data.get("messages", []):
                            if m["message_id"] == message_id:
                                if sub_id not in m["acknowledged_by"]:
                                    m["acknowledged_by"].append(sub_id)
                                break
                        tc.atomic_write(topic_path, json.dumps(topic_data, indent=2, sort_keys=True))
        return tc.ok(topic=topic, message_id=message_id, timestamp=now, delivered_to=delivered_to)

    if op == "subscribe":
        topic = req.get("topic")
        subscriber_id = req.get("subscriber_id")
        filt = req.get("filter")
        if not topic or not TOPIC_RE.match(topic):
            return tc.err(tc.ERR_INVALID_INPUT, "topic required, format: [a-z][a-z0-9._-]{0,63}")
        if not subscriber_id or not SUBSCRIBER_RE.match(subscriber_id):
            return tc.err(tc.ERR_INVALID_INPUT, "subscriber_id required, format: [a-zA-Z][a-zA-Z0-9._-]{0,63}")
        if filt and not _validate_filter(filt):
            return tc.err(tc.ERR_INVALID_INPUT, "invalid filter syntax; use $.field.subfield or $.array[*]")
        with tc.file_lock(SUB_FILE):
            subs = _load_json(SUB_FILE)
            topic_subs = subs.setdefault(topic, {})
            if len(topic_subs) >= MAX_SUBSCRIPTIONS:
                return tc.err(tc.ERR_INVALID_INPUT, f"max {MAX_SUBSCRIPTIONS} subscriptions per topic")
            subscription_id = str(uuid.uuid4())
            topic_subs[subscriber_id] = {
                "subscription_id": subscription_id,
                "topic": topic,
                "subscriber_id": subscriber_id,
                "filter": filt,
                "created_at": time.time(),
            }
            tc.atomic_write(SUB_FILE, json.dumps(subs, indent=2, sort_keys=True))
        return tc.ok(topic=topic, subscriber_id=subscriber_id, subscription_id=subscription_id)

    if op == "unsubscribe":
        topic = req.get("topic")
        subscriber_id = req.get("subscriber_id")
        if not topic or not TOPIC_RE.match(topic):
            return tc.err(tc.ERR_INVALID_INPUT, "topic required")
        if not subscriber_id or not SUBSCRIBER_RE.match(subscriber_id):
            return tc.err(tc.ERR_INVALID_INPUT, "subscriber_id required")
        with tc.file_lock(SUB_FILE):
            subs = _load_json(SUB_FILE)
            topic_subs = subs.get(topic, {})
            if subscriber_id not in topic_subs:
                return tc.err(tc.ERR_INVALID_INPUT, f"subscription not found for {subscriber_id} on {topic}")
            del topic_subs[subscriber_id]
            if not topic_subs:
                subs.pop(topic, None)
            tc.atomic_write(SUB_FILE, json.dumps(subs, indent=2, sort_keys=True))
        return tc.ok(topic=topic, subscriber_id=subscriber_id)

    if op == "list_topics":
        topics = []
        for path in STORE_DIR.glob("*.json"):
            if path.name == "_subscriptions.json":
                continue
            data = _load_json(path)
            topic_name = path.stem
            subs = _load_json(SUB_FILE).get(topic_name, {})
            topics.append({
                "topic": topic_name,
                "subscriber_count": len(subs),
                "message_count": data.get("message_count", len(data.get("messages", []))),
                "last_message_at": data.get("last_message_at"),
            })
        return tc.ok(topics=sorted(topics, key=lambda x: x["topic"]))

    if op == "list_subscriptions":
        subs = _load_json(SUB_FILE)
        result = []
        for topic, topic_subs in subs.items():
            for sub_id, sub in topic_subs.items():
                result.append({
                    "subscription_id": sub["subscription_id"],
                    "topic": topic,
                    "subscriber_id": sub_id,
                    "filter": sub.get("filter"),
                    "created_at": sub["created_at"],
                })
        return tc.ok(subscriptions=sorted(result, key=lambda x: (x["topic"], x["subscriber_id"])))

    if op == "history":
        topic = req.get("topic")
        from_offset = max(0, int(req.get("from_offset", 0)))
        limit = min(max(1, int(req.get("limit", 100))), 1000)
        if not topic or not TOPIC_RE.match(topic):
            return tc.err(tc.ERR_INVALID_INPUT, "topic required")
        topic_path = _topic_file(topic)
        if not topic_path.exists():
            return tc.err(tc.ERR_INVALID_INPUT, f"topic {topic!r} does not exist")
        data = _load_json(topic_path)
        messages = data.get("messages", [])
        messages.sort(key=lambda m: m["timestamp"])
        selected = messages[from_offset:from_offset + limit]
        return tc.ok(messages=[{
            "message_id": m["message_id"],
            "topic": m["topic"],
            "payload": m["payload"],
            "publisher_id": m["publisher_id"],
            "timestamp": m["timestamp"],
            "acknowledged_by": m.get("acknowledged_by", []),
        } for m in selected])

    return tc.err(tc.ERR_NOT_IMPLEMENTED, f"operation {op} not implemented")


if __name__ == "__main__":
    tc.emit_and_exit(run(tc.read_stdin_or_arg()))