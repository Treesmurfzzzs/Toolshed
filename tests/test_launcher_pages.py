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
        # audit should come before extra pages (live-agents, windows, health, dashboard, activity)
        extra_pages = [i for i in ("live-agents", "windows", "health", "dashboard", "activity") if i in top]
        if extra_pages:
            self.assertLess(top.index("audit"), min(top.index(i) for i in extra_pages))
        self.app.goto("health")
        self.app.update()
        self.assertEqual(self.calls[0], ("health_check", {"operation": "check"}))

    def test_every_sidebar_page_renders_through_navigation(self):
        """Select every non-skill sidebar entry the way a click does. A page must draw something and
        raise nothing - including inside Tk callbacks, which tkinter otherwise only prints."""
        nav, errors = self.app.nav, []
        self.app.report_callback_exception = lambda et, ev, tb: errors.append(f"{et.__name__}: {ev}")
        self.addCleanup(lambda: self.app.__dict__.pop("report_callback_exception", None))

        def walk(parent=""):
            for iid in nav.get_children(parent):
                yield iid
                yield from walk(iid)
        targets = [i for i in walk() if not i.startswith("skill:") and i != "skills:none"]
        self.assertGreater(len(targets), 15)
        for iid in targets:
            with self.subTest(page=iid):
                errors.clear()
                nav.selection_remove(*nav.selection())
                self.app.goto(iid)
                self.app.update()
                self.assertEqual(errors, [])
                self.assertTrue(self.app.main.winfo_children(), "page drew nothing")

    def test_update_check_is_opt_in(self):
        m = self.launcher_module
        self.assertFalse(m.update_check_enabled())                      # nothing configured: off
        self.assertFalse((s.ROOT / "launcher" / "version_cache.json").exists())   # startup asked nobody
        for text, expected in (("launcher:\n  check_for_updates: true\n", True),
                               ("launcher:\n  check_for_updates: false\n", False),
                               ("launcher:\n  check_for_updates: 'yes'\n", False),
                               ("local:\n  check_for_updates: true\n", False)):
            with self.subTest(config=text):
                s.set_config(self, "local.yaml", text)
                self.assertEqual(m.update_check_enabled(), expected)

    def test_a_failing_result_callback_does_not_stop_the_result_loop(self):
        seen = []
        self.app._queue.put((lambda res: 1 / 0, {}))
        self.app._queue.put((lambda res: seen.append(res), {"n": 1}))
        self.app._poll()
        self.assertEqual(seen, [{"n": 1}])

    # ---- skill library + Run tab (launcher/skill_form.py)
    def widgets(self, root, cls, text=None):
        found, todo = [], [root]
        while todo:
            w = todo.pop()
            todo.extend(w.winfo_children())
            if w.winfo_class() == cls and (text is None or str(w.cget("text")) == text):
                found.append(w)
        return found

    def test_field_kinds(self):
        import skill_form
        self.assertEqual(skill_form.field_kind("enum: start|stop|status, required"), ("enum", ["start", "stop", "status"]))
        self.assertEqual(skill_form.field_kind("bool, optional")[0], "bool")
        self.assertEqual(skill_form.field_kind("int, optional, default 300")[0], "number")
        self.assertEqual(skill_form.field_kind("list, optional")[0], "json")
        self.assertEqual(skill_form.field_kind("map, required for create")[0], "json")
        self.assertEqual(skill_form.field_kind("string, required")[0], "text")
        self.assertEqual(skill_form.field_kind("string or list, optional")[0], "json")
        self.assertEqual(skill_form.field_kind("int or list of up to 20, optional")[0], "json")

    def test_form_round_trip_keeps_unknown_fields(self):
        import skill_form
        form = skill_form.PayloadForm(self.app.main, self.app, self.app.skills["windows_event_log"])
        form.load({"operation": "query", "level": ["error"], "max_events": 20, "extra": "kept"})
        self.assertEqual(form.fields["level"][1].get(), '["error"]')
        form.fields["max_events"][1].set("40")
        form.fields["log"][1].set("Application")
        out = form.dump({"operation": "query", "level": ["error"], "max_events": 20, "extra": "kept"})
        self.assertEqual(out, {"operation": "query", "level": ["error"], "max_events": 40, "log": "Application",
                               "extra": "kept"})
        form.fields["max_events"][1].set("lots")
        with self.assertRaises(ValueError):
            form.dump({})
        form.fields["max_events"][1].set("")
        self.assertNotIn("max_events", form.dump({"max_events": 5}))     # cleared field is removed

    def test_sidebar_groups_and_search(self):
        nav = self.app.nav
        self.assertEqual(nav.parent("group:Windows"), "cat:local")
        self.assertEqual(nav.parent("skill:windows_event_log"), "group:Windows")
        self.assertEqual(nav.parent("skill:remote_shell"), "cat:remote")
        self.app.skill_query.set("event log")
        self.assertEqual(nav.get_children("skills"), ("skill:windows_event_log",))
        self.app.skill_query.set("zzz-nothing")
        self.assertEqual(nav.get_children("skills"), ("skills:none",))
        self.app.skill_query.set("")
        self.assertIn("cat:local", nav.get_children("skills"))

    def test_every_skill_page_renders_its_form(self):
        for name in self.app.skills:
            with self.subTest(skill=name):
                self.app.goto(f"skill:{name}")
                self.app.update()
                self.assertTrue(self.widgets(self.app.main, "TButton", "Run"))

    def test_run_from_the_form_view(self):
        self.app.goto("skill:system_profile")
        self.app.update()
        fields = [w for w in self.widgets(self.app.main, "TEntry")]
        self.assertTrue(fields)                                          # the Form view is showing
        self.widgets(self.app.main, "TButton", "Run")[0].invoke()
        self.app.update()
        skill, payload = self.calls[-1]
        self.assertEqual((skill, payload), ("system_profile", {"fields": ["cpu", "mem", "disk", "uptime"]}))
        self.assertTrue(self.widgets(self.app.main, "TButton", "Schedule this…"))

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
