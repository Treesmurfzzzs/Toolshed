# Toolshed

A zero-dependency (stdlib Python) local, remote, VM, and cluster skill runner for AI agents, gated behind a fail-closed `permission_guard` and structured audit log.

## Features

- **46+ Built-in Skills**: Filesystem operations, process management, health checks, scheduled tasks, agent orchestration, context compression, and more.
- **Fail-Closed `permission_guard`**: Every skill execution is checked against `config/permissions.yaml` and `config/safety.yaml` before running.
- **Audit Trail**: All skill runs and permission checks are logged to `logs/`.
- **Desktop GUI & CLI**: Run via `toolshed.py` CLI or `Toolshed.pyw` Tkinter GUI.

## Quickstart

```bash
# List available skills
python toolshed.py list

# Check permission status for a skill
python toolshed.py check health_check

# Run a skill
python toolshed.py run health_check
```

## Running Tests

```bash
python -m pytest tests -q
```

## License

[MIT](LICENSE)
