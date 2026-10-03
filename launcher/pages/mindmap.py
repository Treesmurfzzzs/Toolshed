"""Mindmap Page - Cognitive Graph Visualization (Obsidian-style)."""
import tkinter as tk
from tkinter import ttk, messagebox
from typing import List, Dict, Any, Tuple
import math
import random

from theme import get_colors, get_fonts, get_spacing
from ui_components import ModernCard, ModernButton, ModernScrollableFrame
import toolshed_runtime as rt


class MindmapCanvas(tk.Canvas):
    """Interactive force-directed graph canvas."""
    
    NODE_TYPES = {
        "agent": {"color": "#3b82f6", "icon": "🤖", "radius": 30},
        "workflow": {"color": "#10b981", "icon": "🔄", "radius": 28},
        "project": {"color": "#f59e0b", "icon": "📁", "radius": 28},
        "skill": {"color": "#06b6d4", "icon": "⚙️", "radius": 24},
        "doc": {"color": "#8b5cf6", "icon": "📄", "radius": 22},
    }
    
    EDGE_TYPES = {
        "runs": {"color": "#3b82f6", "label": "runs", "style": "solid"},
        "contains": {"color": "#f59e0b", "label": "contains", "style": "dashed"},
        "uses": {"color": "#06b6d4", "label": "uses", "style": "dotted"},
        "triggers": {"color": "#ef4444", "label": "triggers", "style": "solid"},
        "related": {"color": "#8b5cf6", "label": "related", "style": "dotted"},
    }
    
    def __init__(self, parent, app, **kwargs):
        colors = get_colors()
        super().__init__(parent, bg=colors["code_bg"], highlightthickness=0, **kwargs)
        
        self.app = app
        self.colors = get_colors()
        self.fonts = get_fonts(app.os.name == "nt")
        self.spacing = get_spacing()
        
        self.nodes: Dict[str, Dict] = {}
        self.edges: List[Dict] = []
        self.selected_node = None
        self.hovered_node = None
        
        # Physics
        self.force_strength = 0.01
        self.repulsion = 5000
        self.spring_length = 150
        self.damping = 0.9
        self.running = False
        
        # View
        self.scale = 1.0
        self.offset_x = 0
        self.offset_y = 0
        
        # Interaction
        self.drag_node = None
        self.drag_start = (0, 0)
        self.pan_start = (0, 0)
        self.panning = False
        
        self._bind_events()
        self._load_graph_data()
        self._start_physics()
    
    def _bind_events(self):
        self.bind("<ButtonPress-1>", self._on_mouse_down)
        self.bind("<B1-Motion>", self._on_mouse_drag)
        self.bind("<ButtonRelease-1>", self._on_mouse_up)
        self.bind("<ButtonPress-2>", self._on_pan_start)
        self.bind("<B2-Motion>", self._on_pan_drag)
        self.bind("<ButtonRelease-2>", self._on_pan_end)
        self.bind("<MouseWheel>", self._on_zoom)
        self.bind("<Button-4>", self._on_zoom)
        self.bind("<Button-5>", self._on_zoom)
        self.bind("<Motion>", self._on_mouse_move)
        self.bind("<Double-Button-1>", self._on_double_click)
        self.bind("<Button-3>", self._on_right_click)
    
    def _load_graph_data(self):
        """Load or generate the cognitive graph from Toolshed data."""
        # Agents
        for name, skill in rt.discover_skills().items():
            if skill["category"] == "local":
                self._add_node(
                    id=f"agent:{name}",
                    type="agent",
                    label=name,
                    x=random.uniform(200, 800),
                    y=random.uniform(200, 600),
                    data={"skill": skill}
                )
        
        # Workflows (sample)
        workflows = [
            {"id": "wf-research", "name": "Research Pipeline", "agents": ["researcher", "critic", "synthesizer"]},
            {"id": "wf-code-review", "name": "Code Review", "agents": ["coder", "critic", "security"]},
            {"id": "wf-deploy", "name": "Deploy Pipeline", "agents": ["devops", "architect"]},
        ]
        for wf in workflows:
            self._add_node(
                id=f"workflow:{wf['id']}",
                type="workflow",
                label=wf["name"],
                x=random.uniform(200, 800),
                y=random.uniform(200, 600),
                data=wf
            )
            # Connect to agents
            for agent_name in wf["agents"]:
                self._add_edge(f"workflow:{wf['id']}", f"agent:{agent_name}", "runs")
        
        # Projects
        projects = [
            {"id": "proj-ai", "name": "AI Research Platform", "workflows": ["wf-research"], "agents": ["researcher", "critic", "synthesizer"]},
            {"id": "proj-code", "name": "Code Review Bot", "workflows": ["wf-code-review"], "agents": ["coder", "critic"]},
        ]
        for proj in projects:
            self._add_node(
                id=f"project:{proj['id']}",
                type="project",
                label=proj["name"],
                x=random.uniform(200, 800),
                y=random.uniform(200, 600),
                data=proj
            )
            for wf_id in proj["workflows"]:
                self._add_edge(f"project:{proj['id']}", f"workflow:{wf_id}", "contains")
            for agent_name in proj["agents"]:
                self._add_edge(f"project:{proj['id']}", f"agent:{agent_name}", "contains")
        
        # Skills (sample)
        key_skills = ["web_search", "filesystem_ops", "terminal_exec", "git", "static_analysis"]
        for skill in key_skills:
            self._add_node(
                id=f"skill:{skill}",
                type="skill",
                label=skill,
                x=random.uniform(200, 800),
                y=random.uniform(200, 600),
                data={"name": skill}
            )
            # Connect skills to agents that use them
            if skill == "web_search":
                self._add_edge("agent:researcher", f"skill:{skill}", "uses")
            elif skill == "static_analysis":
                self._add_edge("agent:critic", f"skill:{skill}", "uses")
            elif skill == "terminal_exec":
                self._add_edge("agent:coder", f"skill:{skill}", "uses")
    
    def _add_node(self, id: str, type: str, label: str, x: float, y: float, data: dict):
        self.nodes[id] = {
            "id": id,
            "type": type,
            "label": label,
            "x": x,
            "y": y,
            "vx": 0, "vy": 0,  # velocity
            "fixed": False,
            "data": data,
        }
    
    def _add_edge(self, source: str, target: str, edge_type: str):
        self.edges.append({
            "source": source,
            "target": target,
            "type": edge_type,
        })
    
    def _start_physics(self):
        self.running = True
        self._physics_step()
    
    def _physics_step(self):
        if not self.running:
            return
        
        # Repulsion between all nodes
        node_list = list(self.nodes.values())
        for i, a in enumerate(node_list):
            if a["fixed"]:
                continue
            fx, fy = 0, 0
            for b in node_list:
                if a == b:
                    continue
                dx = a["x"] - b["x"]
                dy = a["y"] - b["y"]
                dist = math.hypot(dx, dy) or 1
                force = self.repulsion / (dist * dist)
                fx += force * dx / dist
                fy += force * dy / dist
            
            # Spring forces for edges
            for edge in self.edges:
                if edge["source"] == a["id"]:
                    target = self.nodes.get(edge["target"])
                    if target:
                        dx = target["x"] - a["x"]
                        dy = target["y"] - a["y"]
                        dist = math.hypot(dx, dy) or 1
                        force = self.force_strength * (dist - self.spring_length)
                        fx += force * dx / dist
                        fy += force * dy / dist
                elif edge["target"] == a["id"]:
                    source = self.nodes.get(edge["source"])
                    if source:
                        dx = source["x"] - a["x"]
                        dy = source["y"] - a["y"]
                        dist = math.hypot(dx, dy) or 1
                        force = self.force_strength * (dist - self.spring_length)
                        fx += force * dx / dist
                        fy += force * dy / dist
            
            a["vx"] = (a["vx"] + fx) * self.damping
            a["vy"] = (a["vy"] + fy) * self.damping
            a["x"] += a["vx"]
            a["y"] += a["vy"]
        
        # Constrain to viewport (roughly)
        for node in node_list:
            node["x"] = max(50, min(node["x"], 1200))
            node["y"] = max(50, min(node["y"], 800))
        
        self._render()
        
        # Let the layout settle, then stop: an endless 60 fps re-layout + full redraw starves the
        # rest of the launcher's event loop.
        self._physics_steps = getattr(self, "_physics_steps", 0) + 1
        if self.running and self._physics_steps < 120 and self.winfo_exists():
            self.after(30, self._physics_step)
    
    def _render(self):
        self.delete("all")
        
        # Apply view transform
        self._apply_transform()
        
        # Draw edges first (behind nodes)
        for edge in self.edges:
            source = self.nodes.get(edge["source"])
            target = self.nodes.get(edge["target"])
            if not source or not target:
                continue
            
            sx, sy = self._world_to_screen(source["x"], source["y"])
            tx, ty = self._world_to_screen(target["x"], target["y"])
            
            edge_info = self.EDGE_TYPES.get(edge["type"], self.EDGE_TYPES["related"])
            dash = (5, 5) if edge_info["style"] == "dashed" else (2, 2) if edge_info["style"] == "dotted" else None
            
            self.create_line(sx, sy, tx, ty,
                            fill=edge_info["color"], width=1.5,
                            dash=dash, tags=("edge",))
            
            # Edge label (midpoint)
            mx, my = (sx + tx) / 2, (sy + ty) / 2
            self.create_text(mx, my, text=edge_info["label"],
                            fill=edge_info["color"], font=("Segoe UI", 8),
                            tags=("edge_label",))
        
        # Draw nodes
        for node in self.nodes.values():
            self._draw_node(node)
    
    def _draw_node(self, node):
        info = self.NODE_TYPES.get(node["type"], self.NODE_TYPES["skill"])
        x, y = self._world_to_screen(node["x"], node["y"])
        r = info["radius"]
        
        # Selection highlight
        if node["id"] == self.selected_node:
            self.create_oval(x - r - 4, y - r - 4, x + r + 4, y + r + 4,
                            fill="", outline="#fbbf24", width=3, tags=("node", "selection"))
        
        # Hover highlight
        if node["id"] == self.hovered_node and node["id"] != self.selected_node:
            self.create_oval(x - r - 2, y - r - 2, x + r + 2, y + r + 2,
                            fill="", outline="#94a3b8", width=2, tags=("node", "hover"))
        
        # Node circle
        fill = info["color"]
        if node["fixed"]:
            fill = self._darken(fill)
        self.create_oval(x - r, y - r, x + r, y + r,
                        fill=fill, outline="white", width=2, tags=("node", node["id"]))
        
        # Icon
        self.create_text(x, y - 2, text=info["icon"], fill="white",
                        font=("Segoe UI", max(12, r - 8)), tags=("node", node["id"]))
        
        # Label
        label = node["label"]
        if len(label) > 14:
            label = label[:12] + "…"
        self.create_text(x, y + r + 14, text=label,
                        fill=self.colors["text"], font=("Segoe UI", 8),
                        tags=("node", node["id"], "label"))
    
    def _darken(self, hex_color):
        hex_color = hex_color.lstrip('#')
        r, g, b = tuple(int(hex_color[i:i+2], 16) for i in (0, 2, 4))
        return f"#{int(r*0.7):02x}{int(g*0.7):02x}{int(b*0.7):02x}"
    
    def _world_to_screen(self, x, y):
        return (x + self.offset_x) * self.scale, (y + self.offset_y) * self.scale
    
    def _screen_to_world(self, x, y):
        return (x / self.scale - self.offset_x, y / self.scale - self.offset_y)
    
    def _apply_transform(self):
        # Tkinter canvas doesn't support transform directly, handled in rendering
        pass
    
    # Event handlers
    def _on_mouse_down(self, event):
        wx, wy = self._screen_to_world(event.x, event.y)
        
        # Check if clicking a node
        for node in self.nodes.values():
            nx, ny = self._world_to_screen(node["x"], node["y"])
            dist = math.hypot(event.x - nx, event.y - ny)
            if dist <= self.NODE_TYPES.get(node["type"], {"radius": 30})["radius"] + 10:
                self.drag_node = node["id"]
                self.drag_start = (event.x, event.y)
                node["fixed"] = True
                self.selected_node = node["id"]
                self._render()
                return
        
        # Clicked empty space - start panning
        self.panning = True
        self.pan_start = (event.x, event.y)
        self.config(cursor="fleur")
    
    def _on_mouse_drag(self, event):
        if self.drag_node:
            node = self.nodes[self.drag_node]
            wx, wy = self._screen_to_world(event.x, event.y)
            node["x"], node["y"] = wx, wy
            node["vx"], node["vy"] = 0, 0
            self._render()
        elif self.panning:
            dx = event.x - self.pan_start[0]
            dy = event.y - self.pan_start[1]
            self.offset_x += dx / self.scale
            self.offset_y += dy / self.scale
            self.pan_start = (event.x, event.y)
            self._render()
    
    def _on_mouse_up(self, event):
        if self.drag_node:
            self.nodes[self.drag_node]["fixed"] = False
            self.drag_node = None
        self.panning = False
        self.config(cursor="")
    
    def _on_pan_start(self, event):
        self.panning = True
        self.pan_start = (event.x, event.y)
        self.config(cursor="fleur")
    
    def _on_pan_drag(self, event):
        dx = event.x - self.pan_start[0]
        dy = event.y - self.pan_start[1]
        self.offset_x += dx / self.scale
        self.offset_y += dy / self.scale
        self.pan_start = (event.x, event.y)
        self._render()
    
    def _on_pan_end(self, event):
        self.panning = False
        self.config(cursor="")
    
    def _on_zoom(self, event):
        if event.num == 4 or event.delta > 0:
            factor = 1.1
        else:
            factor = 0.9
        
        # Zoom toward mouse position
        mx, my = self._screen_to_world(event.x, event.y)
        self.scale *= factor
        self.offset_x = event.x - mx * self.scale
        self.offset_y = event.y - my * self.scale
        self._render()
    
    def _on_mouse_move(self, event):
        wx, wy = self._screen_to_world(event.x, event.y)
        
        # Find hovered node
        hovered = None
        for node in self.nodes.values():
            nx, ny = self._world_to_screen(node["x"], node["y"])
            dist = math.hypot(event.x - nx, event.y - ny)
            if dist <= self.NODE_TYPES.get(node["type"], {"radius": 30})["radius"] + 10:
                hovered = node["id"]
                break
        
        if hovered != self.hovered_node:
            self.hovered_node = hovered
            self._render()
    
    def _on_double_click(self, event):
        wx, wy = self._screen_to_world(event.x, event.y)
        
        for node in self.nodes.values():
            nx, ny = self._world_to_screen(node["x"], node["y"])
            dist = math.hypot(event.x - nx, event.y - ny)
            if dist <= self.NODE_TYPES.get(node["type"], {"radius": 30})["radius"] + 10:
                self._open_node_detail(node)
                return
        
        # Double-click empty space: add node
        self._add_node_dialog(wx, wy)
    
    def _on_right_click(self, event):
        # Context menu
        pass
    
    def _open_node_detail(self, node):
        """Open detail panel for node."""
        # In real app, open detail panel or navigate
        messagebox.showinfo("Mindmap", f"Open detail for {node['label']} ({node['type']})")
    
    def _add_node_dialog(self, x, y):
        """Dialog to add new node."""
        pass


class MindmapPage:
    """Mindmap/Cognitive Graph page."""
    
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
        
        # Header with controls
        header = tk.Frame(self.app.main, bg=colors["bg"])
        header.pack(fill="x", padx=spacing["xl"], pady=(spacing["xl"], spacing["md"]))
        
        tk.Label(header, text="Mindmap", bg=colors["bg"], fg=colors["text"],
                 font=fonts["title"]).pack(side="left")
        
        tk.Label(header, text="Cognitive graph of agents, workflows, projects, and tools",
                 bg=colors["bg"], fg=colors["text_muted"], font=fonts["subtitle"]).pack(side="left", padx=(spacing["lg"], 0))
        
        # Controls
        controls = tk.Frame(header, bg=colors["bg"])
        controls.pack(side="right")
        
        # Filter checkboxes
        self.show_types = {}
        for ntype in ["agent", "workflow", "project", "skill", "doc"]:
            var = tk.BooleanVar(value=True)
            self.show_types[ntype] = var
            cb = ttk.Checkbutton(controls, text=ntype.title(), variable=var,
                                command=self._filter_nodes)
            cb.pack(side="left", padx=spacing["sm"])
        
        # Zoom controls
        zoom_frame = tk.Frame(controls, bg=colors["bg"])
        zoom_frame.pack(side="right", padx=spacing["md"])
        
        tk.Label(zoom_frame, text="Zoom:", bg=colors["bg"], fg=colors["text_muted"],
                 font=fonts["caption"]).pack(side="left", padx=(0, spacing["sm"]))
        ttk.Button(zoom_frame, text="−", width=3, command=lambda: self.canvas._zoom_delta(0.9)).pack(side="left")
        ttk.Button(zoom_frame, text="⛶", width=3, command=self._reset_view).pack(side="left", padx=spacing["xs"])
        ttk.Button(zoom_frame, text="+", width=3, command=lambda: self.canvas._zoom_delta(1.1)).pack(side="left")
        
        # Legend
        legend_frame = tk.Frame(self.app.main, bg=colors["surface"])
        legend_frame.pack(fill="x", padx=spacing["xl"], pady=(0, spacing["md"]))
        
        self._build_legend(legend_frame)
        
        # Main canvas area
        canvas_frame = tk.Frame(self.app.main, bg=colors["bg"])
        canvas_frame.pack(fill="both", expand=True, padx=spacing["md"], pady=(0, spacing["md"]))
        
        self.canvas = MindmapCanvas(canvas_frame, self.app)
        self.canvas.pack(fill="both", expand=True)
        
        # Sidebar: Node details / search
        sidebar = tk.Frame(self.app.main, bg=colors["surface"], width=320)
        sidebar.pack(side="right", fill="y", padx=(0, spacing["md"]), pady=spacing["md"])
        sidebar.pack_propagate(False)
        
        self._build_sidebar(sidebar)
    
    def _build_legend(self, parent):
        colors = self.colors
        fonts = self.fonts
        spacing = self.spacing
        
        tk.Label(parent, text="Node Types:", bg=colors["surface"], fg=colors["text_muted"],
                 font=fonts["caption"]).pack(side="left", padx=spacing["lg"])
        
        for ntype, info in MindmapCanvas.NODE_TYPES.items():
            item = tk.Frame(parent, bg=colors["surface"])
            item.pack(side="left", padx=spacing["md"])
            
            dot = tk.Label(item, text="●", bg=colors["surface"], fg=info["color"],
                          font=(fonts["ui"][0], 12))
            dot.pack(side="left", padx=(0, spacing["xs"]))
            
            tk.Label(item, text=ntype.title(), bg=colors["surface"], fg=colors["text"],
                     font=fonts["caption"]).pack(side="left")
        
        # Edge types
        ttk.Separator(parent, orient="vertical").pack(side="left", fill="y", padx=spacing["lg"])
        
        tk.Label(parent, text="Edges:", bg=colors["surface"], fg=colors["text_muted"],
                 font=fonts["caption"]).pack(side="left", padx=spacing["lg"])
        
        for etype, info in MindmapCanvas.EDGE_TYPES.items():
            item = tk.Frame(parent, bg=colors["surface"])
            item.pack(side="left", padx=spacing["md"])
            
            dash = (5, 5) if info["style"] == "dashed" else (2, 2) if info["style"] == "dotted" else None
            line = tk.Canvas(item, width=30, height=10, bg=colors["surface"], highlightthickness=0)
            line.create_line(0, 5, 30, 5, fill=info["color"], width=1.5, dash=dash)
            line.pack(side="left", padx=(0, spacing["xs"]))
            
            tk.Label(item, text=etype, bg=colors["surface"], fg=colors["text"],
                     font=fonts["caption"]).pack(side="left")
    
    def _build_sidebar(self, parent):
        colors = self.colors
        fonts = self.fonts
        spacing = self.spacing
        
        # Search
        tk.Label(parent, text="Search Nodes", bg=colors["surface"], fg=colors["text"],
                 font=fonts["ui_bold"]).pack(anchor="w", padx=spacing["lg"], pady=(spacing["lg"], spacing["sm"]))
        
        self.search_var = tk.StringVar()
        search_entry = tk.Entry(parent, textvariable=self.search_var,
                                bg=colors["bg_secondary"], fg=colors["text"],
                                relief="flat", font=fonts["ui"],
                                insertbackground=colors["primary"])
        search_entry.pack(fill="x", padx=spacing["lg"], pady=(0, spacing["lg"]))
        self.search_var.trace_add("write", lambda *_: self._filter_nodes())
        
        # Node list
        tk.Label(parent, text="All Nodes", bg=colors["surface"], fg=colors["text"],
                 font=fonts["ui_bold"]).pack(anchor="w", padx=spacing["lg"], pady=(spacing["lg"], spacing["sm"]))
        
        list_frame = tk.Frame(parent, bg=colors["surface"])
        list_frame.pack(fill="both", expand=True, padx=spacing["lg"])
        
        self.node_list = tk.Listbox(list_frame, bg=colors["bg_secondary"], fg=colors["text"],
                                    font=fonts["ui"], relief="flat", bd=0,
                                    highlightthickness=0, selectbackground=colors["primary"])
        self.node_list.pack(fill="both", expand=True, side="left")
        
        scrollbar = ttk.Scrollbar(list_frame, orient="vertical", command=self.node_list.yview)
        scrollbar.pack(side="right", fill="y")
        self.node_list.configure(yscrollcommand=scrollbar.set)
        
        self._refresh_node_list()
        
        self.node_list.bind("<Double-Button-1>", self._on_node_select)
        self.node_list.bind("<Return>", self._on_node_select)
    
    def _refresh_node_list(self):
        self.node_list.delete(0, tk.END)
        for node_id, node in self.canvas.nodes.items():
            if self.show_types.get(node["type"], tk.BooleanVar(value=True)).get():
                info = MindmapCanvas.NODE_TYPES.get(node["type"], {})
                display = f"{info.get('icon', '●')} {node['label']} ({node['type']})"
                self.node_list.insert(tk.END, display)
    
    def _filter_nodes(self):
        query = self.search_var.get().lower()
        
        # Filter listbox
        self.node_list.delete(0, tk.END)
        for node_id, node in self.canvas.nodes.items():
            if not self.show_types.get(node["type"], tk.BooleanVar(value=True)).get():
                continue
            if query and query not in node["label"].lower():
                continue
            info = MindmapCanvas.NODE_TYPES.get(node["type"], {})
            display = f"{info.get('icon', '●')} {node['label']} ({node['type']})"
            self.node_list.insert(tk.END, display)
    
    def _on_node_select(self, event):
        selection = self.node_list.curselection()
        if selection:
            idx = selection[0]
            node_id = list(self.canvas.nodes.keys())[idx]
            self.canvas.selected_node = node_id
            self.canvas._render()
    
    def _reset_view(self):
        self.canvas.scale = 1.0
        self.canvas.offset_x = 0
        self.canvas.offset_y = 0
        self.canvas._render()
    
    def _filter_nodes(self):
        # Re-render with current filters
        self._refresh_node_list()


def build(app):
    MindmapPage(app).build()


PAGES = [{"iid": "mindmap-page", "label": "Mindmap", "parent": None, "build": build}]