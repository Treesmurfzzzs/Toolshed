---
name: session_dispatch
category: local
agent: local_agent
protocol_version: 1.0
---

## Purpose
Decide whether a task should run inline (via terminal_exec/sandbox_exec) or be
offloaded to a real terminal/CLI session on the desktop, and perform that
handoff automatically when offloading is the better fit.

## Input Contract
- command (string, required) - the command or task to run
- intent (string, optional) - human-readable description, used as the terminal title
- explicit_request (enum: inline|terminal, optional) - user override, honored unconditionally
- interactive (bool, optional) - task needs an interactive/REPL session
- persistent_state_needed (bool, optional) - task needs a shell that outlives this call
- estimated_duration_sec (int, optional)
- output_volume (enum: low|medium|high, optional)
- cwd (string, optional)

## Output Contract
- decision (enum: inline|terminal)
- rationale (string)
- mode (enum: inline|terminal_opened|background_process)
- details (object) - terminal_opened: {platform, method}; background_process: {pid, log_path}; inline: {}

## Validation Rules
- command is required
- explicit_request, when set, is honored without running the heuristic

## Retry Logic
- Transient errors: up to 3 attempts, exponential backoff.
- Permanent errors: fail immediately with reason.

## Side Effects
- Event emitted: `skill.action_performed`
- Audit entry: logged with timestamp, decision, rationale.
- May open a GUI terminal window or spawn a detached background process on the local machine.

## Error Codes
- `ERR_INVALID_INPUT`: Input validation failed.
- `ERR_PERMISSION_DENIED`: ACL check failed.
- `ERR_TIMEOUT`: Operation exceeded timeout.

## Decision Heuristic
1. explicit_request set -> honor it directly.
2. interactive=true or persistent_state_needed=true -> offload.
3. estimated_duration_sec > `local.offload_duration_threshold_sec` (config, default 60) -> offload.
4. output_volume == "high" -> offload.
5. Otherwise -> inline.

## Offload Mechanics
- GUI available with a known terminal emulator for this platform (Windows: cmd; macOS: Terminal.app; Linux: x-terminal-emulator/gnome-terminal/konsole/xterm) -> open it with the command pre-loaded.
- No GUI terminal available (headless) -> spawn a detached background process, log to `logs/sessions/<id>.log`, return the PID and log path so the caller can poll process_manager or tail the log.

## Notes
- Integrates with: terminal_exec, sandbox_exec, process_manager
- Config keys: local.offload_duration_threshold_sec
- Implementation: scripts/session_dispatch.py
