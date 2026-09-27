"""launcher/pages: every page module loads, registers, and renders with realistic data.

Builds the real Launcher window from the test copy (skipped where tkinter has no display),
with skill runs replaced by canned results and made synchronous."""
import importlib.machinery
import importlib.util
import json
import os
import shutil
import sys
import time
import unittest
from unittest import mock

import _support as s

try:
    import tkinter as tk
    _root = tk.Tk()
    _root.destroy()
    HAVE_DISPLAY = True
except Exception:       # headless CI
    HAVE_DISPLAY = False

sys.path.insert(0, str(s.ROOT / "launcher"))


def load_launcher():
    path = s.ROOT / "launcher" / "toolshed_launcher.pyw"
    loader = importlib.machinery.SourceFileLoader("toolshed_launcher_under_test", str(path))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


CANNED = {
    "windows_service_manager": s.tc.ok(services=[
        {"name": "Spooler", "display_name": "Print Spooler", "state": "Running", "start_type": "Automatic"},
        {"name": "W32Time", "display_name": "Windows Time", "state": "Stopped", "start_type": "Manual"}]),
    "windows_event_log": s.tc.ok(log="System", since_hours=24, truncated=False, events=[
        {"time": "2026-09-27T10:00:00.0+12:00", "id": 7036, "level": "Error", "provider": "Service Control Manager",
         "message": "The X service entered the stopped state.\nmore"}]),
    "scheduled_task_manager": s.tc.ok(tasks=[{"name": "Toolshed-nightly", "path": "\\", "state": "Ready",
                                              "description": "Toolshed: run system_profile"}]),
    "health_check": s.tc.ok(health_status="degraded", checks=[
        {"name": "PyYAML", "status": "ok", "message": "6.0", "level": "required"},
        {"name": "docker", "status": "missing", "message": "not on PATH", "level": "optional", "fix_hint": "install"}]),
}


@unittest.skipUnless(HAVE_DISPLAY, "needs a display for tkinter")
class Pages(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.launcher_module = load_launcher()
        import pages
        cls.pages = pages
        m = cls.launcher_module
        cls.app = m.Launcher()        # one window per class: creating many Tk roots is flaky on Windows
        cls.app.theme = {"C": m.C, "UI": m.UI, "MONO": m.MONO}
        cls.app.run_async = lambda fn, done: done(fn())       # synchronous for tests

    @classmethod
    def tearDownClass(cls):
        cls.app.destroy()

    def setUp(self):
        self.calls = []

        def fake_dispatch(skill, payload=None, actor=None, untrusted=False):
            self.calls.append((skill, payload))
            return json.loads(json.dumps(CANNED.get(skill, s.tc.ok())))

        for patcher in (mock.patch.object(s.rt, "dispatch", fake_dispatch),
                        mock.patch.dict(os.environ, {"TOOLSHED_ACTOR": s.ACTOR})):
            patcher.start()
            self.addCleanup(patcher.stop)

    def render(self, iid):
        page = next(p for p in self.pages.load() if p["iid"] == iid)
        for w in self.app.main.winfo_children():
            w.destroy()
        page["build"](self.app)
        self.app.update_idletasks()

    def trees(self):
        found, todo = [], [self.app.main]
        while todo:
            w = todo.pop()
            todo.extend(w.winfo_children())
            if w.winfo_class() == "Treeview":
                found.append(w)
        return found

    def rows(self):
        return {t: [t.item(i, "text") for i in t.get_children()] for t in self.trees()}

    def test_registry(self):
        pages = self.pages.load()
        iids = [p["iid"] for p in pages]
        for iid in ("live-agents", "windows", "windows:services", "windows:events", "windows:schedules", "health"):
            self.assertIn(iid, iids)
        self.assertFalse([p for p in pages if p["iid"].startswith("page-error:")], "a page module failed to import")
        for p in pages:                                    # parents come before their children
            if p.get("parent"):
                self.assertLess(iids.index(p["parent"]), iids.index(p["iid"]))

    def test_launcher_hook_registers_and_opens_pages(self):
        nav = self.app.nav
        for iid in ("live-agents", "windows", "windows:services", "health"):
            self.assertTrue(nav.exists(iid), iid)
        self.assertEqual(nav.parent("windows:events"), "windows")
        top = list(nav.get_children(""))
        self.assertEqual(top.index("audit") + 1, min(top.index(i) for i in ("live-agents", "windows", "health")))
        self.app.goto("health")
        self.app.update()
        self.assertEqual(self.calls[0], ("health_check", {"operation": "check"}))

    def test_a_failing_result_callback_does_not_stop_the_result_loop(self):
        seen = []
        self.app._queue.put((lambda res: 1 / 0, {}))
        self.app._queue.put((lambda res: seen.append(res), {"n": 1}))
        self.app._poll()
        self.assertEqual(seen, [{"n": 1}])

    def test_live_agents_page_reads_the_stores(self):
        shutil.rmtree(s.ROOT / "state" / "stores", ignore_errors=True)
        reg, wf = s.script("agent_session_registry"), s.script("agent_workflow_coordinator")
        reg.run({"operation": "register", "agent_id": "opencode-main", "agent_type": "opencode",
                 "capabilities": ["review"]})
        wf.run({"operation": "create", "workflow_id": "wf1",
                "definition": {"name": "t", "steps": [{"id": "review", "agent_id": "opencode-main"}]}})
        self.render("live-agents")
        texts = [r for rows in self.rows().values() for r in rows]
        self.assertIn("opencode-main", texts)
        self.assertIn("wf1", texts)
        self.assertIn("agent.lifecycle", texts)          # the registration published on the bus
        self.assertFalse([c for c in self.calls])        # watching doesn't dispatch (no audit noise)

    def test_services_page_offers_control_only_for_allowlisted(self):
        s.set_config(self, "local.yaml", "local:\n  service_control_allowlist: [spooler]\n")
        self.render("windows:services")
        tree = next(t for t in self.trees() if "Spooler" in t.get_children())
        self.assertEqual(tree.set("Spooler", "allowed"), "yes")
        self.assertEqual(tree.set("W32Time", "allowed"), "")
        self.assertEqual(self.calls[0], ("windows_service_manager", {"operation": "list", "pattern": "*"}))

    def test_event_log_page_queries_with_filters(self):
        self.render("windows:events")
        skill, payload = self.calls[0]
        self.assertEqual(skill, "windows_event_log")
        self.assertEqual(payload["level"], ["critical", "error", "warning"])
        self.assertIn("2026-09-27 10:00:00", [r for rows in self.rows().values() for r in rows])

    def test_schedules_page_lists_toolshed_tasks(self):
        self.render("windows:schedules")
        self.assertEqual(self.calls[0], ("scheduled_task_manager", {"operation": "list", "toolshed_only": True}))
        self.assertIn("Toolshed-nightly", [r for rows in self.rows().values() for r in rows])

    def test_schedule_dialog_builds_a_create_request(self):
        windows = importlib.import_module("pages.windows_admin")
        top = windows.schedule_dialog(self.app, skill="system_profile", payload={"fields": ["cpu"]})
        buttons, todo = [], [top]
        while todo:
            w = todo.pop()
            todo.extend(w.winfo_children())
            if w.winfo_class() == "TButton" and w.cget("text") == "Create schedule":
                buttons.append(w)
        buttons[0].invoke()
        skill, payload = self.calls[-1]
        self.assertEqual(skill, "scheduled_task_manager")
        self.assertEqual((payload["operation"], payload["skill"], payload["payload"], payload["trigger"]),
                         ("create", "system_profile", {"fields": ["cpu"]}, {"type": "daily", "at": "09:00"}))

    def test_health_page(self):
        s.tc.audit_log({"actor": "x", "action": "remote_shell", "outcome": "ERR_TIMEOUT", "timestamp": time.time()})
        self.render("health")
        texts = [r for rows in self.rows().values() for r in rows]
        self.assertIn("docker", texts)
        self.assertEqual(self.calls[0], ("health_check", {"operation": "check"}))
        self.assertTrue(any("remote_shell" in t.item(i, "values") for t in self.trees() for i in t.get_children()))


if __name__ == "__main__":
    unittest.main()
