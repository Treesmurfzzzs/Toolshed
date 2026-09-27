"""Agents & workflows - a live view of agent_session_registry, agent_workflow_coordinator
and the agent message bus.

Refreshes every few seconds by reading the stores in state/stores/ directly (read-only),
so watching the page doesn't add an audit entry per refresh. The workflow buttons are
real actions and go through the runtime like any other run.
"""
import json
import time
import tkinter as tk
from tkinter import messagebox, ttk

import agent_bus as ab           # skills/_lib, on sys.path via the runtime
from . import _ui

REFRESH_MS = 3000
WF_DIR = "agent_workflow_coordinator"
BUS_DIR = "agent_message_bus"
STATE_TAG = {"running": "ok", "completed": "ok", "idle": "ok", "busy": "warn", "paused": "warn",
             "starting": "warn", "created": "muted", "degraded": "warn", "failed": "bad",
             "cancelled": "muted", "offline": "muted", "skipped": "muted", "pending": "muted"}


def sessions():
    at = ab.now()
    return sorted((ab.session_view(s, at) for s in ab.load(ab.sessions_path(), {}).values()),
                  key=lambda s: (s["status"] == "offline", s["agent_id"]))


def workflows():
    rows = []
    for path in sorted(ab.store_dir(WF_DIR).glob("*.json")):
        wf = ab.load(path, {})
        if wf.get("workflow_id"):
            rows.append(wf)
    return sorted(rows, key=lambda w: w.get("created_at", 0), reverse=True)


def topics():
    rows = []
    for path in sorted(ab.store_dir(BUS_DIR).glob("*.json")):
        if path.name.startswith("_"):
            continue
        messages = ab.live_messages(ab.load(path, {"messages": []}))
        last = messages[-1] if messages else {}
        rows.append({"topic": path.stem, "count": len(messages), "last_at": last.get("timestamp"),
                     "last_by": last.get("publisher_id", ""), "messages": messages})
    return sorted(rows, key=lambda t: t["last_at"] or 0, reverse=True)


def progress(wf):
    steps = wf.get("steps") or []
    done = sum(s.get("state") in ("completed", "failed", "skipped") for s in steps)
    return f"{done}/{len(steps)}"


def build(app):
    C, UI, _ = _ui.theme(app)
    app.header("Agents & workflows", "Who is online, what every workflow is doing, and what agents are saying "
                                     f"on the message bus. Refreshes every {REFRESH_MS // 1000}s.")
    body = app.scroll_area()

    # ---- agents
    card, head = _ui.section(body, app, "Agent sessions")
    wrap, agents = _ui.table(card, app, [("type", "Type", 100), ("state", "State", 90), ("heartbeat", "Heartbeat", 110),
                                         ("caps", "Capabilities", 380)], height=5, first=("Agent", 180))
    wrap.pack(fill="x", padx=14, pady=(0, 12))

    # ---- workflows
    card, head = _ui.section(body, app, "Workflows")
    wrap, wf_tree = _ui.table(card, app, [("state", "State", 90), ("progress", "Steps", 70), ("owner", "Owner", 100),
                                          ("waiting", "Waiting on", 200), ("started", "Started", 150)],
                              height=5, first=("Workflow", 180))
    wrap.pack(fill="x", padx=14)
    buttons = tk.Frame(card, bg=C["card"])
    buttons.pack(fill="x", padx=14, pady=6)
    status = _ui.status_line(card, app)
    wrap, step_tree = _ui.table(card, app, [("kind", "Runs", 190), ("state", "State", 90), ("tries", "Tries", 50),
                                            ("detail", "Output / error", 380)], height=6, first=("Step", 150))
    wrap.pack(fill="x", padx=14, pady=(0, 12))

    def selected_workflow():
        sel = wf_tree.selection()
        return sel[0] if sel else None

    def act(operation):
        wf_id = selected_workflow()
        if not wf_id:
            status.configure(text="Select a workflow first.", fg=C["muted"])
            return
        if operation == "cancel" and not messagebox.askyesno("Toolshed", f"Cancel workflow {wf_id}?", parent=app):
            return
        _ui.dispatch(app, "agent_workflow_coordinator", {"operation": operation, "workflow_id": wf_id},
                     lambda res: refresh(), status)

    for label, op in (("Pause", "pause"), ("Resume", "resume"), ("Advance", "advance"), ("Cancel", "cancel")):
        ttk.Button(buttons, text=label, command=lambda o=op: act(o)).pack(side="left", padx=(0, 6))
    ttk.Button(buttons, text="Full log", command=lambda: selected_workflow() and app.popup_json(
        selected_workflow(), ab.load(ab.store_dir(WF_DIR) / f"{selected_workflow()}.json", {}))).pack(side="left")

    # ---- bus
    card, head = _ui.section(body, app, "Message bus", pady=(6, 24))
    wrap, topic_tree = _ui.table(card, app, [("count", "Messages", 80), ("last", "Last message", 110),
                                             ("by", "From", 140)], height=5, first=("Topic", 260))
    wrap.pack(fill="x", padx=14)
    msg_wrap, msg_text = app.text_box(card, "", height=8)
    msg_wrap.pack(fill="x", padx=14, pady=(6, 12))

    cache = {"topics": {}}

    def show_steps(_event=None):
        wf = ab.load(ab.store_dir(WF_DIR) / f"{selected_workflow()}.json", {}) if selected_workflow() else {}
        rows = []
        for s in wf.get("steps") or []:
            kind = f"skill {s['skill']}" if s.get("skill") else f"agent {s.get('agent_id')}"
            detail = s.get("error") or (json.dumps(s["output"])[:200] if s.get("output") is not None else "")
            rows.append((f"step:{s['id']}", s["id"], (kind, s.get("state", ""), s.get("attempts", 0), detail),
                         (STATE_TAG.get(s.get("state"), ""),)))
        _ui.fill(step_tree, rows)

    def show_messages(_event=None):
        sel = topic_tree.selection()
        topic = cache["topics"].get(sel[0][6:]) if sel else None
        lines = [f"{_ui.when(m.get('timestamp'))}  {m.get('publisher_id', '')}\n  {json.dumps(m.get('payload'))[:400]}"
                 for m in (topic or {}).get("messages", [])[-20:][::-1]]
        app.set_text(msg_text, "\n".join(lines) or "Select a topic to see its latest messages.")

    def refresh():
        now = time.time()
        _ui.fill(agents, [(f"agent:{s['agent_id']}", s["agent_id"],
                           (s.get("agent_type", ""), s["status"], _ui.ago(s.get("last_heartbeat"), now),
                            ", ".join(s.get("capabilities") or [])), (STATE_TAG.get(s["status"], ""),))
                          for s in sessions()])
        rows = []
        for wf in workflows():
            waiting = [st["id"] for st in wf.get("steps") or []
                       if st.get("agent_id") and st.get("state") in ("pending", "running")]
            rows.append((wf["workflow_id"], wf["workflow_id"],
                         (wf.get("state", ""), progress(wf), wf.get("owner", ""), ", ".join(waiting),
                          _ui.when(wf.get("started_at"))), (STATE_TAG.get(wf.get("state"), ""),)))
        _ui.fill(wf_tree, rows)
        show_steps()
        cache["topics"] = {t["topic"]: t for t in topics()}
        _ui.fill(topic_tree, [(f"topic:{t['topic']}", t["topic"], (t["count"], _ui.ago(t["last_at"], now), t["last_by"]), ())
                              for t in cache["topics"].values()])
        show_messages()

    wf_tree.bind("<<TreeviewSelect>>", show_steps)
    topic_tree.bind("<<TreeviewSelect>>", show_messages)
    _ui.every(agents, REFRESH_MS, refresh)


PAGES = [{"iid": "live-agents", "label": "Agents & workflows", "parent": None, "build": build}]
