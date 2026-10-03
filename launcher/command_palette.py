"""Global Command Palette - Ctrl+K universal search and command interface."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "agents" / "runtime"))
sys.path.insert(0, str(ROOT / "deploy"))
sys.path.insert(0, str(ROOT / "launcher"))

import tkinter as tk
from tkinter import ttk
from typing import List, Dict, Any, Callable
import json

from theme import get_colors, get_fonts, get_spacing
import toolshed_runtime as rt


class CommandPalette:
    """Global command palette invoked with Ctrl+K."""
    
    def __init__(self, app):
        self.app = app
        self.window = None
        self.commands: List[Dict] = []
        self.filtered_commands: List[Dict] = []
        self.selected_index = 0
        self._build_commands()
    
    def _build_commands(self):
        """Build the master command list from all available actions."""
        # Navigation commands
        self.commands.extend([
            {"id": "nav_home", "label": "Go to Home", "icon": "🏠", "category": "Navigation",
             "action": lambda: self.app.goto("home"), "shortcut": "Ctrl+1"},
            {"id": "nav_agents", "label": "Agents", "icon": "🤖", "category": "Navigation",
             "action": lambda: self.app.goto("agents-page"), "shortcut": "Ctrl+2"},
            {"id": "nav_workflows", "label": "Workflows", "icon": "🔄", "category": "Navigation",
             "action": lambda: self.app.goto("workflows-page"), "shortcut": "Ctrl+3"},
            {"id": "nav_projects", "label": "Projects", "icon": "📁", "category": "Navigation",
             "action": lambda: self.app.goto("projects-page"), "shortcut": "Ctrl+4"},
            {"id": "nav_mindmap", "label": "Mindmap", "icon": "🧠", "category": "Navigation",
             "action": lambda: self.app.goto("mindmap-page"), "shortcut": "Ctrl+5"},
            {"id": "nav_activity", "label": "Activity Feed", "icon": "📋", "category": "Navigation",
             "action": lambda: self.app.goto("activity"), "shortcut": "Ctrl+6"},
            {"id": "nav_deploy", "label": "Deploy Center", "icon": "☁️", "category": "Navigation",
             "action": lambda: self.app.goto("deploy-center"), "shortcut": "Ctrl+7"},
            {"id": "nav_health", "label": "Health", "icon": "🏥", "category": "Navigation",
             "action": lambda: self.app.goto("health"), "shortcut": "Ctrl+8"},
            {"id": "nav_audit", "label": "Audit Log", "icon": "📜", "category": "Navigation",
             "action": lambda: self.app.goto("audit"), "shortcut": "Ctrl+9"},
            {"id": "nav_env", "label": "Environment", "icon": "⚙️", "category": "Navigation",
             "action": lambda: self.app.goto("environment"), "shortcut": ""},
            {"id": "nav_tutorial", "label": "Setup Tutorial", "icon": "📚", "category": "Navigation",
             "action": lambda: self.app.goto("tutorial"), "shortcut": ""},
        ])
        
        # Skill execution commands
        for name, skill in self.app.skills.items():
            self.commands.append({
                "id": f"run_{name}",
                "label": f"Run {name}",
                "icon": self._get_skill_icon(skill["category"]),
                "category": f"Skills: {skill['category'].title()}",
                "action": lambda n=name: self.app.goto(f"skill:{n}"),
                "shortcut": ""
            })
        
        # Action commands
        self.commands.extend([
            {"id": "deploy_all", "label": "Deploy All Skills to Claude Code", "icon": "☁️", "category": "Actions",
             "action": self.app.deploy_all, "shortcut": "Ctrl+D"},
            {"id": "open_terminal", "label": "Open Terminal Here", "icon": "💻", "category": "Actions",
             "action": self.app.open_terminal_here, "shortcut": "Ctrl+T"},
            {"id": "create_shortcut", "label": "Create Desktop Shortcut", "icon": "📌", "category": "Actions",
             "action": self.app.create_shortcut, "shortcut": ""},
            {"id": "toggle_theme", "label": "Toggle Dark/Light Mode", "icon": "🌙", "category": "Actions",
             "action": self.app.toggle_theme, "shortcut": "Ctrl+Shift+L"},
            {"id": "open_config", "label": "Open Config Folder", "icon": "📁", "category": "Actions",
             "action": lambda: self.app.open_path(self.app.ROOT / "config"), "shortcut": "Ctrl+O"},
            {"id": "open_logs", "label": "Open Logs Folder", "icon": "📂", "category": "Actions",
             "action": lambda: self.app.open_path(self.app.ROOT / "logs"), "shortcut": ""},
            {"id": "refresh", "label": "Refresh Current Page", "icon": "🔄", "category": "Actions",
             "action": lambda: self.app._refresh_current_page(), "shortcut": "F5"},
            {"id": "check_updates", "label": "Check for Updates", "icon": "🔄", "category": "Actions",
             "action": self.app._check_for_updates_async, "shortcut": ""},
            {"id": "verify_integrity", "label": "Verify Installation Integrity", "icon": "🔐", "category": "Actions",
             "action": self.app._verify_integrity, "shortcut": ""},
        ])
        
        # Agent actions
        self.commands.extend([
            {"id": "create_agent", "label": "Create New Agent", "icon": "➕", "category": "Agents",
             "action": lambda: self.app.goto("agents-page"), "shortcut": ""},
            {"id": "list_agents", "label": "List All Agents", "icon": "📋", "category": "Agents",
             "action": lambda: self.app.goto("agents-page"), "shortcut": ""},
        ])
        
        # Workflow actions
        self.commands.extend([
            {"id": "create_workflow", "label": "Create New Workflow", "icon": "➕", "category": "Workflows",
             "action": lambda: self.app.goto("workflows-page"), "shortcut": ""},
            {"id": "list_workflows", "label": "List Workflows", "icon": "📋", "category": "Workflows",
             "action": lambda: self.app.goto("workflows-page"), "shortcut": ""},
        ])
        
        # Project actions
        self.commands.extend([
            {"id": "create_project", "label": "Create New Project", "icon": "➕", "category": "Projects",
             "action": lambda: self.app.goto("projects-page"), "shortcut": ""},
            {"id": "list_projects", "label": "List Projects", "icon": "📋", "category": "Projects",
             "action": lambda: self.app.goto("projects-page"), "shortcut": ""},
        ])
        
        # Help
        self.commands.extend([
            {"id": "shortcuts_help", "label": "Show Keyboard Shortcuts", "icon": "⌨️", "category": "Help",
             "action": lambda: self.app._shortcuts_help.show(), "shortcut": "F1"},
            {"id": "about", "label": "About Toolshed", "icon": "ℹ️", "category": "Help",
             "action": self._show_about, "shortcut": ""},
        ])
    
    def _get_skill_icon(self, category: str) -> str:
        icons = {
            "local": "💻", "remote": "🌐", "hypervisor": "🖥️",
            "cluster": "☸️", "safety": "🛡️",
        }
        return icons.get(category, "⚙️")
    
    def _show_about(self):
        from tkinter import messagebox
        messagebox.showinfo("About Toolshed", 
            f"Toolshed v0.9.0\n\n"
            f"A cognitive control center for AI agents, workflows, and tools.\n\n"
            f"Built with Python 3.10+ and tkinter.\n\n"
            f"© 2024 Toolshed Project",
            parent=self.app)
    
    def show(self, event=None):
        """Show the command palette."""
        if self.window and self.window.winfo_exists():
            self.window.destroy()
        
        colors = get_colors()
        fonts = get_fonts(self.app.os.name == "nt")
        spacing = get_spacing()
        
        self.window = tk.Toplevel(self.app)
        self.window.title("")
        self.window.overrideredirect(True)
        self.window.attributes("-topmost", True)
        self.window.configure(bg=colors["surface"])
        
        # Center on parent
        self.app.update_idletasks()
        x = self.app.winfo_rootx() + (self.app.winfo_width() // 2) - 350
        y = self.app.winfo_rooty() + 120
        self.window.geometry(f"700x500+{x}+{y}")
        
        # Search entry
        search_frame = tk.Frame(self.window, bg=colors["surface"])
        search_frame.pack(fill="x", padx=spacing["lg"], pady=spacing["lg"])
        
        tk.Label(search_frame, text="⌘K", bg=colors["surface"], fg=colors["text_muted"],
                 font=fonts["ui_bold"]).pack(side="left", padx=(0, spacing["sm"]))
        
        self.search_var = tk.StringVar()
        search_entry = tk.Entry(search_frame, textvariable=self.search_var,
                                bg=colors["bg_secondary"], fg=colors["text"],
                                relief="flat", font=fonts["ui_large"],
                                insertbackground=colors["primary"])
        search_entry.pack(side="left", fill="x", expand=True, ipady=spacing["md"])
        search_entry.bind("<KeyRelease>", self._filter_commands)
        search_entry.bind("<Escape>", lambda e: self.window.destroy())
        search_entry.bind("<Return>", lambda e: self._execute_selected())
        search_entry.bind("<Up>", lambda e: self._navigate(-1))
        search_entry.bind("<Down>", lambda e: self._navigate(1))
        search_entry.focus_set()
        
        # Results list
        list_frame = tk.Frame(self.window, bg=colors["surface"])
        list_frame.pack(fill="both", expand=True, padx=spacing["lg"], pady=(0, spacing["lg"]))
        
        self.results_list = tk.Listbox(list_frame, bg=colors["surface"], fg=colors["text"],
                                       font=fonts["ui"], selectbackground=colors["primary"],
                                       selectforeground=colors["text_on_primary"],
                                       relief="flat", bd=0, highlightthickness=0,
                                       activestyle="none")
        self.results_list.pack(side="left", fill="both", expand=True)
        
        scrollbar = ttk.Scrollbar(list_frame, orient="vertical", command=self.results_list.yview)
        scrollbar.pack(side="right", fill="y")
        self.results_list.configure(yscrollcommand=scrollbar.set)
        
        self.results_list.bind("<Double-Button-1>", lambda e: self._execute_selected())
        self.results_list.bind("<Return>", lambda e: self._execute_selected())
        
        # Footer hint
        hint_frame = tk.Frame(self.window, bg=colors["surface"])
        hint_frame.pack(fill="x", padx=spacing["lg"], pady=(0, spacing["md"]))
        tk.Label(hint_frame, text="↑↓ Navigate  •  Enter Execute  •  Esc Close",
                 bg=colors["surface"], fg=colors["text_muted"], font=fonts["caption"]).pack()
        
        self.filtered_commands = self.commands[:]
        self._populate_results()
    
    def _filter_commands(self, event=None):
        query = self.search_var.get().strip().lower()
        if not query:
            self.filtered_commands = self.commands[:]
        else:
            self.filtered_commands = [
                c for c in self.commands
                if query in c["label"].lower() or query in c["category"].lower()
            ]
        self._populate_results()
    
    def _populate_results(self):
        self.results_list.delete(0, tk.END)
        for cmd in self.filtered_commands[:50]:
            display = f"{cmd['icon']}  {cmd['label']}"
            if cmd["shortcut"]:
                display += f"  ⌘{cmd['shortcut']}"
            self.results_list.insert(tk.END, display)
        if self.filtered_commands:
            self.results_list.selection_set(0)
            self.results_list.activate(0)
            self.selected_index = 0
    
    def _navigate(self, direction: int):
        if not self.filtered_commands:
            return
        self.selected_index = max(0, min(len(self.filtered_commands) - 1, 
                                         self.selected_index + direction))
        self.results_list.selection_clear(0, tk.END)
        self.results_list.selection_set(self.selected_index)
        self.results_list.activate(self.selected_index)
        self.results_list.see(self.selected_index)
    
    def _execute_selected(self):
        selection = self.results_list.curselection()
        if selection and self.filtered_commands:
            cmd = self.filtered_commands[selection[0]]
            self.window.destroy()
            cmd["action"]()


# Global instance
_command_palette: "CommandPalette" = None


def init_command_palette(app) -> CommandPalette:
    """Initialize the global command palette."""
    global _command_palette
    _command_palette = CommandPalette(app)
    return _command_palette


def get_command_palette() -> "CommandPalette":
    return _command_palette