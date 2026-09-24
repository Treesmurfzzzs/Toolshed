# Multi VM Provision

## Scenario
Bring up several VMs from a template on one or more KVM hypervisors, then configure them over SSH.

## Needs
- A `type: kvm` entry in `hypervisors.yaml` (here `wsl-kvm`, from `deploy/wsl_remote_setup.py --with-kvm`)
  and a stopped template VM (here `toolshed-test`).
- `vm_lifecycle`, `hypervisor_manager`, `vm_remote_access` in your role, with the hypervisor in
  `allowed_targets`.

## Flow

```python
from plugins import hypervisor_api as hv, ToolshedError

HOST, TEMPLATE = "wsl-kvm", "toolshed-test"
names = [f"web-{i:02d}" for i in range(1, 4)]

for name in names:                       # 1. clone (virt-clone; the template must be shut off)
    hv.clone(HOST, TEMPLATE, name)
for name in names:                       # 2. start
    hv.power(HOST, name, "start")
print(hv.list(HOST))                     # 3. verify: every web-NN "running"
for name in names:                       # 4. reach them
    print(name, hv.console_url(HOST, name))            # vnc://127.0.0.1:N
    # for guests with networking + sshd: hv.console_url(HOST, name, "ssh_bridge"),
    # then add the VM to machines.yaml and configure it with plugins.remote_access
```

The same thing from the CLI, one call at a time:

```
python toolshed.py run vm_lifecycle '{"hypervisor":"wsl-kvm","vm_name":"web-01","operation":"clone","template":"toolshed-test","spec":{}}'
python toolshed.py run vm_lifecycle '{"hypervisor":"wsl-kvm","vm_name":"web-01","operation":"start"}'
python toolshed.py run hypervisor_manager '{"hypervisor":"wsl-kvm","operation":"list_vms"}'
```

## Failure handling
- A clone fails if the name exists or the template is running (`ERR_INVALID_INPUT` with virsh's message).
  Nothing is retried, because clone isn't idempotent. Fix the cause and run it again for that one name.
- Tear down with `vm_lifecycle` `delete` + `"confirm": true` (it removes the VM's storage too).
- Every step is in `logs/audit.log.jsonl`, and each VM's last state is in `logs/state_registry.json`
  (`vm:wsl-kvm/web-01`).
