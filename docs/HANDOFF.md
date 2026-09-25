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
| 5 Skills implementation | done | 29 scripts, stdlib-only (+4 agent_* coordination, +3 Windows skills 2026-09-26) |
| 6 Agents implementation | done | `agents/runtime/toolshed_runtime.py` + `toolshed.py` CLI |
| extra | done | desktop launcher, Claude Code deploy, imports from other projects, opt-in observation hook |
| 7 Plugins | **done** | `plugins/*.py`: terminal, filesystem, remote_access, hypervisor_api, cluster_api over `dispatch()` |
| 8 Testing | **done** | `tests/`: 140 tests (unittest, pytest optional), isolated temp root; live SSH test opt-in via TOOLSHED_LIVE_MACHINE |
| 9 Docs + examples | **done** | ARCHITECTURE, SAFETY_MODEL, SKILL_PROTOCOLS, AGENT_PATTERNS, 4 example playbooks |

## Skills (29)

- local / local_agent: filesystem_ops, terminal_exec, process_manager, system_profile, session_dispatch,
  shared_store*, app_packager*, agent_session_registry, agent_workflow_coordinator (Claude Code),
  agent_message_bus, agent_knowledge_share (opencode) - multi-agent coordination, storage in state/stores/
- local / Windows: windows_service_manager (changes only for local.service_control_allowlist),
  windows_event_log (read-only), scheduled_task_manager (creates only Toolshed-* tasks that run a skill)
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
- `config/permissions.yaml`: `local-operator` [Tree] = local skills + restricted_exec; `infra-operator` [Tree] =
  remote/VM/cluster skills, `allowed_targets: [wsl-ubuntu, wsl-kvm, wsl-k3s]`. Roles union.
- `sandbox_exec` fails closed without Docker (it used to run the "untrusted" command on the host).
- Remote access is key-only with Toolshed's own `state/known_hosts`; hypervisor/cluster CLIs can run on a
  machine over SSH via `via:` (Windows has no virsh/kubectl).
- `process_manager` reports `state` (not `status`) and treats zombies as dead (some inits never reap).
- Sandbox on `D:/toolshed_sandbox`, app_packager output under `D:/toolshed_builds` (`local.yaml`).

## Verified vs. not (as of 2026-09-25)

- Windows 10 / Python 3.14, live through `dispatch()`: system_profile, filesystem_ops (UTF-8, sandbox
  refusals), restricted_exec, untrusted terminal_exec routing, process_manager start/status/stop (tree kill),
  shared_store, audit_logger, app_packager (built, released, zipped and ran an exe on D:), sandbox_exec refusal,
  permission denials. Launcher: opens from the desktop shortcut, Run / Run in terminal work, D: write and
  sandbox-escape refusal checked in the UI. 23 Claude Code skills deployed.
- Remote/VM/cluster: every code path tested hermetically (ssh/scp commands asserted, real ssh/scp binaries
  run against a closed port). **Not yet run against a live host**: the WSL SSH server isn't installed
  (see Open items).
- Linux (earlier cloud session): local + safety skills, launcher under Xvfb, concurrency.

## First steps on resume

1. `python -m pytest tests -q` - expect all pass (1 skip = live SSH test).
2. Repo: https://github.com/Treesmurfzzzs/Toolshed (private, branch `main`).
3. If Tree has run `python deploy/wsl_remote_setup.py [--with-kvm] [--with-k3s]`: open a WSL window, then
   `TOOLSHED_LIVE_MACHINE=wsl-ubuntu python -m pytest tests/test_remote.py -k Live` and try
   `examples/*.md` against wsl-kvm / wsl-k3s; fix what breaks.

## Open items

- **Two agents work on this repo** (Claude Code + opencode). Split decided by Tree 2026-09-26: opencode owns
  agent_message_bus + agent_knowledge_share; Claude Code owns agent_session_registry, agent_workflow_coordinator,
  skills/_lib/agent_bus.py and integration (runtime, deploy, tests). Notes go in shared_store namespace `toolshed`.
- agent_message_bus (opencode): unlocked first write of _subscriptions.json races on Windows (skipped test);
  history offsets shift after eviction. Details: shared_store toolshed/bugs_for_opencode.
- The 3 Windows skills are not in any role yet (waiting for Tree's OK).

- **WSL remote target needs Tree**: Claude Code's auto-mode blocked Claude from installing an SSH server
  (persistence). Tree runs `python deploy/wsl_remote_setup.py` (idempotent, key-only, scoped sudo for
  `toolshed-demo` only); `--with-kvm` adds libvirt + a 64 MB test VM, `--with-k3s` adds k3s (downloads
  from get.k3s.io). WSL idles out: keep a WSL window open while using it.
- No Docker on this PC: `sandbox_exec` always refuses; untrusted shell goes to `restricted_exec`.
- 13th_State_Hierarchy security finding (reported, not fixed - that repo has its own rules): its Quaestor
  shell allowlist includes `python`, and `find -exec` / `git diff --output=` pass its checks.
- Orchestration beyond the state registry/events (event loop, allocator, failure recovery) is spec only.
- `~/toolshed_sandbox` on C: is an empty leftover from before the D: move.
