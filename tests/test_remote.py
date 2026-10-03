"""Remote skills without a remote: run_cmd is replaced by a recorder, so these
check the exact ssh/scp invocations and how replies are parsed."""
import os
import unittest
from pathlib import Path
from unittest import mock

import _support as s

tc = s.tc
BOX = {"name": "box-a", "host": "10.0.0.5", "user": "ops", "port": 2222, "auth": "ssh_key",
       "identity_file": "~/.ssh/test_key"}


class FakeRemote:
    """Stands in for tc.run_cmd. `replies` maps a substring of the remote
    command to (stdout, stderr, code); scp is emulated against `files`."""

    def __init__(self, replies=None, files=None):
        self.calls, self.replies, self.files = [], replies or {}, files or {}

    def __call__(self, args, timeout=None, input_text=None, cwd=None):
        self.calls.append({"args": args, "cwd": cwd})
        if args[0] == "scp":
            src, dst = args[-2], args[-1]
            if src.startswith("ops@"):                      # remote -> local
                remote = src.split(":", 1)[1]
                if remote not in self.files:
                    return "", f"scp: {remote}: No such file or directory", 1
                (Path(cwd) / dst).write_bytes(self.files[remote])
            else:                                           # local -> remote
                self.files[dst.split(":", 1)[1]] = (Path(cwd) / src).read_bytes()
            return "", "", 0
        for needle, reply in self.replies.items():
            if needle in args[-1]:
                return reply
        return "", "", 0

    def remote_commands(self):
        return [c["args"][-1] for c in self.calls if c["args"][0] == "ssh"]


class RemoteCase(unittest.TestCase):
    def fake(self, **kw):
        fake = FakeRemote(**kw)
        for patcher in (mock.patch.object(tc, "run_cmd", fake), mock.patch.object(tc, "which", lambda _: True)):
            patcher.start()
            self.addCleanup(patcher.stop)
        return fake


class SshArgs(unittest.TestCase):
    def test_non_interactive_key_only(self):
        args = tc.ssh_args(BOX, "uptime")
        joined = " ".join(args)
        self.assertEqual((args[0], args[-2], args[-1]), ("ssh", "ops@10.0.0.5", "uptime"))
        for opt in ("BatchMode=yes", "ConnectTimeout=10", "StrictHostKeyChecking=accept-new", "IdentitiesOnly=yes"):
            self.assertIn(opt, joined)
        self.assertEqual(args[args.index("-p") + 1], "2222")
        self.assertEqual(args[args.index("-i") + 1], str(Path("~/.ssh/test_key").expanduser()))

    def test_known_hosts_are_toolshed_own(self):
        opt = next(a for a in tc.ssh_args(BOX, "x") if a.startswith("UserKnownHostsFile="))
        self.assertEqual(opt.split("=", 1)[1], (s.ROOT / "state" / "known_hosts").as_posix())

    def test_scp_uses_capital_p_and_remote_spec(self):
        args = tc.scp_args(BOX, ("remote", "/etc/hosts"), "local")
        self.assertEqual(args[args.index("-P") + 1], "2222")
        self.assertEqual(args[-2:], ["ops@10.0.0.5:/etc/hosts", "local"])

    def test_minimal_machine(self):
        self.assertEqual(tc.ssh_args({"host": "h"}, "x")[-2:], ["h", "x"])

    def test_auth_errors(self):
        self.assertIsNone(tc.machine_auth_error(BOX))
        self.assertIn("key auth only", tc.machine_auth_error({"host": "h", "auth": "password"}))
        self.assertIn("no host", tc.machine_auth_error({"name": "x"}))


@unittest.skipUnless(tc.which("ssh") and tc.which("scp"), "needs the ssh/scp clients")
class RealClients(unittest.TestCase):
    """The real binaries accept our options: a closed local port gives a connection error, not a usage error."""
    closed = {"host": "127.0.0.1", "port": 1, "user": "nobody", "identity_file": "~/.ssh/none"}

    def test_ssh(self):
        _, err, code = tc.run_cmd(tc.ssh_args(self.closed, "true"), timeout=30)
        self.assertEqual(code, 255, err)
        self.assertRegex(err.lower(), "connect|refused")

    def test_scp(self):
        work = s.TMP / "scp-real"
        work.mkdir(exist_ok=True)
        (work / "f").write_text("x")
        _, err, code = tc.run_cmd(tc.scp_args(self.closed, "f", ("remote", "/tmp/f")), timeout=30, cwd=str(work))
        self.assertNotEqual(code, 0)
        self.assertRegex(err.lower(), "connect|refused|lost")


class RemoteShell(RemoteCase):
    rs = s.script("remote_shell")

    def test_runs_command_over_ssh(self):
        fake = self.fake(replies={"uname": ("Linux\n", "", 0)})
        result = self.rs.run({"machine": "box-a", "command": "uname"})
        self.assertEqual((result["stdout"], result["exit_code"]), ("Linux\n", 0))
        self.assertEqual(fake.remote_commands(), ["uname"])

    def test_command_failure_is_reported_not_raised(self):
        self.fake(replies={"false": ("", "", 1)})
        self.assertEqual(self.rs.run({"machine": "box-a", "command": "false"})["exit_code"], 1)

    def test_ssh_failure_is_an_error(self):
        self.fake(replies={"uname": ("", "Permission denied (publickey).", 255)})
        result = self.rs.run({"machine": "box-a", "command": "uname"})
        self.assertIn("Permission denied", result["message"])

    def test_timeout(self):
        self.fake(replies={"sleep": ("", "timed out", -1)})
        self.assertEqual(self.rs.run({"machine": "box-a", "command": "sleep 99"})["error_code"], tc.ERR_TIMEOUT)

    def test_password_machines_are_refused_before_connecting(self):
        fake = self.fake()
        self.assertEqual(self.rs.run({"machine": "box-pw", "command": "uname"})["error_code"],
                         tc.ERR_NOT_IMPLEMENTED)
        self.assertEqual(fake.calls, [])


class RemoteFilesystem(RemoteCase):
    rf = s.script("remote_filesystem")

    def test_write_then_read_round_trips_utf8(self):
        fake = self.fake()
        text = "tick ✓ café\n"
        self.assertEqual(self.rf.run({"machine": "box-a", "operation": "write", "path": "/tmp/a b.txt",
                                      "content": text})["status"], "ok")
        self.assertEqual(fake.files["/tmp/a b.txt"], text.encode("utf-8"))
        self.assertEqual(self.rf.run({"machine": "box-a", "operation": "read", "path": "/tmp/a b.txt"})["data"], text)

    def test_scp_never_sees_a_drive_letter_path(self):
        fake = self.fake(files={"/f": b"x"})
        self.rf.run({"machine": "box-a", "operation": "read", "path": "/f"})
        call = fake.calls[0]
        self.assertEqual(call["args"][-1], "transfer")        # bare name, resolved against cwd
        self.assertFalse(Path(call["cwd"]).exists())          # temp folder cleaned up

    def test_missing_remote_file(self):
        self.fake()
        result = self.rf.run({"machine": "box-a", "operation": "read", "path": "/nope"})
        self.assertIn("No such file", result["message"])

    def test_paths_are_shell_quoted(self):
        fake = self.fake()
        self.rf.run({"machine": "box-a", "operation": "delete", "path": "/tmp/x; rm -rf ~"})
        self.assertEqual(fake.remote_commands(), ["rm -f '/tmp/x; rm -rf ~'"])

    def test_list_and_stat(self):
        self.fake(replies={"ls -la": ("a\nb\n", "", 0), "stat": ("File: /f", "", 0)})
        self.assertEqual(self.rf.run({"machine": "box-a", "operation": "list", "path": "/"})["data"], ["a", "b"])
        self.assertEqual(self.rf.run({"machine": "box-a", "operation": "stat", "path": "/f"})["data"], "File: /f")


class RemoteMonitor(RemoteCase):
    rm = s.script("remote_monitor")

    def test_metrics(self):
        self.fake(replies={"uptime": ("up 3 days", "", 0)})
        self.assertEqual(self.rm.run({"machine": "box-a", "mode": "metrics"})["metrics_snapshot"], "up 3 days")

    def test_watch_process_uses_pgrep(self):
        fake = self.fake(replies={"pgrep": ("12 sshd: ops\n", "", 0)})
        result = self.rm.run({"machine": "box-a", "mode": "watch_process", "target": "sshd"})
        self.assertEqual(result["matches"], ["12 sshd: ops"])
        self.assertIn("pgrep -a -i -f -- sshd", fake.remote_commands()[0])

    def test_tail_log_quotes_path(self):
        fake = self.fake()
        self.rm.run({"machine": "box-a", "mode": "tail_log", "target": "/var/log/my app.log"})
        self.assertEqual(fake.remote_commands(), ["tail -n 200 '/var/log/my app.log'"])


class RemoteServiceManager(RemoteCase):
    sm = s.script("remote_service_manager")
    mark = "__toolshed_state__"

    def call(self, action, reply):
        fake = self.fake(replies={"systemctl": reply})
        return self.sm.run({"machine": "box-a", "service": "demo", "action": action}), fake

    def test_status_needs_no_sudo(self):
        result, fake = self.call("status", (f"Active: inactive (dead)\n{self.mark} 3 inactive\n", "", 0))
        self.assertEqual(result["service_state"], "stopped")
        self.assertNotIn("sudo", fake.remote_commands()[0])

    def test_start_uses_non_interactive_sudo_and_reads_back_state(self):
        result, fake = self.call("start", (f"{self.mark} 0 active\n", "", 0))
        self.assertEqual(result["service_state"], "running")
        self.assertTrue(fake.remote_commands()[0].startswith("sudo -n systemctl start demo"))

    def test_sudo_password_needed(self):
        result, _ = self.call("stop", (f"sudo: a password is required\n{self.mark} 1 active\n", "", 0))
        self.assertEqual(result["error_code"], tc.ERR_PERMISSION_DENIED)

    def test_failed_change_is_an_error(self):
        result, _ = self.call("restart", (f"Unit demo.service not found.\n{self.mark} 5 inactive\n", "", 0))
        self.assertIn("not found", result["message"])

    def test_unit_name_is_quoted(self):
        fake = self.fake(replies={"systemctl": (f"{self.mark} 0 active\n", "", 0)})
        self.sm.run({"machine": "box-a", "service": "x; reboot", "action": "status"})
        self.assertIn("'x; reboot'", fake.remote_commands()[0])


class MultiRolePermissions(unittest.TestCase):
    guard = s.script("permission_guard")

    def test_actor_in_two_roles_gets_both(self):
        s.set_config(self, "permissions.yaml", """
roles:
  - name: local-operator
    members: [Tester]
    allowed_skills: [system_profile]
  - name: infra-operator
    members: [Tester]
    allowed_skills: [remote_shell]
    allowed_targets: [box-a]
""")
        decide = lambda action, target: self.guard.run({"actor": s.ACTOR, "action": action, "target": target})["decision"]
        self.assertEqual(decide("system_profile", "local"), "allow")
        self.assertEqual(decide("remote_shell", "box-a"), "allow")
        self.assertEqual(decide("remote_shell", "box-b"), "deny")
        self.assertEqual(decide("vm_lifecycle", "box-a"), "deny")


class BackendVia(RemoteCase):
    """Hypervisor/cluster CLIs run on a machines.yaml entry over SSH when the entry sets `via`."""

    def test_virsh_runs_on_the_via_machine(self):
        fake = self.fake(replies={"virsh": (" Id   Name   State\n 1    web    running\n", "", 0)})
        result = s.script("hypervisor_manager").run({"hypervisor": "kvm-via", "operation": "list_vms"})
        self.assertEqual(result["status"], "ok", result)
        call = fake.calls[0]["args"]
        self.assertEqual((call[0], call[-2], call[-1]), ("ssh", "ops@10.0.0.5", "virsh -c qemu:///system list --all"))

    def test_kubectl_stdin_is_forwarded(self):
        fake = self.fake(replies={"kubectl apply": ("job.batch/x created", "", 0)})
        s.script("cluster_job_dispatch").run({"cluster": "k8s-via",
                                              "job_spec": {"image": "busybox", "command": "echo hi"}})
        applied = [c for c in fake.calls if c["args"][-1] == "kubectl apply -f -"]
        self.assertEqual(len(applied), 1)

    def test_arguments_are_quoted_for_the_remote_shell(self):
        fake = self.fake()
        hv, _ = tc.get_entry("hypervisors.yaml", "hypervisors", "kvm-via")
        tc.run_backend(hv, ["virsh", "-c", "qemu:///system", "desc", "web", "a b; reboot"])
        self.assertEqual(fake.calls[0]["args"][-1], "virsh -c qemu:///system desc web 'a b; reboot'")

    def test_hostile_vm_names_never_reach_the_host(self):
        fake = self.fake()
        result = s.script("vm_lifecycle").run({"hypervisor": "kvm-via", "vm_name": "a b; reboot", "operation": "start"})
        self.assertEqual(result["error_code"], tc.ERR_INVALID_INPUT)
        self.assertEqual(fake.calls, [])

    def test_local_backend_without_cli_is_not_implemented(self):
        with mock.patch.object(tc, "which", lambda _: False):
            result = s.script("hypervisor_manager").run({"hypervisor": "kvm-local", "operation": "list_vms"})
        self.assertIn("via: <machine>", result["message"])

    def test_unreachable_cluster_is_not_reported_healthy(self):
        self.fake(replies={"kubectl get nodes": ("", "connection refused", 1)})
        result = s.script("cluster_health_monitor").run({"cluster": "k8s-via", "scope": "all"})
        self.assertEqual(result["status"], "error")


@unittest.skipUnless(os.environ.get("TOOLSHED_LIVE_MACHINE"), "set TOOLSHED_LIVE_MACHINE to a machines.yaml entry")
class Live(unittest.TestCase):
    """End to end against a real machine from the real config/machines.yaml, e.g.
    TOOLSHED_LIVE_MACHINE=wsl-ubuntu python -m pytest tests/test_remote.py -k Live"""

    @classmethod
    def setUpClass(cls):
        import yaml
        cls.name = os.environ["TOOLSHED_LIVE_MACHINE"]
        real = yaml.safe_load((s.REPO / "config" / "machines.yaml").read_text(encoding="utf-8"))
        entry = next(m for m in real["machines"] if m["name"] == cls.name)
        (s.ROOT / "config" / "machines.yaml").write_text(yaml.safe_dump({"machines": [entry]}), encoding="utf-8")

    def test_shell_file_round_trip_and_monitor(self):
        rs, rf, rm = s.script("remote_shell"), s.script("remote_filesystem"), s.script("remote_monitor")
        self.assertEqual(rs.run({"machine": self.name, "command": "echo live-ok"})["stdout"].strip(), "live-ok")
        path, text = "/tmp/toolshed live test.txt", "tick ✓\n"
        self.assertEqual(rf.run({"machine": self.name, "operation": "write", "path": path, "content": text})["status"], "ok")
        self.assertEqual(rf.run({"machine": self.name, "operation": "read", "path": path})["data"], text)
        self.assertEqual(rf.run({"machine": self.name, "operation": "delete", "path": path})["status"], "ok")
        self.assertIn("load average", rm.run({"machine": self.name, "mode": "metrics"})["metrics_snapshot"])


if __name__ == "__main__":
    unittest.main()
