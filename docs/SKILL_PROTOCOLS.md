# Skill Protocols

## Contract

A skill is a spec plus a script:

- `skills/<category>/<name>.md`: front matter (`name`, `category`, `agent`, `protocol_version`) and the
  sections Purpose, Input Contract, Output Contract, Validation Rules, Retry Logic, Side Effects, Error Codes,
  Notes. The runtime builds its registry from these files; the launcher and the Claude Code skills show the
  Purpose and contracts verbatim.
- `skills/<category>/scripts/<name>.py`: defines `run(req) -> dict` and ends with
  `if __name__ == "__main__": tc.emit_and_exit(run(tc.read_stdin_or_arg()))`.

Input is one JSON object (stdin, or argv[1]). Output is one JSON object on stdout; the runtime reads the last
JSON line.

## Result envelope

```json
{"status": "ok", "...skill fields...": "..."}
{"status": "error", "error_code": "ERR_INVALID_INPUT", "message": "what went wrong"}
```

Build them with `tc.ok(**fields)` / `tc.err(code, message)`. Never name a result field `status`; it's the
envelope key (so `process_manager` reports `state`). The runtime adds `_meta`.

## Error codes

| Code | Meaning | Retried |
|---|---|---|
| `ERR_INVALID_INPUT` | bad or missing arguments, unknown target, remote command/transfer failed | no |
| `ERR_PERMISSION_DENIED` | refused by `permissions.yaml` or by the skill's own limits (sandbox, allowlist, ownership) | no |
| `ERR_TIMEOUT` | exceeded its time limit | read-only calls only |
| `ERR_NOT_IMPLEMENTED` | backend/CLI/platform not available here (e.g. no Docker, no virsh, password auth) | no |
| `ERR_INTERNAL` | the script crashed or printed no JSON (set by the runtime) | no |

## Conventions

- Validate before side effects, and fail with the reason. `run({})` must return a clean error, and a test
  enforces that for every skill.
- Text files and subprocess output are UTF-8 (`encoding="utf-8"`); Windows defaults to cp1252.
- External CLIs run through `tc.run_cmd` (argument list, no shell, stdin closed unless input is given) or
  `tc.run_backend` for hypervisor/cluster entries. Remote commands use `tc.ssh_args` / `tc.scp_args` and
  `shlex.quote` every interpolated value.
- Anything path-like goes through `tc.contained(path, roots)` when the skill has a sandbox.
- Shared writable files use `tc.file_lock` + `tc.atomic_write`.

## Adding a skill

1. Write the spec from the template above; `agent:` picks the owning agent.
2. Write the script with `run(req)`.
3. Add a ready-to-run example to `EXAMPLES` in the runtime (placeholders `<sandbox>`, `<machine>`,
   `<hypervisor>`, `<cluster>` are filled from config), a `WHEN` hint in `deploy/claude_code_deploy.py`, and, if
   it is read-only, add it to `READ_ONLY_SKILLS`/`READ_ONLY_OPS`.
4. Add tests (`tests/`). Registry and contract tests pick the new skill up automatically.
5. Add it to a role in `config/permissions.yaml`, but only with Tree's agreement.
