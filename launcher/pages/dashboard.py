"""Modern Dashboard Home Page for Toolshed Launcher."""
import time
import json
import tkinter as tk
from tkinter import ttk
from typing import List, Dict, Any, Callable

from theme import get_colors, get_fonts, get_spacing
from ui_components import ModernCard, ModernButton, ModernScrollableFrame, StatusBadge
import toolshed_runtime as rt


class DashboardWidget:
    """Base class for dashboard widgets."""

    def __init__(self, parent, app, title: str, icon: str = ""):
        self.parent = parent
        self.app = app
        self.title = title
        self.icon = icon
        self.colors = get_colors()
        self.fonts = get_fonts(tm.os.name == "nt")
        self.spacing = get_spacing()
        self.card = None

    def build(self):
        """Build the widget UI. Override in subclasses."""
        self.card = ModernCard(self.parent, elevated=True)
        self.card.grid(sticky="nsew", padx=self.spacing["sm"], pady=self.spacing["sm"])
        self.parent.grid_rowconfigure(0, weight=1)
        self.parent.grid_columnconfigure(0, weight=1)

        header = tk.Frame(self.card, bg=self.colors["surface"])
        header.pack(fill="x", padx=self.spacing["lg"], pady=(self.spacing["lg"], self.spacing["md"]))

        if self.icon:
            tk.Label(header, text=self.icon, bg=self.colors["surface"], fg=self.colors["primary"],
                     font=(self.fonts["ui"][0], 16)).pack(side="left", padx=(0, self.spacing["sm"]))

        tk.Label(header, text=self.title, bg=self.colors["surface"], fg=self.colors["text"],
                 font=self.fonts["ui_large_bold"]).pack(side="left")

        return self.card

    def refresh(self):
        """Refresh widget data. Override in subclasses."""
        pass


class StatsWidget(DashboardWidget):
    """Summary statistics widget."""

    def __init__(self, parent, app):
        super().__init__(parent, app, "Overview", "📊")
        self.stat_cards = []

    def build(self):
        card = super().build()

        # Grid of stat cards
        grid = tk.Frame(card, bg=self.colors["surface"])
        grid.pack(fill="x", padx=self.spacing["lg"], pady=(0, self.spacing["lg"]))

        for i in range(4):
            grid.columnconfigure(i, weight=1)

        self.stat_frames = []
        for i in range(4):
            frame = tk.Frame(grid, bg=self.colors["bg_secondary"],
                            highlightthickness=1, highlightbackground=self.colors["surface_border"])
            frame.grid(row=0, column=i, sticky="nsew", padx=self.spacing["sm"], pady=self.spacing["sm"])
            self.stat_frames.append(frame)
            self.stat_cards.append({})

        self.refresh()
        return card

    def refresh(self):
        """Refresh stats from runtime."""
        try:
            env = rt.environment_report()
            req = [c for c in env if c["level"] == "required"]

            n_skills = len(self.app.skills)
            n_deployed = rt.deploy.deployed_count() if hasattr(rt, 'deploy') else 0
            checks_passing = sum(c['ok'] for c in req)
            checks_total = len(req)
            audit_count = len(rt.tc.audit_query(limit=100000))

            stats = [
                ("Total Skills", str(n_skills), self.colors["primary"], "⚙️"),
                ("Deployed", f"{n_deployed} / {n_skills}", self.colors["success"] if n_deployed == n_skills else self.colors["warning"], "☁️"),
                ("Setup Checks", f"{checks_passing} / {checks_total}", self.colors["success"] if checks_passing == checks_total else self.colors["warning"], "✅"),
                ("Audit Entries", f"{audit_count:,}", self.colors["info"], "📋"),
            ]

            for i, (label, value, color, icon) in enumerate(stats):
                frame = self.stat_frames[i]
                for widget in frame.winfo_children():
                    widget.destroy()

                tk.Label(frame, text=icon, bg=self.colors["bg_secondary"], fg=color,
                         font=(self.fonts["ui"][0], 24)).pack(pady=(self.spacing["lg"], self.spacing["xs"]))
                tk.Label(frame, text=value, bg=self.colors["bg_secondary"], fg=color,
                         font=(self.fonts["ui"][0], 20, "bold")).pack()
                tk.Label(frame, text=label, bg=self.colors["bg_secondary"], fg=self.colors["text_muted"],
                         font=self.fonts["caption"]).pack(pady=(0, self.spacing["lg"]))

        except Exception as e:
            print(f"Stats widget error: {e}")


class RecentActivityWidget(DashboardWidget):
    """Recent activity feed widget."""

    def __init__(self, parent, app, max_items: int = 8):
        super().__init__(parent, app, "Recent Activity", "🕐")
        self.max_items = max_items
        self.tree = None

    def build(self):
        card = super().build()

        # Toolbar
        toolbar = tk.Frame(card, bg=self.colors["surface"])
        toolbar.pack(fill="x", padx=self.spacing["lg"], pady=(0, self.spacing["md"]))

        ModernButton(toolbar, text="View All", style="ghost",
                     command=lambda: self.app.goto("activity")).pack(side="right")

        # Treeview
        columns = ("action", "outcome", "target")
        self.tree = ttk.Treeview(card, columns=columns, show="tree headings",
                                 style="Modern.Treeview", height=self.max_items, selectmode="browse")

        self.tree.heading("#0", text="Time")
        self.tree.column("#0", width=100, stretch=False)
        self.tree.heading("action", text="Skill")
        self.tree.column("action", width=160)
        self.tree.heading("outcome", text="Outcome")
        self.tree.column("outcome", width=80, anchor="center")
        self.tree.heading("target", text="Target")
        self.tree.column("target", width=100)

        self.tree.pack(fill="both", expand=True, padx=self.spacing["lg"], pady=(0, self.spacing["lg"]))

        self.tree.bind("<Double-Button-1>", lambda e: self.app.goto("activity"))

        self.refresh()
        return card

    def refresh(self):
        try:
            entries = rt.tc.audit_query(limit=self.max_items)
            entries = [e for e in entries if "outcome" in e or "decision" in e]
            entries.sort(key=lambda x: x.get("timestamp", 0), reverse=True)
            entries = entries[:self.max_items]

            self.tree.delete(*self.tree.get_children())

            for e in entries:
                ts = e.get("timestamp", 0)
                time_str = time.strftime("%H:%M:%S", time.localtime(ts)) if ts else ""

                action = e.get("action", "")
                outcome = e.get("outcome") or e.get("decision") or ""
                target = e.get("machine") or e.get("target") or "local"

                tag = ""
                if outcome in ("ok", "allow"):
                    tag = "ok"
                elif outcome == "deny":
                    tag = "deny"
                elif outcome == "timeout":
                    tag = "timeout"
                elif outcome and outcome != "ok":
                    tag = "error"

                self.tree.insert("", "end", text=time_str,
                               values=(action, outcome, target), tags=(tag,))

        except Exception as e:
            print(f"Recent activity widget error: {e}")


class QuickActionsWidget(DashboardWidget):
    """Quick action buttons widget."""

    def __init__(self, parent, app):
        super().__init__(parent, app, "Quick Actions", "⚡")
        self.actions = [
            ("Run System Profile", "system_profile", "💻", "primary",
             lambda: self.app.goto("skill:system_profile")),
            ("Open Terminal", "terminal", "💻", "secondary",
             self.app.open_terminal_here),
            ("Deploy All Skills", "deploy_all", "☁️", "primary",
             self.app.deploy_all),
            ("Health Check", "health_check", "🏥", "secondary",
             lambda: self.app.goto("health")),
            ("Create Shortcut", "create_shortcut", "📌", "ghost",
             self.app.create_shortcut),
            ("Open Config", "open_config", "📁", "ghost",
             lambda: self.app.open_path(self.app.ROOT / "config")),
        ]

    def build(self):
        card = super().build()

        grid = tk.Frame(card, bg=self.colors["surface"])
        grid.pack(fill="x", padx=self.spacing["lg"], pady=(0, self.spacing["lg"]))

        for i in range(3):
            grid.columnconfigure(i, weight=1)

        for idx, (label, action_id, icon, style, command) in enumerate(self.actions):
            row, col = divmod(idx, 3)
            btn_frame = tk.Frame(grid, bg=self.colors["surface"])
            btn_frame.grid(row=row, column=col, sticky="ew", padx=self.spacing["sm"], pady=self.spacing["sm"])

            btn = ModernButton(btn_frame, text=f"{icon}  {label}", style=style,
                               command=command)
            btn.pack(fill="x")

        return card


class SystemHealthWidget(DashboardWidget):
    """System health indicator widget."""

    def __init__(self, parent, app):
        super().__init__(parent, app, "System Health", "🏥")
        self.check_labels = {}

    def build(self):
        card = super().build()

        self.checks_frame = tk.Frame(card, bg=self.colors["surface"])
        self.checks_frame.pack(fill="x", padx=self.spacing["lg"], pady=(0, self.spacing["lg"]))

        ModernButton(card, text="Run Full Check", style="secondary",
                     command=lambda: self.app.goto("health")).pack(pady=(0, self.spacing["lg"]))

        self.refresh()
        return card

    def refresh(self):
        try:
            # Clear
            for widget in self.checks_frame.winfo_children():
                widget.destroy()

            # Run quick checks
            env = rt.environment_report()
            for check in env:
                row = tk.Frame(self.checks_frame, bg=self.colors["surface"])
                row.pack(fill="x", pady=self.spacing["xs"])

                status = "✓" if check["ok"] else ("○" if check["level"] == "optional" else "✗")
                color = self.colors["success"] if check["ok"] else \
                       (self.colors["text_muted"] if check["level"] == "optional" else self.colors["error"])

                tk.Label(row, text=status, bg=self.colors["surface"], fg=color,
                         font=(self.fonts["ui"][0], 12), width=2).pack(side="left")
                tk.Label(row, text=check["label"], bg=self.colors["surface"], fg=self.colors["text"],
                         font=self.fonts["ui"], anchor="w").pack(side="left", fill="x", expand=True, padx=self.spacing["sm"])

        except Exception as e:
            print(f"Health widget error: {e}")


class DeployedSkillsWidget(DashboardWidget):
    """Show deployed skills status."""

    def __init__(self, parent, app):
        super().__init__(parent, app, "Deployed Skills", "☁️")
        self.tree = None

    def build(self):
        card = super().build()

        toolbar = tk.Frame(card, bg=self.colors["surface"])
        toolbar.pack(fill="x", padx=self.spacing["lg"], pady=(0, self.spacing["md"]))

        ModernButton(toolbar, text="Manage", style="ghost",
                     command=lambda: self.app.goto("skill:system_profile")).pack(side="right")

        columns = ("status", "agent")
        self.tree = ttk.Treeview(card, columns=columns, show="tree headings",
                                 style="Modern.Treeview", height=6, selectmode="browse")

        self.tree.heading("#0", text="Skill")
        self.tree.column("#0", width=200)
        self.tree.heading("status", text="Status")
        self.tree.column("status", width=100, anchor="center")
        self.tree.heading("agent", text="Agent")
        self.tree.column("agent", width=120)

        self.tree.pack(fill="both", expand=True, padx=self.spacing["lg"], pady=(0, self.spacing["lg"]))

        self.tree.bind("<Double-Button-1>", lambda e: self._on_double_click())

        self.refresh()
        return card

    def refresh(self):
        try:
            self.tree.delete(*self.tree.get_children())

            deployed = 0
            for name, skill in self.app.skills.items():
                is_deployed = rt.deploy.is_deployed(name) if hasattr(rt, 'deploy') else False
                if is_deployed:
                    deployed += 1
                    self.tree.insert("", "end", text=name,
                                   values=("✓ Deployed", skill["agent"]), tags=("ok",))

            if deployed == 0:
                self.tree.insert("", "end", text="(No skills deployed)",
                               values=("", ""), tags=("muted",))

        except Exception as e:
            print(f"Deployed skills widget error: {e}")

    def _on_double_click(self):
        selection = self.tree.selection()
        if selection:
            item = self.tree.item(selection[0])
            skill_name = item["text"]
            if skill_name != "(No skills deployed)":
                self.app.goto(f"skill:{skill_name}")


class ModernDashboard:
    """Main dashboard with widget grid."""

    def __init__(self, app):
        self.app = app
        self.widgets: List[DashboardWidget] = []
        self.scroll_frame = None
        self._build()

    def _build(self):
        colors = get_colors()
        fonts = get_fonts(tm.os.name == "nt")
        spacing = get_spacing()

        # Header
        header = tk.Frame(self.app.main, bg=colors["bg"])
        header.pack(fill="x", padx=spacing["xl"], pady=(spacing["xl"], spacing["md"]))

        tk.Label(header, text="Dashboard", bg=colors["bg"], fg=colors["text"],
                 font=fonts["title"]).pack(side="left")
        tk.Label(header, text="Toolshed control center — real-time overview",
                 bg=colors["bg"], fg=colors["text_muted"], font=fonts["subtitle"]).pack(side="left", padx=(spacing["lg"], 0))

        # Refresh button
        ModernButton(header, text="🔄 Refresh All", style="secondary",
                     command=self.refresh_all).pack(side="right")

        # Scrollable widget area
        self.scroll_frame = ModernScrollableFrame(self.app.main)
        self.scroll_frame.pack(fill="both", expand=True, padx=spacing["xl"], pady=(0, spacing["xl"]))

        # Configure grid (2 columns)
        self.scroll_frame.inner.columnconfigure(0, weight=1)
        self.scroll_frame.inner.columnconfigure(1, weight=1)

        # Create widgets
        self.widgets = [
            StatsWidget(self.scroll_frame.inner, self.app),
            QuickActionsWidget(self.scroll_frame.inner, self.app),
            RecentActivityWidget(self.scroll_frame.inner, self.app),
            SystemHealthWidget(self.scroll_frame.inner, self.app),
            DeployedSkillsWidget(self.scroll_frame.inner, self.app),
        ]

        # Layout widgets in grid
        positions = [
            (0, 0, 1, 2),  # Stats - full width
            (1, 0, 1, 1),  # Quick Actions - left
            (1, 1, 1, 1),  # Recent Activity - right
            (2, 0, 1, 1),  # Health - left
            (2, 1, 1, 1),  # Deployed - right
        ]

        for widget, (row, col, rowspan, colspan) in zip(self.widgets, positions):
            card = widget.build()
            card.grid(row=row, column=col, rowspan=rowspan, columnspan=colspan,
                      sticky="nsew", padx=spacing["sm"], pady=spacing["sm"])

        # Configure row weights
        self.scroll_frame.inner.rowconfigure(0, weight=0)  # Stats - fixed
        self.scroll_frame.inner.rowconfigure(1, weight=1)  # Actions/Activity
        self.scroll_frame.inner.rowconfigure(2, weight=1)  # Health/Deployed

    def refresh_all(self):
        """Refresh all widgets."""
        for widget in self.widgets:
            widget.refresh()


import theme as tm


def build(app):
    ModernDashboard(app)


PAGES = [{"iid": "dashboard", "label": "Dashboard", "parent": None, "build": build}]