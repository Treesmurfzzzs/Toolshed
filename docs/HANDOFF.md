# Handoff - resume point (2026-10-04, HEAD fd54459)

State of play for whoever picks this up (Claude Code, opencode, or Tree). `CLAUDE.md` holds the standing
rules; this file is what is built, what is held, and what is unverified.

## Status by phase

| Phase | State | Notes |
|---|---|---|
| 1 Planning | done | directory tree scaffolded |
| 2 Skill specs | done | one spec per skill under `skills/<category>/` |
| 3 Agent logic | done | decision trees in `agents/*.md` |
| 4 Orchestration design | done (spec) | `orchestration/*.md`; only the state registry + events are implemented (in the runtime) |
| 5 Skills implementation | done | 46 scripts, stdlib-only |
| 6 Agents implementation | done | `agents/runtime/toolshed_runtime.py` + `toolshed.py` CLI |
| 7 Plugins | done | `plugins/*.py`: terminal, filesystem, remote_access, hypervisor_api, cluster_api over `dispatch()` |
| 8 Testing | done | `tests/`: 252 pass, 2 skipped (live SSH opt-in; message-bus race), isolated temp root |
| 9 Docs + examples | done | ARCHITECTURE, SAFETY_MODEL, SKILL_PROTOCOLS, AGENT_PATTERNS, 4 example playbooks |
| extra | done | desktop launcher, Claude Code deploy, observation hook, Notebook skills, WSL setup script |

## Skills (46)

- **local, core**: filesystem_ops, terminal_exec, process_manager, system_profile, session_dispatch,
  shared_store*, app_packager*, health_check
- **local, agent coordination** (storage in `state/stores/`): agent_session_registry,
  agent_workflow_coordinator, agent_message_bus, agent_knowledge_share
- **local, Windows**: windows_service_manager (changes only for `local.service_control_allowlist`),
  windows_event_log (read-only), scheduled_task_manager (creates only `Toolshed-*` tasks that run a skill)
- **local, Notebook / orchestration** (opencode; see `docs/NOTEBOOK_ARCHITECTURE.md`): source_manager,
  workspace_manager, agent_orchestrator, studio_producer, workflow_template_manager, workflow_deployer,
  context_summarizer, context_compressor, token_budget_manager, file_watcher, clipboard_manager,
  environment_capture, pipeline_executor, model_gateway, think_tank
- **remote**: remote_shell, remote_filesystem, remote_monitor, remote_service_manager, remote_context_sync
- **hypervisor** (KVM via virsh only): hypervisor_manager, vm_lifecycle, vm_remote_access
- **cluster** (Kubernetes via kubectl only): cluster_node_discovery, cluster_job_dispatch,
  cluster_health_monitor, cluster_sync
- **safety**: sandbox_exec, permission_guard, audit_logger, restricted_exec*

`*` imported - see `docs/IMPORTS.md`. Proxmox, vSphere, Nomad, Slurm, mDNS and CRDT/consensus sync return
ERR_NOT_IMPLEMENTED on purpose.

### Held - no role grants these (do not add without Tree's OK)

| Skill | Why |
|---|---|
| think_tank | Broken: every op except `create_session` returns "not implemented". Needs a rewrite. Re-held 2026-10-04. |
| pipeline_executor | Never executes its steps. |
| model_gateway | Calls external LLM providers and spends money - Tree's call. |

## Key decisions (don't undo without asking)

- Every call goes through `dispatch()`: permission_guard first (fail closed), untrusted `terminal_exec`
  -> `sandbox_exec` if Docker is reachable else `restricted_exec` (never an unsandboxed shell), retries only
  for read-only calls (`READ_ONLY_SKILLS` / `READ_ONLY_OPS`), audit + `logs/events.jsonl` +
  `logs/state_registry.json` (locked, atomic).
- Deployed Claude Code skills call `toolshed.py run`, never the scripts, so permissions/audit always apply.
- `config/permissions.yaml`: `local-operator` [Tree] = local skills + restricted_exec; `infra-operator` [Tree] =
  remote/VM/cluster skills, `allowed_targets: [wsl-ubuntu, wsl-kvm, wsl-k3s]`. Roles union. A new grant needs
  Tree's explicit yes each time.
- `sandbox_exec` fails closed without Docker.
- Remote access is key-only with Toolshed's own `state/known_hosts`; hypervisor/cluster CLIs can run on a
  machine over SSH via `via:` (Windows has no virsh/kubectl).
- `vm_lifecycle create` builds a VM from a cloud image in `config/vm_templates.yaml`: https-only download,
  checksum verified against the pinned value or the distro's published listing, cloud-init for the user/key,
  cleanup on failure. VM names are validated for every op before anything reaches the host.
- Result fields are never named `status` (`tc.ok()` moves a stray one to `state`); only the four error codes
  in `CLAUDE.md` exist - the extra names in `toolshed_common` are aliases of ERR_INVALID_INPUT.
- Sandbox on `D:/toolshed_sandbox`, app_packager output under `D:/toolshed_builds` (`local.yaml`). C: is
  nearly full.

## Launcher

Native tkinter, one-click desktop shortcut (`Install Desktop Shortcut.bat`). Tree explicitly ruled out a
web/localhost dashboard.

- `launcher/toolshed_launcher.pyw` is the shell; pages are modules in `launcher/pages/*.py`, each exporting
  `PAGES = [{"iid", "label", "parent", "open", "build"}]`, loaded by `pages.load()`. Add a page by adding a
  module - don't edit the shell for it. `_ui.py` has the shared helpers; `skill_form.py` builds the Run form.
- Pages: Home, Dashboard, Launchpad, Activity Feed, Agents & workflows (live), Agents, Deploy Center,
  Mindmap, Projects, Workflows (visual editor), Windows (Services / Event log / Scheduled runs), Health,
  Notebook, Audit, plus one page per skill (form-based Run tab, Schedule this, recent runs, search, groups).
- Theme, navigation, shortcuts, command palette and widgets: `theme.py`, `navigation.py`, `shortcuts.py`,
  `command_palette.py`, `ui_components.py`.
- **No network at startup.** The update check (api.github.com, only opens the release page) runs only if
  `config/local.yaml` has `launcher.check_for_updates: true`.
- `tests/test_launcher_pages.py` walks every sidebar page and fails on any Tk callback error. Run it after
  any launcher change.

## Verified vs. not

- **Windows 10 / Python 3.14, live through `dispatch()`**: local core skills, Windows skills, agent
  coordination skills, restricted_exec, untrusted terminal_exec routing, shared_store, audit_logger,
  app_packager (built and ran an exe on D:), sandbox_exec refusal, permission denials. Launcher: every
  sidebar page renders; Run / Run in terminal work.
- **Notebook skills**: review findings fixed and covered by `tests/test_notebook_fixes.py` (URL validation,
  download caps, tar/path traversal, host-key checking). Not exercised end to end.
- **Remote / VM / cluster, including `vm_lifecycle create`**: tested hermetically only (commands asserted
  against a scripted host; checksum parsing checked against the live published listings). **Never run
  against a real host** - the WSL SSH server isn't installed (see Open items).

## First steps on resume

1. `git fetch` and `git status` first - another agent may have committed or left uncommitted work.
2. `python -m pytest tests -q -rxX` - expect 252 pass, 2 skipped.
3. Repo: https://github.com/Treesmurfzzzs/Toolshed (private, branch `main`).
4. If Tree has run `python deploy/wsl_remote_setup.py --with-kvm --with-k3s`: open a WSL window, then
   `TOOLSHED_LIVE_MACHINE=wsl-ubuntu python -m pytest tests/test_remote.py -k Live`, try `examples/*.md`
   against wsl-kvm / wsl-k3s and a real `vm_lifecycle create`; fix what breaks.

## Working alongside another agent

Claude Code and opencode both edit this repo. Collisions have cost real work, so:

- Ownership: opencode owns agent_message_bus, agent_knowledge_share, the Notebook skills and think_tank;
  Claude Code owns agent_session_registry, agent_workflow_coordinator, `skills/_lib/agent_bus.py`, the
  runtime, deploy, tests and the launcher shell. Ask Tree before editing the other side's files.
- Stage named paths only - never `git add -A` (it sweeps up the other agent's uncommitted work).
- Run the suite before committing and check its real exit code; don't commit code that hasn't been run.
- Don't add a skill to `config/permissions.yaml` yourself.
- Don't leave scratch scripts in the repo root.

## Open items

- **Think Tank rewrite** - who does it is undecided.
- **pipeline_executor** never runs its steps; **remote_context_sync** writes workflows to a folder
  agent_workflow_coordinator doesn't read.
- **agent_message_bus**: unlocked first write of `_subscriptions.json` races on Windows (skipped test);
  history offsets shift after eviction.
- **WSL remote target needs Tree**: Claude Code's auto-mode blocked installing an SSH server (persistence).
  Tree runs `python deploy/wsl_remote_setup.py` (idempotent, key-only, scoped sudo for `toolshed-demo`
  only); `--with-kvm` adds libvirt + a test VM, `--with-k3s` adds k3s (downloads from get.k3s.io). WSL idles
  out: keep a WSL window open while using it.
- No Docker on this PC: `sandbox_exec` always refuses; untrusted shell goes to `restricted_exec`.
- Orchestration beyond the state registry/events (event loop, allocator, failure recovery) is spec only.
- 13th_State_Hierarchy security finding (reported, not fixed - that repo has its own rules): its Quaestor
  shell allowlist includes `python`, and `find -exec` / `git diff --output=` pass its checks.
- `~/toolshed_sandbox` on C: is an empty leftover from before the D: move.
