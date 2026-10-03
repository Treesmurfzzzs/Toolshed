"""vm_lifecycle: name validation for every operation and the `create` flow.

No hypervisor needed: tc.run_backend is replaced by a scripted host that records every
argument vector, so these check exactly what would run on the hypervisor."""
import json
import unittest
from unittest import mock

import _support as s

tc = s.tc
vm = s.script("vm_lifecycle")
GOOD_HASH = "a" * 64
SUMS = f"{'b' * 64} *other.img\n{GOOD_HASH} *demo.img\n"
TEMPLATES = """
vm_templates:
  - name: demo
    url: https://images.example/releases/demo.img
    checksums_url: https://images.example/releases/SHA256SUMS
    os_variant: ubuntu24.04
    default_user: ubuntu
  - name: pinned
    url: https://images.example/pinned.qcow2
    sha256: %s
  - name: unverified
    url: https://images.example/x.img
  - name: plain-http
    url: http://images.example/x.img
    sha256: %s
storage_pool: default
""" % (GOOD_HASH, GOOD_HASH)
SPEC = {"vcpus": 2, "memory_mb": 2048, "disk_gb": 20}


class Host:
    """A scripted hypervisor host. `fail` maps a command prefix (tuple) to (stdout, stderr, code)."""

    def __init__(self, existing_volumes=(), image_hash=GOOD_HASH, fail=None, domstate="running"):
        self.calls, self.inputs = [], {}
        self.volumes, self.image_hash, self.fail, self.domstate = set(existing_volumes), image_hash, fail or {}, domstate

    def __call__(self, hv, args, timeout=None, input_text=None):
        self.calls.append(list(args))
        cmd = args[3:] if args[0] == "virsh" else args            # skip `virsh -c <uri>`
        for prefix, reply in self.fail.items():
            if tuple(cmd[:len(prefix)]) == prefix or tuple(args[:len(prefix)]) == prefix:
                return reply
        if args[0] == "virsh":
            if cmd[0] == "vol-info":
                return ("", "", 0) if cmd[-1] in self.volumes else ("", "no such volume", 1)
            if cmd[0] == "dominfo":
                return "", "no domain", 1
            if cmd[0] == "vol-create-as":
                self.volumes.add(cmd[2])
            if cmd[0] == "vol-delete":
                self.volumes.discard(cmd[-1])
            if cmd[0] == "domstate":
                return self.domstate + "\n", "", 0
            return "", "", 0
        if args[0] == "mktemp":
            return "/tmp/toolshed-vm.Ab12Cd34\n", "", 0
        if args[0] == "curl" and args[-1].endswith("SHA256SUMS"):
            return SUMS, "", 0
        if args[0] == "sha256sum":
            return f"{self.image_hash}  {args[1]}\n", "", 0
        if args[0] == "stat":
            return "629145600\n", "", 0
        if args[0] == "tee":
            self.inputs[args[1]] = input_text
        return "", "", 0

    def ran(self, *prefix):
        return [c for c in self.calls if (c[3:] if c[0] == "virsh" else c)[:len(prefix)] == list(prefix)]


class VmCase(unittest.TestCase):
    def setUp(self):
        s.set_config(self, "vm_templates.yaml", TEMPLATES)

    def host(self, **kw):
        host = Host(**kw)
        for patcher in (mock.patch.object(tc, "run_backend", host), mock.patch.object(tc, "backend_missing", lambda hv, tool: None),
                        mock.patch.object(vm.time, "sleep", lambda _: None)):
            patcher.start()
            self.addCleanup(patcher.stop)
        return host

    def create(self, **extra):
        return vm.run({"hypervisor": "kvm-via", "operation": "create", "vm_name": "web-01", "template": "demo",
                       "spec": dict(SPEC), **extra})


class Names(VmCase):
    def test_every_operation_refuses_unsafe_vm_names(self):
        host = self.host()
        for name in ("--help", "-x", "../../etc/x", "a,format=raw", "a b", "a;b", "", None, "x" * 64):
            for op in vm.OPS:
                with self.subTest(op=op, name=name):
                    result = vm.run({"hypervisor": "kvm-via", "operation": op, "vm_name": name, "template": "demo",
                                     "spec": dict(SPEC), "confirm": True})
                    self.assertEqual(result["error_code"], tc.ERR_INVALID_INPUT)
        self.assertEqual(host.calls, [])                       # nothing reached the hypervisor

    def test_clone_template_and_snapshot_names(self):
        host = self.host()
        self.assertEqual(vm.run({"hypervisor": "kvm-via", "operation": "clone", "vm_name": "a",
                                 "template": "--original=x"})["error_code"], tc.ERR_INVALID_INPUT)
        self.assertEqual(vm.run({"hypervisor": "kvm-via", "operation": "snapshot", "vm_name": "a",
                                 "template": "../snap"})["error_code"], tc.ERR_INVALID_INPUT)
        self.assertEqual(host.calls, [])


class CreateValidation(VmCase):
    def test_bad_requests_run_nothing(self):
        host = self.host()
        cases = [{"template": "nope"}, {"template": "unverified"}, {"template": "plain-http"},
                 {"spec": {"vcpus": 2, "memory_mb": 2048}}, {"spec": {**SPEC, "vcpus": 0}},
                 {"spec": {**SPEC, "memory_mb": "2048"}}, {"spec": {**SPEC, "disk_gb": 99999}},
                 {"spec": {**SPEC, "network": "default,model=e1000"}}, {"hostname": "bad host\nruncmd: [x]"},
                 {"ssh_keys": ["not a key"]}, {"ssh_keys": "ssh-ed25519 AAAA"}, {"packages": ["curl; rm -rf /"]},
                 {"runcmd": [{"x": 1}]}, {"write_files": [{"path": "relative", "content": "x"}]},
                 {"write_files": [{"path": "/etc/x", "content": "x", "permissions": "rwx"}]}]
        for extra in cases:
            with self.subTest(extra=extra):
                self.assertEqual(self.create(**extra)["error_code"], tc.ERR_INVALID_INPUT)
        self.assertEqual(host.calls, [])

    def test_unverified_template_message_says_why(self):
        self.host()
        self.assertIn("unverified images are refused", self.create(template="unverified")["message"])

    def test_existing_vm_is_refused(self):
        host = self.host(fail={("dominfo",): ("Id: 1", "", 0)})
        self.assertIn("already exists", self.create()["message"])
        self.assertEqual(host.ran("mktemp"), [])


class CreateFlow(VmCase):
    def test_downloads_verifies_and_builds(self):
        host = self.host()
        result = self.create(ssh_keys=["ssh-ed25519 AAAAC3NzaC1lZDI1NTE5 tree@pc"], packages=["nginx"],
                             runcmd=["systemctl enable nginx", ["touch", "/tmp/ok"]],
                             write_files=[{"path": "/etc/motd", "content": "hi: there\n", "permissions": "0644"}])
        self.assertEqual(result["status"], "ok", result)
        self.assertEqual((result["state"], result["base_image"], result["disk"]), ("running", "downloaded", "default/web-01.qcow2"))
        download = host.ran("curl", "-fL")[0]
        self.assertEqual(download[-1], "https://images.example/releases/demo.img")
        self.assertIn("=https", download)                                  # https only, also across redirects
        self.assertEqual(host.ran("vol-create-as", "default", "toolshed-base-demo.qcow2")[0][5:8],
                         ["toolshed-base-demo.qcow2", "629145600", "--format"])
        self.assertTrue(host.ran("vol-upload"))
        disk = host.ran("vol-create-as", "default", "web-01.qcow2")[0]
        self.assertEqual(disk[disk.index("--backing-vol") + 1], "toolshed-base-demo.qcow2")
        install = host.ran("virt-install")[0]
        self.assertEqual(install[install.index("--disk") + 1], "vol=default/web-01.qcow2,bus=virtio")
        self.assertEqual(install[install.index("--name") + 1], "web-01")
        self.assertNotIn("--wait", install)
        user_data = host.inputs["/tmp/toolshed-vm.Ab12Cd34/user-data"]
        self.assertTrue(user_data.startswith("#cloud-config\n"))
        config = json.loads(user_data.split("\n", 1)[1])                   # JSON, so nothing can be injected
        self.assertEqual(config["users"][0]["ssh_authorized_keys"], ["ssh-ed25519 AAAAC3NzaC1lZDI1NTE5 tree@pc"])
        self.assertEqual(config["write_files"][0]["content"], "hi: there\n")
        self.assertEqual(config["runcmd"], ["systemctl enable nginx", ["touch", "/tmp/ok"]])
        self.assertEqual(host.calls[-1], ["rm", "-rf", "--", "/tmp/toolshed-vm.Ab12Cd34"])   # temp dir cleaned up

    def test_cached_base_image_is_not_downloaded_again(self):
        host = self.host(existing_volumes={"toolshed-base-demo.qcow2"})
        result = self.create()
        self.assertEqual(result["base_image"], "cached")
        self.assertEqual(host.ran("curl"), [])

    def test_checksum_mismatch_uses_nothing(self):
        host = self.host(image_hash="c" * 64)
        result = self.create()
        self.assertIn("checksum mismatch", result["message"])
        self.assertEqual(host.ran("vol-create-as"), [])
        self.assertEqual(host.ran("virt-install"), [])
        self.assertEqual(host.calls[-1][:2], ["rm", "-rf"])

    def test_image_missing_from_published_checksums(self):
        self.host(fail={("curl", "-fsSL"): ("deadbeef *something-else.img\n", "", 0)})
        self.assertIn("not listed", self.create()["message"])

    def test_pinned_hash_needs_no_checksum_fetch(self):
        host = self.host()
        self.assertEqual(self.create(template="pinned")["status"], "ok")
        self.assertEqual(host.ran("curl", "-fsSL"), [])

    def test_failed_install_removes_the_vm_disk_but_keeps_the_base(self):
        host = self.host(fail={("virt-install",): ("", "ERROR    network 'default' is not active", 1)})
        result = self.create()
        self.assertIn("virt-install failed", result["message"])
        self.assertEqual(host.volumes, {"toolshed-base-demo.qcow2"})
        self.assertTrue(host.ran("vol-delete", "--pool", "default", "web-01.qcow2"))

    def test_missing_tool_and_timeouts_map_to_the_right_codes(self):
        self.host(fail={("mktemp",): ("", "command not found: mktemp", 127)})
        self.assertEqual(self.create()["error_code"], tc.ERR_NOT_IMPLEMENTED)

    def test_download_timeout(self):
        self.host(fail={("curl", "-fL"): ("", "timed out", -1)})
        self.assertEqual(self.create()["error_code"], tc.ERR_TIMEOUT)

    def test_vm_that_never_runs_is_a_timeout(self):
        host = self.host(domstate="shut off")
        with mock.patch.object(vm.time, "monotonic", side_effect=[0.0] + [float(n * 400) for n in range(1, 40)]):
            result = self.create()
        self.assertEqual(result["error_code"], tc.ERR_TIMEOUT)
        self.assertIn("shut off", result["message"])


class Checksums(unittest.TestCase):
    def test_formats(self):
        h256, h512 = "a" * 64, "b" * 128
        self.assertEqual(vm.parse_checksums(f"{h256} *x.img\n", "x.img", "sha256"), h256)        # Ubuntu
        self.assertEqual(vm.parse_checksums(f"{h512}  x.qcow2\n", "x.qcow2", "sha512"), h512)    # Debian
        self.assertEqual(vm.parse_checksums(f"# c\nSHA256 (x.qcow2) = {h256}\n", "x.qcow2", "sha256"), h256)  # Rocky
        self.assertIsNone(vm.parse_checksums(f"{h256} *x.img.sig\n", "x.img", "sha256"))
        self.assertIsNone(vm.parse_checksums(f"{h256} *x.img\n", "x.img", "sha512"))
        self.assertIsNone(vm.parse_checksums("zz *x.img\n", "x.img", "sha256"))

    def test_shipped_templates_are_all_verifiable(self):
        import yaml
        data = yaml.safe_load((s.REPO / "config" / "vm_templates.yaml").read_text(encoding="utf-8"))
        self.assertTrue(data["vm_templates"])
        for template in data["vm_templates"]:
            with self.subTest(template=template["name"]):
                self.assertTrue(template["url"].startswith("https://"))
                vm._checksum_plan(template)                     # raises if it can't be verified


if __name__ == "__main__":
    unittest.main()
