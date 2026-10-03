"""Global Activity Feed page for Toolshed Launcher."""
import time
import json
import tkinter as tk
from tkinter import ttk
from typing import List, Dict, Any
from datetime import datetime

from theme import get_colors, get_fonts, get_spacing
import toolshed_runtime as rt


class ActivityFeedPage:
    """Global activity feed showing all recent Toolshed activity."""

    def __init__(self, app):
        self.app = app
        self.refresh_interval = 5000  # 5 seconds
        self.auto_refresh = True
        self._build_page()

    def _build_page(self):
        colors = get_colors()
        fonts = get_fonts(tm.os.name == "nt")
        spacing = get_spacing()

        # Header with controls
        header = tk.Frame(self.app.main, bg=colors["bg"])
        header.pack(fill="x", padx=spacing["xl"], pady=(spacing["xl"], spacing["md"]))

        tk.Label(header, text="Activity Feed", bg=colors["bg"], fg=colors["text"],
                 font=fonts["title"]).pack(side="left")

        tk.Label(header, text="Real-time view of all Toolshed operations",
                 bg=colors["bg"], fg=colors["text_muted"], font=fonts["subtitle"]).pack(side="left", padx=(spacing["lg"], 0))

        # Controls
        controls = tk.Frame(header, bg=colors["bg"])
        controls.pack(side="right")

        self.auto_refresh_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(controls, text="Auto-refresh", variable=self.auto_refresh_var,
                        command=self._toggle_auto_refresh).pack(side="left", padx=spacing["md"])

        from ui_components import ModernButton
        ModernButton(controls, text="Refresh Now", style="secondary",
                     command=self._refresh).pack(side="left", padx=spacing["sm"])
        ModernButton(controls, text="Clear Filters", style="ghost",
                     command=self._clear_filters).pack(side="left", padx=spacing["sm"])

        # Filter bar
        filter_bar = tk.Frame(self.app.main, bg=colors["bg"])
        filter_bar.pack(fill="x", padx=spacing["xl"], pady=(0, spacing["md"]))

        # Search
        search_frame = tk.Frame(filter_bar, bg=colors["bg"])
        search_frame.pack(side="left", fill="x", expand=True)

        self.search_var = tk.StringVar()
        self.search_var.trace_add("write", lambda *_: self._apply_filters())
        search_entry = tk.Entry(search_frame, textvariable=self.search_var,
                                bg=colors["surface"], fg=colors["text"],
                                relief="flat", font=fonts["ui"],
                                insertbackground=colors["primary"])
        search_entry.pack(side="left", fill="x", expand=True, ipady=spacing["sm"], padx=(0, spacing["md"]))
        tk.Label(search_frame, text="🔍", bg=colors["bg"], fg=colors["text_muted"],
                 font=fonts["ui"]).pack(side="left")

        # Filter dropdowns
        self.filter_actor = tk.StringVar(value="All actors")
        self.filter_action = tk.StringVar(value="All skills")
        self.filter_outcome = tk.StringVar(value="All outcomes")
        self.filter_target = tk.StringVar(value="All targets")
        self.filter_hours = tk.IntVar(value=24)

        for label, var, values in [
            ("Actor", self.filter_actor, ["All actors"]),
            ("Skill", self.filter_action, ["All skills"]),
            ("Outcome", self.filter_outcome, ["All outcomes", "ok", "error", "deny", "timeout"]),
            ("Target", self.filter_target, ["All targets"]),
            ("Hours", None, None),
        ]:
            if label == "Hours":
                tk.Label(filter_bar, text="Last", bg=colors["bg"], fg=colors["text_muted"],
                         font=fonts["caption"]).pack(side="left", padx=(spacing["lg"], spacing["xs"]))
                spin = ttk.Spinbox(filter_bar, from_=1, to=168, textvariable=self.filter_hours, width=4)
                spin.pack(side="left", padx=spacing["xs"])
                spin.bind("<KeyRelease>", lambda e: self._apply_filters())
                tk.Label(filter_bar, text="h", bg=colors["bg"], fg=colors["text_muted"],
                         font=fonts["caption"]).pack(side="left", padx=(0, spacing["md"]))
            else:
                combo = ttk.Combobox(filter_bar, textvariable=var, values=values,
                                     state="readonly", width=16, font=fonts["ui"])
                combo.pack(side="left", padx=(spacing["md"], spacing["sm"]))
                combo.bind("<<ComboboxSelected>>", lambda e: self._apply_filters())

        # Stats summary
        self.stats_frame = tk.Frame(self.app.main, bg=colors["bg"])
        self.stats_frame.pack(fill="x", padx=spacing["xl"], pady=(0, spacing["md"]))

        # Activity list
        list_frame = tk.Frame(self.app.main, bg=colors["bg"])
        list_frame.pack(fill="both", expand=True, padx=spacing["xl"], pady=(0, spacing["xl"]))

        # Treeview for activities
        columns = ("actor", "action", "outcome", "target", "duration")
        self.tree = ttk.Treeview(list_frame, columns=columns, show="tree headings",
                                 style="Modern.Treeview", selectmode="browse")

        self.tree.heading("#0", text="Time")
        self.tree.column("#0", width=160, stretch=False, anchor="center")
        self.tree.heading("actor", text="Actor")
        self.tree.column("actor", width=100, anchor="center")
        self.tree.heading("action", text="Skill / Action")
        self.tree.column("action", width=180)
        self.tree.heading("outcome", text="Outcome")
        self.tree.column("outcome", width=100, anchor="center")
        self.tree.heading("target", text="Target")
        self.tree.column("target", width=140)
        self.tree.heading("duration", text="Duration")
        self.tree.column("duration", width=80, anchor="center")

        # Scrollbars
        vsb = ttk.Scrollbar(list_frame, orient="vertical", command=self.tree.yview)
        hsb = ttk.Scrollbar(list_frame, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)

        vsb.pack(side="right", fill="y")
        hsb.pack(side="bottom", fill="x")
        self.tree.pack(side="left", fill="both", expand=True)

        # Configure tags
        self.tree.tag_configure("ok", foreground=colors["success"])
        self.tree.tag_configure("error", foreground=colors["error"])
        self.tree.tag_configure("deny", foreground=colors["warning"])
        self.tree.tag_configure("timeout", foreground=colors["error"])
        self.tree.tag_configure("running", foreground=colors["primary"])

        # Detail panel (initially hidden)
        self.detail_frame = None
        self.tree.bind("<<TreeviewSelect>>", self._on_select)
        self.tree.bind("<Double-Button-1>", self._on_double_click)

        # Context menu
        from shortcuts import ContextMenu
        self.context_menu = ContextMenu(self.tree)
        self.context_menu.add_item("Copy Details", self._copy_details, "📋", "Ctrl+C")
        self.context_menu.add_item("Open Audit Log", self._open_audit_log, "📋")
        self.context_menu.add_item("Run Again", self._run_again, "▶️")
        self.context_menu.add_separator()
        self.context_menu.add_item("Filter by this Actor", self._filter_by_actor, "👤")
        self.context_menu.add_item("Filter by this Skill", self._filter_by_skill, "⚙️")
        self.context_menu.add_item("Filter by this Outcome", self._filter_by_outcome, "📊")
        self.context_menu.bind_to_widget(self.tree)

        # Load initial data
        self._populate_filter_options()
        self._refresh()
        self._start_auto_refresh()

    def _populate_filter_options(self):
        """Populate filter dropdowns with unique values from audit log."""
        try:
            entries = rt.tc.audit_query(limit=5000)
            actors = set()
            actions = set()
            targets = set()

            for e in entries:
                if e.get("actor"):
                    actors.add(e["actor"])
                if e.get("action"):
                    actions.add(e["action"])
                if e.get("machine") or e.get("target"):
                    targets.add(e.get("machine") or e.get("target"))

            self.filter_actor_combo = self._get_combo("Actor")
            if self.filter_actor_combo:
                self.filter_actor_combo.configure(values=["All actors"] + sorted(actors))

            self.filter_action_combo = self._get_combo("Skill")
            if self.filter_action_combo:
                self.filter_action_combo.configure(values=["All skills"] + sorted(actions))

            self.filter_target_combo = self._get_combo("Target")
            if self.filter_target_combo:
                self.filter_target_combo.configure(values=["All targets"] + sorted(targets))
        except Exception:
            pass

    def _get_combo(self, label):
        """Find combobox by label."""
        for widget in self.app.main.winfo_children():
            if isinstance(widget, tk.Frame):
                for child in widget.winfo_children():
                    if isinstance(child, ttk.Combobox):
                        return child
        return None

    def _toggle_auto_refresh(self):
        self.auto_refresh = self.auto_refresh_var.get()
        if self.auto_refresh:
            self._start_auto_refresh()

    def _start_auto_refresh(self):
        if self.auto_refresh:
            self.app.after(self.refresh_interval, self._auto_refresh)

    def _auto_refresh(self):
        if self.auto_refresh and self.app.winfo_exists():
            self._refresh(silent=True)
            self.app.after(self.refresh_interval, self._auto_refresh)

    def _refresh(self, silent=False):
        """Refresh the activity feed."""
        if not silent:
            colors = get_colors()
            # Show loading indicator
            pass

        try:
            hours = self.filter_hours.get()
            since = time.time() - hours * 3600
            entries = rt.tc.audit_query(since=since, limit=2000)

            # Apply filters
            filtered = self._filter_entries(entries)

            # Update stats
            self._update_stats(filtered)

            # Update tree
            self._update_tree(filtered)

        except Exception as e:
            print(f"Activity feed refresh error: {e}")

    def _filter_entries(self, entries: List[Dict]) -> List[Dict]:
        """Apply current filters to entries."""
        filtered = []
        search = self.search_var.get().strip().lower()
        actor_filter = self.filter_actor.get()
        action_filter = self.filter_action.get()
        outcome_filter = self.filter_outcome.get()
        target_filter = self.filter_target.get()

        for e in entries:
            # Search filter
            if search:
                searchable = " ".join([
                    str(e.get("actor", "")),
                    str(e.get("action", "")),
                    str(e.get("outcome", "")),
                    str(e.get("machine", "") or e.get("target", "")),
                    str(e.get("reason", "") or e.get("message", ""))
                ]).lower()
                if search not in searchable:
                    continue

            # Actor filter
            if actor_filter != "All actors" and e.get("actor") != actor_filter:
                continue

            # Action filter
            if action_filter != "All skills" and e.get("action") != action_filter:
                continue

            # Outcome filter
            outcome = e.get("outcome") or e.get("decision", "")
            if outcome_filter != "All outcomes":
                if outcome_filter == "ok" and outcome not in ("ok", "allow"):
                    continue
                elif outcome_filter == "error" and not (outcome.startswith("ERR") or outcome == "error"):
                    continue
                elif outcome_filter == "deny" and outcome != "deny":
                    continue
                elif outcome_filter == "timeout" and outcome != "timeout":
                    continue

            # Target filter
            target = e.get("machine") or e.get("target") or ""
            if target_filter != "All targets" and target != target_filter:
                continue

            filtered.append(e)

        # Sort by timestamp descending
        filtered.sort(key=lambda x: x.get("timestamp", 0), reverse=True)
        return filtered[:500]  # Limit display

    def _update_stats(self, entries: List[Dict]):
        """Update summary statistics."""
        colors = get_colors()
        fonts = get_fonts(tm.os.name == "nt")
        spacing = get_spacing()

        for widget in self.stats_frame.winfo_children():
            widget.destroy()

        total = len(entries)
        ok_count = sum(1 for e in entries if e.get("outcome") == "ok" or e.get("decision") == "allow")
        error_count = sum(1 for e in entries if e.get("outcome") and e.get("outcome") != "ok")
        deny_count = sum(1 for e in entries if e.get("decision") == "deny")

        stats = [
            ("Total", str(total), colors["text"]),
            ("Successful", str(ok_count), colors["success"]),
            ("Errors", str(error_count), colors["error"]),
            ("Denied", str(deny_count), colors["warning"]),
        ]

        for label, value, color in stats:
            card = tk.Frame(self.stats_frame, bg=colors["surface"],
                           highlightthickness=1, highlightbackground=colors["surface_border"])
            card.pack(side="left", fill="x", expand=True, padx=spacing["sm"])

            tk.Label(card, text=value, bg=colors["surface"], fg=color,
                     font=(fonts["ui"][0], 20, "bold")).pack(pady=(spacing["lg"], spacing["xs"]))
            tk.Label(card, text=label, bg=colors["surface"], fg=colors["text_muted"],
                     font=fonts["caption"]).pack(pady=(0, spacing["lg"]))

    def _update_tree(self, entries: List[Dict]):
        """Update the treeview with filtered entries."""
        # Store current selection
        selection = self.tree.selection()
        selected_iid = selection[0] if selection else None

        # Clear and repopulate
        self.tree.delete(*self.tree.get_children())

        entry_map = {}  # iid -> entry
        for i, e in enumerate(entries):
            ts = e.get("timestamp", 0)
            time_str = datetime.fromtimestamp(ts).strftime("%H:%M:%S") if ts else ""
            date_str = datetime.fromtimestamp(ts).strftime("%Y-%m-%d") if ts else ""

            actor = e.get("actor", "")
            action = e.get("action", "")
            outcome = e.get("outcome") or e.get("decision") or ""
            target = e.get("machine") or e.get("target") or ""
            duration = e.get("duration_ms", 0)
            duration_str = f"{duration}ms" if duration else ""

            # Determine tag
            tag = ""
            if outcome == "ok" or outcome == "allow":
                tag = "ok"
            elif outcome == "deny":
                tag = "deny"
            elif outcome == "timeout":
                tag = "timeout"
            elif outcome and outcome != "ok":
                tag = "error"

            iid = f"entry_{i}"
            entry_map[iid] = e

            self.tree.insert("", "end", iid=iid,
                           text=f"{date_str} {time_str}",
                           values=(actor, action, outcome, target, duration_str),
                           tags=(tag,))

        # Restore selection if possible
        if selected_iid and self.tree.exists(selected_iid):
            self.tree.selection_set(selected_iid)
            self.tree.see(selected_iid)

        # Store entry map for detail view
        self._entry_map = entry_map

    def _apply_filters(self):
        """Apply filters and refresh."""
        self._refresh()

    def _clear_filters(self):
        """Clear all filters."""
        self.search_var.set("")
        self.filter_actor.set("All actors")
        self.filter_action.set("All skills")
        self.filter_outcome.set("All outcomes")
        self.filter_target.set("All targets")
        self.filter_hours.set(24)
        self._refresh()

    def _on_select(self, event):
        """Show details for selected entry."""
        selection = self.tree.selection()
        if not selection:
            self._hide_detail()
            return

        iid = selection[0]
        entry = self._entry_map.get(iid)
        if not entry:
            self._hide_detail()
            return

        self._show_detail(entry)

    def _on_double_click(self, event):
        """Open full JSON on double-click."""
        selection = self.tree.selection()
        if selection:
            iid = selection[0]
            entry = self._entry_map.get(iid)
            if entry:
                self.app.popup_json("Activity Details", entry)

    def _show_detail(self, entry: Dict):
        """Show detail panel for an entry."""
        colors = get_colors()
        fonts = get_fonts(tm.os.name == "nt")
        spacing = get_spacing()

        if self.detail_frame:
            self.detail_frame.destroy()

        self.detail_frame = tk.Frame(self.app.main, bg=colors["surface"],
                                     highlightthickness=1, highlightbackground=colors["primary"])
        self.detail_frame.pack(fill="x", padx=spacing["xl"], pady=(0, spacing["xl"]), side="bottom")

        # Header
        header = tk.Frame(self.detail_frame, bg=colors["surface"])
        header.pack(fill="x", padx=spacing["lg"], pady=spacing["md"])

        outcome = entry.get("outcome") or entry.get("decision") or ""
        outcome_color = colors["success"] if outcome in ("ok", "allow") else \
                       colors["error"] if outcome.startswith("ERR") or outcome in ("error", "timeout") else \
                       colors["warning"]

        tk.Label(header, text=f"📋  {entry.get('action', 'Unknown')}", bg=colors["surface"],
                 fg=colors["text"], font=fonts["ui_large_bold"]).pack(side="left")
        tk.Label(header, text=outcome.upper(), bg=colors["surface"], fg=outcome_color,
                 font=fonts["ui_bold"]).pack(side="right")

        # Meta info
        meta = tk.Frame(self.detail_frame, bg=colors["surface"])
        meta.pack(fill="x", padx=spacing["xl"], pady=(0, spacing["md"]))

        ts = entry.get("timestamp", 0)
        time_str = datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M:%S") if ts else "Unknown"
        meta_items = [
            ("Actor", entry.get("actor", "")),
            ("Target", entry.get("machine") or entry.get("target") or "local"),
            ("Time", time_str),
            ("Duration", f"{entry.get('duration_ms', 0)}ms" if entry.get("duration_ms") else "N/A"),
            ("Attempts", str(entry.get("attempts", 1))),
        ]

        for label, value in meta_items:
            row = tk.Frame(meta, bg=colors["surface"])
            row.pack(side="left", padx=(0, spacing["xl"]))
            tk.Label(row, text=label, bg=colors["surface"], fg=colors["text_muted"],
                     font=fonts["caption"]).pack(side="left", padx=(0, spacing["xs"]))
            tk.Label(row, text=value, bg=colors["surface"], fg=colors["text"],
                     font=fonts["ui"]).pack(side="left")

        # Error details if any
        if entry.get("message") or entry.get("reason"):
            error_frame = tk.Frame(self.detail_frame, bg=colors["error_light"])
            error_frame.pack(fill="x", padx=spacing["xl"], pady=(0, spacing["md"]))
            tk.Label(error_frame, text="Error / Reason:", bg=colors["error_light"], fg=colors["error"],
                     font=fonts["ui_bold"]).pack(anchor="w", padx=spacing["md"], pady=(spacing["sm"], 0))
            tk.Label(error_frame, text=entry.get("message") or entry.get("reason", ""),
                     bg=colors["error_light"], fg=colors["text"], font=fonts["ui"],
                     wraplength=800, justify="left").pack(anchor="w", padx=spacing["md"], pady=(0, spacing["sm"]))

        # Raw JSON
        raw_frame = tk.Frame(self.detail_frame, bg=colors["surface"])
        raw_frame.pack(fill="x", padx=spacing["xl"], pady=(0, spacing["md"]))
        tk.Label(raw_frame, text="Raw Entry:", bg=colors["surface"], fg=colors["text_muted"],
                 font=fonts["caption"]).pack(anchor="w")

        text_wrap, text = self.app.text_box(raw_frame, json.dumps(entry, indent=2), height=8, mono=True)
        text_wrap.pack(fill="x", pady=(spacing["sm"], 0))

    def _hide_detail(self):
        if self.detail_frame:
            self.detail_frame.destroy()
            self.detail_frame = None

    def _copy_details(self):
        selection = self.tree.selection()
        if selection:
            entry = self._entry_map.get(selection[0])
            if entry:
                self.app.clipboard_clear()
                self.app.clipboard_append(json.dumps(entry, indent=2))

    def _open_audit_log(self):
        from pathlib import Path
        log = Path(rt.ROOT) / "logs" / "audit.log.jsonl"
        self.app.open_path(log)

    def _run_again(self):
        selection = self.tree.selection()
        if selection:
            entry = self._entry_map.get(selection[0])
            if entry and entry.get("action"):
                skill = entry["action"]
                # Try to extract payload from entry
                payload = {k: v for k, v in entry.items()
                           if k not in ("actor", "action", "outcome", "decision", "machine",
                                       "target", "timestamp", "duration_ms", "attempts",
                                       "reason", "message", "_meta")}
                self.app.goto(f"skill:{skill}")

    def _filter_by_actor(self):
        selection = self.tree.selection()
        if selection:
            entry = self._entry_map.get(selection[0])
            if entry and entry.get("actor"):
                self.filter_actor.set(entry["actor"])
                self._apply_filters()

    def _filter_by_skill(self):
        selection = self.tree.selection()
        if selection:
            entry = self._entry_map.get(selection[0])
            if entry and entry.get("action"):
                self.filter_action.set(entry["action"])
                self._apply_filters()

    def _filter_by_outcome(self):
        selection = self.tree.selection()
        if selection:
            entry = self._entry_map.get(selection[0])
            if entry:
                outcome = entry.get("outcome") or entry.get("decision", "")
                if outcome in ("ok", "allow"):
                    self.filter_outcome.set("ok")
                elif outcome == "deny":
                    self.filter_outcome.set("deny")
                elif outcome == "timeout":
                    self.filter_outcome.set("timeout")
                elif outcome.startswith("ERR") or outcome == "error":
                    self.filter_outcome.set("error")
                self._apply_filters()


import theme as tm


def build(app):
    ActivityFeedPage(app)


PAGES = [{"iid": "activity", "label": "Activity Feed", "parent": None, "build": build}]