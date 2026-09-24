---
name: restricted_exec
category: safety
agent: safety_agent
protocol_version: 1.0
source: imported from 13th_State_Hierarchy/quaestors/tools.py (Execute.shell), hardened
---

## Purpose
Run an allowlisted, read-only command as a plain argument vector - no shell, no operators, every path argument confined to the sandbox.

## Input Contract
- argv (list, required unless command given) - e.g. ["git", "status"]
- command (string, optional) - split with shlex when argv is absent
- cwd (string, optional) - must sit inside restricted_roots; defaults to the first root
- timeout_sec (int, optional, default 30, max 120)

## Output Contract
- stdout (string)
- stderr (string)
- exit_code (int)
- duration_ms (int)
- cwd (string)

## Validation Rules
- argv[0] must be in `safety.restricted_commands` (config/safety.yaml); interpreters are deliberately absent
- no shell operators (; | & ` $ > < newline) in any argument
- git limited to `safety.restricted_git_subcommands`
- refused flags: find -exec/-execdir/-ok/-delete/-fprint*, git --output/--ext-diff/-c/--git-dir/--work-tree
- every path-like argument (including --flag=path values) must resolve inside restricted_roots (default local.sandbox_roots)

## Retry Logic
- Transient errors: up to 3 attempts, exponential backoff (read-only, so retries are safe).
- Permanent errors: fail immediately with reason.

## Side Effects
- Event emitted: `skill.action_performed`
- Audit entry: logged with timestamp, user, outcome.
- None on the filesystem: the allowlist is read-only by design.

## Error Codes
- `ERR_INVALID_INPUT`: Input validation failed.
- `ERR_PERMISSION_DENIED`: command, flag, operator or path refused.
- `ERR_TIMEOUT`: Operation exceeded timeout.
- `ERR_NOT_IMPLEMENTED`: the command isn't installed on this machine.

## Notes
- Integrates with: terminal_exec, sandbox_exec (the runtime routes untrusted terminal_exec here when Docker isn't available)
- Config keys: safety.restricted_commands, safety.restricted_git_subcommands, safety.restricted_roots, safety.restricted_timeout_sec
- Implementation: scripts/restricted_exec.py
- Hardening vs. the original: `python` removed from the allowlist (it was an arbitrary-code escape), dangerous find/git flags refused, --flag=path values checked.
