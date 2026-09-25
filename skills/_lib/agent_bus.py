"""Storage shared by the agent_* coordination skills (session registry, message
bus, knowledge share, workflow coordinator). Stdlib only.

Everything lives under <toolshed_root>/state/stores/<skill>/ as JSON written
atomically under a file lock (the shared_store pattern). There is no
background process: expiry and clean-up happen lazily whenever a store is
read or written.
"""
import json
import os
import re
import time
import uuid

import toolshed_common as tc

AGENT_ID = re.compile(r"^[a-z][a-z0-9._-]{0,63}$")
TOPIC = re.compile(r"^[a-z][a-z0-9._-]{0,63}$")
MAX_MESSAGE_BYTES = 64 * 1024
MAX_TTL_SEC = 86400
MAX_MESSAGES_PER_TOPIC = 1000


def now():
    return time.time()


def actor():
    """Who is calling: the runtime passes the dispatching actor in TOOLSHED_ACTOR."""
    return os.environ.get("TOOLSHED_ACTOR") or "unattributed"


def store_dir(skill):
    return tc.toolshed_root() / "state" / "stores" / skill


def load(path, default):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return default
    return data if isinstance(data, type(default)) else default


def save(path, data):
    tc.atomic_write(path, json.dumps(data, indent=1, sort_keys=True))


def json_size(value):
    return len(json.dumps(value).encode("utf-8"))


def new_id():
    return uuid.uuid4().hex[:16]


# ---------------------------------------------------------------- message bus storage

def topic_path(topic):
    return store_dir("agent_message_bus") / f"{topic}.json"


def live_messages(data, at=None):
    at = now() if at is None else at
    return [m for m in data.get("messages", []) if m.get("expires_at", 0) > at]


def publish(topic, payload, publisher_id, ttl_sec=3600):
    """Append one message to a topic and return it (caller validates topic/payload)."""
    path = topic_path(topic)
    with tc.file_lock(path):
        data = load(path, {"next_offset": 0, "messages": []})
        t = now()
        message = {"offset": data.get("next_offset", 0), "message_id": new_id(), "topic": topic,
                   "payload": payload, "publisher_id": publisher_id, "timestamp": t,
                   "expires_at": t + min(int(ttl_sec), MAX_TTL_SEC)}
        data["messages"] = (live_messages(data, t) + [message])[-MAX_MESSAGES_PER_TOPIC:]
        data["next_offset"] = message["offset"] + 1
        save(path, data)
    return message


def notify(topic, payload, publisher_id=None):
    """Best-effort system event (agent lifecycle, new knowledge, workflow steps).
    Never fails the action that triggered it."""
    try:
        return publish(topic, payload, publisher_id or actor())
    except (tc.LockTimeout, OSError):
        return None


# ---------------------------------------------------------------- session registry storage

def sessions_path():
    return store_dir("agent_session_registry") / "sessions.json"


def session_view(session, at=None):
    """A stored session with its effective status (offline once its TTL has passed)."""
    at = now() if at is None else at
    view = dict(session)
    if at > view.get("expires_at", 0):
        view["status"] = "offline"
    return view


def live_agent(agent_id):
    """The session for agent_id if it is registered and not expired, else None."""
    session = load(sessions_path(), {}).get(agent_id)
    if not session:
        return None
    view = session_view(session)
    return None if view["status"] == "offline" else view
