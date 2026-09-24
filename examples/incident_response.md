# Incident Response

## Scenario
Something is wrong on a machine (disk filling up, a service down). Gather evidence with read-only calls first,
act with the narrowest fix, and leave a trail.

## Flow

1. **Look (read-only, safe to retry).**

   ```
   python toolshed.py run remote_monitor '{"machine":"wsl-ubuntu","mode":"metrics"}'          # uptime, free, df
   python toolshed.py run remote_monitor '{"machine":"wsl-ubuntu","mode":"watch_process","target":"sshd"}'
   python toolshed.py run remote_monitor '{"machine":"wsl-ubuntu","mode":"tail_log","target":"/var/log/syslog"}'
   python toolshed.py run remote_service_manager '{"machine":"wsl-ubuntu","service":"toolshed-demo","action":"status"}'
   python toolshed.py run system_profile                                                      # this PC
   ```

2. **Decide.** A full disk means finding what's growing (`remote_shell` with `du -sh /var/log/* | sort -h`).
   A dead service means reading its log tail first. Hypervisor or cluster symptoms mean going one layer up:
   `hypervisor_manager host_stats`, `cluster_health_monitor`. `_meta.escalated_to` on a failed call names
   that layer.

3. **Act narrowly.**

   ```
   python toolshed.py run remote_service_manager '{"machine":"wsl-ubuntu","service":"toolshed-demo","action":"restart"}'
   ```

   Service changes need passwordless sudo for that one unit. Without it the call fails at once with
   `ERR_PERMISSION_DENIED` instead of hanging on a password prompt.

4. **Record.** Everything above is already in `logs/audit.log.jsonl`. Pull the incident window:

   ```
   python toolshed.py run audit_logger '{"operation":"query","filter":{"machine":"wsl-ubuntu","limit":50}}'
   ```

## Don'ts
- Don't reach for `terminal_exec` or ad-hoc SSH to get around an `ERR_PERMISSION_DENIED`. Fix the role or the
  sudo rule, so the fix is visible and audited.
- Don't retry state-changing calls blindly: check `status` first.
