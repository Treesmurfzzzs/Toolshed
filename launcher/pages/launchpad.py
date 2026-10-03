"""Launchpad Home Screen - The Cognitive Hub (Layer 1).

Large tiles with smooth hover/tap transitions. Each tile is a portal to a major
domain: Agents, Workflows, Projects, Tools, Mindmap.
"""
import tkinter as tk
from tkinter import ttk
from typing import Callable, List, Tuple
import time

from theme import get_colors, get_fonts, get_spacing
from ui_components import ModernCard, ModernButton, ModernScrollableFrame


class LaunchpadTile(ModernCard):
    """A single large launchpad tile with icon, title, description, and hover animation."""
    
    def __init__(self, parent, app, tile_data: dict, on_click: Callable):
        """
        tile_data: {
            "id": "agents",
            "icon": "🤖",
            "title": "Agents",
            "subtitle": "Manage AI agents",
            "description": "Create, configure, and deploy specialized agents with tools and workflows",
            "color": "primary",  # primary, success, warning, info, error
            "count": 12,  # optional: number of items
        }
        on_click: callback(tile_id)
        """
        self.app = app
        self.tile_data = tile_data
        self.on_click = on_click
        self.tile_id = tile_data["id"]
        self._hover = False
        self._animating = False
        self._animation_start = 0
        self._animation_duration = 150  # ms
        
        colors = get_colors()
        fonts = get_fonts(app.os.name == "nt")
        spacing = get_spacing()
        
        # Determine tile color
        color_key = tile_data.get("color", "primary")
        self.tile_colors = {
            "bg": colors["surface"],
            "border": colors["surface_border"],
            "border_hover": colors[color_key],
            "icon": colors[color_key],
            "title": colors["text"],
            "subtitle": colors["text_muted"],
            "description": colors["text_secondary"],
            "count_bg": colors[color_key],
            "count_fg": colors["text_on_primary"],
        }
        
        super().__init__(parent, elevated=True)
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<Button-1>", self._on_click)
        self.bind("<ButtonRelease-1>", self._on_release)
        
        # Make all child widgets also clickable
        for widget in self.winfo_children():
            widget.bind("<Enter>", self._on_enter)
            widget.bind("<Leave>", self._on_leave)
            widget.bind("<Button-1>", self._on_click)
            widget.bind("<ButtonRelease-1>", self._on_release)
        
        self._build_content()
    
    def _build_content(self):
        colors = self.tile_colors
        fonts = get_fonts(self.app.os.name == "nt")
        spacing = get_spacing()
        tile = self.tile_data
        
        # Main content frame
        content = tk.Frame(self, bg=colors["bg"])
        content.pack(fill="both", expand=True, padx=spacing["xl"], pady=spacing["xl"])
        
        # Icon area
        icon_frame = tk.Frame(content, bg=colors["bg"])
        icon_frame.pack(fill="x", pady=(0, spacing["lg"]))
        
        icon_label = tk.Label(
            icon_frame, 
            text=tile["icon"], 
            bg=colors["bg"], 
            fg=colors["icon"],
            font=(fonts["ui"][0], 48)
        )
        icon_label.pack(anchor="w")
        self._icon_label = icon_label
        
        # Title and subtitle
        title_frame = tk.Frame(content, bg=colors["bg"])
        title_frame.pack(fill="x", pady=(0, spacing["md"]))
        
        self._title_label = tk.Label(
            title_frame,
            text=tile["title"],
            bg=colors["bg"],
            fg=colors["title"],
            font=fonts["title"],
            anchor="w"
        )
        self._title_label.pack(anchor="w")
        
        self._subtitle_label = tk.Label(
            title_frame,
            text=tile["subtitle"],
            bg=colors["bg"],
            fg=colors["subtitle"],
            font=fonts["ui"],
            anchor="w"
        )
        self._subtitle_label.pack(anchor="w")
        
        # Description
        self._desc_label = tk.Label(
            content,
            text=tile.get("description", ""),
            bg=colors["bg"],
            fg=colors["description"],
            font=fonts["ui"],
            anchor="w",
            justify="left",
            wraplength=280
        )
        self._desc_label.pack(fill="x", pady=(spacing["md"], 0))
        
        # Bottom bar with count/chevron
        bottom = tk.Frame(content, bg=colors["bg"])
        bottom.pack(fill="x", side="bottom", pady=(spacing["lg"], 0))
        
        if "count" in tile and tile["count"] > 0:
            count_badge = tk.Frame(bottom, bg=colors["count_bg"])
            count_badge.pack(side="left", padx=spacing["sm"])
            tk.Label(
                count_badge,
                text=str(tile["count"]),
                bg=colors["count_bg"],
                fg=colors["count_fg"],
                font=fonts["ui_bold"],
                padx=spacing["md"],
                pady=spacing["xs"]
            ).pack()
        
        # Chevron indicator
        chevron = tk.Label(
            bottom,
            text="→",
            bg=colors["bg"],
            fg=colors["icon"],
            font=(fonts["ui"][0], 20)
        )
        chevron.pack(side="right")
        self._chevron = chevron
    
    def _on_enter(self, event):
        if self._animating:
            return
        self._hover = True
        self._animate_hover(True)
    
    def _on_leave(self, event):
        if self._animating:
            return
        self._hover = False
        self._animate_hover(False)
    
    def _animate_hover(self, entering: bool):
        """Animate border color, slight scale, and chevron movement."""
        self._animating = True
        colors = self.tile_colors
        start_time = time.time()
        
        start_border = colors["border"] if not entering else colors["border_hover"]
        end_border = colors["border_hover"] if entering else colors["border"]
        start_chevron_x = 0
        end_chevron_x = 8 if entering else 0
        
        def animate():
            elapsed = (time.time() - start_time) * 1000
            progress = min(elapsed / self._animation_duration, 1.0)
            
            # Ease-out cubic
            eased = 1 - (1 - progress) ** 3
            
            # Interpolate border color (simplified - just swap at midpoint)
            if progress > 0.5:
                self.configure(highlightbackground=end_border)
            
            # Move chevron
            if hasattr(self, '_chevron'):
                current_x = int(start_chevron_x + (end_chevron_x - start_chevron_x) * eased)
                # We can't easily move with pack, so just update at end
            
            if progress < 1.0:
                self.after(16, animate)
            else:
                self.configure(highlightbackground=end_border)
                if hasattr(self, '_chevron') and entering:
                    self._chevron.configure(text="→  ")
                elif hasattr(self, '_chevron'):
                    self._chevron.configure(text="→")
                self._animating = False
        
        animate()
    
    def _on_click(self, event):
        self.configure(relief="sunken")
    
    def _on_release(self, event):
        self.configure(relief="raised")
        if self.on_click:
            self.on_click(self.tile_id)


class LaunchpadDashboard:
    """Home Layer: The Cognitive Hub - Large tiles with smooth transitions."""
    
    TILES = [
        {
            "id": "agents",
            "icon": "🤖",
            "title": "Agents",
            "subtitle": "AI Agent Manager",
            "description": "Create, configure, and deploy specialized agents with tools, workflows, and memory",
            "color": "primary",
            "count_key": "agent_count",
        },
        {
            "id": "workflows",
            "icon": "🔄",
            "title": "Workflows",
            "subtitle": "Visual Pipeline Builder",
            "description": "Design agent workflows with drag-and-drop nodes: agents, skills, transforms, conditions",
            "color": "success",
            "count_key": "workflow_count",
        },
        {
            "id": "projects",
            "icon": "📁",
            "title": "Projects",
            "subtitle": "Organize Workspaces",
            "description": "Link agents, workflows, documents, and tasks into cohesive project containers",
            "color": "warning",
            "count_key": "project_count",
        },
        {
            "id": "skills",
            "icon": "🛠️",
            "title": "Tools & Skills",
            "subtitle": "System Capabilities",
            "description": "Browse and run 29+ skills: filesystem, remote, VM, cluster, safety, and more",
            "color": "info",
            "count_key": "skill_count",
        },
        {
            "id": "mindmap",
            "icon": "🧠",
            "title": "Mindmap",
            "subtitle": "Cognitive Graph",
            "description": "Visualize relationships between agents, workflows, projects, and tools",
            "color": "error",
            "count_key": None,
        },
    ]
    
    def __init__(self, app, on_tile_click: Callable[[str], None]):
        self.app = app
        self.on_tile_click = on_tile_click
        self.colors = get_colors()
        self.fonts = get_fonts(app.os.name == "nt")
        self.spacing = get_spacing()
        self.tiles: List[LaunchpadTile] = []
        self._tile_frames = {}  # For animated transitions
    
    def build(self):
        """Build the launchpad into app.main."""
        # Clear main area
        for w in self.app.main.winfo_children():
            w.destroy()
        
        # Header
        header = tk.Frame(self.app.main, bg=self.colors["bg"])
        header.pack(fill="x", padx=self.spacing["xl"], pady=(self.spacing["xl"], self.spacing["md"]))
        
        # Title with animated accent
        title_frame = tk.Frame(header, bg=self.colors["bg"])
        title_frame.pack(side="left")
        
        tk.Label(
            title_frame,
            text="Toolshed",
            bg=self.colors["bg"],
            fg=self.colors["text"],
            font=self.fonts["title"]
        ).pack(anchor="w")
        
        tk.Label(
            title_frame,
            text="Your cognitive control center",
            bg=self.colors["bg"],
            fg=self.colors["text_muted"],
            font=self.fonts["subtitle"]
        ).pack(anchor="w", pady=(self.spacing["xs"], 0))
        
        # System status indicator (right side)
        status_frame = tk.Frame(header, bg=self.colors["bg"])
        status_frame.pack(side="right")
        
        self._build_status_indicators(status_frame)
        
        # Tile grid area with scroll
        grid_container = ModernScrollableFrame(self.app.main)
        grid_container.pack(fill="both", expand=True, padx=self.spacing["xl"], pady=(0, self.spacing["xl"]))
        
        # Configure grid (2 columns on wide, 1 on narrow)
        self._setup_grid(grid_container.inner)
        
        # Build tiles
        self._build_tiles(grid_container.inner)
        
        # Initial animation - staggered tile entrance
        self._animate_entrance()
    
    def _build_status_indicators(self, parent):
        """Build small status pills in header."""
        colors = self.colors
        fonts = self.fonts
        spacing = self.spacing
        
        # Quick stats
        stats = [
            ("Agents", len([n for n, s in self.app.skills.items() if s["category"] == "local"]), colors["primary"]),
            ("Skills", len(self.app.skills), colors["info"]),
            ("Deployed", self.app.deploy.deployed_count() if hasattr(self.app, 'deploy') else 0, colors["success"]),
        ]
        
        for label, value, color in stats:
            pill = tk.Frame(parent, bg=color, padx=spacing["md"], pady=spacing["xs"])
            pill.pack(side="left", padx=spacing["sm"])
            tk.Label(pill, text=f"{value}", bg=color, fg=colors["text_on_primary"], 
                     font=fonts["ui_bold"]).pack(side="left")
            tk.Label(pill, text=f" {label}", bg=color, fg=colors["text_on_primary"], 
                     font=fonts["caption"]).pack(side="left")
    
    def _setup_grid(self, parent):
        """Setup responsive grid - 2 columns if wide enough."""
        parent.columnconfigure(0, weight=1)
        parent.columnconfigure(1, weight=1)
        for i in range(3):
            parent.rowconfigure(i, weight=1)
    
    def _build_tiles(self, parent):
        """Create and place tiles in grid."""
        for i, tile_data in enumerate(self.TILES):
            row, col = divmod(i, 2)
            
            # Get dynamic count
            count = 0
            if tile_data.get("count_key") == "skill_count":
                count = len(self.app.skills)
            elif tile_data.get("count_key") == "agent_count":
                # Count local skills as proxy
                count = len([n for n, s in self.app.skills.items() if s["category"] == "local"])
            
            tile_info = {**tile_data, "count": count}
            
            tile = LaunchpadTile(
                parent,
                self.app,
                tile_info,
                on_click=self._on_tile_click
            )
            tile.grid(row=row, column=col, sticky="nsew", 
                     padx=self.spacing["md"], pady=self.spacing["md"])
            
            self.tiles.append(tile)
            self._tile_frames[tile_data["id"]] = tile
    
    def _animate_entrance(self):
        """Staggered fade-in animation for tiles."""
        for i, tile in enumerate(self.tiles):
            # Start invisible
            tile.configure(highlightthickness=0)
            tile.winfo_children()[0].configure(highlightthickness=0) if tile.winfo_children() else None
            
            def animate_tile(t=tile, delay=i * 80):
                t.after(delay, lambda: self._fade_in_tile(t))
            
            animate_tile()
    
    def _fade_in_tile(self, tile):
        """Fade in a single tile with slide-up."""
        # Simple implementation - just ensure visible
        tile.grid()
    
    def _on_tile_click(self, tile_id: str):
        """Handle tile click - navigate with smooth transition."""
        # Page transition
        self.app._navigate_to_page(tile_id)
        
        # Callback for any external handlers
        if self.on_tile_click:
            self.on_tile_click(tile_id)


def build(app):
    """Entry point for launcher page system."""
    from theme import get_colors, get_fonts, get_spacing
    from ui_components import ModernScrollableFrame
    
    # Store transition function on app
    app._navigate_to_page = lambda page_id: _navigate_with_transition(app, page_id)
    
    launchpad = LaunchpadDashboard(app, on_tile_click=lambda _: None)
    launchpad.build()


def _navigate_with_transition(app, page_id: str):
    """Smooth page transition: fade out → swap → fade in."""
    colors = get_colors()
    
    def fade_out(callback):
        """Fade out current page content."""
        content = app.main
        alpha = 1.0
        def step():
            nonlocal alpha
            alpha -= 0.1
            if alpha > 0:
                # Tkinter doesn't support alpha on frames, use a different approach
                # Just clear and fade in
                callback()
            else:
                content.after(16, step)
        step()
    
    def fade_in():
        """Fade in new page (simplified)."""
        pass
    
    # Navigate using existing goto
    app.goto(page_id)


# Re-export for tests
__all__ = ["LaunchpadDashboard", "LaunchpadTile", "build"]