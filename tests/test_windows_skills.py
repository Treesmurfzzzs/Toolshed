"""windows_service_manager, windows_event_log, scheduled_task_manager and skills/_lib/windows_ps.py.

Hermetic tests replace windows_ps.run with a recorder (so they check the PowerShell that would run);
the Live class runs read-only calls against this PC's real services, event log and Task Scheduler."""
import base64
import json
import os
import unittest
from unittest import mock

import _support as s

tc = s.tc
svc = s.script("windows_service_manager")
evl = s.script("windows_event_log")
tasks = s.script("scheduled_task_manager")
ps = svc.ps          # the windows_ps module the scripts share
EVIL = "x'; Stop-Computer -Force; '"


class Recorder:
    def __init__(self, data=None, error=None):
        self.scripts, self.data, self.error = [], data, error

    def __call__(self, script, timeout=60):
        self.scripts.append(script)
        return (None, self.error) if self.error else (json.loads(json.dumps(self.data)), None)


class PsCase(unittest.TestCase):
    def fake(self, data=None, error=None):
        rec = Recorder([] if data is None else data, error)
        for patcher in (mock.patch.object(ps, "run", rec), mock.patch.object(ps, "available", lambda: True)):
            patcher.start()
            self.addCleanup(patcher.stop)
        return rec


class Quoting(unittest.TestCase):
    def test_single_quoted_literal(self):
        self.assertEqual(ps.quote("it's"), "'it''s'")
        self.assertEqual(ps.quote(EVIL), "'x''; Stop-Computer -Force; '''")

    def test_access_denied_detection(self):
        self.assertTrue(ps.access_denied({"id": "CouldNotStopService", "message": "Cannot open Spooler service"}))
        self.assertTrue(ps.access_denied({"id": "", "message": "Attempted to perform an unauthorized operation."}))
        self.assertFalse(ps.access_denied({"id": "NoServiceFoundForGivenName", "message": "no such service"}))

    @unittest.skipUnless(os.name == "nt", "needs powershell.exe")
    def test_real_round_trip_and_error_capture(self):
        self.assertEqual(ps.run("ConvertTo-Json -Compress -InputObject @(1, 'café')"), ([1, "café"], None))
        data, error = ps.run(f"throw {ps.quote(EVIL)}")
        self.assertIsNone(data)
        self.assertEqual(error["message"], EVIL)        # the value stayed a string; nothing ran

    def test_script_is_passed_encoded(self):
        with mock.patch.object(ps.subprocess, "run") as run:
            run.return_value = mock.Mock(stdout=b"[1]", stderr=b"", returncode=0)
            ps.run("Write-Output 'a b \"c\"'")
        argv = run.call_args.args[0]
        self.assertEqual(argv[:4], ["powershell.exe", "-NoProfile", "-NonInteractive", "-EncodedCommand"])
        self.assertIn("Write-Output 'a b \"c\"'", base64.b64decode(argv[4]).decode("utf-16-le"))


class ServiceManager(PsCase):
    row = {"name": "Spooler", "display_name": "Print Spooler", "state": "Running", "start_type": "Automatic"}

    def test_status_and_list(self):
        rec = self.fake([self.row])
        self.assertEqual(svc.run({"operation": "status", "name": "Spooler"})["service"]["state"], "Running")
        self.assertIn("Get-Service -Name 'Spooler'", rec.scripts[0])
        svc.run({"operation": "list", "pattern": "W*", "state": "Running"})
        self.assertIn("-eq 'Running'", rec.scripts[1])

    def test_changes_need_the_allowlist(self):
        rec = self.fake([self.row])
        result = svc.run({"operation": "stop", "name": "Spooler"})
        self.assertEqual(result["error_code"], tc.ERR_PERMISSION_DENIED)
        self.assertEqual(rec.scripts, [])                                  # nothing ran
        s.set_config(self, "local.yaml", "local:\n  service_control_allowlist: [spooler]\n")
        self.assertEqual(svc.run({"operation": "restart", "name": "Spooler"})["status"], "ok")
        self.assertIn("Restart-Service -Name 'Spooler' -Confirm:$false", rec.scripts[0])
        self.assertNotIn("-Force", rec.scripts[0])

    def test_names_are_literals_and_exact(self):
        rec = self.fake([])
        svc.run({"operation": "status", "name": EVIL})
        self.assertIn(ps.quote(EVIL), rec.scripts[0])
        for name in ("Spool*", "a?b", "", None):
            with self.subTest(name=name):
                self.assertEqual(svc.run({"operation": "status", "name": name})["error_code"], tc.ERR_INVALID_INPUT)

    def test_windows_refusal_is_permission_denied(self):
        s.set_config(self, "local.yaml", "local:\n  service_control_allowlist: [Spooler]\n")
        self.fake(error={"id": "CouldNotStopService", "message": "Cannot open Spooler service on computer '.'."})
        result = svc.run({"operation": "stop", "name": "Spooler"})
        self.assertEqual(result["error_code"], tc.ERR_PERMISSION_DENIED)
        self.assertIn("elevated", result["message"])

    def test_not_windows(self):
        with mock.patch.object(ps, "available", lambda: False):
            self.assertEqual(svc.run({"operation": "list"})["error_code"], tc.ERR_NOT_IMPLEMENTED)


class EventLog(PsCase):
    def test_filter_is_built_from_literals(self):
        rec = self.fake([])
        result = evl.run({"operation": "query", "log": "Microsoft-Windows-PowerShell/Operational",
                          "level": ["warning", "critical"], "event_id": [4104, 7036], "provider": "PowerShell",
                          "since_hours": 5, "max_events": 10})
        self.assertEqual(result["events"], [])
        script = rec.scripts[0]
        for part in ("LogName = 'Microsoft-Windows-PowerShell/Operational'", "AddHours(-5)", "Level = 1,3",
                     "Id = 4104,7036", "ProviderName = 'PowerShell'", "-MaxEvents 10", "NoMatchingEventsFound"):
            self.assertIn(part, script)

    def test_validation(self):
        self.fake([])
        for req in ({"operation": "query", "log": EVIL}, {"operation": "query", "level": "loud"},
                    {"operation": "query", "event_id": "4104"}, {"operation": "query", "event_id": list(range(21))},
                    {"operation": "query", "max_events": "lots"}, {"operation": "list_logs", "pattern": "a;b"}, {}):
            with self.subTest(req=req):
                self.assertEqual(evl.run(req)["error_code"], tc.ERR_INVALID_INPUT)

    def test_limits_are_clamped(self):
        rec = self.fake([])
        evl.run({"operation": "query", "max_events": 99999, "since_hours": 99999})
        self.assertIn("-MaxEvents 500", rec.scripts[0])
        self.assertIn("AddHours(-2160)", rec.scripts[0])

    def test_security_log_refusal(self):
        self.fake(error={"id": "", "message": "Attempted to perform an unauthorized operation."})
        self.assertEqual(evl.run({"operation": "query", "log": "Security"})["error_code"], tc.ERR_PERMISSION_DENIED)


class ScheduledTasks(PsCase):
    def create(self, **extra):
        req = {"operation": "create", "name": "nightly", "skill": "system_profile",
               "payload": {"fields": ["cpu"]}, "trigger": {"type": "daily", "at": "02:30"}, **extra}
        return tasks.run(req)

    def test_create_only_schedules_a_toolshed_run(self):
        rec = self.fake([{"name": "Toolshed-nightly", "path": "\\", "state": "Ready"}])
        with mock.patch.dict(os.environ, {"TOOLSHED_ACTOR": s.ACTOR}):
            result = self.create(untrusted=True)
        self.assertEqual(result["status"], "ok", result)
        script = rec.scripts[0]
        self.assertIn("-TaskName 'Toolshed-nightly' -TaskPath '\\'", script)
        self.assertIn("run system_profile --file", script)
        self.assertIn("--untrusted", script)
        self.assertIn("-Daily -At '02:30'", script)
        saved = json.loads((s.ROOT / "state" / "scheduled_tasks" / "Toolshed-nightly.json").read_text(encoding="utf-8"))
        self.assertEqual((saved["skill"], saved["payload"], saved["created_by"]), ("system_profile", {"fields": ["cpu"]}, s.ACTOR))

    def test_triggers(self):
        cases = {"once": ({"type": "once", "at": "2030-01-01T09:00"}, "-Once -At '2030-01-01T09:00:00'"),
                 "weekly": ({"type": "weekly", "days": ["Friday", "Monday"], "at": "18:00"},
                            "-Weekly -DaysOfWeek Monday,Friday -At '18:00'"),
                 "hourly": ({"type": "hourly", "every_hours": 6}, "-RepetitionInterval (New-TimeSpan -Hours 6)")}
        for name, (trigger, expected) in cases.items():
            with self.subTest(trigger=name):
                rec = self.fake([{"name": "Toolshed-nightly"}])
                self.create(trigger=trigger)
                self.assertIn(expected, rec.scripts[0])

    def test_create_validation_runs_nothing(self):
        rec = self.fake([])
        for extra in ({"name": "../evil"}, {"name": EVIL}, {"skill": "rm_all"}, {"skill": "scheduled_task_manager"},
                      {"trigger": {"type": "daily", "at": "9am"}}, {"trigger": {"type": "weekly", "at": "09:00"}},
                      {"trigger": {"type": "hourly", "every_hours": 0}}, {"trigger": {"type": "cron"}},
                      {"payload": "not-an-object"}):
            with self.subTest(extra=extra):
                self.assertEqual(self.create(**extra)["error_code"], tc.ERR_INVALID_INPUT)
        self.assertEqual(rec.scripts, [])

    def test_changes_only_touch_toolshed_tasks(self):
        rec = self.fake([])
        for op in ("delete", "run", "enable", "disable"):
            for name in ("ScheduledDefrag", "Toolshed-", "Toolshed-a b", "\\Microsoft\\Toolshed-x", EVIL):
                with self.subTest(op=op, name=name):
                    self.assertEqual(tasks.run({"operation": op, "name": name})["error_code"], tc.ERR_PERMISSION_DENIED)
        self.assertEqual(rec.scripts, [])
        tasks.run({"operation": "delete", "name": "Toolshed-nightly"})
        self.assertIn("Unregister-ScheduledTask -TaskName 'Toolshed-nightly' -TaskPath '\\' -Confirm:$false", rec.scripts[0])

    def test_failed_register_removes_the_payload_file(self):
        self.fake(error={"id": "", "message": "Cannot create a file when that file already exists. (0x800700B7)"})
        result = self.create(name="dupe")
        self.assertIn("already exists", result["message"])
        self.assertFalse((s.ROOT / "state" / "scheduled_tasks" / "Toolshed-dupe.json").exists())


@unittest.skipUnless(os.name == "nt", "live Windows checks")
class Live(unittest.TestCase):
    """Read-only, against this PC."""

    def test_service_status(self):
        result = svc.run({"operation": "status", "name": "EventLog"})
        self.assertEqual((result["status"], result["service"]["state"]), ("ok", "Running"))

    def test_event_log_query(self):
        result = evl.run({"operation": "query", "log": "System", "since_hours": 720, "max_events": 3})
        self.assertEqual(result["status"], "ok", result)
        self.assertLessEqual(len(result["events"]), 3)
        for event in result["events"]:
            self.assertTrue({"time", "id", "level", "provider", "message"} <= set(event))

    def test_task_list(self):
        result = tasks.run({"operation": "list", "path": "\\Microsoft\\Windows\\Defrag\\"})
        self.assertEqual(result["status"], "ok", result)


if __name__ == "__main__":
    unittest.main()
