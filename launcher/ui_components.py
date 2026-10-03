"""Modern UI components for Toolshed Launcher."""
import tkinter as tk
from tkinter import ttk
from typing import Callable, Dict, List, Any, Optional
import json

import theme as tm
from theme import get_colors, get_fonts, get_spacing, get_border_radius


class ModernButton(tk.Button):
    """Modern styled button with hover effects."""

    def __init__(self, parent, text="", style="primary", command=None, **kwargs):
        colors = get_colors()
        fonts = get_fonts(tm.os.name == "nt")
        spacing = get_spacing()

        self.style = style
        self._colors = self._get_style_colors(style, colors)

        super().__init__(parent, text=text, command=command,
                         bg=self._colors["bg"], fg=self._colors["fg"],
                         activebackground=self._colors["hover"],
                         activeforeground=self._colors["fg"],
                         relief="flat", bd=0, cursor="hand2",
                         font=fonts["ui"], padx=spacing["lg"], pady=spacing["sm"],
                         **kwargs)

        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)

    def _get_style_colors(self, style, colors):
        if style == "primary":
            return {"bg": colors["primary"], "fg": colors["text_on_primary"], "hover": colors["primary_hover"]}
        elif style == "secondary":
            return {"bg": colors["bg_secondary"], "fg": colors["text"], "hover": colors["bg_tertiary"]}
        elif style == "success":
            return {"bg": colors["success"], "fg": colors["text_on_primary"], "hover": "#166534"}
        elif style == "warning":
            return {"bg": colors["warning"], "fg": colors["text_on_primary"], "hover": "#92400e"}
        elif style == "error":
            return {"bg": colors["error"], "fg": colors["text_on_primary"], "hover": "#991b1b"}
        elif style == "ghost":
            return {"bg": colors["bg_secondary"], "fg": colors["primary"], "hover": colors["primary_subtle"]}
        elif style == "link":
            return {"bg": colors["surface"], "fg": colors["primary"], "hover": colors["primary_subtle"]}
        return {"bg": colors["primary"], "fg": colors["text_on_primary"], "hover": colors["primary_hover"]}

    def _on_enter(self, event):
        self.configure(bg=self._colors["hover"])

    def _on_leave(self, event):
        self.configure(bg=self._colors["bg"])


class ModernCard(tk.Frame):
    """Modern card container with shadow effect."""

    def __init__(self, parent, elevated=False, **kwargs):
        colors = get_colors()
        spacing = get_spacing()

        bg = kwargs.pop("bg", colors["surface"])
        super().__init__(parent, bg=bg, **kwargs)

        self.elevated = elevated
        if elevated:
            self.configure(highlightthickness=1, highlightbackground=colors["surface_border"])
        else:
            self.configure(highlightthickness=0)

        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)

    def _on_enter(self, event):
        if self.elevated:
            colors = get_colors()
            self.configure(highlightbackground=colors["primary"])

    def _on_leave(self, event):
        if self.elevated:
            colors = get_colors()
            self.configure(highlightbackground=colors["surface_border"])


class ModernEntry(tk.Entry):
    """Modern styled entry with focus states."""

    def __init__(self, parent, placeholder="", **kwargs):
        colors = get_colors()
        fonts = get_fonts(tm.os.name == "nt")
        spacing = get_spacing()

        self.placeholder = placeholder
        self._has_focus = False

        super().__init__(parent, bg=colors["surface"], fg=colors["text"],
                         relief="flat", bd=1, highlightthickness=1,
                         highlightbackground=colors["surface_border"],
                         highlightcolor=colors["primary"],
                         insertbackground=colors["primary"],
                         font=fonts["ui"], **kwargs)

        self.bind("<FocusIn>", self._on_focus_in)
        self.bind("<FocusOut>", self._on_focus_out)
        if placeholder:
            self._show_placeholder()

    def _on_focus_in(self, event):
        self._has_focus = True
        if self.get() == self.placeholder:
            self.delete(0, "end")
            colors = get_colors()
            self.configure(fg=colors["text"])

    def _on_focus_out(self, event):
        self._has_focus = False
        if not self.get():
            self._show_placeholder()

    def _show_placeholder(self):
        colors = get_colors()
        self.insert(0, self.placeholder)
        self.configure(fg=colors["text_muted"])

    def get_value(self):
        val = self.get()
        return "" if val == self.placeholder else val


class ModernCombobox(ttk.Combobox):
    """Modern styled combobox."""

    def __init__(self, parent, **kwargs):
        colors = get_colors()
        fonts = get_fonts(tm.os.name == "nt")
        spacing = get_spacing()

        style = ttk.Style()
        style.configure("Modern.TCombobox",
                        fieldbackground=colors["surface"],
                        background=colors["surface"],
                        foreground=colors["text"],
                        bordercolor=colors["surface_border"],
                        lightcolor=colors["surface_border"],
                        darkcolor=colors["surface_border"],
                        arrowcolor=colors["text_muted"],
                        padding=spacing["sm"])

        super().__init__(parent, style="Modern.TCombobox", **kwargs)


class ModernNotebook(ttk.Notebook):
    """Modern styled notebook."""

    def __init__(self, parent, **kwargs):
        colors = get_colors()
        fonts = get_fonts(tm.os.name == "nt")
        spacing = get_spacing()

        style = ttk.Style()
        style.configure("Modern.TNotebook",
                        background=colors["bg"],
                        borderwidth=0)
        style.configure("Modern.TNotebook.Tab",
                        padding=(spacing["lg"], spacing["md"]),
                        font=fonts["ui"],
                        background=colors["bg_secondary"],
                        foreground=colors["text_secondary"])
        style.map("Modern.TNotebook.Tab",
                  background=[("selected", colors["surface"]), ("active", colors["bg_tertiary"])],
                  foreground=[("selected", colors["primary"]), ("active", colors["text"])])

        super().__init__(parent, style="Modern.TNotebook", **kwargs)


class ModernTreeview(ttk.Treeview):
    """Modern styled treeview."""

    def __init__(self, parent, **kwargs):
        colors = get_colors()
        fonts = get_fonts(tm.os.name == "nt")
        spacing = get_spacing()

        style = ttk.Style()
        style.configure("Modern.Treeview",
                        background=colors["surface"],
                        fieldbackground=colors["surface"],
                        foreground=colors["text"],
                        borderwidth=0,
                        rowheight=32,
                        font=fonts["ui"])
        style.configure("Modern.Treeview.Heading",
                        font=fonts["ui_bold"],
                        background=colors["bg_secondary"],
                        foreground=colors["text"],
                        borderwidth=0,
                        padding=(spacing["md"], spacing["sm"]))
        style.map("Modern.Treeview",
                  background=[("selected", colors["primary_light"])],
                  foreground=[("selected", colors["primary"])])

        super().__init__(parent, style="Modern.Treeview", **kwargs)

        self.tag_configure("success", foreground=colors["success"])
        self.tag_configure("warning", foreground=colors["warning"])
        self.tag_configure("error", foreground=colors["error"])
        self.tag_configure("info", foreground=colors["info"])
        self.tag_configure("muted", foreground=colors["text_muted"])


class ModernScrollableFrame(tk.Frame):
    """A scrollable frame with modern styling."""

    def __init__(self, parent, **kwargs):
        colors = get_colors()
        super().__init__(parent, bg=colors["bg"], **kwargs)

        self.canvas = tk.Canvas(self, bg=colors["bg"], highlightthickness=0, bd=0)
        self.scrollbar = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self.scrollbar.set)

        self.scrollbar.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)

        self.inner = tk.Frame(self.canvas, bg=colors["bg"])
        self.canvas_window = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")

        self.inner.bind("<Configure>", self._on_frame_configure)
        self.canvas.bind("<Configure>", self._on_canvas_configure)

        self.canvas.bind_all("<MouseWheel>", self._on_mousewheel)
        self.canvas.bind_all("<Button-4>", self._on_mousewheel)
        self.canvas.bind_all("<Button-5>", self._on_mousewheel)

    def _on_frame_configure(self, event):
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))

    def _on_canvas_configure(self, event):
        self.canvas.itemconfig(self.canvas_window, width=event.width)

    def _on_mousewheel(self, event):
        if event.num == 4 or (hasattr(event, 'delta') and event.delta > 0):
            self.canvas.yview_scroll(-1, "units")
        elif event.num == 5 or (hasattr(event, 'delta') and event.delta < 0):
            self.canvas.yview_scroll(1, "units")


class StatusBadge(tk.Label):
    """Colored status badge."""

    STATUS_COLORS = {
        "running": ("primary", "text_on_primary"),
        "completed": ("success", "text_on_primary"),
        "failed": ("error", "text_on_primary"),
        "pending": ("warning", "text_on_primary"),
        "idle": ("text_muted", "text_on_primary"),
        "ok": ("success", "text_on_primary"),
        "error": ("error", "text_on_primary"),
        "warning": ("warning", "text_on_primary"),
    }

    def __init__(self, parent, status="idle", **kwargs):
        colors = get_colors()
        fonts = get_fonts(tm.os.name == "nt")
        spacing = get_spacing()

        bg_key, fg_key = self.STATUS_COLORS.get(status, ("text_muted", "text_on_primary"))
        super().__init__(parent, text=status.capitalize(),
                         bg=colors[bg_key], fg=colors[fg_key],
                         font=fonts["caption"], padx=spacing["sm"],
                         pady=spacing["xs"], **kwargs)


class Tooltip:
    """Simple tooltip for widgets."""

    def __init__(self, widget, text: str, delay=500):
        self.widget = widget
        self.text = text
        self.delay = delay
        self.tip_window = None
        self.widget.bind("<Enter>", self._schedule_show)
        self.widget.bind("<Leave>", self._hide)
        self.widget.bind("<ButtonPress>", self._hide)

    def _schedule_show(self, event):
        self._hide()
        self.widget.after(self.delay, lambda: self._show(event))

    def _show(self, event):
        if self.tip_window:
            return
        colors = get_colors()
        fonts = get_fonts(tm.os.name == "nt")
        x, y, _, _ = self.widget.bbox("insert") if hasattr(self.widget, 'bbox') else (0, 0, 0, 0)
        x += self.widget.winfo_rootx() + 20
        y += self.widget.winfo_rooty() + 20
        self.tip_window = tw = tk.Toplevel(self.widget)
        tw.wm_overrideredirect(True)
        tw.wm_geometry(f"+{x}+{y}")
        label = tk.Label(tw, text=self.text, bg=colors["text"], fg=colors["bg"],
                         font=fonts["caption"], padx=spacing["md"], pady=spacing["sm"],
                         relief="solid", bd=1)
        label.pack()

    def _hide(self, event=None):
        if self.tip_window:
            self.tip_window.destroy()
            self.tip_window = None


import os
import theme as tm