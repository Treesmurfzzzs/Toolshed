# Toolshed - Claude Code instructions

Toolshed is a modular workshop of skills and agents that let Claude act on this PC, remote machines,
hypervisor VMs and clusters - with a permission check and an audit record on every action.
Owner: Tree (architect/director). Read `docs/HANDOFF.md` first for where the build stands.

## Working rules

- **Phase-gated, approval before code.** Propose the plan for a phase and wait for Tree's explicit
  approval before writing implementation code. Specs and docs don't need a gate.
- Keep responses tight; don't waste usage. If a task needs a stronger reasoning model, say so and stop.
- **Stdlib-only Python 3.10+** for anything under `skills/`, `agents/`, `deploy/`, `launcher/`.
  Optional deps (PyYAML, psutil, PyInstaller) must degrade cleanly; PyYAML absence fails *closed*.
- **Windows is the primary target** (Tree's PC). Watch: cmd.exe quoting, no `sh`, NamedTemporaryFile
  can't be reopened, usernames case-insensitive, pythonw has no stdout (use `rt.python_exe()`).
- **Never weaken the safety model**: default-deny permissions, no unsandboxed shell for untrusted input,
  idempotent-only retries, append-only audit. Skills are raw actions; authorization lives in the runtime.
- Don't commit `logs/` or `state/` (runtime output). Don't edit other projects in `Claude Projects/`
  without being asked - `docs/IMPORTS.md` records what was taken from them.

## Layout

```
toolshed.py                     CLI: list | check | run <skill> | deploy | undeploy | hooks | launch
agents/runtime/toolshed_runtime.py   dispatch(): permission_guard -> route -> run -> audit/events/registry
agents/*.md                     5 agent specs (local, remote, hypervisor, cluster, safety)
skills/<category>/<name>.md     skill spec (frontmatter = registry: name, category, agent)
skills/<category>/scripts/<name>.py  implementation; JSON in (stdin/argv) -> JSON out; run(req) function
skills/_lib/toolshed_common.py  shared helpers: config, ok/err envelope, audit_log, file_lock, atomic_write
deploy/claude_code_deploy.py    writes ~/.claude/skills/toolshed-<name>/SKILL.md (calls toolshed.py)
deploy/claude_code_hooks.py     opt-in observation hook in ~/.claude/settings.json
hooks/toolshed_observe.py       the hook itself (logs/observed/, one file per event, always exit 0)
launcher/toolshed_launcher.pyw  tkinter desktop dashboard (NOT a web app - Tree was explicit)
config/*.yaml                   permissions, local, safety, machines, hypervisors, clusters, audit_policy
tests/                          unittest suite (Phase 8); _support.py = isolated temp-root fixture
plugins/*.py (+ .md specs)       Phase 7 Python API over dispatch(): terminal, filesystem, remote_access, ...
deploy/wsl_remote_setup.py      user-run: WSL Ubuntu as a key-only SSH target (+ --with-kvm, --with-k3s)
orchestration/*.md, examples/*.md   design specs / runnable playbooks
```

## Conventions for a new skill

1. Spec `skills/<cat>/<name>.md` using the existing template (Purpose, Input/Output Contract, Validation,
   Retry, Side Effects, Error Codes, Notes). Frontmatter `agent:` decides the owning agent.
2. Script `skills/<cat>/scripts/<name>.py`: `run(req) -> tc.ok(**fields) | tc.err(code, msg)`;
   error codes ERR_INVALID_INPUT / ERR_PERMISSION_DENIED / ERR_TIMEOUT / ERR_NOT_IMPLEMENTED.
   Never use a result field named `status` (it's the envelope key).
3. Add an example to `EXAMPLES` in the runtime, a `WHEN` hint in `claude_code_deploy.py`, and, if it's
   read-only, to `READ_ONLY_SKILLS`/`READ_ONLY_OPS` (enables retries).
4. Add it to a role in `config/permissions.yaml` only if Tree agrees.

## Checks

```
python toolshed.py check
python toolshed.py list
python toolshed.py run system_profile '{"fields":["cpu","mem"]}'
python -m pytest tests -q -rxX   # or: python -m unittest discover -s tests
python -m py_compile <files>
```

Tests use stdlib `unittest` (pytest optional) and run against a temp copy of the tree built by
`tests/_support.py`, so they never touch real `logs/`, `config/` or `~/.claude`. Known bugs are pinned
with `expectedFailure`; fixing one turns it into a failure, so remove the marker in the same change.
