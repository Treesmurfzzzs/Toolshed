"""Projects Page - Obsidian-style project containers."""
import tkinter as tk
from tkinter import ttk, messagebox
from typing import List, Dict, Any

from theme import get_colors, get_fonts, get_spacing
from ui_components import ModernCard, ModernButton, ModernScrollableFrame, StatusBadge
import toolshed_runtime as rt


class ProjectCard(ModernCard):
    """A project card with overview and quick actions."""
    
    def __init__(self, parent, app, project_data: Dict, on_click: callable = None):
        self.app = app
        self.project_data = project_data
        self.on_click = on_click
        
        super().__init__(parent, elevated=True)
        self.bind("<Button-1>", lambda e: self._on_click())
        self._build_content()
    
    def _build_content(self):
        colors = get_colors()
        fonts = get_fonts(self.app.os.name == "nt")
        spacing = get_spacing()
        proj = self.project_data
        
        content = tk.Frame(self, bg=colors["surface"])
        content.pack(fill="x", padx=spacing["lg"], pady=spacing["lg"])
        
        # Header
        header = tk.Frame(content, bg=colors["surface"])
        header.pack(fill="x", pady=(0, spacing["md"]))
        
        # Icon and title
        left = tk.Frame(header, bg=colors["surface"])
        left.pack(side="left")
        
        tk.Label(left, text="📁", bg=colors["surface"], fg=colors["primary"],
                 font=(fonts["ui"][0], 24)).pack(side="left", padx=(0, spacing["md"]))
        
        name_frame = tk.Frame(left, bg=colors["surface"])
        name_frame.pack(side="left")
        
        tk.Label(name_frame, text=proj.get("name", "Unnamed Project"),
                 bg=colors["surface"], fg=colors["text"],
                 font=fonts["ui_large_bold"]).pack(anchor="w")
        
        # Status
        status = proj.get("status", "active")
        StatusBadge(name_frame, status=status).pack(anchor="w", pady=(spacing["xs"], 0))
        
        # Stats row
        stats = tk.Frame(content, bg=colors["surface"])
        stats.pack(fill="x", pady=(spacing["sm"], 0))
        
        for label, value, color in [
            ("Agents", proj.get("agent_count", 0), colors["primary"]),
            ("Workflows", proj.get("workflow_count", 0), colors["success"]),
            ("Docs", proj.get("doc_count", 0), colors["info"]),
        ]:
            stat_box = tk.Frame(stats, bg=colors["surface"])
            stat_box.pack(side="left", padx=(0, spacing["lg"]))
            tk.Label(stat_box, text=str(value), bg=colors["surface"], fg=color,
                     font=fonts["ui_large_bold"]).pack()
            tk.Label(stat_box, text=label, bg=colors["surface"], fg=colors["text_muted"],
                     font=fonts["caption"]).pack()
        
        # Description
        if proj.get("description"):
            tk.Label(content, text=proj["description"],
                     bg=colors["surface"], fg=colors["text_muted"],
                     font=fonts["ui"], wraplength=350, justify="left").pack(anchor="w", pady=(spacing["md"], 0))
        
        # Tags
        if proj.get("tags"):
            tags_frame = tk.Frame(content, bg=colors["surface"])
            tags_frame.pack(fill="x", pady=(spacing["sm"], 0))
            for tag in proj["tags"]:
                tag_label = tk.Label(tags_frame, text=tag,
                                    bg=colors["primary_light"], fg=colors["primary"],
                                    font=fonts["caption"], padx=spacing["sm"], pady=spacing["xs"])
                tag_label.pack(side="left", padx=(0, spacing["sm"]))
        
        # Actions
        actions = tk.Frame(content, bg=colors["surface"])
        actions.pack(fill="x", pady=(spacing["md"], 0))
        
        for action in ["Open", "Edit", "Duplicate", "Archive"]:
            btn = ModernButton(actions, text=action, style="ghost",
                              command=lambda a=action: self._on_action(a))
            btn.pack(side="left", padx=(0, spacing["sm"]))
    
    def _on_click(self):
        if self.on_click:
            self.on_click(self.project_data["id"])
    
    def _on_action(self, action):
        if self.on_click:
            self.on_click(self.project_data["id"], action)


class ProjectsPage:
    """Projects management page - Obsidian-style project containers."""
    
    def __init__(self, app):
        self.app = app
        self.colors = get_colors()
        self.fonts = get_fonts(app.os.name == "nt")
        self.spacing = get_spacing()
        self.cards: List[ProjectCard] = []
    
    def build(self):
        # Clear main
        for w in self.app.main.winfo_children():
            w.destroy()
        
        # Header with toolbar
        header = tk.Frame(self.app.main, bg=self.colors["bg"])
        header.pack(fill="x", padx=self.spacing["xl"], pady=(self.spacing["xl"], self.spacing["md"]))
        
        # Title
        tk.Label(header, text="Projects", bg=self.colors["bg"], fg=self.colors["text"],
                 font=self.fonts["title"]).pack(side="left")
        
        # View toggle
        view_frame = tk.Frame(header, bg=self.colors["bg"])
        view_frame.pack(side="right", padx=self.spacing["md"])
        
        self.view_var = tk.StringVar(value="Grid")
        for label in ["Grid", "List", "Graph"]:
            rb = ttk.Radiobutton(view_frame, text=label, variable=self.view_var,
                                value=label, command=self._rebuild)
            rb.pack(side="left", padx=self.spacing["sm"])
        
        # Create button
        ModernButton(header, text="➕  New Project", style="primary",
                     command=self._create_project_dialog).pack(side="right", padx=self.spacing["md"])
        
        # Filter tabs
        filter_frame = tk.Frame(self.app.main, bg=self.colors["bg"])
        filter_frame.pack(fill="x", padx=self.spacing["xl"], pady=(0, self.spacing["md"]))
        
        self.filter_var = tk.StringVar(value="All")
        for label in ["All", "Active", "Archived", "Templates"]:
            rb = ttk.Radiobutton(filter_frame, text=label, variable=self.filter_var,
                                value=label, command=self._filter_cards)
            rb.pack(side="left", padx=self.spacing["md"])
        
        # Search
        search_frame = tk.Frame(self.app.main, bg=self.colors["bg"])
        search_frame.pack(fill="x", padx=self.spacing["xl"], pady=(0, self.spacing["md"]))
        
        self.search_var = tk.StringVar()
        search_entry = tk.Entry(search_frame, textvariable=self.search_var,
                                bg=self.colors["surface"], fg=self.colors["text"],
                                relief="flat", font=self.fonts["ui"],
                                insertbackground=self.colors["primary"])
        search_entry.pack(side="left", fill="x", expand=True, ipady=self.spacing["sm"])
        self.search_var.trace_add("write", lambda *_: self._filter_cards())
        
        # Cards grid in scrollable area
        scroll = ModernScrollableFrame(self.app.main)
        scroll.pack(fill="both", expand=True, padx=self.spacing["xl"], pady=(0, self.spacing["xl"]))
        
        # Grid layout (3 columns)
        for i in range(3):
            scroll.inner.columnconfigure(i, weight=1)
        
        self._build_cards(scroll.inner)
    
    def _build_cards(self, parent):
        """Build project cards from data."""
        self.cards.clear()
        
        # Sample project data
        projects = [
            {
                "id": "proj-ai-research",
                "name": "AI Research Platform",
                "status": "active",
                "description": "Building a multi-agent research system with web search, synthesis, and validation",
                "agent_count": 5,
                "workflow_count": 3,
                "doc_count": 12,
                "tags": ["AI", "Research", "Multi-Agent"],
                "created": "2024-01-15",
                "updated": "2024-01-28",
            },
            {
                "id": "proj-code-review",
                "name": "Automated Code Review",
                "status": "active",
                "description": "Adversarial code review pipeline with security, performance, and quality agents",
                "agent_count": 4,
                "workflow_count": 2,
                "doc_count": 8,
                "tags": ["Security", "Code Quality", "Automation"],
                "created": "2024-02-01",
                "updated": "2024-01-30",
            },
            {
                "id": "proj-data-pipeline",
                "name": "Data Processing Pipeline",
                "status": "archived",
                "description": "ETL pipeline for processing large datasets with validation and transformation",
                "agent_count": 2,
                "workflow_count": 1,
                "doc_count": 5,
                "tags": ["Data", "ETL", "Pipeline"],
                "created": "2023-11-10",
                "updated": "2023-12-15",
            },
            {
                "id": "proj-devops",
                "name": "DevOps Automation",
                "status": "active",
                "description": "Infrastructure provisioning, deployment, and monitoring workflows",
                "agent_count": 3,
                "workflow_count": 4,
                "doc_count": 15,
                "tags": ["DevOps", "Infrastructure", "CI/CD"],
                "created": "2024-01-20",
                "updated": "2024-01-29",
            },
        ]
        
        for i, proj in enumerate(projects):
            row, col = divmod(i, 3)
            card = ProjectCard(parent, self.app, proj, on_click=self._on_project_action)
            card.grid(row=row, column=col, sticky="nsew",
                      padx=self.spacing["md"], pady=self.spacing["md"])
            self.cards.append(card)
    
    def _filter_cards(self):
        query = self.search_var.get().lower()
        status_filter = self.filter_var.get()
        
        for card in self.cards:
            proj = card.project_data
            match = True
            
            if query:
                searchable = f"{proj['name']} {' '.join(proj['tags'])} {proj['description']}".lower()
                if query not in searchable:
                    match = False
            
            if status_filter != "All" and proj['status'] != status_filter.lower():
                match = False
            
            if match:
                card.grid()
            else:
                card.grid_remove()
    
    def _rebuild(self):
        self._filter_cards()
    
    def _create_project_dialog(self):
        from tkinter import messagebox
        
        top = tk.Toplevel(self.app)
        top.title("New Project")
        top.geometry("500x500")
        top.configure(bg=self.colors["bg"])
        top.transient(self.app)
        
        form = tk.Frame(top, bg=self.colors["bg"])
        form.pack(fill="both", expand=True, padx=self.spacing["xl"], pady=self.spacing["xl"])
        
        fields = [
            ("Name", "name", "My Project"),
            ("Description", "description", "Project description..."),
            ("Tags (comma-separated)", "tags", "tag1, tag2"),
        ]
        
        entries = {}
        for label, key, placeholder in fields:
            tk.Label(form, text=label, bg=self.colors["bg"], fg=self.colors["text"],
                     font=self.fonts["ui"]).pack(anchor="w", pady=(self.spacing["md"], self.spacing["xs"]))
            if key == "description":
                entry = tk.Text(form, height=4, bg=self.colors["surface"], fg=self.colors["text"],
                               font=self.fonts["ui"], relief="flat", bd=1)
                entry.pack(fill="x")
                entry.insert("1.0", placeholder)
            else:
                entry = tk.Entry(form, bg=self.colors["surface"], fg=self.colors["text"],
                                relief="flat", font=self.fonts["ui"],
                                insertbackground=self.colors["primary"])
                entry.pack(fill="x")
                entry.insert(0, placeholder)
            entries[key] = entry
        
        # Template selector
        tk.Label(form, text="Template", bg=self.colors["bg"], fg=self.colors["text"],
                 font=self.fonts["ui_bold"]).pack(anchor="w", pady=(self.spacing["lg"], self.spacing["sm"]))
        
        template_var = tk.StringVar(value="blank")
        templates = [
            ("blank", "Blank Project", "Start from scratch"),
            ("research", "Research Project", "Agents: Researcher, Critic, Synthesizer"),
            ("code-review", "Code Review Bot", "Agents: Coder, Critic, Security"),
            ("data-pipeline", "Data Pipeline", "Skills: ETL, Transform, Validate"),
        ]
        
        for tid, tname, tdesc in templates:
            rb = ttk.Radiobutton(form, text=f"{tname} - {tdesc}", variable=template_var,
                                value=tid)
            rb.pack(anchor="w", pady=2)
        
        def on_create():
            messagebox.showinfo("Toolshed", "Project created! (Demo - not persisted)")
            top.destroy()
            self.build()
        
        btn_frame = tk.Frame(top, bg=self.colors["bg"])
        btn_frame.pack(fill="x", padx=self.spacing["xl"], pady=self.spacing["xl"])
        ModernButton(btn_frame, text="Create Project", style="primary", command=on_create).pack(side="right")
        ModernButton(btn_frame, text="Cancel", style="secondary", command=top.destroy).pack(side="right", padx=self.spacing["sm"])
    
    def _filter_cards(self):
        query = self.search_var.get().lower()
        status_filter = self.filter_var.get()
        
        for card in self.cards:
            proj = card.project_data
            match = True
            
            if query:
                searchable = f"{proj['name']} {' '.join(proj['tags'])} {proj['description']}".lower()
                if query not in searchable:
                    match = False
            
            if status_filter != "All" and proj['status'] != status_filter.lower():
                match = False
            
            if match:
                card = card
                for w in parent.winfo_children():
                    if w == card:
                        w.grid()
                        break
            else:
                card.grid_remove()
    
    def _on_project_action(self, project_id: str, action: str = "Open"):
        if action == "Open":
            # Navigate to project detail view
            self.app.goto(f"projects-page")  # Would open detail view
        elif action == "Edit":
            messagebox.showinfo("Toolshed", f"Edit project {project_id}")
        elif action == "Archive":
            if messagebox.askyesno("Toolshed", f"Archive project {project_id}?"):
                self.build()


def build(app):
    ProjectsPage(app).build()


PAGES = [{"iid": "projects-page", "label": "Projects", "parent": None, "build": build}]