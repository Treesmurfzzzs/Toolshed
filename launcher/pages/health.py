"""Health - run health_check (checks / doctor / backend tests) and list recent failed runs."""
import time
import tkinter as tk
from tkinter import ttk

import toolshed_runtime as rt
from . import _ui

TESTS = (("Run checks", "check"), ("Doctor", "doctor"), ("Test remote", "test_remote"),
         ("Test hypervisor", "test_hypervisor"), ("Test cluster", "test_cluster"))
FAILURE_WINDOW_H = 24


def recent_failures(hours=FAILURE_WINDOW_H, limit=200):
    since = time.time() - hours * 3600
    rows = []
    for e in rt.tc.audit_query(since=since, limit=5000):
        outcome = e.get("outcome")
        if outcome and outcome != "ok":
            rows.append(e)
    return rows[-limit:][::-1]


def build(app):
    C, UI, _ = _ui.theme(app)
    app.header("Health", "Is everything Toolshed depends on in place, and what has failed recently?")
    body = app.scroll_area()

    card, head = _ui.section(body, app, "Checks")
    verdict = tk.Label(head, text="", bg=C["card"], font=(UI, 11, "bold"))
    verdict.pack(side="right")
    bar = tk.Frame(card, bg=C["card"])
    bar.pack(fill="x", padx=14, pady=(0, 6))
    status = _ui.status_line(card, app)
    wrap, tree = _ui.table(card, app, [("state", "Result", 80), ("level", "Level", 80), ("message", "Detail", 520)],
                           height=14, first=("Check", 220))
    wrap.pack(fill="x", padx=14)
    fix = tk.Label(card, text="", bg=C["card"], fg=C["muted"], anchor="w", justify="left", wraplength=820)
    fix.pack(fill="x", padx=14, pady=(6, 12))
    hints = {}

    def show(res):
        if res.get("status") != "ok":
            return
        overall = res.get("health_status") or ("healthy" if not res.get("issues") else "degraded")
        verdict.configure(text=overall, fg=C["ok"] if overall in ("healthy", "ok") else C["warn"])
        hints.clear()
        rows = []
        for i, c in enumerate(res.get("checks") or []):
            hints[f"c{i}"] = c.get("fix_hint") or ""
            state = c.get("status", "")
            tag = "ok" if state == "ok" else ("muted" if c.get("level") == "optional" else "bad")
            rows.append((f"c{i}", c.get("name", ""), (state, c.get("level", ""), c.get("message", "")), (tag,)))
        if not rows:            # doctor / backend tests return a different shape - show it raw
            app.popup_json(f"health_check {res.get('_meta', {}).get('skill', '')}", res)
        _ui.fill(tree, rows)

    def run(op):
        _ui.dispatch(app, "health_check", {"operation": op}, show, status)

    for label, op in TESTS:
        ttk.Button(bar, text=label, style="Accent.TButton" if op == "check" else "TButton",
                   command=lambda o=op: run(o)).pack(side="left", padx=(0, 6))
    tree.bind("<<TreeviewSelect>>", lambda _e: tree.selection() and fix.configure(
        text=("How to fix: " + hints[tree.selection()[0]]) if hints.get(tree.selection()[0]) else ""))

    card, head = _ui.section(body, app, f"Failed runs in the last {FAILURE_WINDOW_H} hours", pady=(6, 24))
    ttk.Button(head, text="Audit log", command=lambda: app.goto("audit")).pack(side="right")
    wrap, failures = _ui.table(card, app, [("actor", "Actor", 100), ("skill", "Skill", 180), ("outcome", "Outcome", 190),
                                           ("target", "Target", 120)], height=8, first=("Time", 160))
    wrap.pack(fill="x", padx=14, pady=(0, 12))
    _ui.fill(failures, [(f"f{i}", _ui.when(e.get("timestamp")),
                         (e.get("actor", ""), e.get("action", ""), e.get("outcome", ""),
                          e.get("machine") or e.get("target") or ""), ("bad",))
                        for i, e in enumerate(recent_failures())])
    run("check")


PAGES = [{"iid": "health", "label": "Health", "parent": None, "build": build}]
