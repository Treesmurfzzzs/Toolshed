# Architecture

Toolshed lets Claude (or you) act on this PC, SSH machines, KVM hypervisors and Kubernetes clusters, with a
permission check and an audit record on every action. It is stdlib-only Python; PyYAML is required for
permissions, psutil and PyInstaller are optional.

## Layers

```
 callers        Claude Code skills      launcher (tkinter)      toolshed.py CLI      plugins/ (Python API)
                (~/.claude/skills/,      launcher/               run | check | ...     terminal, filesystem,
                 call toolshed.py run)   toolshed_launcher.pyw                         remote_access, ...
                        \                     |                      |                     /
                         +--------------------+----------+-----------+--------------------+
                                                         v
 runtime        agents/runtime/toolshed_runtime.py  dispatch(skill, payload, actor, untrusted)
                  1 validate  2 permission_guard  3 route  4 run (+ read-only retries)  5 record  6 return
                                                         |
                                  one subprocess per skill, JSON on stdin -> JSON on stdout
                                                         v
 skills         skills/<category>/scripts/<name>.py  run(req) -> {"status": "ok"|"error", ...}
                local | remote | hypervisor | cluster | safety          skills/_lib/toolshed_common.py
                                                         |
 backends       this PC       ssh/scp -> machines.yaml    virsh (or via SSH)     kubectl (or via SSH)
```

- **Callers never run skill scripts directly.** Everything enters through `dispatch()`, so the permission
  check, routing and audit can't be skipped. The Claude Code skills written by `deploy/claude_code_deploy.py`
  tell Claude to run `toolshed.py run <skill>` and never the script.
- **Skills are raw actions; authorization lives in the runtime.** A skill script validates its own input and
  enforces its own hard limits (sandbox roots, allowlists), but it doesn't decide who may call it.
- **Each skill runs as its own subprocess**, so a crash in one skill returns `ERR_INTERNAL` instead of taking
  down the caller, and every script is also a standalone CLI (`python skills/.../x.py '{"...": ...}'`).

## The dispatch flow

`dispatch()` in `agents/runtime/toolshed_runtime.py`:

1. **Validate**: the skill exists (registry built from the `skills/**/*.md` front matter) and the payload is a
   JSON object.
2. **Authorize**: run `permission_guard` with `{actor, action: skill, target}`. The target is the payload's
   `machine`/`hypervisor`/`cluster`, else `local`. Anything but an explicit `allow`, including a guard crash,
   is a denial.
3. **Route**: `terminal_exec` with `untrusted=True` goes to `sandbox_exec` when Docker is reachable, otherwise to
   `restricted_exec`. It never goes to a plain shell.
4. **Execute**: run the script. `ERR_TIMEOUT` is retried (3 attempts, backoff) only for read-only calls:
   `READ_ONLY_SKILLS` or an `operation`/`mode` in `READ_ONLY_OPS`.
5. **Record**: append to `logs/audit.log.jsonl` and `logs/events.jsonl`; state-changing results (VMs,
   processes, jobs, sessions) update `logs/state_registry.json` under a file lock.
6. **Return**: the skill's result plus `_meta` (agent, actor, target, decision, attempts, duration, routing,
   escalation).

## Agents

The five agents in `agents/*.md` are ownership and escalation specs, not processes. A skill's front matter
names its agent. The runtime uses that for `_meta`, for escalation on failure
(local -> safety, remote -> hypervisor -> cluster -> safety) and in the launcher. See `AGENT_PATTERNS.md`.

## Where things live

| Path | What | Committed |
|---|---|---|
| `config/*.yaml` | permissions, local limits, safety allowlists, machine/hypervisor/cluster inventories | yes |
| `logs/` | audit log, events, state registry, process table, hook observations | no |
| `state/` | shared_store namespaces, Toolshed's SSH `known_hosts` | no |
| `~/.claude/skills/toolshed-*` | generated Claude Code skills (marker file `.toolshed-managed`) | no |
| `D:/toolshed_sandbox`, `D:/toolshed_builds` | sandbox root and app_packager output (from `local.yaml`) | no |

## Remote, VM and cluster backends

- **Machines** (`machines.yaml`): the system `ssh`/`scp` with key auth only, `BatchMode`, a connect timeout and
  Toolshed's own `known_hosts` (`toolshed_common.ssh_args`).
- **Hypervisors** (`hypervisors.yaml`, `type: kvm`) run `virsh -c <endpoint>`. **Clusters** (`clusters.yaml`,
  `scheduler: kubernetes`) run `kubectl`. Either can set `via: <machine>` to run the CLI on that machine
  over SSH (`toolshed_common.run_backend`). That's how this Windows PC drives libvirt and k3s inside WSL.
- Proxmox, vSphere, Nomad, Slurm, mDNS discovery and `vm_lifecycle create` return `ERR_NOT_IMPLEMENTED`.

## Side channels

- `hooks/toolshed_observe.py` (opt-in, `toolshed.py hooks install`) records Claude Code's own Bash/Write/Edit/
  Agent calls to `logs/observed/`. Its `via_toolshed: false` field flags commands that bypassed Toolshed. It only
  observes, never blocks, and always exits 0.
- `shared_store` is a locked key/value scratchpad under `state/stores/` for several sessions or agents.
