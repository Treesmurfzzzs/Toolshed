# Quick Start

## 1. Open the launcher

Double-click **Install Desktop Shortcut.bat** once. It puts a **Toolshed** icon on your Desktop; from then on
that icon opens the launcher (a normal desktop window, no browser or localhost). You can also double-click
`Toolshed.pyw` in this folder, or run `python toolshed.py launch`.

Needs Python 3.10+ from python.org with tcl/tk (ticked by default in the installer).

## 2. Follow the Setup tutorial page

The launcher's **Setup tutorial** checks each step itself:

1. Python 3.10+
2. Install PyYAML (one click) - without it every skill is refused, because Toolshed fails closed
3. Permissions - `config/permissions.yaml` is default-deny; your OS username must be in a role
4. Sandbox folder - `filesystem_ops` only works inside `local.sandbox_roots` (`config/local.yaml`)
5. Run your first skill (`system_profile`)
6. Terminal handoff via `session_dispatch` (optional)
7. Deploy skills to Claude Code
8. Desktop shortcut
9. to 11. Remote machines, hypervisors, clusters (optional - edit the matching `config/*.yaml`)
12. psutil for richer `system_profile` on Windows (optional)

## 3. Use it from Claude Code

**Deploy all** writes one `SKILL.md` per skill (plus a `toolshed` index skill) to `~/.claude/skills/`.
Restart Claude Code and ask for something like "check this machine's memory" - Claude runs the skill through
`toolshed.py`, so the same permission checks and audit log apply as in the launcher.

## Command line

```
python toolshed.py list                  # skills
python toolshed.py check                 # environment report
python toolshed.py check --fix           # ...and create a missing sandbox folder
python toolshed.py run system_profile    # payload JSON inline, via --file, or on stdin
python toolshed.py deploy | undeploy     # Claude Code skills
python toolshed.py hooks install         # opt-in: log Claude Code tool calls to logs/observed/
```

Skills imported from other projects are listed in `docs/IMPORTS.md`.

## How a run works

`toolshed.py run` -> `agents/runtime/toolshed_runtime.py dispatch()`:
permission_guard (deny = stop) -> route (untrusted `terminal_exec` goes to `sandbox_exec` with Docker, else
`restricted_exec`) -> run the skill script
(read-only calls retry on timeout) -> audit log (`logs/audit.log.jsonl`), events (`logs/events.jsonl`) and state
registry (`logs/state_registry.json`) -> JSON result with a `_meta` block.
