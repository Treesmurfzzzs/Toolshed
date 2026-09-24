#!/usr/bin/env python3
"""
filesystem_ops - Toolshed local skill implementation.

Implements the contract defined in skills/local/filesystem_ops.md:
  operation: read | write | list | delete | stat
  path:      string, required
  content:   string, required for write
  recursive: bool, optional (default false) - required=true to delete a non-empty dir

Invocation:
  python filesystem_ops.py '{"operation": "read", "path": "/some/file.txt"}'
  echo '{"operation": "list", "path": "."}' | python filesystem_ops.py

Output (stdout, JSON):
  {"status": "ok"|"error", "data": ..., "bytes_affected": <int>, "error_code": <str, on error>}

Config (local.sandbox_roots, local.max_file_size_mb):
  Read from <toolshed_root>/config/local.yaml if present. Falls back to a
  single sandbox root of the user's home directory and a 50MB file size cap
  if no config is found. Config is read with toolshed_common (PyYAML if
  installed, otherwise its minimal parser). Files are read and written as UTF-8.
"""

import json
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "_lib"))
import toolshed_common as tc

ERR_INVALID_INPUT = "ERR_INVALID_INPUT"
ERR_PERMISSION_DENIED = "ERR_PERMISSION_DENIED"

DEFAULT_MAX_FILE_SIZE_MB = 50


def load_config():
    local_cfg = tc.load_config_section("local.yaml", "local")
    roots = local_cfg.get("sandbox_roots") or [str(Path.home())]
    max_file_size_mb = int(local_cfg.get("max_file_size_mb") or DEFAULT_MAX_FILE_SIZE_MB)
    return [str(Path(r).expanduser()) for r in roots], max_file_size_mb


def resolve_in_sandbox(path_str, sandbox_roots):
    target = Path(path_str).expanduser().resolve()
    for root in sandbox_roots:
        root_resolved = Path(root).expanduser().resolve()
        if target == root_resolved or root_resolved in target.parents:
            return target
    return None


def error(code, message):
    return {"status": "error", "error_code": code, "message": message, "data": None, "bytes_affected": 0}


def ok(data, bytes_affected=0):
    return {"status": "ok", "data": data, "bytes_affected": bytes_affected}


def run(req, sandbox_roots, max_file_size_mb):
    operation = req.get("operation")
    path_str = req.get("path")
    recursive = bool(req.get("recursive", False))

    if operation not in ("read", "write", "list", "delete", "stat"):
        return error(ERR_INVALID_INPUT, f"unknown operation: {operation!r}")
    if not path_str:
        return error(ERR_INVALID_INPUT, "path is required")

    target = resolve_in_sandbox(path_str, sandbox_roots)
    if target is None:
        return error(ERR_PERMISSION_DENIED, f"path escapes configured sandbox_roots: {sandbox_roots}")

    try:
        if operation == "read":
            if not target.is_file():
                return error(ERR_INVALID_INPUT, "not a file")
            size_mb = target.stat().st_size / (1024 * 1024)
            if size_mb > max_file_size_mb:
                return error(ERR_INVALID_INPUT, f"file exceeds max_file_size_mb ({max_file_size_mb})")
            content = target.read_text(encoding="utf-8")
            return ok(content, bytes_affected=len(content.encode()))

        if operation == "write":
            content = req.get("content")
            if content is None:
                return error(ERR_INVALID_INPUT, "content is required for write")
            if not target.parent.exists():
                return error(ERR_INVALID_INPUT, "parent directory does not exist")
            size_mb = len(content.encode()) / (1024 * 1024)
            if size_mb > max_file_size_mb:
                return error(ERR_INVALID_INPUT, f"content exceeds max_file_size_mb ({max_file_size_mb})")
            target.write_text(content, encoding="utf-8")
            return ok(None, bytes_affected=len(content.encode()))

        if operation == "list":
            if not target.is_dir():
                return error(ERR_INVALID_INPUT, "not a directory")
            entries = [
                {"name": p.name, "type": "dir" if p.is_dir() else "file", "size": p.stat().st_size}
                for p in sorted(target.iterdir())
            ]
            return ok(entries)

        if operation == "delete":
            if target.is_dir():
                if any(target.iterdir()) and not recursive:
                    return error(ERR_INVALID_INPUT, "directory not empty; recursive=true required")
                import shutil
                shutil.rmtree(target)
            elif target.exists():
                target.unlink()
            else:
                return error(ERR_INVALID_INPUT, "path does not exist")
            return ok(None)

        if operation == "stat":
            if not target.exists():
                return error(ERR_INVALID_INPUT, "path does not exist")
            st = target.stat()
            return ok({"size": st.st_size, "mtime": st.st_mtime, "is_dir": target.is_dir()})

    except UnicodeDecodeError:
        return error(ERR_INVALID_INPUT, "file is not UTF-8 text")
    except PermissionError as e:
        return error(ERR_PERMISSION_DENIED, str(e))
    except OSError as e:
        return error(ERR_INVALID_INPUT, str(e))


def main():
    raw = sys.argv[1] if len(sys.argv) > 1 else sys.stdin.read()
    try:
        req = json.loads(raw)
    except json.JSONDecodeError as e:
        print(json.dumps(error(ERR_INVALID_INPUT, f"invalid JSON input: {e}")))
        sys.exit(1)

    sandbox_roots, max_file_size_mb = load_config()
    result = run(req, sandbox_roots, max_file_size_mb)
    print(json.dumps(result))
    sys.exit(0 if result["status"] == "ok" else 1)


if __name__ == "__main__":
    main()
