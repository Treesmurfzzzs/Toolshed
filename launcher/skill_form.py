"""Payload forms generated from a skill's Input Contract, and the skill-library grouping.

Each contract line `- name (spec)` becomes a field: an enum becomes a drop-down, a bool a
yes/no/unset drop-down, an int a number field, lists and maps take JSON, anything else is
text. The JSON editor stays the source of truth - the form reads from and writes to it -
so fields the contract doesn't describe are never lost.
"""
import json
import re
import tkinter as tk
from tkinter import ttk

import toolshed_runtime as rt

# Local skills are too many for one flat list; everything not named here lands in "Other".
LOCAL_GROUPS = {
    "System & files": ("system_profile", "filesystem_ops", "terminal_exec", "process_manager", "session_dispatch",
                       "file_watcher", "environment_capture", "health_check", "app_packager", "clipboard_manager"),
    "Windows": ("windows_service_manager", "windows_event_log", "scheduled_task_manager"),
    "Agents & workflows": ("agent_session_registry", "agent_message_bus", "agent_knowledge_share",
                           "agent_workflow_coordinator", "shared_store", "workflow_template_manager",
                           "pipeline_executor", "workflow_deployer", "token_budget_manager",
                           "context_summarizer", "context_compressor"),
    "Notebook": ("source_manager", "model_gateway", "agent_orchestrator", "workspace_manager", "studio_producer"),
}


def local_group(name):
    return next((group for group, names in LOCAL_GROUPS.items() if name in names), "Other")


def matches(skill, query):
    query = query.lower().strip()
    return not query or query in skill["name"].lower() or query in " ".join(skill["purpose"].split()).lower()


def field_kind(spec):
    """(kind, choices) for a contract spec such as 'enum: a|b, required' or 'int, optional, default 30'."""
    enum = re.search(r"enum:\s*([\w|.-]+)", spec)
    if enum:
        return "enum", enum.group(1).split("|")
    head = spec.split(",")[0].strip().lower()
    # "list", "map", and mixed types such as "string or list" / "int or list": JSON, with a bare word
    # still accepted as plain text by dump()
    if re.search(r"\b(list|map|object|array|any|dict)\b", head) or " or " in head:
        return "json", None
    if head.startswith("bool"):
        return "bool", ["", "true", "false"]
    if head.startswith("int") or head.startswith("number") or head.startswith("float"):
        return "number", None
    return "text", None


class PayloadForm:
    """Fields for one skill inside `parent`; load(payload) fills them, dump(base) returns the merged payload."""

    def __init__(self, parent, app, skill):
        C, UI = app.theme["C"], app.theme["UI"]
        self.frame = tk.Frame(parent, bg=C["card"])
        self.fields = {}
        params = rt.contract_params(skill)
        if not params:
            tk.Label(self.frame, text="This skill's contract lists no fields - use the JSON view.",
                     bg=C["card"], fg=C["muted"]).pack(anchor="w", padx=4, pady=6)
        for row, (name, spec, required) in enumerate(params):
            kind, choices = field_kind(spec)
            label = tk.Label(self.frame, text=name + (" *" if required else ""), bg=C["card"],
                             font=(UI, 9, "bold" if required else "normal"), anchor="w")
            label.grid(row=row, column=0, sticky="w", padx=(4, 10), pady=2)
            var = tk.StringVar()
            if kind in ("enum", "bool"):
                widget = ttk.Combobox(self.frame, textvariable=var, values=([""] + choices) if kind == "enum" else choices,
                                      state="readonly", width=28)
            else:
                widget = ttk.Entry(self.frame, textvariable=var, width=60 if kind in ("json", "text") else 14)
            widget.grid(row=row, column=1, sticky="w", pady=2)
            hint = spec if len(spec) < 90 else spec[:87] + "..."
            tk.Label(self.frame, text=hint, bg=C["card"], fg=C["muted"], font=(UI, 8), anchor="w").grid(
                row=row, column=2, sticky="w", padx=8)
            self.fields[name] = (kind, var)
        self.frame.columnconfigure(2, weight=1)

    def load(self, payload):
        for name, (kind, var) in self.fields.items():
            value = payload.get(name)
            if value is None:
                var.set("")
            elif kind == "json" or (kind == "text" and not isinstance(value, str)):
                var.set(json.dumps(value))
            elif kind == "bool":
                var.set("true" if value else "false")
            else:
                var.set(str(value))

    def dump(self, base=None):
        """base (the JSON editor's payload) merged with the form; raises ValueError naming the bad field."""
        payload = dict(base or {})
        for name, (kind, var) in self.fields.items():
            raw = var.get().strip()
            if raw == "":
                payload.pop(name, None)
                continue
            if kind == "bool":
                payload[name] = raw == "true"
            elif kind == "number":
                try:
                    payload[name] = int(raw) if re.fullmatch(r"-?\d+", raw) else float(raw)
                except ValueError:
                    raise ValueError(f"{name} must be a number")
            elif kind == "json":
                try:
                    payload[name] = json.loads(raw)
                except ValueError:
                    if raw.startswith(("[", "{")):
                        raise ValueError(f"{name} must be JSON (a list [...] or a map {{...}})")
                    payload[name] = raw          # e.g. a single pid or name
            else:
                payload[name] = raw
        return payload


def recent_runs(skill_name, limit=25):
    """Latest dispatches of this skill from the audit log, newest first."""
    runs = [e for e in rt.tc.audit_query(limit=3000) if e.get("action") == skill_name and "outcome" in e]
    return runs[-limit:][::-1]
