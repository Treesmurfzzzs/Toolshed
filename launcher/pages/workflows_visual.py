"""Workflows Visual Builder Page - Node-based pipeline editor."""
import tkinter as tk
from tkinter import ttk, messagebox
from typing import List, Dict, Any

from theme import get_colors, get_fonts, get_spacing
from ui_components import ModernCard, ModernButton, ModernScrollableFrame
import toolshed_runtime as rt


class WorkflowNode:
    """A draggable node in the pipeline canvas."""
    
    NODE_TYPES = {
        "agent": {"color": "#3b82f6", "icon": "🤖", "label": "Agent"},
        "skill": {"color": "#10b981", "icon": "⚙️", "label": "Skill"},
        "transform": {"color": "#f59e0b", "icon": "🔄", "label": "Transform"},
        "condition": {"color": "#ef4444", "icon": "🔀", "label": "Condition"},
        "parallel": {"color": "#8b5cf6", "icon": "⚡", "label": "Parallel"},
    }
    
    def __init__(self, canvas, x, y, node_type="skill", data=None):
        self.canvas = canvas
        self.node_type = node_type
        self.data = data or {}
        self.node_info = self.NODE_TYPES.get(node_type, self.NODE_TYPES["skill"])
        self.connections: List[tuple] = []  # (other_node, output_port, input_port)
        self.selected = False
        
        self.width = 180
        self.height = 100
        self.x = x
        self.y = y
        
        self._create_visual()
        self._bind_events()
    
    def _create_visual(self):
        """Create the node visual on canvas."""
        c = self.canvas
        info = self.node_info
        
        # Main rect
        self.rect = c.create_rectangle(
            self.x, self.y, self.x + self.width, self.y + self.height,
            fill=info["color"], outline="", width=2,
            tags=("node", self.data.get("id", "node"))
        )
        
        # Header bar
        self.header = c.create_rectangle(
            self.x, self.y, self.x + self.width, self.y + 30,
            fill=self._darken(info["color"]), outline="",
            tags=("node", "header")
        )
        
        # Icon and label
        c.create_text(
            self.x + 12, self.y + 15,
            text=f"{info['icon']} {info['label']}",
            fill="white", font=("Segoe UI", 10, "bold"),
            anchor="w", tags=("node", "label")
        )
        
        # Node name
        name = self.data.get("name", "New Node")
        self.name_text = c.create_text(
            self.x + 12, self.y + 55,
            text=name, fill="white", font=("Segoe UI", 9),
            anchor="w", tags=("node", "name")
        )
        
        # Ports
        self.input_port = c.create_oval(
            self.x - 6, self.y + self.height // 2 - 6,
            self.x + 6, self.y + self.height // 2 + 6,
            fill="#94a3b8", outline="white", width=2,
            tags=("node", "port", "input")
        )
        self.output_port = c.create_oval(
            self.x + self.width - 6, self.y + self.height // 2 - 6,
            self.x + self.width + 6, self.y + self.height // 2 + 6,
            fill="#94a3b8", outline="white", width=2,
            tags=("node", "port", "output")
        )
    
    def _darken(self, hex_color):
        """Darken a hex color."""
        hex_color = hex_color.lstrip('#')
        r, g, b = tuple(int(hex_color[i:i+2], 16) for i in (0, 2, 4))
        r, g, b = int(r * 0.7), int(g * 0.7), int(b * 0.7)
        return f"#{r:02x}{g:02x}{b:02x}"
    
    def _bind_events(self):
        tags = ("node", "header", "label", "name")
        for tag in tags:
            self.canvas.tag_bind(tag, "<ButtonPress-1>", self._on_drag_start)
            self.canvas.tag_bind(tag, "<B1-Motion>", self._on_drag)
            self.canvas.tag_bind(tag, "<ButtonRelease-1>", self._on_drag_end)
            self.canvas.tag_bind(tag, "<Button-1>", self._on_click)
        
        # Port connections
        self.canvas.tag_bind("output", "<ButtonPress-1>", self._start_connection)
        self.canvas.tag_bind("input", "<ButtonRelease-1>", self._end_connection)
    
    def _on_drag_start(self, event):
        self._drag_start_x = event.x
        self._drag_start_y = event.y
    
    def _on_drag(self, event):
        dx = event.x - self._drag_start_x
        dy = event.y - self._drag_start_y
        self.move(dx, dy)
    
    def _on_drag_end(self, event):
        pass
    
    def _on_click(self, event):
        # Toggle selection
        pass
    
    def _start_connection(self, event):
        # Start drawing connection line
        pass
    
    def _end_connection(self, event):
        # Complete connection to another node
        pass
    
    def move(self, dx, dy):
        """Move node and all its visual elements."""
        self.x += dx
        self.y += dy
        for item in self.canvas.find_withtag(self.data.get("id", "node")):
            self.canvas.move(item, dx, dy)


class PipelineCanvas(tk.Canvas):
    """Canvas for the pipeline editor with pan/zoom."""
    
    def __init__(self, parent, **kwargs):
        colors = get_colors()
        super().__init__(parent, bg=colors["code_bg"], highlightthickness=0, **kwargs)
        
        self.nodes: List[WorkflowNode] = []
        self.connections: List[tuple] = []
        
        # Pan/zoom
        self.bind("<ButtonPress-2>", self._pan_start)
        self.bind("<B2-Motion>", self._pan)
        self.bind("<MouseWheel>", self._zoom)
        self.bind("<Button-4>", self._zoom)
        self.bind("<Button-5>", self._zoom)
        
        self._pan_start_x = 0
        self._pan_start_y = 0
        self._scale = 1.0
    
    def _pan_start(self, event):
        self._pan_start_x = event.x
        self._pan_start_y = event.y
        self.config(cursor="fleur")
    
    def _pan(self, event):
        dx = event.x - self._pan_start_x
        dy = event.y - self._pan_start_y
        self.move("all", dx, dy)
        self._pan_start_x = event.x
        self._pan_start_y = event.y
    
    def _zoom(self, event):
        if event.num == 4 or event.delta > 0:
            factor = 1.1
        else:
            factor = 0.9
        self._scale *= factor
        self.scale("all", event.x, event.y, factor, factor)
    
    def add_node(self, node_type="skill", x=100, y=100, data=None):
        """Add a new node to the canvas."""
        node = WorkflowNode(self, x, y, node_type, data)
        self.nodes.append(node)
        return node


class WorkflowsVisualPage:
    """Visual pipeline builder page."""
    
    def __init__(self, app):
        self.app = app
        self.colors = get_colors()
        self.fonts = get_fonts(app.os.name == "nt")
        self.spacing = get_spacing()
    
    def build(self):
        # Clear main
        for w in self.app.main.winfo_children():
            w.destroy()
        
        colors = self.colors
        fonts = self.fonts
        spacing = self.spacing
        
        # Main layout: toolbar + canvas + sidebar
        main_frame = tk.Frame(self.app.main, bg=colors["bg"])
        main_frame.pack(fill="both", expand=True)
        
        # Toolbar
        toolbar = tk.Frame(main_frame, bg=colors["surface"], height=50)
        toolbar.pack(fill="x", side="top")
        toolbar.pack_propagate(False)
        
        # Title
        tk.Label(toolbar, text="Workflow Builder", bg=colors["surface"], fg=colors["text"],
                 font=fonts["title"]).pack(side="left", padx=spacing["xl"], pady=spacing["md"])
        
        # Node palette
        palette_frame = tk.Frame(toolbar, bg=colors["surface"])
        palette_frame.pack(side="left", padx=spacing["xl"])
        
        tk.Label(palette_frame, text="Nodes:", bg=colors["surface"], fg=colors["text_muted"],
                 font=fonts["caption"]).pack(side="left", padx=(0, spacing["sm"]))
        
        for node_type, info in WorkflowNode.NODE_TYPES.items():
            btn = tk.Button(palette_frame, text=f"{info['icon']} {info['label']}",
                           bg=info["color"], fg="white", relief="flat",
                           font=("Segoe UI", 9, "bold"), padx=spacing["md"], pady=spacing["xs"],
                           cursor="hand2",
                           command=lambda t=node_type: self._add_node(t))
            btn.pack(side="left", padx=spacing["xs"])
        
        # Actions
        actions_frame = tk.Frame(toolbar, bg=colors["surface"])
        actions_frame.pack(side="right", padx=spacing["xl"])
        
        ModernButton(actions_frame, text="Save", style="primary",
                     command=self._save_workflow).pack(side="left", padx=spacing["sm"])
        ModernButton(actions_frame, text="Run", style="success",
                     command=self._run_workflow).pack(side="left", padx=spacing["sm"])
        ModernButton(actions_frame, text="Export", style="ghost",
                     command=self._export_workflow).pack(side="left", padx=spacing["sm"])
        
        # Main content area
        content = tk.Frame(main_frame, bg=colors["bg"])
        content.pack(fill="both", expand=True)
        
        # Left: Canvas
        canvas_frame = tk.Frame(content, bg=colors["bg"])
        canvas_frame.pack(side="left", fill="both", expand=True, padx=spacing["md"], pady=spacing["md"])
        
        self.canvas = PipelineCanvas(canvas_frame)
        self.canvas.pack(fill="both", expand=True)
        
        # Add some example nodes
        self.canvas.add_node("agent", 100, 100, {"id": "agent-1", "name": "Researcher"})
        self.canvas.add_node("skill", 400, 100, {"id": "skill-1", "name": "web_search"})
        self.canvas.add_node("transform", 250, 300, {"id": "transform-1", "name": "Summarize"})
        
        # Right sidebar: Node properties / workflow list
        sidebar = tk.Frame(content, bg=colors["surface"], width=300)
        sidebar.pack(side="right", fill="y", padx=(0, spacing["md"]), pady=spacing["md"])
        sidebar.pack_propagate(False)
        
        self._build_sidebar(sidebar)
    
    def _build_sidebar(self, parent):
        colors = self.colors
        fonts = self.fonts
        spacing = self.spacing
        
        # Workflow list
        tk.Label(parent, text="Workflows", bg=colors["surface"], fg=colors["text"],
                 font=fonts["ui_large_bold"]).pack(anchor="w", padx=spacing["lg"], pady=spacing["lg"])
        
        # Sample workflows
        workflows = [
            {"name": "Research Pipeline", "nodes": 5, "status": "ready"},
            {"name": "Code Review Bot", "nodes": 4, "status": "running"},
            {"name": "Data Processing", "nodes": 8, "status": "draft"},
        ]
        
        for wf in workflows:
            card = tk.Frame(parent, bg=colors["bg_secondary"], 
                           highlightthickness=1, highlightbackground=colors["surface_border"])
            card.pack(fill="x", padx=spacing["md"], pady=spacing["sm"])
            
            tk.Label(card, text=wf["name"], bg=colors["bg_secondary"], fg=colors["text"],
                     font=fonts["ui_bold"]).pack(anchor="w", padx=spacing["md"], pady=(spacing["md"], 0))
            tk.Label(card, text=f"{wf['nodes']} nodes · {wf['status']}", 
                     bg=colors["bg_secondary"], fg=colors["text_muted"],
                     font=fonts["caption"]).pack(anchor="w", padx=spacing["md"], pady=(0, spacing["md"]))
        
        # Divider
        ttk.Separator(parent, orient="horizontal").pack(fill="x", padx=spacing["md"], pady=spacing["lg"])
        
        # Node properties (when selected)
        tk.Label(parent, text="Node Properties", bg=colors["surface"], fg=colors["text"],
                 font=fonts["ui_large_bold"]).pack(anchor="w", padx=spacing["lg"], pady=spacing["lg"])
        
        props_frame = tk.Frame(parent, bg=colors["surface"])
        props_frame.pack(fill="x", padx=spacing["lg"])
        
        tk.Label(props_frame, text="Select a node to edit properties",
                 bg=colors["surface"], fg=colors["text_muted"],
                 font=fonts["ui"]).pack(pady=spacing["xl"])
    
    def _add_node(self, node_type: str):
        """Add a new node to the canvas."""
        self.canvas.add_node(node_type, 200, 200, {"name": f"New {node_type.title()}"})
    
    def _save_workflow(self):
        # In real app, serialize canvas to JSON
        messagebox.showinfo("Toolshed", "Workflow saved! (Demo)")
    
    def _run_workflow(self):
        messagebox.showinfo("Toolshed", "Running workflow... (Demo)")
    
    def _export_workflow(self):
        messagebox.showinfo("Toolshed", "Exported to JSON! (Demo)")


def build(app):
    WorkflowsVisualPage(app).build()


PAGES = [{"iid": "workflows-page", "label": "Workflows", "parent": None, "build": build}]