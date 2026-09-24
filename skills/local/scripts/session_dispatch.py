#!/usr/bin/env python3
"""session_dispatch - decide inline vs. terminal/CLI offload, and perform the
handoff. See skills/local/session_dispatch.md.

Heuristic: explicit_request always wins; otherwise interactive tasks,
tasks needing persistent shell state, long-running tasks, or high-output
tasks are offloaded to a real terminal (GUI, if available) or, headlessly,
to a detached background process with a log file the caller can tail."""
import platform, subprocess, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "_lib"))
import toolshed_common as tc


def _decide(req, threshold):
    explicit = req.get("explicit_request")
    if explicit in ("inline", "terminal"):
        return explicit, f"explicit_request={explicit}"
    if req.get("interactive"):
        return "terminal", "interactive session requested"
    if req.get("persistent_state_needed"):
        return "terminal", "task needs a persistent shell"
    duration = req.get("estimated_duration_sec") or 0
    if duration > threshold:
        return "terminal", f"estimated_duration_sec {duration} > threshold {threshold}"
    if req.get("output_volume") == "high":
        return "terminal", "high expected output volume"
    return "inline", "short, non-interactive, low-output task"


def _open_gui_terminal(command, cwd, title):
    system = platform.system()
    try:
        if system == "Windows":
            # One raw command line: list2cmdline would escape inner quotes as \"
            # which cmd.exe doesn't understand. The extra outer quotes around the
            # /k argument are stripped by cmd, leaving the command intact.
            safe_title = title.replace('"', "'")
            subprocess.Popen(f'cmd /c start "{safe_title}" cmd /k "{command}"', cwd=cwd)
            return {"platform": "windows", "method": "cmd"}
        if system == "Darwin":
            script = command.replace("\\", "\\\\").replace('"', '\\"')
            osa = f'tell application "Terminal" to do script "{script}"'
            subprocess.Popen(["osascript", "-e", osa])
            return {"platform": "darwin", "method": "Terminal.app"}
        if system == "Linux":
            for term in ("x-terminal-emulator", "gnome-terminal", "konsole", "xterm"):
                if tc.which(term):
                    inner = f"{command}; exec bash"
                    if term == "gnome-terminal":
                        subprocess.Popen([term, "--", "bash", "-c", inner], cwd=cwd)
                    else:
                        subprocess.Popen([term, "-e", f"bash -c '{inner}'"], cwd=cwd)
                    return {"platform": "linux", "method": term}
    except Exception:
        return None
    return None


def _spawn_background(command, cwd, session_id):
    log_dir = tc.toolshed_root() / "logs" / "sessions"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_path = log_dir / f"{session_id}.log"
    with open(log_path, "w") as log_file:
        proc = subprocess.Popen(command, shell=True, cwd=cwd, stdout=log_file,
                                 stderr=subprocess.STDOUT, start_new_session=True)
    return proc.pid, str(log_path)


def run(req):
    command = req.get("command")
    if not command:
        return tc.err(tc.ERR_INVALID_INPUT, "command is required")
    cfg = tc.load_config_section("local.yaml", "local")
    threshold = cfg.get("offload_duration_threshold_sec", 60)

    decision, rationale = _decide(req, threshold)
    tc.audit_log({"actor": "session_dispatch", "action": "session_dispatch",
                  "decision": decision, "rationale": rationale})

    if decision == "inline":
        return tc.ok(decision="inline", rationale=rationale, mode="inline", details={})

    cwd = req.get("cwd")
    title = req.get("intent") or "toolshed session"
    session_id = f"session-{int(time.time())}"

    gui = _open_gui_terminal(command, cwd, title)
    if gui:
        return tc.ok(decision="terminal", rationale=rationale, mode="terminal_opened", details=gui)

    pid, log_path = _spawn_background(command, cwd, session_id)
    return tc.ok(decision="terminal", rationale=rationale, mode="background_process",
                  details={"pid": pid, "log_path": log_path,
                           "note": "no GUI terminal available; ran detached in background"})


if __name__ == "__main__":
    tc.emit_and_exit(run(tc.read_stdin_or_arg()))
