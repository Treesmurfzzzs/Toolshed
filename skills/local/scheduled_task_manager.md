---
name: scheduled_task_manager
category: local
agent: local_agent
protocol_version: 1.0
---

## Purpose
Schedule Toolshed skill runs with Windows Task Scheduler (once, daily, weekly or hourly), and inspect any scheduled task on this PC. A scheduled run goes through the same permission check and audit trail as a manual one.

## Input Contract
- operation (enum: list|get|create|delete|enable|disable|run, required)
- name (string) - create: short name, the task becomes Toolshed-<name>; get: any exact task name; delete/enable/disable/run: a Toolshed-<name> task
- path (string, optional) - list/get: task folder such as \ or \Microsoft\Windows\Defrag\ (get defaults to \)
- toolshed_only (bool, optional) - list: only Toolshed-* tasks
- skill (string, required for create) - the Toolshed skill to run (not scheduled_task_manager)
- payload (map, optional) - create: the skill's JSON payload, at most 64 KB
- untrusted (bool, optional) - create: run with --untrusted
- trigger (map, required for create): {type: once, at: "2026-09-27T09:00"} | {type: daily, at: "HH:MM"} | {type: weekly, days: [Monday, ...], at: "HH:MM"} | {type: hourly, every_hours: 1-24}
- description (string, optional), enabled (bool, optional, default true)

## Output Contract
- list: tasks [{name, path, state, description}]
- get: task {name, path, state, description, last_run, last_result, next_run, actions, triggers}, managed_by_toolshed, scheduled_run (the saved skill + payload for Toolshed tasks)
- create: task, scheduled_run {skill, payload, untrusted, created_by}, command
- delete / enable / disable / run: task {name, state}, action

## Validation Rules
- create, delete, enable, disable and run only touch tasks named Toolshed-<name> in the root folder \
- the created task's only action is `pythonw toolshed.py run <skill> --file state/scheduled_tasks/<task>.json` - never an arbitrary command
- skill must be a Toolshed skill; trigger fields as above

## Retry Logic
- list and get are read-only and retried on ERR_TIMEOUT; nothing else is.

## Side Effects
- create registers a Windows scheduled task (current user, runs only while logged on, starts when available if a run was missed, 1 hour limit, no overlapping runs) and writes its payload to state/scheduled_tasks/
- delete removes the task and its payload file
- Each scheduled run is a normal dispatch as the logged-on user: permission check, audit, events

## Error Codes
- ERR_INVALID_INPUT: bad input, unknown task, task already exists
- ERR_PERMISSION_DENIED: the task isn't a Toolshed task, or Task Scheduler refused
- ERR_NOT_IMPLEMENTED: not running on Windows

## Notes
- The permission check happens when the task fires, as the logged-on user; a skill that user may not run is refused and audited then.
- Implementation: scripts/scheduled_task_manager.py via skills/_lib/windows_ps.py
