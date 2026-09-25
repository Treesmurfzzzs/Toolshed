#!/usr/bin/env python3
"""scheduled_task_manager - schedule Toolshed skill runs with Windows Task Scheduler,
and inspect any scheduled task. See skills/local/scheduled_task_manager.md.

What it can create is deliberately narrow: a task named `Toolshed-<name>` whose
only action is `pythonw toolshed.py run <skill> --file <saved payload>`. So a
scheduled run goes through the same permission check, routing and audit as a
manual one, and it can't be used to schedule an arbitrary command. Only
Toolshed-* tasks can be run, enabled, disabled or deleted; every task can be
listed and read. Tasks run as the current user, only while they are logged on
(no stored password)."""
import json
import os
import re
import sys
from datetime import datetime
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "_lib"))
import toolshed_common as tc
import windows_ps as ps

SELF = "scheduled_task_manager"
OPS = ("list", "get", "create", "delete", "enable", "disable", "run")
PREFIX = "Toolshed-"
NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
ANY_TASK = re.compile(r"^[^\x00-\x1f*?\[\]]{1,200}$")
TASK_PATH = re.compile(r"^\\([^\x00-\x1f*?\[\]\\]+\\)*$")
DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
HHMM = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
SUMMARY = ("Select-Object @{n='name';e={$_.TaskName}}, @{n='path';e={$_.TaskPath}}, "
           "@{n='state';e={$_.State.ToString()}}, @{n='description';e={$_.Description}}")


def _payload_path(name):
    return tc.toolshed_root() / "state" / "scheduled_tasks" / f"{name}.json"


def _known_skill(skill):
    return isinstance(skill, str) and re.match(r"^[a-z_]{1,64}$", skill) and \
        any((tc.toolshed_root() / "skills").glob(f"*/{skill}.md"))


def _pythonw():
    exe = Path(sys.executable)
    windowless = exe.with_name("pythonw.exe")
    return windowless if windowless.exists() else exe


def _trigger(trigger):
    """New-ScheduledTaskTrigger arguments for a trigger spec, or raise ValueError."""
    if not isinstance(trigger, dict):
        raise ValueError("trigger must be an object with a type")
    kind, at = trigger.get("type"), trigger.get("at")
    if kind == "once":
        try:
            when = datetime.fromisoformat(str(at))
        except ValueError:
            raise ValueError("once: at must be a local date-time like 2026-09-27T09:00")
        return f"-Once -At {ps.quote(when.strftime('%Y-%m-%dT%H:%M:%S'))}"
    if kind in ("daily", "weekly"):
        if not isinstance(at, str) or not HHMM.match(at):
            raise ValueError(f"{kind}: at must be HH:MM (24h)")
        if kind == "daily":
            return f"-Daily -At {ps.quote(at)}"
        days = trigger.get("days") or []
        if not days or not all(d in DAYS for d in days):
            raise ValueError(f"weekly: days must be a non-empty list of {', '.join(DAYS)}")
        return f"-Weekly -DaysOfWeek {','.join(sorted(set(days), key=DAYS.index))} -At {ps.quote(at)}"
    if kind == "hourly":
        try:
            every = int(trigger.get("every_hours", 1))
        except (TypeError, ValueError):
            every = 0
        if not 1 <= every <= 24:
            raise ValueError("hourly: every_hours must be 1-24")
        return f"-Once -At (Get-Date).AddMinutes(1) -RepetitionInterval (New-TimeSpan -Hours {every})"
    raise ValueError("trigger.type must be once, daily, weekly or hourly")


def _task_error(error, what):
    if "0x80070002" in error["message"] or "No MSFT_ScheduledTask objects found" in error["message"]:
        return tc.err(tc.ERR_INVALID_INPUT, f"no scheduled task {what}")
    if "0x800700B7" in error["message"] or "already exists" in error["message"].lower():
        return tc.err(tc.ERR_INVALID_INPUT, f"task {what} already exists - delete it first")
    if ps.access_denied(error):
        return tc.err(tc.ERR_PERMISSION_DENIED, f"Task Scheduler refused ({error['message'].strip()})")
    return tc.err(tc.ERR_INVALID_INPUT, error["message"].strip() or error["id"])


def run(req):
    op = req.get("operation")
    if op not in OPS:
        return tc.err(tc.ERR_INVALID_INPUT, f"unknown operation {op!r}; use {', '.join(OPS)}")
    if not ps.available():
        return tc.err(tc.ERR_NOT_IMPLEMENTED, "scheduled_task_manager only runs on Windows (Task Scheduler)")
    try:
        return {"list": _list, "get": _get, "create": _create}.get(op, _change)(req)
    except ValueError as e:
        return tc.err(tc.ERR_INVALID_INPUT, str(e))


def _list(req):
    path = req.get("path")
    if path is not None and (not isinstance(path, str) or not TASK_PATH.match(path)):
        raise ValueError("path must look like \\ or \\Microsoft\\Windows\\Defrag\\")
    where = f" | Where-Object {{ $_.TaskName -like '{PREFIX}*' -and $_.TaskPath -eq '\\' }}" \
        if req.get("toolshed_only") else ""
    scope = f" -TaskPath {ps.quote(path)}" if path else ""
    data, error = ps.run(f"ConvertTo-Json -Compress -InputObject @(Get-ScheduledTask{scope}{where} | "
                         f"Sort-Object TaskPath, TaskName | Select-Object -First 1000 | {SUMMARY})", timeout=120)
    if error:
        return _task_error(error, f"under {path}")
    return tc.ok(tasks=data or [])


def _get(req):
    name, path = req.get("name"), req.get("path") or "\\"
    if not isinstance(name, str) or not ANY_TASK.match(name) or not TASK_PATH.match(path):
        raise ValueError("name (exact task name) is required; path defaults to \\")
    q = f"-TaskName {ps.quote(name)} -TaskPath {ps.quote(path)}"
    data, error = ps.run(
        f"$t = Get-ScheduledTask {q}; $i = Get-ScheduledTaskInfo {q}; ConvertTo-Json -Compress -Depth 4 -InputObject "
        f"@{{ name = $t.TaskName; path = $t.TaskPath; state = $t.State.ToString(); description = $t.Description; "
        f"last_run = $(if ($i.LastRunTime) {{ $i.LastRunTime.ToString('o') }}); last_result = $i.LastTaskResult; "
        f"next_run = $(if ($i.NextRunTime) {{ $i.NextRunTime.ToString('o') }}); "
        f"actions = @($t.Actions | Where-Object {{ $_ }} | ForEach-Object {{ @{{ execute = $_.Execute; arguments = $_.Arguments }} }}); "
        f"triggers = @($t.Triggers | Where-Object {{ $_ }} | ForEach-Object {{ @{{ kind = $_.CimClass.CimClassName; "
        f"start = $_.StartBoundary; enabled = $_.Enabled }} }}) }}")
    if error:
        return _task_error(error, f"{path}{name}")
    managed = name.startswith(PREFIX) and path == "\\"
    payload = None
    if managed and _payload_path(name).exists():
        payload = json.loads(_payload_path(name).read_text(encoding="utf-8"))
    return tc.ok(task=data, managed_by_toolshed=managed, scheduled_run=payload)


def _create(req):
    short = req.get("name")
    if not isinstance(short, str) or not NAME.match(short):
        raise ValueError("name must match [A-Za-z0-9][A-Za-z0-9._-]{0,63}; the task is created as Toolshed-<name>")
    skill, payload = req.get("skill"), req.get("payload") or {}
    if skill == SELF:
        raise ValueError("a scheduled task can't run scheduled_task_manager itself")
    if not _known_skill(skill):
        raise ValueError(f"skill {skill!r} is not a Toolshed skill")
    if not isinstance(payload, dict) or len(json.dumps(payload)) > 64 * 1024:
        raise ValueError("payload must be an object of at most 64 KB")
    trigger = _trigger(req.get("trigger"))
    description = str(req.get("description") or f"Toolshed: run {skill}")[:500]
    name = PREFIX + short
    payload_file = _payload_path(name)
    record = {"skill": skill, "payload": payload, "untrusted": bool(req.get("untrusted")),
              "created_by": os.environ.get("TOOLSHED_ACTOR") or "unattributed"}
    tc.atomic_write(payload_file, json.dumps({**record, "payload_file": str(payload_file)}, indent=2))
    args = f'"{tc.toolshed_root() / "toolshed.py"}" run {skill} --file "{payload_file}"' + \
        (" --untrusted" if record["untrusted"] else "")
    data, error = ps.run(
        f"$a = New-ScheduledTaskAction -Execute {ps.quote(_pythonw())} -Argument {ps.quote(args)} "
        f"-WorkingDirectory {ps.quote(tc.toolshed_root())}; "
        f"$tr = New-ScheduledTaskTrigger {trigger}; "
        f"$s = New-ScheduledTaskSettingsSet -StartWhenAvailable -MultipleInstances IgnoreNew "
        f"-ExecutionTimeLimit (New-TimeSpan -Hours 1); "
        f"$t = Register-ScheduledTask -TaskName {ps.quote(name)} -TaskPath '\\' -Action $a -Trigger $tr "
        f"-Settings $s -Description {ps.quote(description)}; "
        + ("" if req.get("enabled", True) else f"Disable-ScheduledTask -TaskName {ps.quote(name)} -TaskPath '\\' | Out-Null; ")
        + f"ConvertTo-Json -Compress -InputObject @(Get-ScheduledTask -TaskName {ps.quote(name)} -TaskPath '\\' | {SUMMARY})")
    if error:
        payload_file.unlink(missing_ok=True)
        return _task_error(error, name)
    return tc.ok(task=data[0] if data else {"name": name}, scheduled_run=record, command=f"{_pythonw()} {args}")


def _change(req):
    op, name = req["operation"], req.get("name")
    if not isinstance(name, str) or not name.startswith(PREFIX) or not NAME.match(name[len(PREFIX):] or "-"):
        return tc.err(tc.ERR_PERMISSION_DENIED,
                      f"{op} only works on tasks Toolshed created (named {PREFIX}<name> in \\); got {name!r}")
    q = f"-TaskName {ps.quote(name)} -TaskPath '\\'"
    script = {"delete": f"Unregister-ScheduledTask {q} -Confirm:$false; ConvertTo-Json -Compress -InputObject @()",
              "enable": f"Enable-ScheduledTask {q} | Out-Null",
              "disable": f"Disable-ScheduledTask {q} | Out-Null",
              "run": f"Start-ScheduledTask {q}"}[op]
    if op != "delete":
        script += f"; ConvertTo-Json -Compress -InputObject @(Get-ScheduledTask {q} | {SUMMARY})"
    data, error = ps.run(script)
    if error:
        return _task_error(error, name)
    if op == "delete":
        _payload_path(name).unlink(missing_ok=True)
        return tc.ok(task={"name": name, "state": "deleted"})
    return tc.ok(task=data[0] if data else {"name": name}, action=op)


if __name__ == "__main__":
    tc.emit_and_exit(run(tc.read_stdin_or_arg()))
