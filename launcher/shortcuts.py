"""Keyboard shortcuts and context menus for Toolshed Launcher."""
import tkinter as tk
from tkinter import ttk
from typing import Dict, Callable, Optional, List, Any
import json

import theme as tm
from theme import get_colors, get_fonts, get_spacing


class ShortcutManager:
    """Manages keyboard shortcuts for the application."""

    def __init__(self, root: tk.Tk):
        self.root = root
        self.shortcuts: Dict[str, Callable] = {}
        self._bind_default_shortcuts()

    def _bind_default_shortcuts(self):
        """Bind default application shortcuts."""
        # These will be overridden by the app
        pass

    def register(self, key: str, callback: Callable, description: str = ""):
        """Register a keyboard shortcut.
        
        Key format: "Ctrl+K", "Ctrl+Shift+P", "F1", etc.
        """
        self.shortcuts[key] = callback
        self._bind_key(key, callback)

    def _bind_key(self, key: str, callback: Callable):
        """Bind a key combination to a callback."""
        # Convert to tkinter format
        tk_key = self._to_tkinter_key(key)
        self.root.bind_all(tk_key, lambda e: callback())

    def _to_tkinter_key(self, key: str) -> str:
        """Convert human-readable key to tkinter format."""
        parts = key.split("+")
        modifiers = []
        main_key = parts[-1]

        for part in parts[:-1]:
            part_lower = part.lower()
            if part_lower in ("ctrl", "control"):
                modifiers.append("Control")
            elif part_lower in ("shift",):
                modifiers.append("Shift")
            elif part_lower in ("alt",):
                modifiers.append("Alt")
            elif part_lower in ("cmd", "meta", "super"):
                modifiers.append("Meta")

        if len(main_key) == 1:
            main_key = main_key.upper()

        if modifiers:
            return f"<{'-'.join(modifiers)}-{main_key}>"
        return f"<{main_key}>"

    def unregister(self, key: str):
        """Unregister a shortcut."""
        if key in self.shortcuts:
            tk_key = self._to_tkinter_key(key)
            self.root.unbind_all(tk_key)
            del self.shortcuts[key]

    def get_shortcuts_list(self) -> List[Dict[str, str]]:
        """Get list of all registered shortcuts for help display."""
        return [{"key": k, "description": v.__doc__ or ""} for k, v in self.shortcuts.items()]


class ContextMenu:
    """Modern context menu."""

    def __init__(self, parent: tk.Widget):
        self.parent = parent
        colors = get_colors()
        fonts = get_fonts(tm.os.name == "nt")
        spacing = get_spacing()

        self.menu = tk.Menu(parent, tearoff=0,
                            bg=colors["surface"], fg=colors["text"],
                            activebackground=colors["primary"],
                            activeforeground=colors["text_on_primary"],
                            relief="flat", bd=1,
                            font=fonts["ui"])
        # (tk.Menu has no highlightthickness option)

        self.items: List[Dict] = []

    def add_item(self, label: str, command: Callable, icon: str = "",
                 shortcut: str = "", enabled: bool = True):
        """Add a menu item."""
        display_label = f"  {icon}  {label}" if icon else f"  {label}"
        if shortcut:
            display_label += f"{' ' * 4}{shortcut}"

        self.menu.add_command(label=display_label, command=command,
                              state="normal" if enabled else "disabled")
        self.items.append({"label": label, "command": command, "enabled": enabled})

    def add_separator(self):
        """Add a separator."""
        colors = get_colors()
        self.menu.add_separator()

    def add_submenu(self, label: str, icon: str = "") -> 'ContextMenu':
        """Add a submenu."""
        colors = get_colors()
        fonts = get_fonts(tm.os.name == "nt")
        display_label = f"  {icon}  {label}" if icon else f"  {label}"

        submenu = ContextMenu(self.parent)
        submenu.menu.configure(bg=colors["surface"], fg=colors["text"],
                               activebackground=colors["primary"],
                               activeforeground=colors["text_on_primary"])
        self.menu.add_cascade(label=display_label, menu=submenu.menu)
        return submenu

    def show(self, event):
        """Show the menu at the event position."""
        try:
            self.menu.tk_popup(event.x_root, event.y_root)
        finally:
            self.menu.grab_release()

    def bind_to_widget(self, widget: tk.Widget, button: str = "<Button-3>"):
        """Bind context menu to a widget."""
        widget.bind(button, self.show)


class CommandPalette:
    """Command palette for quick actions (Ctrl+K)."""

    def __init__(self, app):
        self.app = app
        self.window: Optional[tk.Toplevel] = None
        self.commands: List[Dict[str, Any]] = []
        self._build_commands()

    def _build_commands(self):
        """Build the list of available commands."""
        # Navigation commands
        self.commands.extend([
            {"id": "go_home", "label": "Go to Home", "icon": "🏠", "category": "Navigation",
             "action": lambda: self.app.goto("home"), "shortcut": "Ctrl+1"},
            {"id": "go_tutorial", "label": "Setup Tutorial", "icon": "📚", "category": "Navigation",
             "action": lambda: self.app.goto("tutorial"), "shortcut": "Ctrl+2"},
            {"id": "go_environment", "label": "Environment", "icon": "⚙️", "category": "Navigation",
             "action": lambda: self.app.goto("environment"), "shortcut": "Ctrl+3"},
            {"id": "go_audit", "label": "Audit Log", "icon": "📋", "category": "Navigation",
             "action": lambda: self.app.goto("audit"), "shortcut": "Ctrl+4"},
            {"id": "go_health", "label": "Health", "icon": "🏥", "category": "Navigation",
             "action": lambda: self.app.goto("health"), "shortcut": "Ctrl+5"},
            {"id": "go_agents", "label": "Agents & Workflows", "icon": "🤖", "category": "Navigation",
             "action": lambda: self.app.goto("live-agents"), "shortcut": "Ctrl+6"},
        ])

        # Skill commands
        for name, skill in self.app.skills.items():
            self.commands.append({
                "id": f"skill_{name}",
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
             "action": lambda: self.app.goto_refresh(self.app.nav.selection()[0] if self.app.nav.selection() else "home"), "shortcut": "F5"},
        ])

    def _get_skill_icon(self, category: str) -> str:
        icons = {
            "local": "💻",
            "remote": "🌐",
            "hypervisor": "🖥️",
            "cluster": "☸️",
            "safety": "🛡️",
        }
        return icons.get(category, "⚙️")

    def show(self, event=None):
        """Show the command palette."""
        if self.window and self.window.winfo_exists():
            self.window.destroy()

        colors = get_colors()
        fonts = get_fonts(tm.os.name == "nt")
        spacing = get_spacing()

        self.window = tk.Toplevel(self.app)
        self.window.title("")
        self.window.overrideredirect(True)
        self.window.attributes("-topmost", True)

        # Center on parent
        self.app.update_idletasks()
        x = self.app.winfo_rootx() + (self.app.winfo_width() // 2) - 300
        y = self.app.winfo_rooty() + 100
        self.window.geometry(f"600x400+{x}+{y}")
        self.window.configure(bg=colors["surface"])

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
        self.results_list.bind("<Up>", lambda e: self._navigate(-1))
        self.results_list.bind("<Down>", lambda e: self._navigate(1))

        self._filtered_commands = self.commands[:]
        self._populate_results()

    def _filter_commands(self, event=None):
        query = self.search_var.get().strip().lower()
        if not query:
            self._filtered_commands = self.commands[:]
        else:
            self._filtered_commands = [
                c for c in self.commands
                if query in c["label"].lower() or query in c["category"].lower()
            ]
        self._populate_results()

    def _populate_results(self):
        self.results_list.delete(0, tk.END)
        for cmd in self._filtered_commands[:50]:
            display = f"{cmd['icon']}  {cmd['label']}"
            if cmd["shortcut"]:
                display += f"  ⌘{cmd['shortcut']}"
            self.results_list.insert(tk.END, display)
        if self._filtered_commands:
            self.results_list.selection_set(0)
            self.results_list.activate(0)

    def _navigate(self, direction: int):
        selection = self.results_list.curselection()
        if not selection:
            return
        idx = selection[0] + direction
        if 0 <= idx < self.results_list.size():
            self.results_list.selection_clear(0, tk.END)
            self.results_list.selection_set(idx)
            self.results_list.activate(idx)
            self.results_list.see(idx)

    def _execute_selected(self):
        selection = self.results_list.curselection()
        if selection and self._filtered_commands:
            cmd = self._filtered_commands[selection[0]]
            self.window.destroy()
            cmd["action"]()


class KeyboardShortcutsHelp:
    """Show keyboard shortcuts help dialog."""

    def __init__(self, app):
        self.app = app
        self.window = None

    def show(self):
        """Show the shortcuts help dialog."""
        if self.window and self.window.winfo_exists():
            self.window.lift()
            return

        colors = get_colors()
        fonts = get_fonts(tm.os.name == "nt")
        spacing = get_spacing()

        self.window = tk.Toplevel(self.app)
        self.window.title("Keyboard Shortcuts")
        self.window.geometry("500x600")
        self.window.configure(bg=colors["bg"])
        self.window.transient(self.app)

        # Center on parent
        self.app.update_idletasks()
        x = self.app.winfo_rootx() + (self.app.winfo_width() // 2) - 250
        y = self.app.winfo_rooty() + (self.app.winfo_height() // 2) - 300
        self.window.geometry(f"+{x}+{y}")

        # Header
        header = tk.Frame(self.window, bg=colors["bg"])
        header.pack(fill="x", padx=spacing["xl"], pady=spacing["lg"])
        tk.Label(header, text="Keyboard Shortcuts", bg=colors["bg"], fg=colors["text"],
                 font=fonts["title"]).pack(anchor="w")

        # Shortcuts list in a scrollable frame
        scroll = ModernScrollableFrame(self.window)
        scroll.pack(fill="both", expand=True, padx=spacing["xl"], pady=(0, spacing["xl"]))

        categories = {
            "Global": [
                ("Ctrl+K", "Open Command Palette"),
                ("Ctrl+Shift+L", "Toggle Dark/Light Mode"),
                ("F1", "Show This Help"),
                ("F5", "Refresh Current Page"),
                ("Ctrl+1-6", "Navigate to Main Pages"),
                ("Escape", "Close Dialogs / Clear Search"),
            ],
            "Navigation": [
                ("Tab / Shift+Tab", "Focus Next/Previous Element"),
                ("Arrow Keys", "Navigate Lists & Trees"),
                ("Enter", "Activate Selected Item"),
                ("Space", "Toggle Checkbox / Expand Node"),
            ],
            "Skill Run Tab": [
                ("Ctrl+Enter", "Run Skill"),
                ("Ctrl+Shift+Enter", "Run in Terminal"),
                ("Ctrl+S", "Schedule This Skill"),
                ("Tab", "Switch Between Form/JSON Views"),
            ],
            "Command Palette": [
                ("Type to Search", "Filter Commands"),
                ("Arrow Up/Down", "Navigate Results"),
                ("Enter", "Execute Selected Command"),
                ("Escape", "Close Palette"),
            ],
        }

        for category, shortcuts in categories.items():
            cat_frame = tk.Frame(scroll.inner, bg=colors["bg"])
            cat_frame.pack(fill="x", pady=(spacing["lg"], spacing["sm"]))
            tk.Label(cat_frame, text=category, bg=colors["bg"], fg=colors["text_muted"],
                     font=fonts["ui_bold"]).pack(anchor="w")

            for key, desc in shortcuts:
                row = tk.Frame(cat_frame, bg=colors["bg"])
                row.pack(fill="x", padx=spacing["lg"], pady=spacing["xs"])
                tk.Label(row, text=key, bg=colors["bg"], fg=colors["text"],
                         font=fonts["mono"], width=20, anchor="w").pack(side="left")
                tk.Label(row, text=desc, bg=colors["bg"], fg=colors["text_secondary"],
                         font=fonts["ui"], anchor="w").pack(side="left", fill="x", expand=True)

        # Close button
        btn_frame = tk.Frame(self.window, bg=colors["bg"])
        btn_frame.pack(fill="x", padx=spacing["xl"], pady=spacing["lg"])
        ModernButton(btn_frame, text="Close", style="secondary",
                     command=self.window.destroy).pack(side="right")


# Global shortcut manager
_shortcut_manager: Optional[ShortcutManager] = None


def init_shortcuts(root: tk.Tk) -> ShortcutManager:
    global _shortcut_manager
    _shortcut_manager = ShortcutManager(root)
    return _shortcut_manager


def get_shortcuts() -> Optional[ShortcutManager]:
    return _shortcut_manager