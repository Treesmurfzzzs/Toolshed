---
name: app_packager
category: local
agent: local_agent
protocol_version: 1.0
source: generalised from Skill Generation Pipeline/conlang_studio/build_exe.py + package_release.py
---

## Purpose
Build a Python app into a standalone executable with PyInstaller, then assemble a versioned release folder and zip ready to ship.

## Input Contract
- entry (string, required) - path to the app's main .py
- name (string, required) - executable/app name
- project_dir (string, optional) - defaults to the entry's folder; relative extra_files resolve here
- out_dir (string, optional) - where dist/, build/ and release/ go; default `<local.build_root>/<name>`,
  or project_dir when build_root isn't set
- version (string, optional, default "0.0.0")
- windowed (bool, optional, default true) - false keeps a console window for debugging
- onefile (bool, optional, default true)
- icon (string, optional) - .ico path
- add_data (list, optional) - [{"src": "...", "dest": "..."}]
- hidden_imports (list, optional)
- collect_submodules (list, optional)
- exclude_modules (list, optional)
- extra_files (list, optional) - README, LICENSE etc. copied into the release folder
- zip (bool, optional, default true)
- skip_build (bool, optional) - reuse the existing dist/ output, only assemble
- timeout_sec (int, optional, default 840)

## Output Contract
- exe_path (string)
- release_dir (string)
- zip_path (string or null)
- files (list) - contents of the release folder
- missing_extra_files (list)
- build_log_tail (string)

## Validation Rules
- entry must exist; name limited to letters, digits, dash, underscore, dot
- PyInstaller must be installed for the Python running Toolshed

## Retry Logic
- Not retried (a build is not idempotent to interrupt). Permanent errors fail immediately with the PyInstaller log tail.

## Side Effects
- Event emitted: `skill.action_performed`
- Audit entry: logged with timestamp, user, outcome.
- Writes dist/, build/ and release/ inside project_dir; replaces an existing release/<name>-<version>/.
- Takes minutes: prefer "Run in terminal" / session_dispatch for interactive use.

## Error Codes
- `ERR_INVALID_INPUT`: bad input or PyInstaller failed (log tail included).
- `ERR_PERMISSION_DENIED`: ACL check failed.
- `ERR_TIMEOUT`: build exceeded timeout_sec.
- `ERR_NOT_IMPLEMENTED`: PyInstaller not installed.

## Notes
- Integrates with: session_dispatch (long builds), terminal_exec
- Config keys: none
- Implementation: scripts/app_packager.py
