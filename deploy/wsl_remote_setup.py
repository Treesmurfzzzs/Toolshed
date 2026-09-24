"""Make a WSL distro Toolshed's first real remote machine. Run it yourself:

    python deploy/wsl_remote_setup.py [--distro Ubuntu] [--port 2222] [--with-kvm] [--with-k3s]

It is safe to re-run. What it changes:
  Windows  ~/.ssh/toolshed_ed25519(.pub)   a key used only by Toolshed (created if missing)
  WSL      openssh-server installed; /etc/ssh/sshd_config.d/toolshed.conf:
           key-only login on <port>, root login off, only the distro's default user
           ~/.ssh/authorized_keys of that user gets the Toolshed public key
           toolshed-demo.service (runs `sleep infinity`, no privileges) plus a sudoers
           rule letting that user start/stop/restart ONLY toolshed-demo without a password
  --with-kvm  libvirt + qemu-kvm (Ubuntu packages); the user joins groups libvirt/kvm; a
           throwaway VM `toolshed-test` (64 MB RAM, 64 MB empty disk, no network) is
           defined so vm_lifecycle/hypervisor_manager have something to act on
  --with-k3s  single-node Kubernetes from the official installer (https://get.k3s.io),
           kubeconfig readable by the user; kubectl comes with it
It does not touch config/ - add the machine to machines.yaml and your role's
allowed_targets yourself (the script prints the entry).
Stdlib only.
"""
import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
KEY = Path.home() / ".ssh" / "toolshed_ed25519"

ROOT_SETUP = r"""
set -eu
PORT="$1"; USER_NAME="$2"  # PUBKEY is prepended to this script by main()
export DEBIAN_FRONTEND=noninteractive
if ! command -v sshd >/dev/null; then
  apt-get update -qq && apt-get install -y -qq openssh-server >/dev/null
fi
cat > /etc/ssh/sshd_config.d/toolshed.conf <<EOF
# written by Toolshed deploy/wsl_remote_setup.py
Port $PORT
PasswordAuthentication no
KbdInteractiveAuthentication no
PermitRootLogin no
AllowUsers $USER_NAME
EOF
HOME_DIR=$(getent passwd "$USER_NAME" | cut -d: -f6)
install -d -m 700 -o "$USER_NAME" -g "$USER_NAME" "$HOME_DIR/.ssh"
touch "$HOME_DIR/.ssh/authorized_keys"
grep -qxF "$PUBKEY" "$HOME_DIR/.ssh/authorized_keys" || echo "$PUBKEY" >> "$HOME_DIR/.ssh/authorized_keys"
chown "$USER_NAME:$USER_NAME" "$HOME_DIR/.ssh/authorized_keys"; chmod 600 "$HOME_DIR/.ssh/authorized_keys"

cat > /etc/systemd/system/toolshed-demo.service <<EOF
[Unit]
Description=Toolshed demo service (safe target for remote_service_manager tests)
[Service]
ExecStart=/bin/sleep infinity
DynamicUser=yes
EOF
SYSTEMCTL=$(command -v systemctl)
RULE=/etc/sudoers.d/toolshed-demo
printf '%s ALL=(root) NOPASSWD: %s start toolshed-demo, %s stop toolshed-demo, %s restart toolshed-demo\n' \
  "$USER_NAME" "$SYSTEMCTL" "$SYSTEMCTL" "$SYSTEMCTL" > "$RULE.new"
chmod 440 "$RULE.new"; visudo -cf "$RULE.new" >/dev/null && mv "$RULE.new" "$RULE"

systemctl daemon-reload
if systemctl list-unit-files ssh.socket >/dev/null 2>&1 && systemctl cat ssh.socket >/dev/null 2>&1; then
  systemctl enable ssh.socket >/dev/null 2>&1; systemctl restart ssh.socket
else
  systemctl enable ssh >/dev/null 2>&1; systemctl restart ssh
fi
sshd -t
echo "sshd ready on port $PORT for $USER_NAME"
"""


KVM_SETUP = r"""
set -eu
USER_NAME="$1"
export DEBIAN_FRONTEND=noninteractive
apt-get install -y -qq qemu-system-x86 qemu-utils libvirt-daemon-system libvirt-clients virtinst >/dev/null
usermod -aG libvirt,kvm "$USER_NAME"
systemctl enable --now libvirtd >/dev/null 2>&1 || true
DISK=/var/lib/libvirt/images/toolshed-test.qcow2
[ -f "$DISK" ] || qemu-img create -q -f qcow2 "$DISK" 64M
if ! virsh -c qemu:///system dominfo toolshed-test >/dev/null 2>&1; then
  cat > /tmp/toolshed-test.xml <<EOF
<domain type='kvm'>
  <name>toolshed-test</name>
  <description>Toolshed test VM - safe to start, stop, snapshot and delete</description>
  <memory unit='MiB'>64</memory>
  <vcpu>1</vcpu>
  <os><type arch='x86_64'>hvm</type><boot dev='hd'/></os>
  <devices>
    <disk type='file' device='disk'><driver name='qemu' type='qcow2'/>
      <source file='$DISK'/><target dev='vda' bus='virtio'/></disk>
    <graphics type='vnc' port='-1' listen='127.0.0.1'/>
    <console type='pty'/>
  </devices>
</domain>
EOF
  virsh -c qemu:///system define /tmp/toolshed-test.xml >/dev/null
fi
echo "libvirt ready; VM toolshed-test defined (user $USER_NAME in group libvirt)"
"""

K3S_SETUP = r"""
set -eu
if ! command -v k3s >/dev/null; then
  curl -sfL https://get.k3s.io | INSTALL_K3S_EXEC="--write-kubeconfig-mode 644" sh - >/dev/null
fi
for i in $(seq 1 60); do kubectl get nodes >/dev/null 2>&1 && break; sleep 2; done
kubectl get nodes
"""


def sh(args, **kw):
    print("  $", " ".join(str(a) for a in args[:6]), "..." if len(args) > 6 else "")
    return subprocess.run(args, check=True, text=True, **kw)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--distro", default="Ubuntu")
    ap.add_argument("--port", type=int, default=2222)
    ap.add_argument("--name", default="wsl-ubuntu", help="machines.yaml entry name to print")
    ap.add_argument("--with-kvm", action="store_true", help="also install libvirt/KVM and a test VM")
    ap.add_argument("--with-k3s", action="store_true", help="also install single-node k3s Kubernetes")
    args = ap.parse_args()

    print("1. Toolshed SSH key")
    if not KEY.exists():
        KEY.parent.mkdir(mode=0o700, exist_ok=True)
        sh(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "toolshed", "-f", str(KEY)])
    pubkey = KEY.with_suffix(".pub").read_text(encoding="utf-8").strip()

    print(f"2. Default user of WSL distro {args.distro}")
    user = sh(["wsl.exe", "-d", args.distro, "--", "whoami"], capture_output=True).stdout.strip()
    if not user or user == "root":
        sys.exit(f"distro {args.distro} has no non-root default user; create one first")

    print(f"3. sshd, demo service and sudo rule inside WSL (as root, user {user})")
    if "'" in pubkey:
        sys.exit(f"unexpected quote in {KEY}.pub")
    script = f"PUBKEY='{pubkey}'\n" + ROOT_SETUP  # stdin, not argv: wsl.exe re-splits arguments on spaces
    sh(["wsl.exe", "-d", args.distro, "-u", "root", "--", "bash", "-s", "--", str(args.port), user],
       input=script.replace("\r\n", "\n"))

    root = ["wsl.exe", "-d", args.distro, "-u", "root", "--", "bash", "-s", "--"]
    if args.with_kvm:
        print("4. libvirt/KVM and the toolshed-test VM")
        sh(root + [user], input=KVM_SETUP.replace("\r\n", "\n"))
    if args.with_k3s:
        print("5. k3s single-node Kubernetes (downloads from https://get.k3s.io)")
        sh(root, input=K3S_SETUP.replace("\r\n", "\n"))

    print("\nDone. Add this to config/machines.yaml:\n")
    print(f"  - name: {args.name}\n    host: 127.0.0.1\n    port: {args.port}\n    user: {user}\n"
          f"    auth: ssh_key\n    identity_file: ~/.ssh/{KEY.name}\n    tags: [wsl, test]")
    print(f"\nthen test with:  python toolshed.py run remote_shell "
          f"'{{\"machine\": \"{args.name}\", \"command\": \"uname -a\"}}'")
    print("WSL stops when idle; open any WSL window (or `wsl -d Ubuntu`) before using it.")


if __name__ == "__main__":
    main()
