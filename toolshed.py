#!/usr/bin/env python3
"""Toolshed command line - the entry point Claude Code and the launcher use.

  python toolshed.py list                      list skills
  python toolshed.py check [--fix]             environment report (--fix creates missing sandbox folders)
  python toolshed.py run <skill> [JSON]        run a skill through its agent
        JSON may be given inline, via --file, or on stdin
        --actor NAME   run as a different permission actor
        --untrusted    route terminal_exec through sandbox_exec
  python toolshed.py deploy [skill ...]        install skills into Claude Code
  python toolshed.py undeploy [skill ...]      remove them again
  python toolshed.py hooks install|uninstall|status
                                               opt-in: record Claude Code tool calls
  python toolshed.py launch                    open the desktop launcher
"""
import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
os.environ.setdefault("TOOLSHED_ROOT", str(ROOT))
sys.path.insert(0, str(ROOT / "agents" / "runtime"))
sys.path.insert(0, str(ROOT / "deploy"))
import toolshed_runtime as rt  # noqa: E402


def _payload(args):
    if args.file:
        return json.loads(Path(args.file).read_text(encoding="utf-8"))
    if args.payload and args.payload != "-":
        return json.loads(args.payload)
    if not sys.stdin.isatty():
        raw = sys.stdin.read().strip()
        return json.loads(raw) if raw else {}
    return {}


def main():
    parser = argparse.ArgumentParser(prog="toolshed", description="Toolshed skill runner")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list")
    chk = sub.add_parser("check")
    chk.add_argument("--fix", action="store_true", help="create missing sandbox folders")
    run = sub.add_parser("run")
    run.add_argument("skill")
    run.add_argument("payload", nargs="?")
    run.add_argument("--file")
    run.add_argument("--actor")
    run.add_argument("--untrusted", action="store_true")
    dep = sub.add_parser("deploy")
    dep.add_argument("skills", nargs="*")
    undep = sub.add_parser("undeploy")
    undep.add_argument("skills", nargs="*")
    sub.add_parser("launch")
    hk = sub.add_parser("hooks", help="opt-in Claude Code observation hook")
    hk.add_argument("action", choices=["install", "uninstall", "status"])
    args = parser.parse_args()

    if args.cmd == "list":
        for s in rt.discover_skills().values():
            print(f"{s['name']:<24} {s['category']:<11} {' '.join(s['purpose'].split())}")
        return 0
    if args.cmd == "check":
        if args.fix:
            for path in rt.fix_environment():
                print(f"fixed created sandbox folder {path}")
        for c in rt.environment_report():
            mark = "ok " if c["ok"] else ("-- " if c["level"] == "optional" else "!! ")
            print(f"{mark}{c['label']:<18} {c['detail']}")
        return 0
    if args.cmd == "run":
        try:
            payload = _payload(args)
        except (json.JSONDecodeError, OSError) as e:
            print(json.dumps({"status": "error", "error_code": "ERR_INVALID_INPUT", "message": f"bad payload: {e}"}))
            return 1
        result = rt.dispatch(args.skill, payload, actor=args.actor, untrusted=args.untrusted)
        print(json.dumps(result, indent=2))
        return 0 if result.get("status") == "ok" else 1
    if args.cmd in ("deploy", "undeploy"):
        import claude_code_deploy as deploy
        out = deploy.deploy(args.skills or None) if args.cmd == "deploy" else deploy.undeploy(args.skills or None)
        print(json.dumps(out, indent=2))
        return 0
    if args.cmd == "hooks":
        import claude_code_hooks as hooks
        print(json.dumps(getattr(hooks, args.action)(), indent=2))
        return 0
    if args.cmd == "launch":
        launcher = ROOT / "launcher" / "toolshed_launcher.pyw"
        exe = Path(rt.python_exe())
        gui = exe.with_name("pythonw.exe") if os.name == "nt" and exe.with_name("pythonw.exe").exists() else exe
        subprocess.Popen([str(gui), str(launcher)], cwd=str(ROOT))
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
