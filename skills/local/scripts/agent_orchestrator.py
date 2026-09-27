#!/usr/bin/env python3
"""agent_orchestrator - Manage multiple AI agents with shared context.

Storage: <toolshed_root>/state/stores/agent_orchestrator/
  agents/               - per-agent state files
  shared_context.json   - CRDT-based shared context
"""
import json
import os
import sys
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "_lib"))
sys.path.insert(0, str(Path(__file__).resolve().parents[2].parent))
import toolshed_common as tc
from agents.runtime.toolshed_runtime import dispatch as rt_dispatch

STORE_DIR = tc.toolshed_root() / "state" / "stores" / "agent_orchestrator"
AGENTS_DIR = STORE_DIR / "agents"
SHARED_CTX_FILE = STORE_DIR / "shared_context.json"

VALID_PERSONAS = {"researcher", "coder", "critic", "synthesizer", "planner", "custom"}
VALID_STATUSES = {"idle", "running", "paused", "completed", "failed", "terminated"}
DEFAULT_MAX_AGENTS = 5


def _ensure_store():
    AGENTS_DIR.mkdir(parents=True, exist_ok=True)
    if not SHARED_CTX_FILE.exists():
        tc.atomic_write(SHARED_CTX_FILE, json.dumps({"data": {}, "version": 0}, indent=2))


def _agent_file(agent_id: str) -> Path:
    return AGENTS_DIR / f"{agent_id}.json"


def _load_agent(agent_id: str) -> Optional[Dict]:
    path = _agent_file(agent_id)
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def _save_agent(agent_id: str, data: Dict):
    path = _agent_file(agent_id)
    with tc.file_lock(path):
        tc.atomic_write(path, json.dumps(data, indent=2, sort_keys=True))


def _load_shared_context() -> Dict:
    try:
        return json.loads(SHARED_CTX_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {"data": {}, "version": 0}


def _save_shared_context(ctx: Dict):
    with tc.file_lock(SHARED_CTX_FILE):
        tc.atomic_write(SHARED_CTX_FILE, json.dumps(ctx, indent=2, sort_keys=True))


def _merge_crdt(local: Dict, remote: Dict) -> Dict:
    """Simple last-writer-wins CRDT merge for shared context."""
    merged = dict(local)
    for k, v in remote.items():
        if k not in merged or isinstance(v, dict) and isinstance(merged.get(k), dict):
            merged[k] = _merge_crdt(merged.get(k, {}), v) if isinstance(v, dict) else v
        else:
            merged[k] = v
    return merged


def _publish_agent_event(agent_id: str, event_type: str, data: Dict):
    try:
        rt_dispatch("agent_message_bus", {
            "operation": "publish",
            "topic": f"agent.{agent_id}.events",
            "payload": {"event": event_type, "agent_id": agent_id, "data": data, "timestamp": time.time()}
        })   # as the calling actor (TOOLSHED_ACTOR); a made-up actor has no role and is always denied
    except Exception:
        pass


def _get_available_tools() -> List[str]:
    """Get list of available skill names from runtime."""
    from agents.runtime.toolshed_runtime import discover_skills
    skills = list(discover_skills().keys())
    # Also allow skill.operation format
    expanded = set(skills)
    for s in skills:
        expanded.add(f"{s}.*")  # wildcard for any operation
    return list(expanded)


def _is_tool_allowed(tool: str, available: List[str]) -> bool:
    """Check if tool is allowed (exact match or skill.* wildcard)."""
    if tool in available:
        return True
    # Check skill.* pattern
    if "." in tool:
        skill_name = tool.split(".")[0]
        if skill_name in available or f"{skill_name}.*" in available:
            return True
    return False


def run(req):
    _ensure_store()
    op = req.get("operation")
    if op not in ("spawn_agent", "run_task", "get_status", "share_context", "terminate_agent",
                   "list_agents", "get_agent_context", "update_agent_context"):
        return tc.err(tc.ERR_INVALID_INPUT, f"unknown operation {op!r}")

    cfg = tc.load_config_section("notebook.yaml", "agent_orchestrator") or {}
    max_agents = cfg.get("max_concurrent_agents", DEFAULT_MAX_AGENTS)
    available_tools = _get_available_tools()

    if op == "spawn_agent":
        persona = req.get("persona")
        if persona not in VALID_PERSONAS:
            return tc.err(tc.ERR_INVALID_INPUT, f"persona must be one of {sorted(VALID_PERSONAS)}")
        if persona == "custom" and not req.get("custom_prompt"):
            return tc.err(tc.ERR_INVALID_INPUT, "custom_prompt required for custom persona")

        tools = req.get("tools", [])
        for t in tools:
            if not _is_tool_allowed(t, available_tools):
                return tc.err(tc.ERR_INVALID_INPUT, f"tool {t} not available")

        active_count = sum(1 for f in AGENTS_DIR.glob("*.json")
                          if _load_agent(f.stem).get("status") in ("idle", "running"))
        if active_count >= 5:
            return tc.err(tc.ERR_QUOTA_EXCEEDED, f"max {max_agents} concurrent agents")

        agent_id = req.get("agent_id") or f"agent-{uuid.uuid4().hex[:8]}"
        if _agent_file(agent_id).exists():
            return tc.err(tc.ERR_CONFLICT, f"agent_id {agent_id} already exists")

        custom_prompt = req.get("custom_prompt")
        if persona == "custom":
            system_prompt = custom_prompt
        else:
            cfg_ac = tc.load_config_section("notebook.yaml", "agent_orchestrator") or {}
            system_prompt = cfg_ac.get("default_personas", {}).get(persona, {}).get("system_prompt", "")

        now = time.time()
        agent = {
            "agent_id": agent_id,
            "persona": persona,
            "custom_prompt": custom_prompt,
            "system_prompt": system_prompt,
            "tools": tools,
            "status": "idle",
            "created_at": now,
            "last_active": now,
            "context": req.get("context", {}),
            "shared_context": req.get("shared", False),
            "current_task": None,
            "tokens_used": 0,
            "cost_usd": 0.0,
        }
        _save_agent(agent_id, agent)

        # Register in session registry
        try:
            rt_dispatch("agent_session_registry", {
                "operation": "register",
                "agent_id": agent_id,
                "agent_type": "custom",
                "capabilities": tools,
                "metadata": {"persona": persona, "orchestrator": True}
            })
        except Exception:
            pass

        _publish_agent_event(agent_id, "spawned", {"persona": persona, "tools": tools})
        return tc.ok(agent_id=agent_id, persona=persona, agent_status="idle", created_at=now,
                     tools=tools, context_keys=list(agent["context"].keys()))

    agent_id = req.get("agent_id")
    agent = None
    if op != "list_agents":                  # the only operation that isn't about one agent
        if not agent_id:
            return tc.err(tc.ERR_INVALID_INPUT, "agent_id required")
        agent = _load_agent(agent_id)
        if not agent:
            return tc.err(tc.ERR_NOT_FOUND, f"agent {agent_id!r} not found")

    if op == "run_task":
        task = req.get("task")
        if not task or not isinstance(task, dict):
            return tc.err(tc.ERR_INVALID_INPUT, "task object required")
        description = task.get("description")
        if not description:
            return tc.err(tc.ERR_INVALID_INPUT, "task.description required")

        task_id = f"task-{uuid.uuid4().hex[:8]}"
        timeout = task.get("timeout_sec", 300)
        input_data = task.get("input_data", {})
        expected = task.get("expected_output", "")

        # Build prompt with context
        context = {**agent.get("context", {}), **task.get("context", {})}
        shared = _load_shared_context() if agent.get("shared_context") else {"data": {}}
        prompt = f"""Task: {description}

Expected Output: {expected}

Input Data: {json.dumps(input_data, indent=2)}

Agent Context: {json.dumps(context, indent=2)}

Shared Context: {json.dumps(shared.get("data", {}), indent=2)}

You are a {agent["persona"]} agent. {agent["system_prompt"]}
Available tools: {", ".join(agent["tools"]) if agent["tools"] else "none"}

Execute the task and provide the result."""

        messages = [
            {"role": "system", "content": agent["system_prompt"]},
            {"role": "user", "content": prompt}
        ]

        agent["status"] = "running"
        agent["current_task"] = {"task_id": task_id, "description": description, "started_at": time.time()}
        _save_agent(agent_id, agent)
        _publish_agent_event(agent_id, "task_started", {"task_id": task_id, "description": description})

        start = time.time()
        try:
            # Call model_gateway with agent's tools available
            result = rt_dispatch("model_gateway", {
                "operation": "chat",
                "task_type": "coding" if agent["persona"] == "coder" else "creative",
                "messages": messages,
                "temperature": 0.7,
                "max_tokens": 4000,
            })
            elapsed = time.time() - start

            if result.get("status") != "ok":
                agent["status"] = "failed"
                agent["current_task"] = None
                _save_agent(agent_id, agent)
                _publish_agent_event(agent_id, "task_failed", {"task_id": task_id, "error": result.get("message")})
                return tc.err(tc.ERR_NOT_IMPLEMENTED, result.get("message"))

            response = result.get("response", {})
            content = response.get("choices", [{}])[0].get("message", {}).get("content", "")
            usage = response.get("usage", {})

            # Update agent stats
            prompt_tokens = usage.get("prompt_tokens", 0)
            completion_tokens = usage.get("completion_tokens", 0)
            cost = 0.0  # model_gateway records cost
            agent["tokens_used"] += prompt_tokens + completion_tokens
            agent["cost_usd"] += cost

            agent["status"] = "idle"
            agent["current_task"] = None
            agent["last_active"] = time.time()
            agent["context"]["last_result"] = content
            _save_agent(agent_id, agent)

            _publish_agent_event(agent_id, "task_completed", {"task_id": task_id, "elapsed_sec": elapsed})

            return tc.ok(
                agent_id=agent_id,
                task_id=task_id,
                status="completed",
                result=content,
                started_at=start,
                completed_at=time.time(),
                tokens_used=prompt_tokens + completion_tokens,
                cost_usd=cost,
            )

        except Exception as e:
            agent["status"] = "failed"
            agent["current_task"] = None
            _save_agent(agent_id, agent)
            _publish_agent_event(agent_id, "task_failed", {"task_id": task_id, "error": str(e)})
            return tc.err(tc.ERR_NOT_IMPLEMENTED, f"task execution failed: {e}")

    elif op == "get_status":
        return tc.ok(
            agent_id=agent["agent_id"],
            persona=agent["persona"],
            status=agent["status"],
            tools=agent["tools"],
            context_keys=list(agent.get("context", {}).keys()),
            created_at=agent["created_at"],
            last_active=agent["last_active"],
            tokens_used=agent["tokens_used"],
            cost_usd=agent["cost_usd"],
            current_task=agent.get("current_task"),
        )

    elif op == "share_context":
        context_data = req.get("context_data")
        if not context_data:
            return tc.err(tc.ERR_INVALID_INPUT, "context_data required")
        target = req.get("target_agent_id", "all")
        shared = _load_shared_context()
        merged = _merge_crdt(shared["data"], context_data)
        shared["data"] = merged
        shared["version"] += 1
        _save_shared_context(shared)

        # Notify affected agents
        agents = [f.stem for f in AGENTS_DIR.glob("*.json")]
        for aid in agents:
            a = _load_agent(aid)
            if a and a.get("shared_context") and (target == "all" or target == aid):
                a["context"] = _merge_crdt(a.get("context", {}), context_data)
                _save_agent(aid, a)
                _publish_agent_event(aid, "context_updated", {"source_agent": agent_id, "keys": list(context_data.keys())})

        return tc.ok(agent_id=agent_id, context_data=context_data, updated_at=time.time())

    elif op == "update_agent_context":
        context_data = req.get("context_data")
        if not context_data:
            return tc.err(tc.ERR_INVALID_INPUT, "context_data required")
        agent["context"].update(context_data)
        agent["last_active"] = time.time()
        _save_agent(agent_id, agent)
        return tc.ok(agent_id=agent_id, context_data=context_data, updated_at=time.time())

    elif op == "terminate_agent":
        agent["status"] = "terminated"
        agent["terminated_at"] = time.time()
        _save_agent(agent_id, agent)
        _publish_agent_event(agent_id, "terminated", {})
        # Deregister from session registry
        try:
            rt_dispatch("agent_session_registry", {"operation": "deregister", "agent_id": agent_id})
        except Exception:
            pass
        return tc.ok(agent_id=agent_id, agent_status="terminated")

    elif op == "list_agents":
        agents = []
        for f in AGENTS_DIR.glob("*.json"):
            a = _load_agent(f.stem)
            if a:
                agents.append({
                    "agent_id": a["agent_id"],
                    "persona": a["persona"],
                    "status": a["status"],
                    "tools": a["tools"],
                    "context_keys": list(a.get("context", {}).keys()),
                    "created_at": a["created_at"],
                    "last_active": a["last_active"],
                })
        return tc.ok(agents=sorted(agents, key=lambda x: x["created_at"], reverse=True))

    elif op == "get_agent_context":
        return tc.ok(agent_id=agent_id, context=agent.get("context", {}), shared_context=_load_shared_context())

    elif op == "update_agent_context":
        context_data = req.get("context_data")
        if not context_data:
            return tc.err(tc.ERR_INVALID_INPUT, "context_data required")
        agent["context"].update(context_data)
        agent["last_active"] = time.time()
        _save_agent(agent_id, agent)
        return tc.ok(agent_id=agent_id, context_data=context_data, updated_at=time.time())

    return tc.err(tc.ERR_NOT_IMPLEMENTED, f"operation {op} not implemented")


if __name__ == "__main__":
    tc.emit_and_exit(run(tc.read_stdin_or_arg()))