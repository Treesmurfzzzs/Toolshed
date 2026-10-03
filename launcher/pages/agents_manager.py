"""Agents Manager Page - Cursor-style agent management (real data)."""
import tkinter as tk
from tkinter import ttk, messagebox
from typing import List, Dict, Any
import json

from theme import get_colors, get_fonts, get_spacing
from ui_components import ModernCard, ModernButton, ModernScrollableFrame, StatusBadge
import toolshed_runtime as rt


class AgentCard(ModernCard):
    """A single agent card with expandable detail."""
    
    def __init__(self, parent, app, agent_data: Dict, on_click: callable = None):
        self.app = app
        self.agent_data = agent_data
        self.on_click = on_click
        self.expanded = False
        
        super().__init__(parent, elevated=True)
        self.bind("<Button-1>", lambda e: self._toggle_expand())
        self._build_content()
    
    def _build_content(self):
        colors = get_colors()
        fonts = get_fonts(self.app.os.name == "nt")
        spacing = get_spacing()
        agent = self.agent_data
        
        # Main content
        content = tk.Frame(self, bg=colors["surface"])
        content.pack(fill="x", padx=spacing["lg"], pady=spacing["lg"])
        
        # Header row
        header = tk.Frame(content, bg=colors["surface"])
        header.pack(fill="x", pady=(0, spacing["md"]))
        
        # Icon and name
        left = tk.Frame(header, bg=colors["surface"])
        left.pack(side="left")
        
        # Determine icon from persona or agent_type
        agent_type = agent.get("agent_type", "custom")
        persona = agent.get("persona", agent_type)
        icon_map = {
            "researcher": "🔬", "coder": "💻", "critic": "🎭",
            "synthesizer": "🧩", "planner": "📋", "architect": "🏗️",
            "claude_code": "🤖", "opencode": "💻", "custom": "⚙️",
        }
        icon = agent.get("icon", icon_map.get(persona, icon_map.get(agent_type, "🤖")))
        
        tk.Label(left, text=icon, bg=colors["surface"], fg=colors["primary"],
                 font=(fonts["ui"][0], 28)).pack(side="left", padx=(0, spacing["md"]))
        
        name_frame = tk.Frame(left, bg=colors["surface"])
        name_frame.pack(side="left")
        
        # Name from persona or agent_id
        name = agent.get("name") or agent.get("persona") or agent.get("agent_id", "Unknown")
        tk.Label(name_frame, text=name.replace("-", " ").title(),
                 bg=colors["surface"], fg=colors["text"],
                 font=fonts["ui_large_bold"]).pack(anchor="w")
        
        # Status badge
        status = agent.get("status") or agent.get("agent_status") or "idle"
        StatusBadge(name_frame, status=status).pack(anchor="w", pady=(spacing["xs"], 0))
        
        # Tags - from tools/capabilities or persona
        tags_frame = tk.Frame(content, bg=colors["surface"])
        tags_frame.pack(fill="x", pady=(spacing["sm"], 0))
        
        tags = agent.get("tags") or agent.get("tools") or agent.get("capabilities") or []
        if not tags and agent.get("persona"):
            tags = [agent["persona"]]
        for tag in tags[:6]:  # Limit visible tags
            tag_label = tk.Label(tags_frame, text=tag,
                                bg=colors["primary_light"], fg=colors["primary"],
                                font=fonts["caption"], padx=spacing["sm"], pady=spacing["xs"])
            tag_label.pack(side="left", padx=(0, spacing["sm"]))
        
        if len(tags) > 6:
            more = tk.Label(tags_frame, text=f"+{len(tags)-6} more",
                           bg=colors["surface"], fg=colors["text_muted"],
                           font=fonts["caption"])
            more.pack(side="left", padx=(spacing["sm"], 0))
        
        # Description
        self._desc_frame = tk.Frame(content, bg=colors["surface"])
        desc = agent.get("description") or f"{agent.get('persona', 'custom')} agent"
        if agent.get("system_prompt"):
            desc = agent["system_prompt"][:150] + "..." if len(agent["system_prompt"]) > 150 else agent["system_prompt"]
        tk.Label(self._desc_frame, text=desc,
                 bg=colors["surface"], fg=colors["text_muted"],
                 font=fonts["ui"], wraplength=400, justify="left").pack(anchor="w")
        
        # Metadata row
        meta_frame = tk.Frame(content, bg=colors["surface"])
        meta_frame.pack(fill="x", pady=(spacing["sm"], 0))
        
        if agent.get("tokens_used"):
            tk.Label(meta_frame, text=f"Tokens: {agent['tokens_used']:,}",
                     bg=colors["surface"], fg=colors["text_muted"],
                     font=fonts["caption"]).pack(side="left", padx=(0, spacing["lg"]))
        if agent.get("cost_usd"):
            tk.Label(meta_frame, text=f"Cost: ${agent['cost_usd']:.4f}",
                     bg=colors["surface"], fg=colors["text_muted"],
                     font=fonts["caption"]).pack(side="left", padx=(0, spacing["lg"]))
        if agent.get("last_active"):
            from datetime import datetime
            last = datetime.fromtimestamp(agent["last_active"]).strftime("%Y-%m-%d %H:%M")
            tk.Label(meta_frame, text=f"Last active: {last}",
                     bg=colors["surface"], fg=colors["text_muted"],
                     font=fonts["caption"]).pack(side="left", padx=(0, spacing["lg"]))
        
        # Action row
        self._actions_frame = tk.Frame(content, bg=colors["surface"])
        actions = ["Open", "Run Task", "Terminate"]
        for action in actions:
            btn = ModernButton(self._actions_frame, text=action, style="ghost",
                              command=lambda a=action: self._on_action(a))
            btn.pack(side="left", padx=(0, spacing["sm"]))
        
        # Chevron indicator
        self._chevron = tk.Label(self, text="▼", bg=colors["surface"], fg=colors["text_muted"],
                                 font=fonts["ui"])
        self._chevron.pack(anchor="e", padx=spacing["lg"], pady=(0, 0))
        
        # Initially collapsed
        self._desc_frame = tk.Frame(self, bg=colors["surface"])  # Placeholder
        self._actions_frame = tk.Frame(self, bg=colors["surface"])  # Placeholder
        self._chevron = tk.Label(self, text="▼", bg=colors["surface"], fg=colors["text_muted"],
                                 font=fonts["ui"])
        self._chevron.place(relx=1.0, rely=0, anchor="ne", x=-spacing["lg"], y=spacing["lg"])
        
        # Actually rebuild with proper layout
        self._rebuild_layout()
    
    def _rebuild_layout(self):
        """Rebuild with proper nested frames."""
        # Clear and rebuild properly
        for w in self.winfo_children():
            if w != self._chevron:
                w.destroy()
        
        colors = get_colors()
        fonts = get_fonts(self.app.os.name == "nt")
        spacing = get_spacing()
        agent = self.agent_data
        
        # Main content frame
        content = tk.Frame(self, bg=colors["surface"])
        content.pack(fill="both", expand=True, padx=spacing["lg"], pady=spacing["lg"])
        
        # Header row
        header = tk.Frame(content, bg=colors["surface"])
        header.pack(fill="x", pady=(0, spacing["md"]))
        
        left = tk.Frame(header, bg=colors["surface"])
        left.pack(side="left")
        
        agent_type = agent.get("agent_type", "custom")
        persona = agent.get("persona", agent_type)
        icon_map = {
            "researcher": "🔬", "coder": "💻", "critic": "🎭",
            "synthesizer": "🧩", "planner": "📋", "architect": "🏗️",
            "claude_code": "🤖", "opencode": "💻", "custom": "⚙️",
        }
        icon = agent.get("icon", persona.get("icon") if isinstance(persona, dict) else icon_map.get(persona, icon_map.get(agent_type, "🤖")))
        if isinstance(persona, dict):
            persona = persona.get("name", "custom")
        
        tk.Label(left, text=icon, bg=colors["surface"], fg=colors["primary"],
                 font=(fonts["ui"][0], 28)).pack(side="left", padx=(0, spacing["md"]))
        
        name_frame = tk.Frame(left, bg=colors["surface"])
        name_frame.pack(side="left")
        
        name = agent.get("name") or agent.get("persona") or agent.get("agent_id", "Unknown")
        if isinstance(persona, str):
            tk.Label(name_frame, text=persona.replace("-", " ").title(),
                     bg=colors["surface"], fg=colors["text"],
                     font=fonts["ui_large_bold"]).pack(anchor="w")
        else:
            tk.Label(name_frame, text=name.replace("-", " ").title(),
                     bg=colors["surface"], fg=colors["text"],
                     font=fonts["ui_large_bold"]).pack(anchor="w")
        
        status = agent.get("status") or agent.get("agent_status") or "idle"
        StatusBadge(name_frame, status=status).pack(anchor="w", pady=(spacing["xs"], 0))
        
        # Chevron
        self._chevron = tk.Label(header, text="▼", bg=colors["surface"], fg=colors["text_muted"],
                                 font=fonts["ui"])
        self._chevron.pack(side="right")
        
        # Tags
        tags_frame = tk.Frame(content, bg=colors["surface"])
        tags_frame.pack(fill="x", pady=(spacing["sm"], 0))
        
        tags = agent.get("tags") or agent.get("tools") or agent.get("capabilities") or []
        if not tags and agent.get("persona"):
            tags = [agent["persona"]]
        for tag in tags[:6]:
            tag_label = tk.Label(tags_frame, text=tag,
                                bg=colors["primary_light"], fg=colors["primary"],
                                font=fonts["caption"], padx=spacing["sm"], pady=spacing["xs"])
            tag_label.pack(side="left", padx=(0, spacing["sm"]))
        
        # Description (collapsible)
        self._desc_frame = tk.Frame(content, bg=colors["surface"])
        desc = agent.get("description") or f"{agent.get('persona', 'custom')} agent"
        if agent.get("system_prompt"):
            desc = agent["system_prompt"][:150] + "..." if len(agent["system_prompt"]) > 150 else agent["system_prompt"]
        tk.Label(self._desc_frame, text=desc,
                 bg=colors["surface"], fg=colors["text_muted"],
                 font=fonts["ui"], wraplength=400, justify="left").pack(anchor="w")
        
        # Metadata
        meta_frame = tk.Frame(content, bg=colors["surface"])
        meta_frame.pack(fill="x", pady=(spacing["sm"], 0))
        
        if agent.get("tokens_used"):
            tk.Label(meta_frame, text=f"Tokens: {agent['tokens_used']:,}",
                     bg=colors["surface"], fg=colors["text_muted"],
                     font=fonts["caption"]).pack(side="left", padx=(0, spacing["lg"]))
        if agent.get("cost_usd"):
            tk.Label(meta_frame, text=f"Cost: ${agent['cost_usd']:.4f}",
                     bg=colors["surface"], fg=colors["text_muted"],
                     font=fonts["caption"]).pack(side="left", padx=(0, spacing["lg"]))
        if agent.get("last_active"):
            from datetime import datetime
            last = datetime.fromtimestamp(agent["last_active"]).strftime("%Y-%m-%d %H:%M")
            tk.Label(meta_frame, text=f"Last active: {last}",
                     bg=colors["surface"], fg=colors["text_muted"],
                     font=fonts["caption"]).pack(side="left", padx=(0, spacing["lg"]))
        
        # Actions
        self._actions_frame = tk.Frame(content, bg=colors["surface"])
        for action in ["Open", "Run Task", "Terminate"]:
            btn = ModernButton(self._actions_frame, text=action, style="ghost",
                              command=lambda a=action: self._on_action(a))
            btn.pack(side="left", padx=(0, spacing["sm"]))
        
        # Chevron
        self._chevron = tk.Label(content, text="▼", bg=colors["surface"], fg=colors["text_muted"],
                                 font=fonts["ui"])
        self._chevron.place(relx=1.0, rely=0, anchor="ne", x=-spacing["lg"], y=spacing["lg"])
        
        # Initially collapsed
        self._desc_frame.pack_forget()
        self._actions_frame.pack_forget()
    
    def _toggle_expand(self):
        self.expanded = not self.expanded
        if self.expanded:
            self._desc_frame.pack(fill="x", pady=(spacing["md"], spacing["sm"]))
            self._actions_frame.pack(fill="x", pady=(spacing["sm"], 0))
            self._chevron.configure(text="▲")
        else:
            self._desc_frame.pack_forget()
            self._actions_frame.pack_forget()
            self._chevron.configure(text="▼")
    
    def _on_action(self, action):
        if self.on_click:
            self.on_click(self.agent_data.get("agent_id", self.agent_data.get("id")), action)


class AgentsManagerPage:
    """Agents management page - Cursor-style agent grid (real data)."""
    
    def __init__(self, app):
        self.app = app
        self.colors = get_colors()
        self.fonts = get_fonts(app.os.name == "nt")
        self.spacing = get_spacing()
        self.cards: List[AgentCard] = []
        self.all_agents: List[Dict] = []
    
    def build(self):
        # Clear main
        for w in self.app.main.winfo_children():
            w.destroy()
        
        # Header with toolbar
        header = tk.Frame(self.app.main, bg=self.colors["bg"])
        header.pack(fill="x", padx=self.spacing["xl"], pady=(self.spacing["xl"], self.spacing["md"]))
        
        # Title
        tk.Label(header, text="Agents", bg=self.colors["bg"], fg=self.colors["text"],
                 font=self.fonts["title"]).pack(side="left")
        
        # Refresh button
        ModernButton(header, text="⟳ Refresh", style="ghost",
                     command=self._load_agents).pack(side="right", padx=self.spacing["md"])
        
        # Create button
        ModernButton(header, text="➕  Create Agent", style="primary",
                     command=self._create_agent_dialog).pack(side="right", padx=self.spacing["md"])
        
        # Search
        search_frame = tk.Frame(header, bg=self.colors["bg"])
        search_frame.pack(side="right", padx=self.spacing["md"])
        
        self.search_var = tk.StringVar()
        search_entry = tk.Entry(search_frame, textvariable=self.search_var,
                                bg=self.colors["surface"], fg=self.colors["text"],
                                relief="flat", font=self.fonts["ui"],
                                insertbackground=self.colors["primary"])
        search_entry.pack(side="left", ipady=self.spacing["sm"])
        self.search_var.trace_add("write", lambda *_: self._filter_cards())
        
        # Filter tabs
        filter_frame = tk.Frame(self.app.main, bg=self.colors["bg"])
        filter_frame.pack(fill="x", padx=self.spacing["xl"], pady=(0, self.spacing["md"]))
        
        self.filter_var = tk.StringVar(value="All")
        for label in ["All", "Idle", "Running", "Busy", "Paused", "Failed", "Terminated"]:
            rb = ttk.Radiobutton(filter_frame, text=label, variable=self.filter_var,
                                value=label, command=self._filter_cards)
            rb.pack(side="left", padx=self.spacing["md"])
        
        # Source filter
        self.source_var = tk.StringVar(value="All")
        source_frame = tk.Frame(self.app.main, bg=self.colors["bg"])
        source_frame.pack(fill="x", padx=self.spacing["xl"], pady=(0, self.spacing["md"]))
        
        for label in ["All", "Orchestrator", "Session Registry"]:
            rb = ttk.Radiobutton(source_frame, text=label, variable=self.source_var,
                                value=label, command=self._filter_cards)
            rb.pack(side="left", padx=self.spacing["md"])
        
        # Cards grid in scrollable area
        scroll = ModernScrollableFrame(self.app.main)
        scroll.pack(fill="both", expand=True, padx=self.spacing["xl"], pady=(0, self.spacing["xl"]))
        
        for i in range(3):
            scroll.inner.columnconfigure(i, weight=1)
        
        self._load_agents()
    
    def _load_agents(self):
        """Load agents from both agent_orchestrator and agent_session_registry."""
        self.all_agents.clear()
        
        # Load from agent_orchestrator
        try:
            result = rt.dispatch("agent_orchestrator", {"operation": "list_agents"})
            if result.get("status") == "ok":
                for agent in result.get("agents", []):
                    agent["_source"] = "orchestrator"
                    self.all_agents.append(agent)
        except Exception as e:
            print(f"Failed to load orchestrator agents: {e}")
        
        # Load from agent_session_registry
        try:
            result = rt.dispatch("agent_session_registry", {"operation": "list", "filter": {}})
            if result.get("status") == "ok":
                for agent in result.get("agents", []):
                    # Add source marker
                    agent["_source"] = "session_registry"
                    agent["agent_type"] = agent.get("agent_type", "custom")
                    agent["name"] = agent.get("agent_id", "Unknown")
                    agent["status"] = agent.get("agent_status", "offline")
                    agent["tools"] = agent.get("capabilities", [])
                    agent["last_active"] = agent.get("last_heartbeat")
                    self.all_agents.append(agent)
        except Exception as e:
            print(f"Failed to load session registry agents: {e}")
        
        self._build_cards()
    
    def _build_cards(self):
        """Build agent cards from loaded data."""
        # Clear existing
        for card in self.cards:
            card.destroy()
        self.cards.clear()
        
        # Apply filters first
        filtered = self._get_filtered_agents()
        
        # Find parent for grid
        parent = None
        for w in self.app.main.winfo_children():
            if isinstance(w, ModernScrollableFrame):
                parent = w.inner
                break
        
        if not parent:
            return
        
        # Configure grid
        for i in range(3):
            parent.columnconfigure(i, weight=1)
        
        self.cards.clear()
        
        agents = self._get_filtered_agents()
        
        for i, agent in enumerate(agents):
            row, col = divmod(i, 3)
            card = AgentCard(parent, self.app, agent, on_click=self._on_agent_action)
            card.grid(row=row, column=col, sticky="nsew",
                      padx=self.spacing["md"], pady=self.spacing["md"])
            self.cards.append(card)
        
        if not agents:
            # Show empty state
            empty = tk.Label(self.app.main, text="No agents found.\nClick 'Create Agent' to add one.",
                            bg=self.colors["bg"], fg=self.colors["text_muted"],
                            font=self.fonts["ui"], justify="center")
            empty.place(relx=0.5, rely=0.5, anchor="center")
    
    def _get_filtered_agents(self) -> List[Dict]:
        query = self.search_var.get().lower()
        status_filter = self.filter_var.get()
        source_filter = self.source_var.get()
        
        filtered = []
        for agent in self.all_agents:
            match = True
            
            # Search filter
            if self.search_var.get().strip():
                query = self.search_var.get().lower()
                searchable = " ".join([
                    str(agent.get("agent_id", "")),
                    str(agent.get("name", "")),
                    str(agent.get("persona", "")),
                    str(agent.get("agent_type", "")),
                    " ".join(agent.get("tools", [])),
                    " ".join(agent.get("capabilities", [])),
                ]).lower()
                if query not in searchable:
                    match = False
            
            # Status filter
            status = agent.get("status") or agent.get("agent_status", "idle")
            if status_filter != "All" and status != status_filter.lower():
                match = False
            
            # Source filter
            source = agent.get("_source", "orchestrator")
            if source_filter != "All" and source != source_filter.lower().replace(" ", "_"):
                match = False
            
            if match:
                filtered.append(agent)
        
        return filtered
    
    def _filter_cards(self):
        """Rebuild cards with current filters."""
        self._build_cards()
    
    def _create_agent_dialog(self):
        """Show create agent dialog - calls agent_orchestrator.spawn_agent."""
        top = tk.Toplevel(self.app)
        top.title("Create New Agent")
        top.geometry("500x550")
        top.configure(bg=self.colors["bg"])
        top.transient(self.app)
        
        form = tk.Frame(top, bg=self.colors["bg"])
        form.pack(fill="both", expand=True, padx=self.spacing["xl"], pady=self.spacing["xl"])
        
        # Persona selection
        tk.Label(form, text="Persona", bg=self.colors["bg"], fg=self.colors["text"],
                 font=self.fonts["ui_bold"]).pack(anchor="w", pady=(0, self.spacing["sm"]))
        
        persona_var = tk.StringVar(value="researcher")
        personas = ["researcher", "coder", "critic", "synthesizer", "planner", "architect", "custom"]
        for p in personas:
            rb = ttk.Radiobutton(form, text=p.title(), variable=persona_var,
                                value=p, command=lambda: self._on_persona_change(p, custom_frame))
            rb.pack(anchor="w", pady=1)
        
        # Custom prompt (shown for custom persona)
        custom_frame = tk.Frame(top, bg=self.colors["bg"])
        custom_frame.pack(fill="x", pady=(self.spacing["sm"], 0))
        tk.Label(custom_frame, text="Custom System Prompt",
                 bg=self.colors["bg"], fg=self.colors["text"],
                 font=self.fonts["ui"]).pack(anchor="w")
        custom_prompt = tk.Text(custom_frame, height=4, bg=self.colors["surface"],
                               fg=self.colors["text"], font=self.fonts["ui"],
                               relief="flat", bd=1)
        custom_prompt.pack(fill="x", pady=(self.spacing["xs"], 0))
        custom_frame.pack_forget()  # Hidden initially
        
        def _on_persona_change(p, frame):
            if p == "custom":
                frame.pack(fill="x", pady=(self.spacing["sm"], 0))
            else:
                frame.pack_forget()
        
        # Tools/Capabilities
        tk.Label(form, text="Tools (Capabilities)", bg=self.colors["bg"],
                 fg=self.colors["text"], font=self.fonts["ui_bold"]).pack(anchor="w", pady=(self.spacing["lg"], self.spacing["sm"]))
        
        caps = ["terminal", "filesystem", "web_search", "git", "lsp", "static_analysis", 
                "security_audit", "code_review", "system_design", "web_search",
                "document_analysis", "synthesis", "task_planning", "capacity_planning"]
        cap_vars = {}
        cap_frame = tk.Frame(top, bg=self.colors["bg"])
        cap_frame.pack(fill="x", pady=self.spacing["sm"])
        
        for i, cap in enumerate(caps):
            var = tk.BooleanVar()
            cap_vars[cap] = var
            cb = ttk.Checkbutton(cap_frame, text=cap, variable=var)
            cb.grid(row=i // 3, column=i % 3, sticky="w", padx=self.spacing["sm"], pady=2)
        
        # Initial context
        tk.Label(form, text="Initial Context (JSON)", bg=self.colors["bg"],
                 fg=self.colors["text"], font=self.fonts["ui_bold"]).pack(anchor="w", pady=(self.spacing["lg"], self.spacing["sm"]))
        
        context_text = tk.Text(top, height=5, bg=self.colors["surface"], fg=self.colors["text"],
                               font=("Consolas", 9), relief="flat", bd=1)
        context_text.pack(fill="x", pady=(0, self.spacing["lg"]))
        context_text.insert("1.0", "{}")
        
        def on_create():
            persona = persona_var.get()
            custom_prompt = custom_prompt.get("1.0", "end").strip() if persona == "custom" else ""
            tools = [cap for cap, var in cap_vars.items() if var.get()]
            
            try:
                context = json.loads(context_text.get("1.0", "end").strip() or "{}")
            except json.JSONDecodeError as e:
                messagebox.showerror("Toolshed", f"Invalid JSON: {e}", parent=top)
                return
            
            # Call agent_orchestrator.spawn_agent
            def spawn():
                result = rt.dispatch("agent_orchestrator", {
                    "operation": "spawn_agent",
                    "persona": persona,
                    "custom_prompt": custom_prompt,
                    "tools": tools,
                    "context": context,
                })
                return result
            
            def done(result):
                if result.get("status") == "ok":
                    messagebox.showinfo("Toolshed", f"Agent {result.get('agent_id')} spawned!", parent=top)
                    top.destroy()
                    self._load_agents()
                else:
                    messagebox.showerror("Toolshed", result.get("message", "Failed to create agent"), parent=top)
            
            self.app.run_async(spawn, done)
        
        btn_frame = tk.Frame(top, bg=self.colors["bg"])
        btn_frame.pack(fill="x", padx=self.spacing["xl"], pady=self.spacing["xl"])
        ModernButton(btn_frame, text="Create Agent", style="primary", command=on_create).pack(side="right")
        ModernButton(btn_frame, text="Cancel", style="secondary", command=top.destroy).pack(side="right", padx=self.spacing["sm"])
    
    def _on_agent_action(self, agent_id: str, action: str):
        """Handle agent card actions."""
        agent = next((a for a in self.all_agents if a.get("agent_id") == agent_id or a.get("id") == agent_id), None)
        if not agent:
            return
        
        if action == "Open":
            # Navigate to agent detail (could open a detail panel)
            messagebox.showinfo("Toolshed", f"Opening agent {agent_id}\nPersona: {agent.get('persona', 'N/A')}\nStatus: {agent.get('status', 'N/A')}")
        
        elif action == "Run Task":
            # Show task dialog
            self._run_task_dialog(agent)
        
        elif action == "Terminate":
            if messagebox.askyesno("Toolshed", f"Terminate agent {agent.get('agent_id', agent_id)}?"):
                def terminate():
                    return rt.dispatch("agent_orchestrator", {
                        "operation": "terminate_agent",
                        "agent_id": agent.get("agent_id", agent_id)
                    })
                
                def done(result):
                    if result.get("status") == "ok":
                        messagebox.showinfo("Toolshed", f"Agent terminated")
                        self._load_agents()
                    else:
                        messagebox.showerror("Toolshed", result.get("message", "Failed to terminate"))
                
                self.app.run_async(terminate, done)
    
    def _run_task_dialog(self, agent: Dict):
        """Show dialog to run a task on the agent."""
        top = tk.Toplevel(self.app)
        top.title(f"Run Task on {agent.get('persona', 'Agent')}")
        top.geometry("500x400")
        top.configure(bg=self.colors["bg"])
        top.transient(self.app)
        
        form = tk.Frame(top, bg=self.colors["bg"])
        form.pack(fill="both", expand=True, padx=self.spacing["xl"], pady=self.spacing["xl"])
        
        tk.Label(form, text="Task Description", bg=self.colors["bg"], fg=self.colors["text"],
                 font=self.fonts["ui_bold"]).pack(anchor="w")
        
        desc_text = tk.Text(form, height=4, bg=self.colors["surface"], fg=self.colors["text"],
                           font=self.fonts["ui"], relief="flat", bd=1)
        desc_text.pack(fill="x", pady=(self.spacing["sm"], self.spacing["md"]))
        
        tk.Label(form, text="Expected Output (optional)", bg=self.colors["bg"],
                 fg=self.colors["text"], font=self.fonts["ui"]).pack(anchor="w")
        
        expected_text = tk.Text(form, height=2, bg=self.colors["surface"], fg=self.colors["text"],
                               font=self.fonts["ui"], relief="flat", bd=1)
        expected_text.pack(fill="x", pady=(self.spacing["sm"], self.spacing["md"]))
        
        tk.Label(form, text="Input Data (JSON, optional)", bg=self.colors["bg"],
                 fg=self.colors["text"], font=self.fonts["ui"]).pack(anchor="w")
        
        input_text = tk.Text(form, height=3, bg=self.colors["surface"], fg=self.colors["text"],
                            font=("Consolas", 9), relief="flat", bd=1)
        input_text.pack(fill="x", pady=(self.spacing["sm"], self.spacing["md"]))
        input_text.insert("1.0", "{}")
        
        def run_task():
            try:
                input_data = json.loads(input_text.get("1.0", "end").strip() or "{}")
            except json.JSONDecodeError as e:
                messagebox.showerror("Toolshed", f"Invalid JSON: {e}", parent=top)
                return
            
            def run():
                return rt.dispatch("agent_orchestrator", {
                    "operation": "run_task",
                    "agent_id": agent.get("agent_id"),
                    "task": {
                        "description": desc_text.get("1.0", "end").strip(),
                        "expected_output": expected_text.get("1.0", "end").strip(),
                        "input_data": input_data,
                    }
                })
            
            def done(result):
                if result.get("status") == "ok":
                    messagebox.showinfo("Toolshed", f"Task completed!\n\n{result.get('result', '')[:500]}", parent=top)
                    top.destroy()
                else:
                    messagebox.showerror("Toolshed", result.get("message", "Task failed"), parent=top)
            
            self.app.run_async(run, done)
        
        btn_frame = tk.Frame(top, bg=self.colors["bg"])
        btn_frame.pack(fill="x", padx=self.spacing["xl"], pady=self.spacing["xl"])
        ModernButton(btn_frame, text="Run Task", style="primary", command=run_task).pack(side="right")
        ModernButton(btn_frame, text="Cancel", style="secondary", command=top.destroy).pack(side="right", padx=self.spacing["sm"])


def build(app):
    AgentsManagerPage(app).build()


PAGES = [{"iid": "agents-page", "label": "Agents", "parent": None, "build": build}]