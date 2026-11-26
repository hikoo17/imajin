# IMAJIN VPS and MikroTik Security Collector

This directory contains the lightweight collector and deterministic detection
engine used by the IMAJIN Security Threat Detection module. It is an
extension of the existing VPS monitor, not a separate web application.

```text
Ubuntu logs + /proc + fixed system tools + read-only RouterOS logs
                  ↓
       vistra-security-monitor
         ├─ normalized events (non-retained)
         ├─ correlated incidents (non-retained)
         ├─ collector health (retained)
         └─ aggregate NORMAL/ABNORMAL IoT state
                  ↓ AWS IoT
        existing FastAPI + MySQL + WebSocket
```

Detection continues locally when FastAPI or Hermes is unavailable. Failed MQTT
publications are kept in a bounded, mode-0600 local spool and retried. Active
incidents, pre-threshold windows, source cursors, service baselines, and UFW file
hashes survive collector restarts.

## Collected evidence

- **SSH authentication:** accepted and failed authentication, source address,
  username, and authentication method when present. The `journal_or_file`
  source prefers restricted journald access and falls back to
  `/var/log/auth.log` when journald is unavailable.
- **Firewall:** UFW block records from the kernel journal, including source IP,
  protocol, and destination port when the log contains one. Port-scan detection
  requires distinct blocked destination ports; listening ports alone are never
  treated as scan evidence.
- **Host/network:** CPU from `/proc`, top process name/PID/owner/CPU/memory,
  interfaces, listening ports, and active connections from fixed `ss` arguments.
- **Performance snapshot:** aggregate and per-core CPU, load, RAM/cache/buffers,
  swap, root/filesystem capacity, disk I/O counters, aggregate/interface network
  counters, uptime, process count, and bounded host/OS inventory. Collection is
  read-only and uses `/proc`, `/sys`, and filesystem metadata.
- **Services:** fixed, configured systemd units. Missing services are reported as
  not installed and do not create incidents. A failure is raised only after a
  service previously observed as active becomes inactive.
- **UFW configuration:** SHA-256 changes for configured readable files. Contents
  are never published. The first readable state is only a baseline.
- **MikroTik security logs:** RouterOS management login failures and firewall
  records whose reviewed log prefix matches `mikrotik.firewall_log_prefixes`.
  The poller uses the same pinned, key-only read account as metrics, baselines
  existing records on first start, and persists bounded fingerprints so records
  are not replayed after a restart.

Raw excerpts are truncated and secret-like key/value fields are redacted before
publication. The API applies a second redaction and a shorter raw-log retention
period.

## Included deterministic rules

| Rule | Default evidence | Default threshold |
|---|---|---|
| SSH brute force | Failed SSH events grouped by source IP | 5 in 5 minutes |
| Suspicious port scan | UFW blocks grouped by source IP and distinct destination port | 10 ports in 1 minute |
| Abnormal CPU | `/proc` CPU samples | Above 90% for 5 minutes |
| Suspicious authentication | Root attempt, or success after failures | 3 prior failures in 5 minutes |
| Critical service failure | Installed service active → inactive | 1 transition |
| Firewall configuration change | Readable UFW file hash change | 1 transition |
| sudo failures | sudo journal events grouped by username | 3 in 2 minutes |
| Sensitive web paths | Nginx access evidence grouped by source IP | 3 in 1 minute |
| MikroTik login brute force | RouterOS login failures grouped by source IP | 5 in 5 minutes |
| MikroTik port scan | Logged RouterOS drops grouped by source IP and distinct destination port | 10 ports in 1 minute |
| MikroTik firewall flood | Logged RouterOS drops grouped by source IP | 100 in 1 minute |

Thresholds, windows, severity, and enablement can be synchronized from the
admin-only dashboard. The collector accepts only a bounded `SYNC_RULES` JSON
schema containing known rule IDs and numeric/enum values. It never turns user
input into shell commands.

## Ubuntu dependencies

Ubuntu 22.04/24.04 or a comparable systemd-based release is expected.

```bash
sudo apt-get update
sudo apt-get install -y --no-install-recommends \
  python3-venv ca-certificates iproute2 openssh-client
```

Python dependencies remain limited to the AWS SDKs in `requirements.txt`.
UFW, Nginx, Apache, Docker, and Fail2ban are optional and are not installed or
reconfigured by the collector.

If Nginx is absent, remove the `nginx-access` source and its parser or disable
`sensitive-web-path-scan`. The PowerShell provisioner does this automatically;
the generic installer preserves the reviewed configuration exactly.

## Least-privilege access

`install.sh` creates the non-login `vistra-monitor` user and grants only the
standard read-only `adm` and `systemd-journal` supplementary groups. The service
has an empty Linux capability bounding set, `NoNewPrivileges=true`, and a
read-only system filesystem except `/var/lib/vistra-security-monitor`.

Validate access after installation:

```bash
sudo -u vistra-monitor journalctl -n 1 --no-pager
sudo -u vistra-monitor test -r /var/log/auth.log && echo auth.log-readable || true
```

UFW rule files are commonly root-only. If configuration-change detection is
required, grant read access to only the existing files after reviewing this
choice; this does not grant permission to change firewall rules:

```bash
sudo apt-get install -y acl
sudo setfacl -m u:vistra-monitor:r /etc/ufw/user.rules
sudo setfacl -m u:vistra-monitor:r /etc/ufw/user6.rules
```

If those files are absent or unreadable, block-log monitoring still works and
collector health reports `firewall_config_monitoring=false`. Do not grant sudo,
write access, broad `/etc` access, or firewall capabilities.

## AWS authorization

Use an EC2 instance role on AWS. For another VPS provider, use a dedicated AWS
IoT X.509 certificate; never copy the ESP8266 private key. The collector needs:

- `iot:Connect` for its fixed subscriber and bounded publisher client IDs;
- `iot:Publish` on the command, security-alert, and metrics topics;
- `iot:RetainPublish` for aggregate state, health, and metric snapshots; and
- `iot:Subscribe`/`iot:Receive` only on the security-control topic.

Templates are under `iam/`. No AWS, SSH, database, or Hermes secret belongs in
`config.json` or source control.

## Validate before installation

```bash
cd vps-monitor
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python -m unittest discover -s tests -v
.venv/bin/python -m security_monitor --config config.example.json --check-config
.venv/bin/python -m security_monitor --config config.example.json --dry-run
```

Dry-run follows real sources and logs outbound payloads without contacting AWS.
It does not generate synthetic production events.

The metrics command emits schema version 2. FastAPI remains compatible with
existing schema-version-1 retained snapshots, and the collector can migrate an
existing version-1 local history file without discarding valid samples.

### Optional MikroTik metrics and attack detection

`vistra-mikrotik-metrics.service` is a separate oneshot collector. It invokes
OpenSSH with `BatchMode`, `IdentitiesOnly`, strict host-key checking, an explicit
known-hosts file, and one fixed RouterOS read-command string. It does not accept
passwords or arbitrary commands and does not modify RouterOS. RouterOS 7 is
required for the JSON serialization used by both fixed queries.

When both `mikrotik.enabled` and `mikrotik.security_enabled` are true, the
long-running `vistra-security-monitor` also polls the bounded RouterOS memory
log every 10–60 seconds (15 seconds by default). Login failures are available
without firewall changes. Port-scan and flood detection require the relevant
RouterOS drop rule to log with a reviewed prefix such as `VISTRA-DROP`; the
collector ignores all other firewall log prefixes to avoid treating accepted
traffic as blocked attack evidence.

Keep `MIKROTIK_ENABLED=false` until a dedicated read-only RouterOS identity and
key are ready. Then review the `mikrotik` object in `config.json`, update the AWS
IoT policy for `monitoring/mikrotik/metrics` and the existing security-alert
topic, and validate manually:

```bash
sudo -u vistra-monitor /opt/vistra-security-monitor/venv/bin/python \
  -m security_monitor \
  --config /etc/vistra-security-monitor/config.json \
  --publish-mikrotik
sudo -u vistra-monitor /opt/vistra-security-monitor/venv/bin/python \
  -m security_monitor \
  --config /etc/vistra-security-monitor/config.json \
  --check-mikrotik-security
sudo systemctl enable --now vistra-mikrotik-metrics.timer
```

Use an administrator session on RouterOS to select the existing input drop rule
that should provide evidence and enable logging with exactly the configured
prefix. For example, after replacing `<DROP_RULE_ID>` with a reviewed rule ID:

```routeros
/ip/firewall/filter/set <DROP_RULE_ID> log=yes log-prefix="VISTRA-DROP "
```

Do not run a broad `find`/`set` command against every firewall rule. Confirm the
chosen rule is a drop/reject rule, monitor RouterOS log volume, and keep the
collector account limited to `read,ssh` (no `write`, `policy`, or `sensitive`).
Restrict that account and the RouterOS SSH service to the collector's management
address/path rather than exposing SSH broadly.
Restart `vistra-security-monitor` after enabling the settings. Its health entry
uses the MikroTik `source_id`, while events use `mikrotik-auth` and
`mikrotik-firewall` as filterable sources.

Do not enable the timer if the configured RouterOS username is `admin`, the key
or known-hosts file is missing, or the oneshot command fails.

## Install and operate

Review `config.example.json`, then:

```bash
sudo bash ./install.sh
sudo systemctl status vistra-security-monitor --no-pager
sudo journalctl -u vistra-security-monitor -f
sudo systemctl list-timers 'vistra-*'
```

After upgrading collector code, force one verified sample and inspect only
non-secret output/status:

```bash
sudo systemctl start vistra-vps-metrics.service
sudo systemctl status vistra-vps-metrics.service --no-pager
```

Restart FastAPI once so SQLAlchemy creates `vps_metrics` and `vps_host_state`.
Set `VPS_METRICS_RETENTION_DAYS=31` (or longer) and
`VPS_METRICS_STALE_SECONDS=900` in `backend/.env` if the defaults are not
appropriate. No VPS, AWS, database, or Hermes credential is exposed to Vue.

The installer stores code under `/opt/vistra-security-monitor`, configuration at
`/etc/vistra-security-monitor/config.json`, and private state under
`/var/lib/vistra-security-monitor`. It intentionally does **not** overwrite an
existing configuration.

When upgrading an older collector, compare and install the new schema manually:

```bash
sudo cp -a /etc/vistra-security-monitor/config.json \
  /etc/vistra-security-monitor/config.json.before-security-v2
diff -u /etc/vistra-security-monitor/config.json ./config.example.json || true
# After reviewing local topics, sources, services, and paths:
sudo install -m 0640 -o root -g vistra-monitor \
  ./config.example.json /etc/vistra-security-monitor/config.json
sudo systemctl restart vistra-security-monitor
```

Do not blindly replace local AWS topics or source paths. `--no-start` remains
available for deployment wrappers that must install a certificate/environment
file before enabling services. MikroTik attack detection also requires adopting
the three `mikrotik-*` entries under `detection_rules`; enabling only the poller
will publish normalized events but cannot open those correlated incidents.

## Controlled validation

Only test systems you own and are authorized to test.

1. **SSH failures:** run `scripts/test-ssh-alert.ps1` against your own staging
   instance, or make five deliberately rejected attempts from one authorized IP.
2. **SSH success:** perform one normal authorized login and verify an
   `ssh_auth_success` event without an incident unless a stronger sequence rule
   is satisfied.
3. **Port scan rule:** from an authorized test host, send traffic to ten blocked
   ports on the staging VPS within one minute. Confirm UFW logging is enabled.
   Never scan third-party addresses.
4. **CPU rule:** temporarily lower the threshold in staging or use a bounded
   local workload for longer than the sustained period. High CPU is reported as
   an anomaly, not malware.
5. **Service transition:** add a disposable test systemd unit to the configured
   service list, establish an active baseline, then stop that test unit. Do not
   stop production SSH to validate the rule.
6. **UFW hash rule:** point `firewall_files` at a disposable root-owned test file,
   establish a baseline, then alter that file. The collector never changes UFW.
7. Restart the service between pre-threshold events and verify its cursor/window
   state resumes without duplicate incident creation.
8. **MikroTik login rule:** from an authorized test address, make five rejected
   management logins only after collector health reports
   `baseline_established=true`, then verify a `mikrotik_login_brute_force`
   incident under the router collector ID. Do not test against an account that
   may lock out a production administrator.
9. **MikroTik firewall rules:** only on an owned staging router, send traffic to
   ten blocked ports covered by the reviewed `VISTRA-DROP` rule. Confirm the
   normalized events are `mikrotik_firewall_drop` and no accepted traffic is
   classified as a drop.

The collector is detection-only: it does not block IPs, kill processes, modify
firewall rules, restart services, or execute Hermes actions.
