"""Small helpers shared by the launcher page modules."""
import time
import tkinter as tk
from tkinter import ttk

import toolshed_runtime as rt


def theme(app):
    return app.theme["C"], app.theme["UI"], app.theme["MONO"]


def table(parent, app, columns, height=8, first=("Name", 180)):
    """A Data.Treeview with (key, heading, width) columns and a vertical scrollbar."""
    C, _, _ = theme(app)
    wrap = tk.Frame(parent, bg=C["card"])
    tree = ttk.Treeview(wrap, style="Data.Treeview", columns=[c[0] for c in columns], show="tree headings",
                        height=height, selectmode="browse")
    tree.heading("#0", text=first[0])
    tree.column("#0", width=first[1], stretch=False)
    for key, heading, width in columns:
        tree.heading(key, text=heading)
        tree.column(key, width=width, stretch=key == columns[-1][0])
    bar = ttk.Scrollbar(wrap, orient="vertical", command=tree.yview)
    tree.configure(yscrollcommand=bar.set)
    bar.pack(side="right", fill="y")
    tree.pack(side="left", fill="both", expand=True)
    tree.tag_configure("ok", foreground=C["ok"])
    tree.tag_configure("bad", foreground=C["bad"])
    tree.tag_configure("warn", foreground=C["warn"])
    tree.tag_configure("muted", foreground=C["muted"])
    return wrap, tree


def fill(tree, rows):
    """Replace a tree's rows with (iid, text, values, tags), keeping the selection when the row survives."""
    selected = tree.selection()
    tree.delete(*tree.get_children())
    for iid, text, values, tags in rows:
        tree.insert("", "end", iid=iid, text=text, values=values, tags=tags)
    keep = [i for i in selected if tree.exists(i)]
    if keep:
        tree.selection_set(keep)


def section(parent, app, title, **pack):
    C, UI, _ = theme(app)
    card = app.card(parent, **pack)
    head = tk.Frame(card, bg=C["card"])
    head.pack(fill="x", padx=14, pady=(10, 4))
    tk.Label(head, text=title, bg=C["card"], font=(UI, 11, "bold")).pack(side="left")
    return card, head


def when(ts):
    return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(ts)) if ts else ""


def ago(ts, now=None):
    if not ts:
        return ""
    seconds = int((now or time.time()) - ts)
    if seconds < 0:
        return f"in {-seconds}s" if -seconds < 120 else f"in {-seconds // 60}m"
    for unit, size in (("d", 86400), ("h", 3600), ("m", 60)):
        if seconds >= size:
            return f"{seconds // size}{unit} ago"
    return f"{seconds}s ago"


def dispatch(app, skill, payload, done, status=None, owner=None):
    """Run a skill through the runtime off the UI thread; done(result) runs on the UI thread.

    If the page was left before the result arrived (owner - default status - no longer
    exists), the result is dropped: updating destroyed widgets would raise inside the
    launcher's result loop."""
    C, _, _ = theme(app)
    guard = owner if owner is not None else status
    if status is not None:
        status.configure(text=f"Running {skill}…", fg=C["muted"])

    def finished(result):
        if guard is not None and not guard.winfo_exists():
            return
        if status is not None:
            if result.get("status") == "ok":
                status.configure(text=f"{skill}: ok", fg=C["ok"])
            else:
                status.configure(text=f"{skill}: {result.get('error_code', 'error')} - {result.get('message', '')}",
                                 fg=C["bad"])
        done(result)
    app.run_async(lambda: rt.dispatch(skill, payload), finished)


def every(widget, ms, fn):
    """Call fn now and every ms while widget exists (stops by itself when the page is left)."""
    def tick():
        if widget.winfo_exists():
            fn()
            widget.after(ms, tick)
    tick()


def status_line(parent, app):
    C, _, _ = theme(app)
    label = tk.Label(parent, text="", bg=C["card"], fg=C["muted"], anchor="w", justify="left", wraplength=820)
    label.pack(fill="x", padx=14, pady=(0, 8))
    return label
