# Safety Model

The rules below are enforced in code and pinned by tests (`tests/`). Changing one means changing its test,
which is deliberate friction. The standing instruction in `CLAUDE.md` is to never weaken them.

## 1. Default deny

`permission_guard` reads `config/permissions.yaml`:

- An actor with no role is refused. A role's `allowed_skills` is an allow-list; empty means nothing.
- `allowed_targets` optionally narrows the machines/hypervisors/clusters (or `local`) a role may touch.
- An actor in several roles is allowed if **any one** role permits that skill on that target.
- Usernames match case-insensitively (Windows).
- **Fails closed** when PyYAML is missing, when `permissions.yaml` is missing, or when the guard itself
  errors or returns anything but `allow`.
- Every decision, allow or deny, is audited.

The actor is the OS login name (`TOOLSHED_ACTOR` / `--actor` override it). That is attribution, not
authentication: someone who can run `toolshed.py` as you can claim any actor name. The trust boundary is your
Windows account.

## 2. No unsandboxed shell for untrusted input

| Path | What runs |
|---|---|
| `terminal_exec` (trusted, default) | your command through `cmd.exe`, timeout-capped (`local.max_exec_timeout`), `denylist_patterns` applied. This is an operator shell, not a sandbox. |
| `terminal_exec` + `untrusted` | routed by the runtime to `sandbox_exec` (Docker) or, without Docker, `restricted_exec` |
| `sandbox_exec` | `docker run --rm --network=none` with memory/CPU limits. **Without Docker it refuses** (`ERR_NOT_IMPLEMENTED`); it never falls back to the host. |
| `restricted_exec` | allowlisted read-only commands (`config/safety.yaml`), argument vector only, no shell operators, git limited to read-only subcommands, `find -exec/-delete` and `git --output/-c/...` refused, every path argument (including `--flag=path` and drive-relative `D:name`) must resolve inside the sandbox, and so must `cwd` |

## 3. Containment

- `filesystem_ops` resolves every path (`..`, symlinks, absolute paths) and refuses anything outside
  `local.sandbox_roots` (currently `D:/toolshed_sandbox`). A sibling folder such as `sandbox2` is outside.
- `shared_store` namespaces must match `[A-Za-z0-9_.-]{1,64}`, so they can't form a path.
- `process_manager` only stops or signals processes it started unless `override=true`. On Windows, liveness is
  read with `OpenProcess` (never `os.kill(pid, 0)`, which sends Ctrl+C there) and stop kills the whole tree.

## 4. Remote access

- Key auth only (`auth: ssh_key`). `BatchMode=yes` makes a missing key fail at once instead of prompting;
  `auth: password` entries are refused before any connection.
- Host keys: first contact is recorded in Toolshed's own `state/known_hosts` (`accept-new`). A **changed** key
  is refused. The user's `~/.ssh/known_hosts` is never written.
- Remote paths and service/VM names are shell-quoted before they reach the remote shell.
- `remote_service_manager` uses `sudo -n`: no password prompt, and privilege must be granted per service in
  sudoers. `deploy/wsl_remote_setup.py` grants only `toolshed-demo`.
- `remote_shell` runs whatever command you give on an allowed machine. The control is the role's
  `allowed_targets`.

## 5. Retries only when idempotent

Only `ERR_TIMEOUT` is retried, and only for read-only skills or operations (`READ_ONLY_SKILLS`,
`READ_ONLY_OPS`). A write that timed out is never replayed.

## 6. Append-only audit

- `logs/audit.log.jsonl` gets one JSON line per dispatch and per permission decision, under a file lock. If
  the lock can't be taken, the record is written to `logs/audit-spill/`. It is never dropped.
- The audit log is append-only by convention and code path; nothing in Toolshed rewrites or truncates it. It is
  not tamper-proof against someone with write access to the folder.

## 7. Claude Code integration

- Deployed skills only ever call `toolshed.py run`, so everything above applies to Claude too.
- Deploy/undeploy only touch folders carrying the `.toolshed-managed` marker; hand-written skills are left alone.
- The observation hook is opt-in, keeps a backup of `settings.json`, preserves existing hooks, and only records.

## Known limits

- `terminal_exec` is a real shell for trusted operators; `denylist_patterns` is a convenience, not a boundary.
  Use `untrusted=True` (or `restricted_exec`) for anything you didn't write.
- No Docker on this PC, so `sandbox_exec` currently always refuses and untrusted shell goes to
  `restricted_exec`.
- `via:` is a transport chosen in config; the permission check is on the hypervisor/cluster, not the via machine.
