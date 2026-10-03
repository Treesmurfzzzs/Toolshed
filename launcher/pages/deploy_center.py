"""Deployment management page with bulk actions."""
import tkinter as tk
from tkinter import ttk, messagebox
from typing import List, Dict, Any

from theme import get_colors, get_fonts, get_spacing
from ui_components import ModernButton, ModernCard, StatusBadge
import claude_code_deploy as deploy
import toolshed_runtime as rt


class DeployManagementPage:
    """Page for managing skill deployments to Claude Code with bulk actions."""

    def __init__(self, app):
        self.app = app
        self.tree = None
        self.select_all_var = tk.BooleanVar()
        self._build_page()

    def _build_page(self):
        colors = get_colors()
        fonts = get_fonts(tm.os.name == "nt")
        spacing = get_spacing()

        # Header
        header = tk.Frame(self.app.main, bg=colors["bg"])
        header.pack(fill="x", padx=spacing["xl"], pady=(spacing["xl"], spacing["md"]))

        tk.Label(header, text="Deployment Center", bg=colors["bg"], fg=colors["text"],
                 font=fonts["title"]).pack(side="left")
        tk.Label(header, text="Manage skill deployments to Claude Code",
                 bg=colors["bg"], fg=colors["text_muted"], font=fonts["subtitle"]).pack(side="left", padx=(spacing["lg"], 0))

        # Summary cards
        summary_frame = tk.Frame(self.app.main, bg=colors["bg"])
        summary_frame.pack(fill="x", padx=spacing["xl"], pady=(0, spacing["md"]))

        total = len(self.app.skills)
        deployed_count = deploy.deployed_count()

        for label, value, color, icon in [
            ("Total Skills", str(total), colors["primary"], "⚙️"),
            ("Deployed", f"{deployed_count} / {total}", colors["success"] if deployed_count == total else colors["warning"], "☁️"),
            ("Pending", str(total - deployed_count), colors["info"], "⏳"),
            ("Claude Skills Dir", str(deploy.claude_skills_dir()), colors["text_muted"], "📁"),
        ]:
            card = tk.Frame(summary_frame, bg=colors["surface"],
                           highlightthickness=1, highlightbackground=colors["surface_border"])
            card.pack(side="left", fill="x", expand=True, padx=spacing["sm"])
            tk.Label(card, text=icon, bg=colors["surface"], fg=color,
                     font=(fonts["ui"][0], 20)).pack(pady=(spacing["lg"], spacing["xs"]))
            tk.Label(card, text=value, bg=colors["surface"], fg=color,
                     font=(fonts["ui"][0], 18, "bold")).pack()
            tk.Label(card, text=label, bg=colors["surface"], fg=colors["text_muted"],
                     font=fonts["caption"]).pack(pady=(0, spacing["lg"]))

        # Toolbar
        toolbar = tk.Frame(self.app.main, bg=colors["bg"])
        toolbar.pack(fill="x", padx=spacing["xl"], pady=(0, spacing["md"]))

        # Select all checkbox
        select_all_cb = ttk.Checkbutton(toolbar, text="Select All", variable=self.select_all_var,
                                        command=self._toggle_select_all)
        select_all_cb.pack(side="left", padx=(0, spacing["lg"]))

        # Bulk actions
        ModernButton(toolbar, text="Deploy Selected", style="primary",
                     command=self._bulk_deploy).pack(side="left", padx=spacing["sm"])
        ModernButton(toolbar, text="Undeploy Selected", style="warning",
                     command=self._bulk_undeploy).pack(side="left", padx=spacing["sm"])
        ModernButton(toolbar, text="Refresh", style="secondary",
                     command=self._refresh).pack(side="left", padx=spacing["sm"])

        # Filter
        filter_frame = tk.Frame(toolbar, bg=colors["bg"])
        filter_frame.pack(side="right")

        self.filter_var = tk.StringVar(value="All")
        filter_combo = ttk.Combobox(filter_frame, textvariable=self.filter_var,
                                    values=["All", "Deployed", "Not Deployed", "Local", "Remote", "Hypervisor", "Cluster", "Safety"],
                                    state="readonly", width=18, font=fonts["ui"])
        filter_combo.pack(side="left", padx=spacing["sm"])
        filter_combo.bind("<<ComboboxSelected>>", lambda e: self._apply_filter())

        tk.Label(filter_frame, text="Filter:", bg=colors["bg"], fg=colors["text_muted"],
                 font=fonts["caption"]).pack(side="left", padx=(0, spacing["sm"]))

        # Skills table
        table_frame = tk.Frame(self.app.main, bg=colors["bg"])
        table_frame.pack(fill="both", expand=True, padx=spacing["xl"], pady=(0, spacing["xl"]))

        columns = ("category", "agent", "status", "target")
        self.tree = ttk.Treeview(table_frame, columns=columns, show="tree headings",
                                 style="Modern.Treeview", selectmode="extended")

        self.tree.heading("#0", text="Skill")
        self.tree.column("#0", width=220, stretch=False)
        self.tree.heading("category", text="Category")
        self.tree.column("category", width=140, anchor="center")
        self.tree.heading("agent", text="Agent")
        self.tree.column("agent", width=120, anchor="center")
        self.tree.heading("status", text="Status")
        self.tree.column("status", width=120, anchor="center")
        self.tree.heading("target", text="Target")
        self.tree.column("target", width=180)

        # Scrollbars
        vsb = ttk.Scrollbar(table_frame, orient="vertical", command=self.tree.yview)
        hsb = ttk.Scrollbar(table_frame, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)

        vsb.pack(side="right", fill="y")
        hsb.pack(side="bottom", fill="x")
        self.tree.pack(side="left", fill="both", expand=True)

        # Tags
        self.tree.tag_configure("deployed", foreground=colors["success"])
        self.tree.tag_configure("not-deployed", foreground=colors["text_muted"])
        self.tree.tag_configure("local", foreground=colors["primary"])
        self.tree.tag_configure("remote", foreground=colors["info"])
        self.tree.tag_configure("hypervisor", foreground=colors["warning"])
        self.tree.tag_configure("cluster", foreground=colors["error"])

        # Bindings
        self.tree.bind("<Double-Button-1>", self._on_double_click)
        self.tree.bind("<space>", self._toggle_selection)

        # Context menu
        from shortcuts import ContextMenu
        self.context_menu = ContextMenu(self.tree)
        self.context_menu.add_item("Deploy", lambda: self._deploy_selected(), "☁️")
        self.context_menu.add_item("Undeploy", lambda: self._undeploy_selected(), "🗑️")
        self.context_menu.add_separator()
        self.context_menu.add_item("Open Skill", lambda: self._open_skill(), "📖")
        self.context_menu.add_item("Open Deploy Folder", lambda: self._open_deploy_folder(), "📁")
        self.context_menu.bind_to_widget(self.tree)

        # Status bar
        self.status_label = tk.Label(self.app.main, text="", bg=colors["bg"], fg=colors["text_muted"],
                                     font=fonts["caption"], anchor="w")
        self.status_label.pack(fill="x", padx=spacing["xl"], pady=(0, spacing["md"]))

        self._refresh()

    def _refresh(self):
        """Refresh the skills list."""
        self.tree.delete(*self.tree.get_children())

        filter_val = self.filter_var.get()
        deployed_skills = set()
        try:
            deployed_skills = set(deploy.list_deployed())
        except Exception:
            pass

        count = 0
        for name, skill in sorted(self.app.skills.items()):
            # Apply filter
            is_deployed = name in deployed_skills
            if filter_val == "Deployed" and not is_deployed:
                continue
            if filter_val == "Not Deployed" and is_deployed:
                continue
            if filter_val != "All" and filter_val != "Deployed" and filter_val != "Not Deployed":
                if skill["category"] != filter_val.lower():
                    continue

            status_text = "✓ Deployed" if is_deployed else "○ Not deployed"
            status_tag = "deployed" if is_deployed else "not-deployed"

            # Category tag
            cat_tag = skill["category"]

            iid = self.tree.insert("", "end", text=name,
                                   values=(skill["category"].title(), skill["agent"],
                                           status_text, "local"),
                                   tags=(status_tag, cat_tag))

            count += 1

        self.status_label.configure(text=f"Showing {count} of {len(self.app.skills)} skills")
        self.select_all_var.set(False)

    def _apply_filter(self):
        self._refresh()

    def _toggle_select_all(self):
        if self.select_all_var.get():
            for iid in self.tree.get_children():
                self.tree.selection_add(iid)
        else:
            self.tree.selection_clear()

    def _toggle_selection(self, event):
        """Toggle selection on space key."""
        selection = self.tree.selection()
        if not selection:
            return
        # Toggle first selected item
        item = selection[0]
        if item in self.tree.selection():
            self.tree.selection_remove(item)
        else:
            self.tree.selection_add(item)
        return "break"

    def _get_selected_skills(self) -> List[str]:
        """Get list of selected skill names."""
        selected = []
        for iid in self.tree.selection():
            item = self.tree.item(iid)
            selected.append(item["text"])
        return selected

    def _deploy_selected(self):
        skills = self._get_selected_skills()
        if not skills:
            messagebox.showinfo("Toolshed", "No skills selected", parent=self.app)
            return

        if not messagebox.askyesno("Toolshed", f"Deploy {len(skills)} skill(s) to Claude Code?", parent=self.app):
            return

        def done(res):
            errors = {k: v for k, v in res.items() if str(v).startswith("error")}
            if errors:
                messagebox.showerror("Toolshed",
                                     f"Deployed {len(res) - len(errors)} skill(s).\n\nErrors:\n{errors}",
                                     parent=self.app)
            else:
                messagebox.showinfo("Toolshed", f"Successfully deployed {len(res)} skill(s).", parent=self.app)
            self._refresh()
            self.app._refresh_nav_marks()

        self.app.run_async(lambda: deploy.deploy(skills), done)

    def _undeploy_selected(self):
        skills = self._get_selected_skills()
        if not skills:
            messagebox.showinfo("Toolshed", "No skills selected", parent=self.app)
            return

        if not messagebox.askyesno("Toolshed", f"Undeploy {len(skills)} skill(s) from Claude Code?", parent=self.app):
            return

        def done(res):
            errors = {k: v for k, v in res.items() if str(v).startswith("error")}
            if errors:
                messagebox.showerror("Toolshed",
                                     f"Undeployed {len(res) - len(errors)} skill(s).\n\nErrors:\n{errors}",
                                     parent=self.app)
            else:
                messagebox.showinfo("Toolshed", f"Successfully undeployed {len(res)} skill(s).", parent=self.app)
            self._refresh()
            self.app._refresh_nav_marks()

        self.app.run_async(lambda: deploy.undeploy(skills), done)

    def _bulk_deploy(self):
        self._deploy_selected()

    def _bulk_undeploy(self):
        self._undeploy_selected()

    def _on_double_click(self, event):
        selection = self.tree.selection()
        if selection:
            item = self.tree.item(selection[0])
            skill_name = item["text"]
            self.app.goto(f"skill:{skill_name}")

    def _open_skill(self):
        selection = self.tree.selection()
        if selection:
            item = self.tree.item(selection[0])
            skill_name = item["text"]
            self.app.goto(f"skill:{skill_name}")

    def _open_deploy_folder(self):
        self.app.open_path(deploy.claude_skills_dir())


import theme as tm


def build(app):
    DeployManagementPage(app)


PAGES = [{"iid": "deploy-center", "label": "Deploy Center", "parent": None, "build": build}]