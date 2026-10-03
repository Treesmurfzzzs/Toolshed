"""Modern navigation sidebar for Toolshed Launcher."""
import os
import tkinter as tk
from tkinter import ttk
from typing import Callable, Dict, List, Optional, Any
import difflib

import theme as tm
from theme import get_colors, get_fonts, get_spacing


class NavItem:
    """A single navigation item."""

    def __init__(self, iid: str, label: str, icon: str = "",
                 parent: str = "", children: List['NavItem'] = None,
                 build: Callable = None, badge: str = "", open: bool = False):
        self.iid = iid
        self.label = label
        self.icon = icon
        self.parent = parent
        self.children = children or []
        self.build = build
        self.badge = badge
        self.expanded = open or parent == ""  # Top-level expanded by default
        self.selected = False


class ModernSidebar(tk.Frame):
    """Modern collapsible sidebar with tabs and search."""

    def __init__(self, parent, app, on_select: Callable[[str], None],
                 on_toggle_theme: Callable = None):
        self.app = app
        self.on_select = on_select
        self.on_toggle_theme = on_toggle_theme
        self.items: Dict[str, NavItem] = {}
        self.visible_items: List[NavItem] = []
        self.search_var = tk.StringVar()
        self.search_mode = False

        colors = get_colors()
        fonts = get_fonts(os.name == "nt")
        spacing = get_spacing()

        super().__init__(parent, bg=colors["sidebar_bg"], width=280)
        self.pack_propagate(False)

        self._build_header(colors, fonts, spacing)
        self._build_search(colors, fonts, spacing)
        self._build_nav_tree(colors, fonts, spacing)
        self._build_footer(colors, fonts, spacing)

        self.bind("<Configure>", self._on_resize)

    def _build_header(self, colors, fonts, spacing):
        header = tk.Frame(self, bg=colors["sidebar_bg"], height=80)
        header.pack(fill="x", padx=spacing["lg"], pady=(spacing["lg"], spacing["md"]))
        header.pack_propagate(False)

        # Logo/Title
        title_frame = tk.Frame(header, bg=colors["sidebar_bg"])
        title_frame.pack(fill="x")

        tk.Label(title_frame, text="🔧", bg=colors["sidebar_bg"],
                 fg=colors["sidebar_fg"], font=(fonts["ui"][0], 24)).pack(side="left")
        tk.Label(title_frame, text="Toolshed", bg=colors["sidebar_bg"],
                 fg="#ffffff", font=fonts["title"]).pack(side="left", padx=(spacing["sm"], 0))

        # User badge
        user_frame = tk.Frame(header, bg=colors["sidebar_bg"])
        user_frame.pack(fill="x", pady=(spacing["sm"], 0))
        tk.Label(user_frame, text=f"@{self.app.actor}", bg=colors["sidebar_bg"],
                 fg=colors["sidebar_muted"], font=fonts["caption"]).pack(side="left")

    def _build_search(self, colors, fonts, spacing):
        self.search_frame = tk.Frame(self, bg=colors["sidebar_bg"])
        self.search_frame.pack(fill="x", padx=spacing["md"], pady=(0, spacing["md"]))

        search_container = tk.Frame(self.search_frame, bg=colors["sidebar_hover"])
        search_container.pack(fill="x")

        self.search_icon = tk.Label(search_container, text="🔍", bg=colors["sidebar_hover"],
                                    fg=colors["sidebar_muted"], font=fonts["ui"])
        self.search_icon.pack(side="left", padx=(spacing["md"], spacing["sm"]))

        self.search_entry = tk.Entry(search_container, textvariable=self.search_var,
                                     bg=colors["sidebar_hover"], fg=colors["sidebar_fg"],
                                     relief="flat", font=fonts["ui"], insertbackground=colors["sidebar_fg"])
        self.search_entry.pack(side="left", fill="x", expand=True, padx=(0, spacing["md"]), pady=spacing["sm"])
        self.search_entry.bind("<KeyRelease>", self._on_search)
        self.search_entry.bind("<FocusIn>", self._on_search_focus)
        self.search_entry.bind("<FocusOut>", self._on_search_blur)
        self.search_entry.bind("<Escape>", lambda e: self._clear_search())

        self.clear_btn = tk.Label(search_container, text="✕", bg=colors["sidebar_hover"],
                                  fg=colors["sidebar_muted"], font=fonts["ui"], cursor="hand2")
        self.clear_btn.pack(side="right", padx=spacing["md"])
        self.clear_btn.bind("<Button-1>", lambda e: self._clear_search())
        self.clear_btn.pack_forget()  # Hidden initially

        tk.Label(self.search_frame, text="Search skills, pages...", bg=colors["sidebar_bg"],
                 fg=colors["sidebar_muted"], font=fonts["caption"]).pack(anchor="w", padx=spacing["md"])

    def _build_nav_tree(self, colors, fonts, spacing):
        # Canvas for smooth scrolling
        self.canvas = tk.Canvas(self, bg=colors["sidebar_bg"], highlightthickness=0,
                                bd=0, yscrollincrement=1)
        self.scrollbar = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self.scrollbar.set)

        self.scrollbar.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)

        self.nav_frame = tk.Frame(self.canvas, bg=colors["sidebar_bg"])
        self.canvas_window = self.canvas.create_window((0, 0), window=self.nav_frame, anchor="nw")

        self.nav_frame.bind("<Configure>", self._on_frame_configure)
        self.canvas.bind("<Configure>", self._on_canvas_configure)

        # Bind mousewheel
        self.canvas.bind_all("<MouseWheel>", self._on_mousewheel)
        self.canvas.bind_all("<Button-4>", self._on_mousewheel)
        self.canvas.bind_all("<Button-5>", self._on_mousewheel)

    def _build_footer(self, colors, fonts, spacing):
        footer = tk.Frame(self, bg=colors["sidebar_bg"])
        footer.pack(fill="x", side="bottom", padx=spacing["md"], pady=spacing["md"])

        # Theme toggle
        if self.on_toggle_theme:
            theme_btn = tk.Button(footer, text="🌙 Dark" if tm.get_theme().current_mode == "light" else "☀️ Light",
                                  bg=colors["sidebar_hover"], fg=colors["sidebar_fg"],
                                  relief="flat", font=fonts["ui"], cursor="hand2",
                                  command=self.on_toggle_theme)
            theme_btn.pack(fill="x", ipady=spacing["sm"])

        # Version
        tk.Label(footer, text="Toolshed v0.9.0", bg=colors["sidebar_bg"],
                 fg=colors["sidebar_muted"], font=fonts["caption"]).pack(anchor="e")

    def _on_frame_configure(self, event):
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))

    def _on_canvas_configure(self, event):
        self.canvas.itemconfig(self.canvas_window, width=event.width)

    def _on_mousewheel(self, event):
        if event.num == 4 or (hasattr(event, 'delta') and event.delta > 0):
            self.canvas.yview_scroll(-1, "units")
        elif event.num == 5 or (hasattr(event, 'delta') and event.delta < 0):
            self.canvas.yview_scroll(1, "units")

    def _on_resize(self, event):
        self.canvas.itemconfig(self.canvas_window, width=event.width)

    def _on_search(self, event=None):
        query = self.search_var.get().strip().lower()
        if query:
            self.search_mode = True
            self.clear_btn.pack(side="right", padx=spacing["md"])
            self._filter_items(query)
        else:
            self.search_mode = False
            self.clear_btn.pack_forget()
            self._restore_full_tree()

    def _on_search_focus(self, event):
        self.search_frame.configure(bg=tm.get_colors()["sidebar_hover"])

    def _on_search_blur(self, event):
        if not self.search_var.get().strip():
            self.search_frame.configure(bg=tm.get_colors()["sidebar_bg"])

    def _clear_search(self):
        self.search_var.set("")
        self.search_mode = False
        self.clear_btn.pack_forget()
        self._restore_full_tree()
        self.search_entry.focus_set()

    def _filter_items(self, query: str):
        # Clear current tree
        for widget in self.nav_frame.winfo_children():
            widget.destroy()

        # Find matching items with fuzzy search
        matches = self._fuzzy_search(query)
        
        if not matches:
            empty = tk.Label(self.nav_frame, text="No matches found",
                             bg=tm.get_colors()["sidebar_bg"], fg=tm.get_colors()["sidebar_muted"],
                             font=tm.get_fonts(os.name == "nt")["ui"])
            empty.pack(pady=tm.get_spacing()["xl"])
            return

        # Show matches as flat list with scores
        for item, score in matches:
            self._create_item_widget(item, level=0, is_search_result=True)
            # Add score indicator
            if hasattr(item, '_widget') and item._widget:
                score_label = tk.Label(item._widget, text=f"{int(score*100)}%", 
                                       bg=tm.get_colors()["sidebar_selected"], 
                                       fg=tm.get_colors()["sidebar_selected_fg"],
                                       font=tm.get_fonts(os.name == "nt")["caption"])
                score_label.pack(side="right", padx=tm.get_spacing()["sm"])

    def _fuzzy_search(self, query: str) -> List[tuple]:
        """Perform fuzzy search on navigation items."""
        if not query:
            return [(item, 1.0) for item in self.items.values()]
        
        query = query.lower().strip()
        results = []
        
        for item in self.items.values():
            score = 0.0
            
            # Exact match in label (highest score)
            if query == item.label.lower():
                score = 1.0
            elif query in item.label.lower():
                score = 0.9
            # Exact match in iid
            elif query == item.iid.lower():
                score = 0.85
            elif query in item.iid.lower():
                score = 0.75
            # Check purpose/description if available
            elif hasattr(item, 'build') and item.build:
                # Can't easily access purpose here, skip
                pass
            else:
                # Fuzzy match using difflib
                label_ratio = difflib.SequenceMatcher(None, query, item.label.lower()).ratio()
                iid_ratio = difflib.SequenceMatcher(None, query, item.iid.lower()).ratio()
                score = max(label_ratio, iid_ratio) * 0.6
            
            # Boost score for skills
            if item.iid.startswith("skill:"):
                score *= 1.1
            
            if score > 0.3:  # Minimum threshold
                results.append((item, min(score, 1.0)))
        
        # Sort by score descending
        results.sort(key=lambda x: x[1], reverse=True)
        return results[:50]  # Limit results

    def _restore_full_tree(self):
        for widget in self.nav_frame.winfo_children():
            widget.destroy()
        self._build_tree()

    def set_items(self, items: List[NavItem]):
        self.items = {item.iid: item for item in items}
        self._build_tree()

    def _build_tree(self):
        for widget in self.nav_frame.winfo_children():
            widget.destroy()

        # Build top-level items (no parent)
        top_level = [item for item in self.items.values() if not item.parent]
        for item in top_level:
            self._create_item_widget(item, level=0)
            if item.expanded:
                self._render_children(item, level=1)

    def _render_children(self, parent_item: NavItem, level: int):
        for child in parent_item.children:
            self._create_item_widget(child, level=level)
            if child.expanded and child.children:
                self._render_children(child, level + 1)

    def _create_item_widget(self, item: NavItem, level: int, is_search_result: bool = False):
        colors = get_colors()
        fonts = get_fonts(os.name == "nt")
        spacing = get_spacing()

        indent = spacing["xl"] + level * spacing["lg"]
        item_height = 36

        frame = tk.Frame(self.nav_frame, bg=colors["sidebar_bg"], cursor="hand2")
        frame.pack(fill="x", padx=(indent, spacing["md"]), pady=1)

        # Selection highlight
        if item.selected or (is_search_result and item.iid == getattr(self, '_last_selected', None)):
            frame.configure(bg=colors["sidebar_selected"])
            bg_color = colors["sidebar_selected"]
            fg_color = colors["sidebar_selected_fg"]
        else:
            bg_color = colors["sidebar_bg"]
            fg_color = colors["sidebar_fg"]

        frame.configure(bg=bg_color)

        # Expand/collapse indicator for items with children
        if item.children and not is_search_result:
            indicator = "▼" if item.expanded else "▶"
            exp_btn = tk.Label(frame, text=indicator, bg=bg_color, fg=fg_color,
                               font=fonts["caption"], width=2)
            exp_btn.pack(side="left")
            exp_btn.bind("<Button-1>", lambda e, i=item: self._toggle_expand(i))

        # Icon
        if item.icon:
            tk.Label(frame, text=item.icon, bg=bg_color, fg=fg_color,
                     font=fonts["ui"]).pack(side="left", padx=(spacing["sm"], 0))

        # Label
        label = tk.Label(frame, text=item.label, bg=bg_color, fg=fg_color,
                         font=fonts["ui"], anchor="w")
        label.pack(side="left", fill="x", expand=True, padx=spacing["sm"])

        # Badge
        if item.badge:
            badge = tk.Label(frame, text=item.badge, bg=colors["primary"],
                             fg=colors["text_on_primary"], font=fonts["caption"],
                             padx=spacing["sm"])
            badge.pack(side="right", padx=spacing["sm"])

        # Bind clicks
        for widget in [frame, label]:
            widget.bind("<Button-1>", lambda e, i=item: self._select_item(i))
            widget.bind("<Enter>", lambda e, f=frame: self._on_hover(f, True))
            widget.bind("<Leave>", lambda e, f=frame: self._on_hover(f, False))

        item._widget = frame

    def _toggle_expand(self, item: NavItem):
        item.expanded = not item.expanded
        self._rebuild_tree()

    def _select_item(self, item: NavItem):
        # Clear previous selection
        for i in self.items.values():
            i.selected = False
            if hasattr(i, '_widget') and i._widget:
                i._widget.configure(bg=get_colors()["sidebar_bg"])
                for child in i._widget.winfo_children():
                    child.configure(bg=get_colors()["sidebar_bg"])

        item.selected = True
        self._last_selected = item.iid

        if hasattr(item, '_widget') and item._widget:
            item._widget.configure(bg=get_colors()["sidebar_selected"])
            for child in item._widget.winfo_children():
                child.configure(bg=get_colors()["sidebar_selected"],
                                fg=get_colors()["sidebar_selected_fg"])

        self.on_select(item.iid)

    def _on_hover(self, frame, entering):
        colors = get_colors()
        if not getattr(frame, '_selected', False):
            if entering:
                frame.configure(bg=colors["sidebar_hover"])
                for child in frame.winfo_children():
                    if isinstance(child, tk.Label) and child.cget("text") not in ("▶", "▼"):
                        child.configure(bg=colors["sidebar_hover"])
            else:
                frame.configure(bg=colors["sidebar_bg"])
                for child in frame.winfo_children():
                    if isinstance(child, tk.Label) and child.cget("text") not in ("▶", "▼"):
                        child.configure(bg=colors["sidebar_bg"])

    def _rebuild_tree(self):
        if self.search_mode:
            self._filter_items(self.search_var.get().strip().lower())
        else:
            self._build_tree()

    def select(self, iid: str):
        """Programmatically select an item."""
        if iid in self.items:
            self._select_item(self.items[iid])

    def update_badge(self, iid: str, badge: str):
        """Update badge on an item."""
        if iid in self.items:
            self.items[iid].badge = badge
            self._rebuild_tree()

    # ---- ttk.Treeview compatibility methods for tests ----
    
    def exists(self, iid: str) -> bool:
        """Check if item exists (Treeview compatibility)."""
        return iid in self.items
    
    def parent(self, iid: str) -> str:
        """Get parent of item (Treeview compatibility)."""
        item = self.items.get(iid)
        return item.parent if item else ""
    
    def selection(self) -> tuple:
        """Get selected items (Treeview compatibility)."""
        selected = [iid for iid, item in self.items.items() if item.selected]
        return tuple(selected)
    
    def selection_set(self, iid: str):
        """Set selection (Treeview compatibility)."""
        self.select(iid)
    
    def selection_remove(self, iid: str):
        """Remove selection (Treeview compatibility)."""
        if iid in self.items:
            self.items[iid].selected = False
            if hasattr(self.items[iid], '_widget') and self.items[iid]._widget:
                self.items[iid]._widget.configure(bg=get_colors()["sidebar_bg"])
                for child in self.items[iid]._widget.winfo_children():
                    child.configure(bg=get_colors()["sidebar_bg"])
    
    def get_children(self, parent: str = "") -> tuple:
        """Get children of item (Treeview compatibility)."""
        if not parent:
            # Return top-level items
            return tuple(iid for iid, item in self.items.items() if not item.parent)
        item = self.items.get(parent)
        if item:
            return tuple(child.iid for child in item.children)
        return ()
    
    def item(self, iid: str, option: str = None):
        """Get item properties (Treeview compatibility)."""
        item = self.items.get(iid)
        if not item:
            return {}
        if option == "text":
            return item.label
        if option == "open":
            return item.expanded
        return {"text": item.label, "open": item.expanded}
    
    def see(self, iid: str):
        """Scroll to item (Treeview compatibility)."""
        # Not implemented for modern sidebar
        pass
    
    def index(self, iid: str) -> int:
        """Get index of item among siblings (Treeview compatibility)."""
        item = self.items.get(iid)
        if not item or not item.parent:
            # Top-level item
            top_level = [i for i, it in self.items.items() if not it.parent]
            return top_level.index(iid) if iid in top_level else 0
        parent = self.items.get(item.parent)
        if parent:
            return [c.iid for c in parent.children].index(iid)
        return 0
    
    def bind(self, event, callback):
        """Bind event (Treeview compatibility)."""
        # For <<TreeviewSelect>>, bind to selection change
        if event == "<<TreeviewSelect>>":
            self.on_select = callback
        # Other events not supported