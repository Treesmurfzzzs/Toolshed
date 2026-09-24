# Handoff - resume point (2026-09-25, updated after Phase 8 + fixes)

Built in a Claude Cowork session (Sonnet 5, then Opus 5.5). This file is the state of play; `CLAUDE.md`
holds the standing rules.

## Status by phase

| Phase | State | Notes |
|---|---|---|
| 1 Planning | done | directory tree scaffolded |
| 2 Skill specs | done | 22 specs under `skills/` |
| 3 Agent logic | done | decision trees in `agents/*.md` |
| 4 Orchestration design | done (spec) | `orchestration/*.md`; only the state registry + events are implemented (in the runtime) |
| 5 Skills implementation | done | 22 scripts, stdlib-only |
| 6 Agents implementation | done | `agents/runtime/toolshed_runtime.py` + `toolshed.py` CLI |
| extra | done | desktop launcher, Claude Code deploy, imports from other projects, opt-in observation hook |
| 7 Plugins | not started, needs approval | `plugins/*.md` are specs only |
| 8 Testing | **done (first pass)** | `tests/`: 91 tests, unittest (pytest optional), isolated temp root; all pass. The 4 bugs it found are fixed |
| 9 Docs + examples | partial | QUICK_START + IMPORTS written; ARCHITECTURE/SKILL_PROTOCOLS/AGENT_PATTERNS/SAFETY_MODEL and `examples/` are stubs |

## Skills (22)

- local / local_agent: filesystem_ops, terminal_exec, process_manager, system_profile, session_dispatch,
  shared_store*, app_packager*
- remote / remote_agent: remote_shell, remote_filesystem, remote_monitor, remote_service_manager (ssh/scp CLI)
- hypervisor / hypervisor_agent: hypervisor_manager, vm_lifecycle, vm_remote_access (KVM via virsh only)
- cluster / cluster_agent: cluster_node_discovery, cluster_job_dispatch, cluster_health_monitor,
  cluster_sync (Kubernetes via kubectl only)
- safety / safety_agent: sandbox_exec, permission_guard, audit_logger, restricted_exec*

`*` imported - see `docs/IMPORTS.md`. Proxmox, vSphere, Nomad, Slurm, mDNS, CRDT/consensus sync and
`vm_lifecycle create` return ERR_NOT_IMPLEMENTED on purpose.

## Key decisions (don't undo without asking)

- Launcher is native tkinter, one-click desktop shortcut (`Install Desktop Shortcut.bat` makes
  `Desktop\Toolshed.lnk`; `Toolshed.pyw` also works). Tree explicitly ruled out a web/localhost dashboard.
- Every call goes through `dispatch()`: permission_guard first (fail closed), untrusted `terminal_exec`
  -> `sandbox_exec` if Docker is reachable else `restricted_exec` (never an unsandboxed shell), retries only
  for read-only calls, audit + `logs/events.jsonl` + `logs/state_registry.json` (locked, atomic).
- Deployed Claude Code skills call `toolshed.py run`, never the scripts, so permissions/audit always apply.
- `config/permissions.yaml`: role `local-operator` (members [Tree]) = local skills + restricted_exec;
  role `infra-operator` (remote/VM/cluster) has no members yet.
- `process_manager` reports `state` (not `status`) and treats zombies as dead (some inits never reap).

## Verified vs. not

- Verified on Linux (cloud sandbox): all local + safety skills, runtime allow/deny/routing/retry, deploy +
  undeploy, hook install/uninstall round-trip, launcher rendered under Xvfb, app_packager built a real exe,
  concurrency (30/30 store writes, 60/60 audit lines).
- Verified on Windows 10 / Python 3.14 (2026-09-25, Claude Code): `check`, `system_profile`, py_compile of
  every file, full test suite. Fixed: uptime was always null on Windows; `check --fix` creates the sandbox.
- Launcher verified on Windows (2026-09-25): `Install Desktop Shortcut.bat` made `Desktop\Toolshed.lnk`,
  the launcher opens from it and "Run in terminal" opens cmd.
- Fixed after Phase 8 (2026-09-25): restricted_exec drive-relative path escape (`C:x` / `D:x` args now
  checked against the sandbox), backslash-preserving `command` splitting on Windows, working no-PyYAML
  config parser (filesystem_ops now shares it), UTF-8 text I/O in filesystem_ops/config/permission_guard.
- Sandbox moved to `D:/toolshed_sandbox` (isolated drive; `~/toolshed_sandbox` on C: left in place, empty).
  All 22 skills + index deployed to `~/.claude/skills` via `toolshed.py deploy`. Verified in the launcher:
  Environment shows the D: sandbox ok, a UTF-8 filesystem_ops write to D: succeeds, and restricted_exec
  `cat C:toolshed_escape_probe.txt` is refused with ERR_PERMISSION_DENIED.
- Never run against real SSH hosts, hypervisors or clusters (none were available).

## First steps on resume

1. `python -m pytest tests -q` - expect all pass.
2. Code lives in the private repo https://github.com/Treesmurfzzzs/Toolshed (branch `main`).
3. Ask Tree what's next: Phase 7 (plugins), extra backends, or Phase 9 docs. Optional: an `out_dir` for
   app_packager so builds can go to D: (currently always `<project>/dist` and `/release`).

## Open items

- 13th_State_Hierarchy security finding (reported, not fixed - that repo has its own rules): its Quaestor
  shell allowlist includes `python`, and `find -exec` / `git diff --output=` pass its checks.
- Config inventories (`machines/hypervisors/clusters.yaml`) still hold `example-*` placeholders.
- `docs/` stubs and `examples/` playbooks pending (Phase 9).
