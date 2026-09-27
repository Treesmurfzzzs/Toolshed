"""Deploy Toolshed skills into Claude Code as personal skills.

Each Toolshed skill becomes ~/.claude/skills/toolshed-<name>/SKILL.md, plus a
`toolshed` index skill. The generated SKILL.md tells Claude to call the skill
through `toolshed.py run` (the agent runtime), never the raw script, so
permission checks and the audit trail always apply.

Only folders carrying the .toolshed-managed marker are ever updated or
removed - hand-written skills in the same directory are left alone.
Override the target with the CLAUDE_SKILLS_DIR environment variable.
"""
import json
import os
import shutil
import sys
from pathlib import Path

ROOT = Path(os.environ.get("TOOLSHED_ROOT", Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(ROOT / "agents" / "runtime"))
import toolshed_runtime as rt  # noqa: E402

MARKER = ".toolshed-managed"
INDEX_NAME = "toolshed"

WHEN = {
    "filesystem_ops": "read, write, list, delete or inspect files inside the Toolshed sandbox on this machine",
    "terminal_exec": "run a short shell command on this machine and get its output",
    "process_manager": "start, stop, signal, list or check a background process on this machine",
    "system_profile": "check this machine's CPU, memory, disk, network or uptime",
    "session_dispatch": "a task is long-running, interactive or needs a persistent shell, or the user asks to open it in a terminal",
    "remote_shell": "run a command on a configured remote machine over SSH",
    "remote_filesystem": "read, write, list or delete files on a configured remote machine",
    "remote_monitor": "tail a log, pull metrics or check a process on a remote machine",
    "remote_service_manager": "start, stop, restart or check a systemd service on a remote machine",
    "hypervisor_manager": "list VMs, check hypervisor host resources or tag a VM",
    "vm_lifecycle": "clone, start, stop, snapshot or delete a VM",
    "vm_remote_access": "get a console, VNC/SPICE address or SSH route into a VM",
    "cluster_node_discovery": "list or discover the nodes in a configured cluster",
    "cluster_job_dispatch": "submit a batch job or container to a cluster",
    "cluster_health_monitor": "check node and job health on a cluster",
    "cluster_sync": "push a config value out to every node in a cluster",
    "sandbox_exec": "run an untrusted command in an isolated sandbox",
    "permission_guard": "check whether a user is allowed to run a Toolshed skill",
    "audit_logger": "review what Toolshed has done (the audit trail) or record an audit entry",
    "restricted_exec": "run a read-only command (ls, cat, grep, git status/log/diff...) with no shell and every path confined to the sandbox",
    "shared_store": "leave or read a note, claim or result that other Claude sessions, subagents or scheduled tasks on this machine can see",
    "app_packager": "build a Python app into a standalone .exe and a zipped release folder",
    "windows_service_manager": "check, list, start, stop or restart a Windows service on this PC",
    "windows_event_log": "read this PC's Windows event logs (errors, warnings, a service's log, an event ID)",
    "scheduled_task_manager": "run a Toolshed skill on a schedule (once, daily, weekly, hourly) or inspect Windows scheduled tasks",
    "agent_message_bus": "publish or subscribe to topics for async communication between AI agents (Claude Code, Opencode, custom)",
    "agent_session_registry": "register, discover, and track active AI agent sessions and their capabilities on this machine",
    "agent_workflow_coordinator": "orchestrate multi-step workflows across AI agents with dependencies, checkpoints, and failure recovery",
    "agent_knowledge_share": "store, search, and share insights, patterns, and decisions across AI agent sessions",
    "context_summarizer": "summarize long conversations, logs, or text to manage context bloat",
    "context_compressor": "compress context by deduplication and pattern encoding to reduce token usage",
    "token_budget_manager": "track and enforce token budgets across agent sessions with alerts",
    "remote_context_sync": "synchronize agent context, knowledge, and workflows across machines via SSH",
    "file_watcher": "watch files and directories for changes and emit events for reactive workflows",
    "clipboard_manager": "cross-agent clipboard for sharing text, code, paths, and structured data",
    "environment_capture": "capture and restore complete environment state for reproducibility",
    "workflow_template_manager": "create, manage, and instantiate reusable parameterized workflow templates",
    "pipeline_executor": "execute complex pipelines with parallel steps, conditionals, loops, and transforms",
    "workflow_deployer": "package workflows as executables, scheduled tasks, or scripts for deployment",
    "health_check": "system health and dependency verification for Toolshed runtime and config",
    "source_manager": "ingest, chunk, embed, index, and search knowledge sources (files, URLs, YouTube, GitHub) for AI grounding",
    "model_gateway": "unified LLM gateway for multiple providers (OpenAI, Anthropic, Google, Ollama, etc.) with routing, streaming, and cost tracking",
    "agent_orchestrator": "spawn and manage specialized AI agents (researcher, coder, critic, etc.) with shared context and tool access",
    "workspace_manager": "create and manage collaborative workspaces with sources, agents, chats, and live staging areas for multi-agent teamwork",
    "studio_producer": "generate studio-quality productions (podcasts, guides, FAQs, timelines, briefings, reports, newsletters) from workspace sources using multi-agent orchestration",
    "think_tank": "run a live multi-agent Think Tank for real-time ideation, adversarial peer review, and autonomous deployment of validated ideas through structured critique and deployment pipelines",
}


def claude_skills_dir():
    return Path(os.environ.get("CLAUDE_SKILLS_DIR", Path.home() / ".claude" / "skills"))


def skill_dir(name):
    folder = INDEX_NAME if name == INDEX_NAME else "toolshed-" + name.replace("_", "-")
    return claude_skills_dir() / folder


def is_deployed(name):
    d = skill_dir(name)
    return (d / "SKILL.md").exists() and (d / MARKER).exists()


def deployed_count():
    return sum(1 for n in rt.discover_skills() if is_deployed(n))


def _paths():
    return rt.python_exe(), str(ROOT / "toolshed.py")


def _render(info):
    name = info["name"]
    python, cli = _paths()
    cli_posix = cli.replace("\\", "/")
    python_posix = python.replace("\\", "/")
    example = rt.example_payload(info)
    purpose = " ".join(info["purpose"].split())
    description = (f"{purpose} Toolshed {info['category']} skill, run through {info['agent']} with permission "
                   f"checks and audit logging. Use when you need to {WHEN.get(name, 'use this Toolshed action')}.")
    return f"""---
name: {skill_dir(name).name}
description: {json.dumps(description[:1000])}
---

# Toolshed: {name}

{purpose}

Category: {info['category']} | Agent: {info['agent']}

## How to run

Always go through the Toolshed runtime. It checks `config/permissions.yaml`, retries safe calls and writes
the audit log. Never run the script under `skills/` directly.

bash (Git Bash, WSL, macOS, Linux):

```bash
"{python_posix}" "{cli_posix}" run {name} <<'JSON'
{json.dumps(example, indent=2)}
JSON
```

PowerShell:

```powershell
'{json.dumps(example)}' | & "{python}" "{cli}" run {name}
```

Replace the example values with the real ones. The payload must be a JSON object matching the input contract.

## Input contract

{info['input_contract']}

## Output contract

{info['output_contract']}

Every result is one JSON object with `status` = `ok` or `error`. Errors carry `error_code` and `message`.
`_meta` shows the agent, the permission decision, attempts and duration.

## If it fails

- `ERR_PERMISSION_DENIED`: tell the user which role in `{ROOT / 'config' / 'permissions.yaml'}` needs `{name}`. Do not work around the check.
- `ERR_NOT_IMPLEMENTED`: a backend or CLI tool isn't available (the message says which). Report it.
- `ERR_INVALID_INPUT`: fix the payload using the input contract above.
- For anything long-running or interactive, use `toolshed-session-dispatch` to hand it to a terminal instead.
"""


def _render_index(skills):
    python, cli = _paths()
    rows = "\n".join(f"| `{s['name']}` | {s['category']} | {' '.join(s['purpose'].split())} |"
                     for s in skills.values())
    return f"""---
name: {INDEX_NAME}
description: Toolshed control plane - the catalogue of Toolshed skills for controlling this PC, remote machines, VMs and clusters, and how to run them. Use when the user mentions Toolshed or asks what machine-control actions are available.
---

# Toolshed

Toolshed lives at `{ROOT}`. Each action below is also installed as its own `toolshed-<name>` skill
with its input contract and a ready-to-edit example.

| Skill | Category | What it does |
|---|---|---|
{rows}

List skills: `"{python}" "{cli}" list`
Check the environment: `"{python}" "{cli}" check`
Run a skill: `"{python}" "{cli}" run <skill>` with the JSON payload on stdin.

Everything is default-deny: if a call returns `ERR_PERMISSION_DENIED`, the user has to add the skill to
their role in `{ROOT / 'config' / 'permissions.yaml'}`.
"""


def _write(name, content):
    d = skill_dir(name)
    if d.exists() and not (d / MARKER).exists():
        raise FileExistsError(f"{d} exists and isn't managed by Toolshed - left untouched")
    d.mkdir(parents=True, exist_ok=True)
    (d / "SKILL.md").write_text(content, encoding="utf-8")
    (d / MARKER).write_text(json.dumps({"toolshed_root": str(ROOT)}), encoding="utf-8")
    return d


def deploy(names=None):
    """Deploy the named skills (default: all) plus the index. Returns {name: path|error}."""
    skills = rt.discover_skills()
    names = names or list(skills)
    results = {}
    for name in names:
        if name not in skills:
            results[name] = "error: unknown skill"
            continue
        try:
            results[name] = str(_write(name, _render(skills[name])))
        except OSError as e:
            results[name] = f"error: {e}"
    try:
        results[INDEX_NAME] = str(_write(INDEX_NAME, _render_index(skills)))
    except OSError as e:
        results[INDEX_NAME] = f"error: {e}"
    return results


def undeploy(names=None):
    """Remove Toolshed-managed skill folders (default: all, including the index)."""
    names = names or list(rt.discover_skills()) + [INDEX_NAME]
    removed = []
    for name in names:
        d = skill_dir(name)
        if (d / MARKER).exists():
            shutil.rmtree(d)
            removed.append(str(d))
    return removed


if __name__ == "__main__":
    action = sys.argv[1] if len(sys.argv) > 1 else "deploy"
    targets = sys.argv[2:] or None
    print(json.dumps(deploy(targets) if action == "deploy" else undeploy(targets), indent=2))
