# Security Threat Detection — Implementation Guide

## Architecture

The Ubuntu-side collector performs host and read-only RouterOS collection plus
deterministic detection locally;
Hermes and FastAPI are not required for an incident to be detected or retained
in collector state.

```text
journald/auth.log + UFW + /proc + systemd + ss + RouterOS memory logs
                         ↓
       EventParser → DetectionEngine → Incident correlation
                         ↓
         AWS IoT schema-v2 security envelopes
                         ↓
       FastAPI validation → MySQL → REST + /ws/security
                         ↓
       Existing authenticated Vue application
```

AWS IoT is reused because it is already the application's authenticated bridge
between the Ubuntu host and the Windows FastAPI service. Individual event and
incident messages are non-retained; collector health is retained. The MQTT
client uses a persistent session and the collector maintains a bounded local
retry spool for publish failures.

## Main files

### Added

- `backend/routes/security.py`
- `backend/schemas/security.py`
- `backend/services/security.py`
- `backend/services/security_websocket.py`
- `backend/services/security_integrations.py`
- `backend/tests/test_security.py`
- `frontend/src/pages/SecurityPage.vue`
- `frontend/src/composables/useSecurity.js`
- `frontend/src/components/SecurityOverviewPanel.vue`
- `frontend/src/components/ThreatActivityChart.vue`
- `frontend/src/components/ThreatDetectionPanel.vue`
- `frontend/src/components/IncidentManagementPanel.vue`
- `frontend/src/components/SecurityLogsPanel.vue`
- `vps-monitor/security_monitor/events.py`
- `vps-monitor/security_monitor/detector.py`
- `vps-monitor/security_monitor/host.py`
- `vps-monitor/security_monitor/monitor.py`
- `vps-monitor/tests/test_detection.py`

### Integrated or extended

- `backend/main.py`, `config.py`, `.env.example`, `services/aws_iot.py`,
  `services/security_rules.py`
- `frontend/src/App.vue`, `services/api.js`, `components/ChatSidebar.vue`
- Existing frontend pages and hash navigation
- `vps-monitor/config.example.json`, `environment.example`, source followers,
  publisher, CLI entry point, legacy severity ranking, and the systemd service
- Root/VPS documentation and the existing PowerShell provisioner

The existing `database.py` and `models/security.py` schema were reused unchanged
and are now wired into startup, ingestion, and routes.

## Database

The project already uses SQLAlchemy `create_all` plus additive startup changes,
not Alembic. The existing security models are now activated and seeded:

- `security_events`
- `security_incidents`
- `detection_rules`
- `incident_audit_history`
- `security_collector_state`

Indexes cover event/incident timestamps, severity, status, source IP, type, rule,
and unique transport IDs. AWS QoS redelivery is deduplicated by `event_uid` and
`incident_uid`. Administrative status changes are appended to audit history.

Normalized events expire after `SECURITY_EVENT_RETENTION_DAYS` (default 30).
Redacted raw excerpts are nulled after `SECURITY_RAW_RETENTION_DAYS` (default 7).
Cleanup runs at startup and opportunistically during ingestion without adding a
second polling worker.

## Backend configuration

Add or retain these values in `backend/.env`:

```dotenv
SECURITY_EVENT_RETENTION_DAYS=30
SECURITY_RAW_RETENTION_DAYS=7
SECURITY_COLLECTOR_STALE_SECONDS=180
```

The existing AWS IoT endpoint/topics and MySQL configuration are reused. Do not
put AWS credentials, database passwords, certificates, or Hermes secrets in the
frontend.

## API

Every route below requires an active admin session:

| Method | Route | Purpose |
|---|---|---|
| GET | `/api/security/overview` | Cards, prioritized active incident, 24-hour trend, recent feed |
| GET | `/api/security/events` | Paginated normalized events |
| GET | `/api/security/incidents` | Search/filter incident list |
| GET | `/api/security/incidents/{id}` | Evidence and audit detail |
| PATCH | `/api/security/incidents/{id}` | Change administrative status |
| GET | `/api/security/rules` | Detection configuration/status |
| PATCH | `/api/security/rules/{id}` | Update supported settings |
| GET | `/api/security/logs` | Redacted, paginated source logs |
| GET | `/api/security/health` | Collector and sanitized host health |
| WS | `/ws/security` | Persisted live event/incident updates |

Pagination uses `page` and `page_size` (`1..100`). Event/log filters include
`severity`, `event_type`, `source`, `source_ip`, dates, and `search`. Incident
filters include `severity`, `status`, `category`, dates, and `search`.

Rule updates publish a retained, bounded `SYNC_RULES` snapshot. The collector
accepts only known IDs plus `enabled`, numeric threshold/window/sustained values,
and a severity enum. It acknowledges applied settings; no command string is
accepted or executed.

Security Overview exposes a guided, non-destructive response workflow. The
highest-severity active incident links directly to its evidence, detector
recommendation, rule-specific manual response playbook, status controls, and
audit timeline. `resolved` is rejected while the collector still reports the
incident as active. No response control runs a firewall, process, or service
command.

## Ubuntu installation

Review the detailed permissions and upgrade notes in `vps-monitor/README.md`.

```bash
sudo apt-get update
sudo apt-get install -y --no-install-recommends \
  python3-venv ca-certificates iproute2 openssh-client

cd vps-monitor
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python -m unittest discover -s tests -v
.venv/bin/python -m security_monitor \
  --config config.example.json --check-config

sudo bash ./install.sh
sudo systemctl status vistra-security-monitor --no-pager
sudo journalctl -u vistra-security-monitor -f
```

The installer does not overwrite `/etc/vistra-security-monitor/config.json`.
Existing installations must compare and deliberately adopt the new
`detection_rules`, `host_monitor`, `collector_id`, cursor settings, and the
MikroTik security fields/rules before enabling RouterOS polling.

The service runs as `vistra-monitor`, without sudo or Linux capabilities. It
uses read-only `adm`/`systemd-journal` group access. UFW configuration hash
monitoring may require a manually reviewed ACL for only `user.rules` and
`user6.rules`; block-log detection works without that ACL.

## Validation completed

- Backend: **60 tests passed**.
- VPS/MikroTik collector: **31 tests passed**.
- Backend and collector Python compile checks passed.
- Vue production build passed under Vite 7.3.7.
- Collector configuration validation passed with 5 host sources, 9 parsers,
  and 11 detection rules.

Tests cover SSH success/failure parsing, five-in-five-minute brute-force
correlation, distinct-port evidence, sustained CPU, restart recovery,
RouterOS login/firewall normalization, collector isolation, deduplication,
redaction, RBAC, MikroTik containment, incident audit history, and fixed rule
sync.

Live AWS/Ubuntu/RouterOS evidence was not fabricated in the local Windows test
environment. Follow the controlled staging procedures in `vps-monitor/README.md`
to verify journald permissions, real UFW logs, systemd transitions, MQTT
reconnection, and browser WebSocket fallback on the target EC2 instance.

Incident management is embedded directly in Security Overview, allowing an
administrator to monitor metrics, the live feed, and the complete investigation
workflow on one page. The former incident URL remains compatible but is no
longer displayed as a separate navigation item.

## Known limitations

- This phase is detection and monitoring only; it performs no automatic block,
  firewall edit, process kill, or service restart.
- Service failures require a prior active baseline, preventing a missing optional
  package from being mislabeled as an incident.
- UFW file-change detection is unavailable when the exact configured files are
  unreadable; collector health reports this explicitly.
- VPS port scans require UFW connection-attempt evidence with destination ports;
  MikroTik scans require RouterOS firewall drops with an allowlisted log prefix.
  Listening-port snapshots never trigger either rule.
- CPU/process evidence indicates an anomaly, not malware.
- There is no IP reputation, packet inspection, eBPF sensor, geo-IP, Telegram,
  or mandatory Hermes analysis in this phase.
- The existing fixed MQTT backend client ID still requires one backend instance,
  unless deployments assign unique IDs and coordinate message fan-out.

## MikroTik integration

The long-running service now treats each enabled MikroTik as a logical read-only
collector with its own `source_id`/`collector_id`. A fixed SSH command retrieves
bounded RouterOS memory logs through the pinned identity already used by the
metrics collector. Existing log records are baselined on first start and bounded
fingerprints, correlation windows, and incidents survive restarts.

The collector normalizes RouterOS management login failures and firewall drops
whose prefix matches the reviewed `firewall_log_prefixes` allowlist. It detects
login brute force, distinct-port scans, and high-rate drop floods, then publishes
the same schema-v2 events, incidents, and health envelopes used by the VPS. It
does not enable RouterOS logging, edit firewall rules, block addresses, or accept
arbitrary commands.

`SecurityAnalysisProvider` can later provide read-only Hermes explanations, and
`SecurityNotificationSink` can support Telegram, web, or ESP32 destinations.
Neither interface can execute remediation and neither is invoked by detection.
