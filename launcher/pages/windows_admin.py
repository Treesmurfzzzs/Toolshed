"""Windows - services, event logs and scheduled Toolshed runs on this PC.

Everything here is a normal skill run (windows_service_manager, windows_event_log,
scheduled_task_manager) through the runtime: permission check and audit entry
included, and loaded on demand rather than polled.
"""
import json
import tkinter as tk
from tkinter import messagebox, ttk

import toolshed_runtime as rt
from . import _ui

LOGS = ("System", "Application", "Setup", "Windows PowerShell", "Microsoft-Windows-PowerShell/Operational")
LEVELS = ("critical", "error", "warning", "info")
DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")


def allowlist():
    return {str(s).lower() for s in rt.tc.load_config_section("local.yaml", "local").get("service_control_allowlist") or []}


# ------------------------------------------------------------------ services

def build_services(app):
    C, UI, _ = _ui.theme(app)
    app.header("Windows services", "Status of every service. Start, stop and restart are offered only for "
                                   "services listed in local.service_control_allowlist (config/local.yaml).")
    card = app.card(app.main, fill="both", expand=True, pady=(6, 24))
    bar = tk.Frame(card, bg=C["card"])
    bar.pack(fill="x", padx=14, pady=(12, 6))
    tk.Label(bar, text="Name filter", bg=C["card"]).pack(side="left")
    pattern = tk.StringVar(value="*")
    ttk.Entry(bar, textvariable=pattern, width=18).pack(side="left", padx=(6, 12))
    tk.Label(bar, text="State", bg=C["card"]).pack(side="left")
    state = tk.StringVar(value="any")
    ttk.Combobox(bar, textvariable=state, values=("any", "Running", "Stopped", "Paused"), width=10,
                 state="readonly").pack(side="left", padx=(6, 12))
    only_allowed = tk.BooleanVar(value=False)
    ttk.Checkbutton(bar, text="allowlisted only", variable=only_allowed).pack(side="left")
    load_btn = ttk.Button(bar, text="Load", style="Accent.TButton")
    load_btn.pack(side="left", padx=12)
    ttk.Button(bar, text="Edit allowlist", command=lambda: app_open(app, "local.yaml")).pack(side="right")
    status = _ui.status_line(card, app)
    wrap, tree = _ui.table(card, app, [("display", "Display name", 300), ("state", "State", 90),
                                       ("start", "Start type", 90), ("allowed", "Can control", 90)],
                           height=14, first=("Service", 200))
    wrap.pack(fill="both", expand=True, padx=14)
    actions = tk.Frame(card, bg=C["card"])
    actions.pack(fill="x", padx=14, pady=10)
    control = {op: ttk.Button(actions, text=op.capitalize(), state="disabled") for op in ("start", "stop", "restart")}
    for button in control.values():
        button.pack(side="left", padx=(0, 6))

    def on_select(_event=None):
        sel = tree.selection()
        ok = bool(sel) and sel[0].lower() in allowlist()
        for button in control.values():
            button.state(["!disabled"] if ok else ["disabled"])

    def show(res):
        load_btn.state(["!disabled"])
        if res.get("status") != "ok":
            return
        allowed = allowlist()
        rows = []
        for s in res["services"]:
            can = s["name"].lower() in allowed
            if only_allowed.get() and not can:
                continue
            tag = "ok" if s["state"] == "Running" else "muted"
            rows.append((s["name"], s["name"], (s["display_name"], s["state"], s["start_type"], "yes" if can else ""),
                         (tag,)))
        _ui.fill(tree, rows)
        status.configure(text=f"{len(rows)} services", fg=C["muted"])
        on_select()

    def load():
        load_btn.state(["disabled"])
        payload = {"operation": "list", "pattern": pattern.get().strip() or "*"}
        if state.get() != "any":
            payload["state"] = state.get()
        _ui.dispatch(app, "windows_service_manager", payload, show, status)
        status.configure(text="Loading services - listing all of them takes about 10 seconds…")

    def change(op):
        name = tree.selection()[0]
        if not messagebox.askyesno("Toolshed", f"{op.capitalize()} the {name} service?", parent=app):
            return
        _ui.dispatch(app, "windows_service_manager", {"operation": op, "name": name}, lambda res: load(), status)

    for op, button in control.items():
        button.configure(command=lambda o=op: change(o))
    load_btn.configure(command=load)
    tree.bind("<<TreeviewSelect>>", on_select)
    load()


def app_open(app, config_file):
    from pathlib import Path
    import os
    path = Path(rt.ROOT) / "config" / config_file
    if os.name == "nt":
        os.startfile(str(path))  # noqa: S606 - user-initiated open of their own config


# ------------------------------------------------------------------ event log

def build_events(app):
    C, UI, _ = _ui.theme(app)
    app.header("Event log", "Windows event log entries, newest first. The Security log needs Toolshed to run "
                            "as administrator.")
    card = app.card(app.main, fill="both", expand=True, pady=(6, 24))
    bar = tk.Frame(card, bg=C["card"])
    bar.pack(fill="x", padx=14, pady=(12, 4))
    tk.Label(bar, text="Log", bg=C["card"]).pack(side="left")
    log = tk.StringVar(value="System")
    ttk.Combobox(bar, textvariable=log, values=LOGS, width=34).pack(side="left", padx=(6, 12))
    tk.Label(bar, text="Last", bg=C["card"]).pack(side="left")
    hours = tk.IntVar(value=24)
    ttk.Spinbox(bar, from_=1, to=2160, textvariable=hours, width=6).pack(side="left", padx=4)
    tk.Label(bar, text="hours", bg=C["card"]).pack(side="left", padx=(0, 12))
    tk.Label(bar, text="Max", bg=C["card"]).pack(side="left")
    limit = tk.IntVar(value=100)
    ttk.Spinbox(bar, from_=1, to=500, textvariable=limit, width=5).pack(side="left", padx=4)
    bar2 = tk.Frame(card, bg=C["card"])
    bar2.pack(fill="x", padx=14, pady=(0, 6))
    level_vars = {lv: tk.BooleanVar(value=lv in ("critical", "error", "warning")) for lv in LEVELS}
    for lv, var in level_vars.items():
        ttk.Checkbutton(bar2, text=lv, variable=var).pack(side="left", padx=(0, 8))
    tk.Label(bar2, text="Source", bg=C["card"]).pack(side="left", padx=(8, 0))
    provider = tk.StringVar()
    ttk.Entry(bar2, textvariable=provider, width=22).pack(side="left", padx=6)
    tk.Label(bar2, text="Event IDs", bg=C["card"]).pack(side="left")
    ids = tk.StringVar()
    ttk.Entry(bar2, textvariable=ids, width=12).pack(side="left", padx=6)
    query_btn = ttk.Button(bar2, text="Query", style="Accent.TButton")
    query_btn.pack(side="left", padx=8)
    status = _ui.status_line(card, app)
    pane = ttk.PanedWindow(card, orient="vertical")
    pane.pack(fill="both", expand=True, padx=14, pady=(0, 12))
    wrap, tree = _ui.table(pane, app, [("level", "Level", 80), ("id", "ID", 60), ("provider", "Source", 220),
                                       ("message", "Message", 420)], height=12, first=("Time", 160))
    msg_wrap, msg = app.text_box(pane, "", height=6, mono=False)
    pane.add(wrap, weight=3)
    pane.add(msg_wrap, weight=1)
    events = {}

    def show(res):
        query_btn.state(["!disabled"])
        events.clear()
        rows = []
        for i, e in enumerate(res.get("events", []) if res.get("status") == "ok" else []):
            events[f"e{i}"] = e
            tag = {"Critical": "bad", "Error": "bad", "Warning": "warn"}.get(e.get("level"), "")
            first_line = (e.get("message") or "").strip().splitlines()[0][:200] if e.get("message") else ""
            rows.append((f"e{i}", e["time"][:19].replace("T", " "), (e.get("level"), e.get("id"), e.get("provider"),
                                                                     first_line), (tag,)))
        _ui.fill(tree, rows)
        if res.get("status") == "ok":
            status.configure(text=f"{len(rows)} events" + ("  (limit reached)" if res.get("truncated") else ""),
                             fg=C["muted"])
        app.set_text(msg, "")

    def query():
        payload = {"operation": "query", "log": log.get().strip() or "System", "since_hours": hours.get(),
                   "max_events": limit.get(), "level": [lv for lv, v in level_vars.items() if v.get()]}
        if provider.get().strip():
            payload["provider"] = provider.get().strip()
        try:
            id_list = [int(x) for x in ids.get().replace(",", " ").split()]
        except ValueError:
            status.configure(text="Event IDs must be numbers separated by commas or spaces.", fg=C["bad"])
            return
        if id_list:
            payload["event_id"] = id_list
        query_btn.state(["disabled"])
        _ui.dispatch(app, "windows_event_log", payload, show, status)

    tree.bind("<<TreeviewSelect>>", lambda _e: tree.selection() and app.set_text(
        msg, events[tree.selection()[0]].get("message", ""), readonly=True))
    query_btn.configure(command=query)
    query()


# ------------------------------------------------------------------ scheduled runs

def build_schedules(app):
    C, UI, _ = _ui.theme(app)
    app.header("Scheduled runs", "Toolshed skills run by Windows Task Scheduler. Each run goes through the same "
                                 "permission check and audit log as a manual one.")
    card = app.card(app.main, fill="both", expand=True, pady=(6, 24))
    bar = tk.Frame(card, bg=C["card"])
    bar.pack(fill="x", padx=14, pady=(12, 6))
    ttk.Button(bar, text="New schedule…", style="Accent.TButton",
               command=lambda: schedule_dialog(app, on_done=load)).pack(side="left")
    ttk.Button(bar, text="Refresh", command=lambda: load()).pack(side="left", padx=6)
    status = _ui.status_line(card, app)
    wrap, tree = _ui.table(card, app, [("state", "State", 90), ("description", "Description", 420)], height=10,
                           first=("Task", 240))
    wrap.pack(fill="x", padx=14)
    actions = tk.Frame(card, bg=C["card"])
    actions.pack(fill="x", padx=14, pady=8)
    detail_wrap, detail = app.text_box(card, "Select a task to see its schedule, last result and the run it performs.",
                                       height=12, mono=False)
    detail_wrap.pack(fill="both", expand=True, padx=14, pady=(0, 12))

    def selected():
        sel = tree.selection()
        return sel[0] if sel else None

    def show(res):
        if res.get("status") == "ok":
            _ui.fill(tree, [(t["name"], t["name"], (t["state"], t.get("description") or ""),
                             ("muted",) if t["state"] == "Disabled" else ()) for t in res["tasks"]])
            status.configure(text=f"{len(res['tasks'])} Toolshed tasks", fg=C["muted"])

    def load():
        _ui.dispatch(app, "scheduled_task_manager", {"operation": "list", "toolshed_only": True}, show, status)

    def show_detail(res):
        if res.get("status") != "ok":
            return
        task, run = res["task"], res.get("scheduled_run") or {}
        result = task.get("last_result")
        lines = [f"Runs:        {run.get('skill', '?')}  {json.dumps(run.get('payload', {}))}",
                 f"Created by:  {run.get('created_by', '?')}",
                 f"State:       {task.get('state')}",
                 f"Next run:    {task.get('next_run') or '-'}",
                 f"Last run:    {task.get('last_run') or '-'}",
                 f"Last result: {result}" + ("  (ok)" if result == 0 else "  (never run)" if result == 267011 else ""),
                 "", "Triggers:"] + [f"  {t.get('kind')}  from {t.get('start')}" for t in task.get("triggers") or []]
        app.set_text(detail, "\n".join(lines))

    def on_select(_event=None):
        if selected():
            _ui.dispatch(app, "scheduled_task_manager", {"operation": "get", "name": selected()}, show_detail,
                         owner=detail)

    def act(op):
        name = selected()
        if not name:
            status.configure(text="Select a task first.", fg=C["muted"])
            return
        if op == "delete" and not messagebox.askyesno("Toolshed", f"Delete scheduled task {name}?", parent=app):
            return
        _ui.dispatch(app, "scheduled_task_manager", {"operation": op, "name": name}, lambda res: load(), status)

    for label, op in (("Run now", "run"), ("Enable", "enable"), ("Disable", "disable"), ("Delete", "delete")):
        ttk.Button(actions, text=label, command=lambda o=op: act(o)).pack(side="left", padx=(0, 6))
    tree.bind("<<TreeviewSelect>>", on_select)
    load()


def schedule_dialog(app, skill=None, payload=None, on_done=None):
    """Dialog that schedules a Toolshed skill run. Also usable from a skill's Run tab."""
    C, UI, _ = _ui.theme(app)
    top = tk.Toplevel(app)
    top.title("Schedule a Toolshed run")
    top.geometry("560x560")
    top.configure(bg=C["card"])
    form = tk.Frame(top, bg=C["card"])
    form.pack(fill="both", expand=True, padx=16, pady=12)
    names = sorted(n for n in app.skills if n != "scheduled_task_manager")
    skill_var = tk.StringVar(value=skill or "system_profile")
    name_var = tk.StringVar(value=(skill or "run").replace("_", "-"))

    def row(label, widget):
        tk.Label(form, text=label, bg=C["card"], anchor="w").pack(fill="x", pady=(8, 2))
        widget.pack(fill="x")
        return widget

    row("Task name (becomes Toolshed-<name>)", ttk.Entry(form, textvariable=name_var))
    skill_box = row("Skill", ttk.Combobox(form, textvariable=skill_var, values=names, state="readonly"))
    tk.Label(form, text="Payload (JSON)", bg=C["card"], anchor="w").pack(fill="x", pady=(8, 2))
    pay_wrap, pay = app.text_box(form, "", height=6, readonly=False)
    pay_wrap.pack(fill="x")

    def example(_event=None):
        body = payload if (payload is not None and skill_var.get() == skill) else \
            rt.example_payload(app.skills[skill_var.get()])
        app.set_text(pay, json.dumps(body, indent=2), readonly=False)
    skill_box.bind("<<ComboboxSelected>>", example)
    example()

    kind = tk.StringVar(value="daily")
    at = tk.StringVar(value="09:00")
    every = tk.IntVar(value=6)
    day_vars = {d: tk.BooleanVar(value=d == "Monday") for d in DAYS}
    trig = tk.Frame(form, bg=C["card"])
    row("When", ttk.Combobox(form, textvariable=kind, values=("once", "daily", "weekly", "hourly"), state="readonly"))
    trig.pack(fill="x", pady=(6, 0))
    hint = tk.Label(form, text="", bg=C["card"], fg=C["muted"], anchor="w", justify="left")
    hint.pack(fill="x", pady=(4, 0))

    def draw_trigger(*_):
        for w in trig.winfo_children():
            w.destroy()
        k = kind.get()
        if k == "hourly":
            tk.Label(trig, text="every", bg=C["card"]).pack(side="left")
            ttk.Spinbox(trig, from_=1, to=24, textvariable=every, width=4).pack(side="left", padx=4)
            tk.Label(trig, text="hours", bg=C["card"]).pack(side="left")
            hint.configure(text="Starts a minute after it is created.")
            return
        tk.Label(trig, text="at", bg=C["card"]).pack(side="left")
        ttk.Entry(trig, textvariable=at, width=18).pack(side="left", padx=4)
        hint.configure(text={"once": "Date and time, e.g. 2026-10-01T09:00", "daily": "24h time, e.g. 09:00",
                             "weekly": "24h time, e.g. 18:30"}[k])
        if k == "once" and ":" in at.get() and "T" not in at.get():
            at.set(__import__("datetime").date.today().isoformat() + "T" + at.get())
        if k == "weekly":
            for d, v in day_vars.items():
                ttk.Checkbutton(trig, text=d[:3], variable=v).pack(side="left")
    kind.trace_add("write", draw_trigger)
    draw_trigger()

    status = tk.Label(top, text="", bg=C["card"], fg=C["muted"], anchor="w", wraplength=520, justify="left")
    status.pack(fill="x", padx=16)

    def create():
        try:
            body = json.loads(pay.get("1.0", "end").strip() or "{}")
        except ValueError as e:
            status.configure(text=f"Payload isn't valid JSON: {e}", fg=C["bad"])
            return
        k = kind.get()
        trigger = {"type": k}
        if k == "hourly":
            trigger["every_hours"] = every.get()
        else:
            trigger["at"] = at.get().strip()
        if k == "weekly":
            trigger["days"] = [d for d, v in day_vars.items() if v.get()]

        def done(res):
            if res.get("status") == "ok":
                top.destroy()
                messagebox.showinfo("Toolshed", f"Scheduled {res['task']['name']}.", parent=app)
                if on_done:
                    on_done()
        _ui.dispatch(app, "scheduled_task_manager", {"operation": "create", "name": name_var.get().strip(),
                                                     "skill": skill_var.get(), "payload": body, "trigger": trigger},
                     done, status)

    buttons = tk.Frame(top, bg=C["card"])
    buttons.pack(fill="x", padx=16, pady=12)
    ttk.Button(buttons, text="Create schedule", style="Accent.TButton", command=create).pack(side="left")
    ttk.Button(buttons, text="Cancel", command=top.destroy).pack(side="left", padx=6)
    return top


PAGES = [
    {"iid": "windows", "label": "Windows", "parent": None, "open": True, "build": build_services},
    {"iid": "windows:services", "label": "Services", "parent": "windows", "build": build_services},
    {"iid": "windows:events", "label": "Event log", "parent": "windows", "build": build_events},
    {"iid": "windows:schedules", "label": "Scheduled runs", "parent": "windows", "build": build_schedules},
]
