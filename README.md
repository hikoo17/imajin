# IMAJIN

A lightweight local text/voice application for a private Hermes Agent, with real-time AWS IoT activity monitoring and alerts from an ESP8266.

```text
Browser (Vue, Windows)
        ↓ /api + /ws/iot
FastAPI (Windows, 127.0.0.1:8000)
        ├── HTTPX → SSH tunnel → Hermes API Server (EC2)
        ├── Boto3 → AWS IoT command topic
        └── AWS IoT Device SDK v2 ← device status + security alerts + VPS/MikroTik metrics

VPS security monitor (systemd)
        ├── journald / application logs
        ├── 5-minute VPS metrics timer → retained recovery snapshot
        ├── optional read-only MikroTik metrics + security-log collectors
        ├── 5-minute isolated application-cache cleanup timer
        └── AWS IoT → command + detailed alert + metrics topics
```

The browser never receives Hermes or AWS credentials and never calls either service directly. Conversation UI state is stored only in browser `localStorage`; it is not a claim of persistence in Hermes' own session store.

## Project structure

```text
.
├── frontend/
│   ├── public/hermes.svg
│   ├── src/
│   │   ├── assets/main.css
│   │   ├── components/
│   │   │   ├── DeviceControl.vue
│   │   │   ├── ChatHeader.vue
│   │   │   ├── ChatInput.vue
│   │   │   ├── ChatMessage.vue
│   │   │   ├── ChatSidebar.vue
│   │   │   └── WelcomeScreen.vue
│   │   ├── composables/
│   │   │   ├── useConversations.js
│   │   │   ├── useIotDevice.js
│   │   │   ├── usePageNavigation.js
│   │   │   ├── useSpeechRecognition.js
│   │   │   ├── useSpeechSynthesis.js
│   │   │   └── useTheme.js
│   │   ├── pages/
│   │   │   ├── ChatPage.vue
│   │   │   ├── DevicesPage.vue
│   │   │   ├── VoiceCallPage.vue
│   │   │   └── VpsMonitoringPage.vue
│   │   ├── services/api.js
│   │   ├── utils/markdown.js
│   │   ├── App.vue
│   │   └── main.js
│   ├── package.json
│   └── vite.config.js
├── backend/
│   ├── routes/admin_sessions.py
│   ├── routes/iot.py
│   ├── schemas/iot.py
│   ├── services/aws_iot.py
│   ├── services/hermes.py
│   ├── services/iot_websocket.py
│   ├── config.py
│   ├── main.py
│   ├── requirements.txt
│   └── .env.example
├── vps-monitor/
│   ├── security_monitor/
│   ├── systemd/vistra-security-monitor.service
│   ├── systemd/vistra-vps-metrics.{service,timer}
│   ├── systemd/vistra-cache-cleanup.{service,timer}
│   ├── config.example.json
│   └── install.sh
├── .gitignore
└── README.md
```

## Hermes API compatibility

The implementation follows Hermes Agent's documented OpenAI-compatible endpoint:

- `POST /v1/chat/completions`
- Bearer authentication
- `model`, `messages`, and `stream: false`
- Response text at `choices[0].message.content`
- `GET /v1/models` for an authenticated connectivity check

Official documentation: <https://hermes-agent.nousresearch.com/docs/user-guide/features/api-server>

The integration was live-validated against Hermes Agent **v0.23.1 (2026.9.24)** using its advertised `hermes-agent` model, capabilities, and curated model-options endpoints.

### Web model selection

Admin users can select an authenticated Hermes provider/model from the chat or
voice header. FastAPI obtains the curated inventory from Hermes'
`GET /api/model/options` endpoint, filters unauthenticated providers and models
that Hermes marks unavailable, and sends both `provider` and `model` with each
turn so the override is honored. The picker can explicitly refresh Hermes'
provider cache and otherwise uses a short backend cache.

The choice is stored per signed-in user in that browser. Each assistant message
also records the selection used for the request, so an idempotent retry keeps the
same model. Selecting **Hermes default** leaves provider/model routing to the
current Hermes configuration; this feature never rewrites Hermes credentials or
server configuration.

Models that Hermes reports as zero-cost are sorted first and marked **FREE** in
the selector. Recognized free SKUs such as
`meituan/longcat-2.5-preview:free` are also detected from their `:free` or
`-free` suffix. The list remains dynamic: only models currently reported as
authenticated and available by Hermes are shown, so retired free SKUs are not
hard-coded into the application.

Chat Completions is documented as stateless, so FastAPI forwards the prior `user` and `assistant` messages with every turn. The application's `conversation_id` is only a local correlation ID and is **not** sent to Hermes as an invented JSON parameter. This baseline works without depending on newer Hermes session headers or the Responses API.

Before connecting, verify the installed EC2 version rather than assuming it matches the current documentation:

```bash
hermes --version
curl --fail http://127.0.0.1:8642/health
```

After the tunnel is running, authenticated checks from Windows are shown under [Validation](#validation).

## Prerequisites

- Windows 10 or 11
- Node.js 20+ and npm
- Python 3.10+
- Windows OpenSSH Client
- The existing EC2 SSH private key
- Hermes Agent already configured on EC2 with its API server enabled
- An existing model provider configured in Hermes
- A microphone and current Chrome or Microsoft Edge for Web Speech API support
- An AWS identity allowed to publish to `monitoring/esp8266/command`
- IAM permission to connect, subscribe, receive, and publish through AWS IoT Core

No Vue, FastAPI, Node, or local-web-app package needs to be installed on EC2.

## 1. Install the frontend

Open PowerShell in the project directory:

```powershell
cd frontend
npm install
```

## 2. Create the backend environment

Open a second PowerShell window:

```powershell
cd backend
python -m venv venv
venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
```

If PowerShell blocks activation, do not change the machine execution policy. Run the virtual environment executables directly:

```powershell
cd backend
python -m venv venv
venv\Scripts\python.exe -m pip install --upgrade pip
venv\Scripts\python.exe -m pip install -r requirements.txt
```

You can then start FastAPI with `venv\Scripts\python.exe -m uvicorn ...` as shown below.

## 3. Configure FastAPI

From `backend`:

```powershell
Copy-Item .env.example .env
notepad .env
```

Set the newly rotated Hermes API key only in `backend/.env`:

```dotenv
HERMES_API_URL=http://127.0.0.1:8642/v1
HERMES_API_KEY=replace_with_the_rotated_secret
HERMES_MODEL=hermes-agent
HERMES_CONNECT_TIMEOUT=5
HERMES_REQUEST_TIMEOUT=180
FRONTEND_ORIGINS=http://localhost:5173,http://127.0.0.1:5173

AWS_ACCESS_KEY_ID=
AWS_SECRET_ACCESS_KEY=
AWS_SESSION_TOKEN=
AWS_DEFAULT_REGION=us-east-1
BACKUP_S3_BUCKET=
BACKUP_S3_REGION=ap-southeast-1
BACKUP_S3_ROUTINE_PREFIX=routine
BACKUP_S3_EMERGENCY_PREFIX=emergency
BACKUP_S3_LIST_LIMIT=200
AWS_IOT_ENDPOINT=a306oo8k7b8nx7-ats.iot.us-east-1.amazonaws.com
AWS_IOT_COMMAND_TOPIC=monitoring/esp8266/command
AWS_IOT_STATUS_TOPIC=monitoring/esp8266/status
AWS_IOT_ALERT_TOPIC=monitoring/security/alert
AWS_IOT_CONTROL_TOPIC=monitoring/security/control
AWS_IOT_METRICS_TOPIC=monitoring/vps/metrics
AWS_IOT_MIKROTIK_METRICS_TOPIC=monitoring/mikrotik/metrics
AWS_IOT_CLIENT_ID=hermes-dashboard-backend
AWS_IOT_ENABLED=true
AWS_IOT_MQTT_AUTH=iam
AWS_IOT_CERT_PATH=
AWS_IOT_PRIVATE_KEY_PATH=
AWS_IOT_ROOT_CA_PATH=
AWS_IOT_METRICS_HISTORY_LIMIT=288

SECURITY_EVENT_RETENTION_DAYS=30
SECURITY_RAW_RETENTION_DAYS=7
SECURITY_COLLECTOR_STALE_SECONDS=180
VPS_METRICS_RETENTION_DAYS=31
VPS_METRICS_STALE_SECONDS=900
MIKROTIK_METRICS_RETENTION_DAYS=31
MIKROTIK_METRICS_STALE_SECONDS=300
```

### MySQL authentication and roles

The application stores users and revocable login sessions in MySQL. Create a
dedicated database/user and add these values to `backend/.env`:

```dotenv
DATABASE_URL=mysql+pymysql://vistra_app:URL_ENCODED_PASSWORD@127.0.0.1:3306/vistra?charset=utf8mb4
AUTH_COOKIE_NAME=vistra_session
AUTH_COOKIE_SECURE=false
AUTH_SESSION_HOURS=12

INITIAL_ADMIN_USERNAME=admin
INITIAL_ADMIN_PASSWORD=replace_with_a_unique_password
INITIAL_ADMIN_FULL_NAME=Administrator
INITIAL_EMPLOYEE_USERNAME=pegawai
INITIAL_EMPLOYEE_PASSWORD=replace_with_a_different_password
INITIAL_EMPLOYEE_FULL_NAME=Pegawai
```

On first startup SQLAlchemy creates the `users` and `auth_sessions` tables and
seeds missing initial accounts. Remove the two initial password values after
confirming the accounts, then use the admin-only **User management** page for
new users, role changes, password resets, deactivation, and deletion.

The same page shows active login sessions with the last known IP, browser/device,
login time, last activity, and expiry. Admins can revoke one session or all
sessions for a user; revoking the current admin session is blocked, while
**Logout perangkat lain** keeps the current device signed in. Existing databases
receive the additive session-metadata columns automatically at startup.

- `admin`: Network, VPS, IoT, Security, Chat, Voice, encrypted Backup Downloads, User management, and optional firewall port control.
- `pegawai`: read-only Network, VPS, and IoT monitoring access.
- The Security section and every `/api/security/*` route are admin-only.
- Sessions use a random opaque token in an HttpOnly SameSite cookie. Set
  `AUTH_COOKIE_SECURE=true` when serving the application through HTTPS.

`backend/.env` is ignored by Git. Never add the key to `frontend/.env*` or any variable beginning with `VITE_`; Vite variables are visible to browsers.

### Web firewall controls

Admins can inspect selected inbound IPv4 allow rules and open or close preapproved
TCP/UDP rules from the **Firewall ports** panel on **VPS Monitoring** (Ubuntu UFW)
and **Network Monitoring** (MikroTik RouterOS). The feature is disabled by default.
Follow the [deployment guide](deploy/firewall/README.md) to configure the allowlist
and set up the separate firewall broker. Collector credentials remain read-only.

### Encrypted backup downloads

When `BACKUP_S3_BUCKET` is configured, admins can use `#/backups` to list and
download the existing `.age` archives without opening AWS Console. FastAPI
proxies only archive names matching the scheduled/emergency backup convention;
the browser never receives AWS credentials. Give the backend IAM identity only
the S3 permissions in
[`deploy/iam/vistra-backup-read-policy.template.json`](deploy/iam/vistra-backup-read-policy.template.json).

The portal deliberately does not decrypt archives. Keep the age identity
offline and decrypt a downloaded file on an administrator workstation:

```bash
age --decrypt --identity backup.agekey --output backup.tar.gz backup.age
```

Do not copy the age private key into the repository, frontend, VPS application
directory, or `/etc/vistra/backend.env`.

The key in `backend/.env` must match the EC2 Hermes `API_SERVER_KEY`. If rotating the existing key, update the existing Hermes configuration and restart its currently configured gateway/service using the same service-management method already used on that server. Do not replace unrelated Hermes settings.

### AWS IoT authentication

- The default `AWS_IOT_MQTT_AUTH=iam` uses the normal AWS credential provider chain for both Boto3 publishing and MQTT-over-WebSocket status subscription. For local development, use an AWS profile or fill in the access key fields. On AWS, leave them blank and use an IAM role.
- No backend certificate is required in IAM mode. The ESP8266 continues using its own device certificate.
- Optional `AWS_IOT_MQTT_AUTH=mtls` remains supported. In that mode, put a **new, dedicated backend** certificate, private key, and Amazon root CA under an ignored directory such as `backend/certs/`, then configure all three paths. Never copy or reuse the ESP8266 private key.
- Certificate paths are validated together, and mTLS mode fails startup if any are missing.
- The fixed client ID requires only one backend instance at a time. Give additional instances unique client IDs.

Minimal IAM policy for the default IAM/SigV4 mode (replace `ACCOUNT_ID`):

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": "iot:Connect",
      "Resource": "arn:aws:iot:us-east-1:ACCOUNT_ID:client/hermes-dashboard-backend"
    },
    {
      "Effect": "Allow",
      "Action": "iot:Subscribe",
      "Resource": [
        "arn:aws:iot:us-east-1:ACCOUNT_ID:topicfilter/monitoring/esp8266/status",
        "arn:aws:iot:us-east-1:ACCOUNT_ID:topicfilter/monitoring/security/alert",
        "arn:aws:iot:us-east-1:ACCOUNT_ID:topicfilter/monitoring/vps/metrics",
        "arn:aws:iot:us-east-1:ACCOUNT_ID:topicfilter/monitoring/mikrotik/metrics"
      ]
    },
    {
      "Effect": "Allow",
      "Action": "iot:Receive",
      "Resource": [
        "arn:aws:iot:us-east-1:ACCOUNT_ID:topic/monitoring/esp8266/status",
        "arn:aws:iot:us-east-1:ACCOUNT_ID:topic/monitoring/security/alert",
        "arn:aws:iot:us-east-1:ACCOUNT_ID:topic/monitoring/vps/metrics",
        "arn:aws:iot:us-east-1:ACCOUNT_ID:topic/monitoring/mikrotik/metrics"
      ]
    },
    {
      "Effect": "Allow",
      "Action": "iot:Publish",
      "Resource": [
        "arn:aws:iot:us-east-1:ACCOUNT_ID:topic/monitoring/esp8266/command",
        "arn:aws:iot:us-east-1:ACCOUNT_ID:topic/monitoring/security/control"
      ]
    },
    {
      "Effect": "Allow",
      "Action": "iot:RetainPublish",
      "Resource": "arn:aws:iot:us-east-1:ACCOUNT_ID:topic/monitoring/security/control"
    }
  ]
}
```

For optional mTLS mode, attach this AWS IoT policy to the dedicated backend certificate:

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": "iot:Connect",
      "Resource": "arn:aws:iot:us-east-1:ACCOUNT_ID:client/hermes-dashboard-backend"
    },
    {
      "Effect": "Allow",
      "Action": "iot:Subscribe",
      "Resource": [
        "arn:aws:iot:us-east-1:ACCOUNT_ID:topicfilter/monitoring/esp8266/status",
        "arn:aws:iot:us-east-1:ACCOUNT_ID:topicfilter/monitoring/security/alert",
        "arn:aws:iot:us-east-1:ACCOUNT_ID:topicfilter/monitoring/vps/metrics",
        "arn:aws:iot:us-east-1:ACCOUNT_ID:topicfilter/monitoring/mikrotik/metrics"
      ]
    },
    {
      "Effect": "Allow",
      "Action": "iot:Receive",
      "Resource": [
        "arn:aws:iot:us-east-1:ACCOUNT_ID:topic/monitoring/esp8266/status",
        "arn:aws:iot:us-east-1:ACCOUNT_ID:topic/monitoring/security/alert",
        "arn:aws:iot:us-east-1:ACCOUNT_ID:topic/monitoring/vps/metrics",
        "arn:aws:iot:us-east-1:ACCOUNT_ID:topic/monitoring/mikrotik/metrics"
      ]
    }
  ]
}
```

Attach and activate that certificate in AWS IoT Core. Certificate policy permissions and IAM permissions are separate.

### Automatic VPS and MikroTik security monitor

`vps-monitor/` contains the systemd service that detects configurable security
events from journald, application log files, and an optional read-only RouterOS
log poller. It publishes the generic
`activity + area` command for Arduino and a detailed event to
`monitoring/security/alert` for the dashboard. Its companion timers publish the
bounded VPS performance history and clear only the isolated IMAJIN cache. See
[`vps-monitor/README.md`](vps-monitor/README.md) for rule configuration, the
least-privilege IAM/mTLS options, dry-run validation, and installation. The
repository also includes `scripts/provision-vps-monitor.ps1`, which provisions
the configured non-EC2 VPS with a dedicated AWS IoT certificate and validates
that retained metrics identify the new source.

The current collector uses versioned security telemetry and additionally:

- records successful and failed SSH authentication from journald or
  `/var/log/auth.log`;
- correlates five failures in five minutes by source address;
- requires ten **distinct UFW-blocked destination ports** for port-scan
  detection;
- detects sustained CPU anomalies, installed-service transitions, and readable
  UFW configuration hash changes;
- publishes bounded process/network/service health snapshots;
- persists cursors, detection windows, incidents, and baselines across restarts;
- uses a distinct MikroTik collector identity to correlate RouterOS login brute
  force, distinct-port scans, and high-rate logged firewall drops;
- accepts only fixed-schema rule settings from the authenticated admin API; and
- never blocks an address, changes UFW/RouterOS, kills a process, or restarts a
  service.

FastAPI validates and persists the events in MySQL independently of Hermes. The
tables are `security_events`, `security_incidents`, `detection_rules`,
`incident_audit_history`, and `security_collector_state`. Normalized events are
retained for `SECURITY_EVENT_RETENTION_DAYS`; redacted raw excerpts are cleared
after `SECURITY_RAW_RETENTION_DAYS`.

Admin pages:

- `#/security-overview`
- `#/security-incidents`
- `#/security-threats`
- `#/security-logs`

**Security Overview** is intentionally concise: current posture, the
highest-priority active incident, the 24-hour trend, collector health, and a
Hermes-generated response advisory. Full incident investigation remains under
**Security Incidents**, while detailed normalized events remain under
**Security Logs**.

See [`vps-monitor/README.md`](vps-monitor/README.md) for exact Ubuntu packages,
least-privilege log access, optional narrowly scoped UFW read ACLs, upgrade
steps, and controlled validation procedures.

## 4. Start the private SSH tunnel

Hermes should listen only on EC2 loopback (`127.0.0.1:8642`). Do **not** add port 8642 to the EC2 security group.

Open a dedicated PowerShell window and keep it running:

```powershell
ssh -i "C:\path\to\your-key.pem" -N -o ExitOnForwardFailure=yes -o ServerAliveInterval=30 -L 127.0.0.1:8642:127.0.0.1:8642 ubuntu@YOUR_EC2_PUBLIC_IP
```

The first connection should show the normal SSH host-key confirmation. Verify the fingerprint through a trusted AWS source before accepting it. Do not disable host-key verification.

If the EC2 login user is not `ubuntu`, use the account configured for that instance.

## 5. Start FastAPI

With the backend virtual environment activated:

```powershell
cd backend
uvicorn main:app --reload --host 127.0.0.1 --port 8000
```

Without activation:

```powershell
cd backend
venv\Scripts\python.exe -m uvicorn main:app --reload --host 127.0.0.1 --port 8000
```

FastAPI is intentionally bound to Windows loopback only.

## 6. Start Vue

In another PowerShell window:

```powershell
cd frontend
npm run dev
```

Open <http://localhost:5173>. Vite proxies `/api` to FastAPI at `127.0.0.1:8000`.
It also proxies `/ws/iot`; no AWS endpoint, key, certificate, or private key belongs in the Vue environment.

## Activity monitoring

Open `http://localhost:5173/#/iot`. The page displays the confirmed ESP8266 state in real time. The former `#/devices` URL redirects to this page:

- `NORMAL` or `ABNORMAL` activity and its area;
- red LED on D4, green LED on D8, and buzzer on D5;
- device/MQTT connection and the last update time;
- a persistent red warning plus a global web notification for abnormal activity.

The dashboard keeps its compact VPS performance cards. The dedicated `#/vps`
page adds host/OS identity, deterministic health reasons, per-core CPU,
RAM/cache/buffer/swap details, filesystems, disk I/O, network interfaces, and
historical charts for 1 hour, 6 hours, 24 hours, 7 days, and 30 days.

`vistra-vps-metrics.timer` collects one sample every five minutes and publishes
a retained, bounded recovery snapshot on `monitoring/vps/metrics`. FastAPI
validates schema versions 1 and 2 and persists deduplicated samples in MySQL
tables `vps_metrics` and `vps_host_state`. The retained MQTT history remains
bounded to 288 samples and may be trimmed further to stay below the payload
limit; MySQL provides the 30-day application history. Seven-day data is grouped
into 15-minute buckets and 30-day data into hourly buckets. API responses mark
aggregated data explicitly.

`vistra-cache-cleanup.timer` separately clears only
`/var/cache/vistra-security-monitor` every five minutes. It runs as the
unprivileged `vistra-monitor` account and does **not** drop the Linux page cache,
clear package-manager caches, or touch arbitrary application directories.

The VPS monitor automatically publishes the generic Arduino command:

```json
{"activity":"ABNORMAL","area":"VPS-SSH"}
```

It simultaneously publishes versioned events and incident snapshots on the
separate security topic. Individual events are not retained; the collector
health envelope is retained so FastAPI can establish health after reconnecting:

```json
{"schema_version":2,"kind":"incident","collector_id":"vps","incident_uid":"...","rule_id":"ssh-brute-force","incident_type":"ssh_brute_force","title":"Repeated SSH authentication failures","description":"Five failures from one source in five minutes.","severity":"high","source_ip":"203.0.113.10","target_service":"ssh","destination_port":22,"occurrences":5,"detection_state":"active","first_detected":"2026-11-08T11:58:00Z","last_detected":"2026-11-08T12:00:00Z","evidence":[],"recommended_action":"Review SSH evidence.","action":"opened","observed_at":"2026-11-08T12:00:00Z"}
```

The firmware applies the generic command, updates the LCD, and publishes a complete hardware confirmation:

```json
{"status":"online","activity":"ABNORMAL","area":"VPS-SSH","alert":true,"red_led":"ON","green_led":"OFF","buzzer":"ON","led":"OFF"}
```

`led` remains a compatibility alias for the green LED. The dashboard is read-only; hardware outputs are derived from activity rather than changed manually.

## Voice Mode

Text chat and voice calls are separate views:

- `http://localhost:5173/#/chat` — regular text chat with sidebar and history.
- `http://localhost:5173/#/voice` — full-screen, call-style voice conversation.

Voice calls are implemented entirely with browser APIs:

- `SpeechRecognition` / `webkitSpeechRecognition` converts Indonesian speech (`id-ID`) to text.
- The final transcript is automatically sent through the existing `POST /api/chat` route.
- `SpeechSynthesis` reads the Hermes response automatically and prefers an Indonesian voice.
- FastAPI and Hermes receive text only. This application neither records nor stores raw microphone audio.

To use it:

1. Open **Voice call** from the chat header/sidebar.
2. Press **Start call** and allow microphone access when the browser asks.
3. Speak normally. Transcription stays hidden so the interface remains focused on the call.
4. Pause when finished. The browser finalizes and sends the transcript automatically.
5. The answer is read aloud. When playback ends, the call returns to listening automatically.
6. Use **Mute**, **Interrupt**, **Stop audio**, **Replay**, or **End** as needed.
7. Press **Back to chat** to end the call and return to the separate text-chat page.

Voice input is sent to Hermes as conversation text. Device outputs are not manually controlled by voice because the activity state determines them automatically.

Voice Mode is opt-in: merely opening the voice page does not start the microphone or audio. Chrome and Edge provide the best desktop support. Browsers without Speech Recognition show a graceful link back to text chat. Browser vendors may process speech through their own speech service; microphone audio is not sent to this project, FastAPI, EC2, or Hermes.

Starting a voice call explicitly requests browser microphone permission through
`getUserMedia`, immediately closes the permission-check stream, and starts speech
recognition only after access is granted. This requires HTTPS or a localhost
origin; ordinary public HTTP pages cannot receive microphone permission.

## Local API

### `GET /api/health`

Checks FastAPI and performs an authenticated request to Hermes `/v1/models`:

```json
{
  "status": "ok",
  "hermes_connected": true
}
```

### `POST /api/chat`

```json
{
  "message": "Explain AWS VPC",
  "conversation_id": "browser-generated-id",
  "history": [
    { "role": "user", "content": "What is AWS?" },
    { "role": "assistant", "content": "AWS is..." }
  ]
}
```

Response:

```json
{
  "reply": "An AWS VPC is...",
  "conversation_id": "browser-generated-id"
}
```

`history` is an optional compatibility extension used to preserve follow-up context through the stateless Hermes Chat Completions endpoint.
The browser sends at most the latest 100 completed messages per request to keep payloads bounded.

### `POST /api/chat/stream`

The web UI uses this SSE endpoint for normal conversations. FastAPI forwards Hermes' real streaming events and emits normalized events for:

- response text deltas;
- reasoning/activity status without exposing private reasoning text;
- tool lifecycle (`running` and `completed`);
- provider/runtime status;
- approval requests for sensitive operations;
- terminal completion or error state.

The UI therefore shows progress such as **Sedang menganalisis**, **Menjalankan perintah**, and **Memperbarui file** while Hermes works. These are derived from Hermes events, not simulated timers.

### `POST /api/chat/approval`

For a sensitive terminal or filesystem action, the UI can forward an explicit **Izinkan sekali** or **Tolak** decision to the active Hermes run. It never disables or bypasses Hermes' approval policy.

### `GET /api/config`

Returns only browser-safe display configuration. It never includes URLs, API keys, environment variables, or EC2 details.

### `GET /api/models` (admin only)

Returns a bounded browser-safe view of authenticated, currently available
provider/model pairs from Hermes. `GET /api/models?refresh=true` asks Hermes to
refresh its provider model cache first. Provider credentials, endpoint URLs, and
other Hermes configuration are never returned to the browser. Each model has a
browser-safe `free` flag used by the selector's **FREE** label and ordering.

### Admin session API

- `GET /api/admin/sessions` — lists active sessions without exposing session tokens.
- `DELETE /api/admin/sessions/{session_id}` — revokes one non-current session.
- `DELETE /api/admin/sessions/users/{user_id}` — revokes every session for another user, or every other session for the current admin.

Session tokens remain in HttpOnly cookies and are stored only as SHA-256 digests.
The IoT WebSocket revalidates them on its heartbeat, so a revoked browser is
returned to the login page without requiring a full page reload.

### AWS IoT API

- `GET /api/iot/status` — latest validated activity, area, output, and MQTT connection state.
- `GET /api/iot/metrics` — latest validated VPS sample plus the bounded chart history.
- `POST /api/iot/activity` with `{"activity":"ABNORMAL","area":"VPS-TEST"}` (or `NORMAL`) for authorized manual testing.
- `POST /api/iot/reset-demo` — clears active demo incidents through the authenticated VPS control topic.
- `WS /ws/iot` — initial state plus real-time MQTT status broadcasts to every connected browser.
- `WS /ws/iot` also emits `vps_metrics` frames when a new retained metrics snapshot arrives.

### Security API (admin only)

- `GET /api/security/overview` — posture metrics, active-incident count,
  highest-priority active incident, and 24-hour trend.
- `GET /api/security/events` — paginated normalized live-feed events.
- `GET /api/security/incidents` — filtered, searchable incidents.
- `GET /api/security/incidents/{id}` — evidence and audit history.
- `POST /api/security/incidents/{id}/guidance` — generate a bounded defensive
  response advisory through the configured Hermes service.
- `PATCH /api/security/incidents/{id}` — change status to `new`,
  `investigating`, `resolved`, or `false_positive`.
- `GET /api/security/rules` and `PATCH /api/security/rules/{id}` — inspect and
  synchronize supported detector settings.
- `GET /api/security/logs` — paginated redacted source excerpts.
- `GET /api/security/health` — collector source/capability health and sanitized
  host snapshot.
- `WS /ws/security` — authenticated event, incident, rule-sync, and health
  updates. The browser reconnects with exponential backoff and uses periodic
  REST refresh while disconnected.

All list query values are validated and bounded. Session cookies are required
and employees receive `403`. Security Overview automatically requests guidance
for the highest-severity active incident that has not been contained. A
post-detection `fail2ban_ban` event, or a matching UFW block for a port-scan
incident, is treated as containment evidence; handled incidents count toward the
safe posture and do not trigger Hermes. Only bounded incident fields are sent to
Hermes; raw logs and evidence records are excluded and treated as untrusted
telemetry. The result is advisory only: it cannot execute tools, change the
firewall, block an address, or isolate a system.

### VPS monitoring API (authenticated)

- `GET /api/vps/overview` — latest host identity, inventory, metric sample,
  freshness, and transparent deterministic health reasons.
- `GET /api/vps/metrics?period=1h|6h|24h|7d|30d` — database-backed history with
  bounded deterministic aggregation for longer periods.

Both admin and employee roles have read-only access. A stale collector is
reported as stale/unknown rather than claiming the VPS is offline; independent
external uptime monitoring remains a later phase.

### MikroTik monitoring API (authenticated)

- `GET /api/mikrotik/overview` — router identity, freshness, resource health,
  interfaces, management-service inventory, and deterministic health reasons.
- `GET /api/mikrotik/metrics?period=1h|6h|24h|7d|30d` — persisted CPU, memory,
  storage, temperature, connection/device count, and RX/TX history.

The `#/network` page consumes these read-only endpoints. Until a dedicated
RouterOS user and pinned SSH key are configured, it deliberately displays a
configuration-required state rather than using the administrator account.

Command responses deliberately distinguish publication from execution:

```json
{
  "command_id": "...",
  "publication_status": "published",
  "device_receipt": "unconfirmed",
  "requested": {"activity":"ABNORMAL","area":"VPS-TEST"},
  "baseline_version": 4,
  "published_at": "2026-11-08T12:00:00Z",
  "message": "Activity published to AWS IoT. Device execution remains unconfirmed until a newer status message is received."
}
```

## Validation

Run these checks in order. A successful frontend build does not prove the EC2 connection works.

1. **Confirm the local tunnel port**

   ```powershell
   Test-NetConnection 127.0.0.1 -Port 8642
   ```

2. **Confirm Hermes liveness through the tunnel**

   ```powershell
   Invoke-RestMethod http://127.0.0.1:8642/health
   ```

3. **Confirm API compatibility and authentication**

   ```powershell
   $headers = @{ Authorization = "Bearer YOUR_ROTATED_HERMES_KEY" }
   Invoke-RestMethod -Headers $headers http://127.0.0.1:8642/v1/models
   Invoke-RestMethod -Headers $headers http://127.0.0.1:8642/v1/capabilities
   ```

   Older Hermes versions may not expose `/v1/capabilities`; `/v1/models` and `/v1/chat/completions` are the required baseline for this application.

4. **Check FastAPI**

   ```powershell
   Invoke-RestMethod http://127.0.0.1:8000/api/health
   ```

   Confirm `hermes_connected` is `true`.

5. **Send a backend-only test message**

   ```powershell
   $body = @{ message = "Reply with exactly: connected" } | ConvertTo-Json
   Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/api/chat -ContentType "application/json" -Body $body
   ```

6. **Validate the browser flow**

   - Send a message and then a follow-up that depends on the first answer.
   - Create a new chat and confirm it starts without prior context.
   - Switch conversations and reload the page to verify local history.
   - Delete a conversation.
   - Toggle dark/light mode and collapse the sidebar.
   - Resize to a mobile viewport and open/close the drawer.
   - Render headings, lists, a table, and a fenced code block; test both copy buttons.
   - Ask Hermes to run a harmless command such as `pwd`; confirm real tool progress appears before the final response.
   - For a task requiring approval, confirm **Izinkan sekali** and **Tolak** are shown and that nothing runs before a choice is made.
   - Stop the SSH tunnel, send a message, confirm the error and Retry action, then restart the tunnel.

7. **Validate Voice Mode in Chrome or Edge**

   - Open **Voice call**, press **Start call**, and approve the site permission.
   - Speak an Indonesian sentence and confirm the call moves from Listening to Processing without displaying transcript text.
   - Stop speaking and confirm exactly one user message is submitted without pressing Send.
   - Confirm the Hermes response appears and starts speaking automatically.
   - Confirm listening resumes after Hermes finishes speaking.
   - Press **Stop audio**, then use **Replay**.
   - During playback, press **Interrupt** and confirm playback stops before listening begins.
   - Press **End**, return to `#/chat`, and confirm ordinary text chat still works.
    - Deny microphone permission once and confirm the concise error and Retry action appear.

8. **Validate AWS IoT and the physical ESP8266**

   - Confirm backend startup logs show subscriptions to both the status and security-alert topics.
   - Run the VPS monitor in dry-run mode and confirm authorized test log lines cross the configured threshold without contacting AWS.
   - Start `vistra-security-monitor` and confirm its detailed event reaches `monitoring/security/alert` while its generic state reaches `monitoring/esp8266/command`.
   - In the AWS IoT MQTT test client, verify the ESP8266 publishes valid JSON to `monitoring/esp8266/status`.
    - Open `#/iot` and confirm connection, activity, area, LEDs, buzzer, and timestamp match the physical device.
   - Publish `{"activity":"ABNORMAL","area":"VPS-TEST"}` through `POST /api/iot/activity`; confirm D4 and D5 turn on, D8 turns off, and the LCD/web show the warning area.
   - Publish `NORMAL`; confirm D4 and D5 turn off, D8 turns on, and both LCD and web return to normal.
   - Disconnect the ESP8266 and confirm the dashboard reports unavailable/offline state without incorrectly clearing an active physical alarm.
    - Stop/restart network access and confirm the MQTT SDK reconnects and browser WebSocket reconnects.
    - Run `systemctl list-timers 'vistra-*'` on the VPS and confirm both five-minute timers are active.
    - Run `sudo systemctl start vistra-vps-metrics.service`, then confirm `/api/iot/metrics` and the VPS chart receive a sample.
    - Open `#/vps`, confirm host inventory and the latest sample, then select all five historical periods.
    - Put a disposable file under `/var/cache/vistra-security-monitor`, run `sudo systemctl start vistra-cache-cleanup.service`, and confirm only that isolated cache file is removed.

## Production build check

```powershell
cd frontend
npm run build
```

The generated static assets are written to `frontend/dist`. This project intentionally does not deploy those assets to EC2.

## Ubuntu VPS web deployment

The complete dashboard can also run on the same Ubuntu VPS as Hermes while
keeping both FastAPI and Hermes bound to loopback:

```text
Browser → Nginx :80/:443 → Vue static files
                         → /api + /ws → FastAPI 127.0.0.1:8000
                                            → Hermes 127.0.0.1:8642
                                            → MariaDB 127.0.0.1:3306
```

Production templates are under [`deploy/`](deploy/):

- `deploy/nginx/vistra.conf` serves the Vue build and proxies API, SSE, and
  WebSocket traffic;
- `deploy/systemd/vistra-backend.service` runs FastAPI as an unprivileged
  service account; and
- runtime secrets stay outside the checkout in `/etc/vistra/backend.env`.

The production template uses a trusted Let's Encrypt certificate for the bare
public IP; no domain is required. Follow [`deploy/README.md`](deploy/README.md)
to bootstrap the HTTP-01 challenge before enabling the TLS template. Then set
`FRONTEND_ORIGINS=https://43.157.224.59` and `AUTH_COOKIE_SECURE=true`.
Trusted HTTPS is required for public-IP microphone access.

For a Python syntax check:

```powershell
cd backend
venv\Scripts\python.exe -m compileall -q .
```

Run the backend unit tests (they use a stub and do not contact EC2):

```powershell
cd backend
venv\Scripts\python.exe -m unittest discover -s tests -v
```

Run the standalone VPS/MikroTik collector tests:

```powershell
cd vps-monitor
python -m unittest discover -s tests -v
python -m security_monitor --config config.example.json --check-config
python -m security_monitor --config config.example.json --dry-run --publish-metrics
```

Security backend tests are included in the normal backend suite. They cover
RBAC, MQTT deduplication, retention-safe redaction, incident audit history, and
fixed-schema rule synchronization. Collector tests cover SSH parsing,
five-minute windows, VPS and RouterOS distinct-port evidence, MikroTik collector
isolation, sustained CPU, and restart state.

## Troubleshooting

### `hermes_connected` is `false`

- Confirm the SSH window is still running.
- Run `Test-NetConnection 127.0.0.1 -Port 8642`.
- On EC2, run `curl --fail http://127.0.0.1:8642/health`.
- Verify the key in `backend/.env` matches Hermes `API_SERVER_KEY`.
- Verify `HERMES_API_URL` ends in `/v1`.
- Restart FastAPI after changing `.env`.

### `503 Hermes is unreachable`

The TCP connection failed. Start the tunnel, confirm Hermes is running on EC2 loopback, and make sure another local process is not occupying port 8642.

### `502 Hermes authentication failed`

Rotate or correct the API key on both sides, then restart the Hermes gateway/service and FastAPI. Do not paste the key into browser developer tools.

### `504 Hermes took too long to respond`

The agent exceeded `HERMES_REQUEST_TIMEOUT`. Tool-heavy tasks can take longer; increase the value in `backend/.env` and restart FastAPI. A timed-out request may still have reached Hermes, so retry tool-executing prompts carefully.

### `429 Hermes is busy`

Wait briefly and use Retry. Hermes may have reached its concurrent-run or provider rate limit.
For an interactive web deployment, avoid letting a failed provider hold the
conversation queue through Hermes' multi-minute recovery ladder:

```bash
hermes config set agent.auto_recovery_cycles 0
systemctl --user restart hermes-gateway
```

Hermes still performs its normal bounded API retries before returning the error,
and the user can immediately select another available model.

### Vue reports a proxy/network error

Confirm FastAPI is listening at `127.0.0.1:8000`. The Vite proxy is defined in `frontend/vite.config.js`; no Hermes key belongs in Vite.

### Port 8642 is already in use

Find the owning process before stopping anything:

```powershell
Get-NetTCPConnection -LocalPort 8642 -ErrorAction SilentlyContinue | Select-Object LocalAddress,LocalPort,State,OwningProcess
```

Use a different **local** tunnel port only if necessary, for example `18642`, and set `HERMES_API_URL=http://127.0.0.1:18642/v1`. The remote destination remains `127.0.0.1:8642`.

### Conversation history disappears or cannot save

History belongs to that browser profile and origin (`localhost` and `127.0.0.1` have separate storage). Private browsing or cleared site data removes it. Large histories can exceed the browser's `localStorage` quota; delete old conversations if the storage warning appears.

### Microphone permission is denied

- Open the lock/site-controls icon beside the browser address and set **Microphone** to **Allow**.
- In Windows, open **Settings → Privacy & security → Microphone** and allow microphone access for desktop apps.
- Reload the page, select **Voice**, and press Retry.
- For local use, open `localhost` or `127.0.0.1`. For the VPS, use the trusted
  `https://43.157.224.59` URL; browsers block microphone access on ordinary
  public HTTP origins.

### Voice recognition is unsupported

Use a current Chrome or Microsoft Edge release. Firefox commonly does not expose Web Speech Recognition. Text chat remains available without any configuration change.

### No Indonesian TTS voice is available

The app first prefers `id-ID`, then another Indonesian voice, then Malay, then the browser default. Install an Indonesian speech/language pack under Windows **Settings → Time & language** if you want a better local voice. The response text is never translated or modified.

### Device shows `Status unavailable`

- In IAM mode, confirm the IAM identity has `Connect`, `Subscribe`, and `Receive` permissions above.
- In mTLS mode, confirm all three certificate paths exist and the active certificate has the corresponding AWS IoT policy.
- Confirm no other process is using `hermes-dashboard-backend`; duplicate MQTT client IDs disconnect one another.
- Verify the endpoint and status topic exactly match AWS IoT Core and the ESP8266 firmware.

### Activity is published but never confirmed

- Subscribe to both configured topics in the AWS IoT MQTT test client.
- Confirm the complete command reaches `monitoring/esp8266/command`.
- Confirm the firmware receives `activity` and `area`, applies the outputs, then publishes the complete activity/status payload to `monitoring/esp8266/status` using exact `NORMAL`/`ABNORMAL` and `ON`/`OFF` values.
- A missing or malformed status payload is intentionally ignored and cannot produce a false success.

## Security notes

- Keep Hermes bound to `127.0.0.1` on EC2.
- Keep FastAPI and Vite bound to local Windows interfaces during development.
- Never open EC2 security-group port 8642.
- Never commit `backend/.env` or a real SSH key.
- Never expose the Hermes key through `VITE_*` variables or `/api/config`.
- Never expose AWS credentials, certificate private keys, or `.env` values through Vue or browser-safe configuration.
- Keep the backend private unless it is deliberately deployed behind HTTPS.
  IoT and security routes also enforce the existing cookie authentication and
  role checks; network isolation is still defense in depth.
- Use one least-privilege backend IAM identity for Boto3 and SigV4 MQTT; keep the ESP8266 on its separate device certificate.
- Raw microphone recordings are not stored or sent to FastAPI/Hermes; only the browser-generated transcript is submitted.
- The cache-cleanup timer is intentionally confined to `/var/cache/vistra-security-monitor`; do not replace it with periodic Linux `drop_caches` commands.
- Tool and filesystem requests run in Hermes' EC2 environment. They do not access Windows files unless a separate, explicitly secured local integration is added.
- Sensitive actions retain Hermes' approval controls; the web application only forwards the user's explicit one-time decision.
- Security detection does not call Hermes. `SecurityAnalysisProvider` and
  `SecurityNotificationSink` are optional extension contracts only; future AI
  or Telegram integrations cannot become a prerequisite for detection.
- MikroTik collection uses only a fixed allowlist of read commands over pinned,
  key-based SSH. It rejects passwords, unrestricted commands, unknown host keys,
  oversized output, malformed JSON, and unsupported telemetry schemas.
- Hermes can use powerful tools, including terminal access. Treat the API key and SSH key as privileged credentials.

## MikroTik collector activation

The collector code and systemd units are installed with `vps-monitor/`, but
MikroTik collection is not enabled automatically. Activation requires all of
the following:

1. A dedicated RouterOS account limited to read-only SSH; never use `admin`.
2. A dedicated private key readable only by `vistra-monitor` and a pinned
   `known_hosts` file under `/etc/vistra-security-monitor/`.
3. Reviewed `mikrotik` settings in the collector `config.json`, including
   `security_enabled`, polling interval, and the exact firewall log-prefix
   allowlist; set `MIKROTIK_ENABLED=true` in its environment file.
4. Collector publish authorization for `monitoring/mikrotik/metrics` and the
   existing `monitoring/security/alert` topic, plus backend subscriptions to
   both.
5. Successful manual `--publish-mikrotik` and
   `--check-mikrotik-security` runs before enabling the timer/restarting the
   long-running monitor.
6. For scan/flood detection, one specifically reviewed RouterOS input drop rule
   with logging enabled and a prefix matching `VISTRA-DROP` (or the configured
   allowlist). Login-failure detection does not require firewall logging.

The timer collects resource, interface, traffic, connection/device count, and
service inventory. The long-running security service separately baselines and
correlates bounded RouterOS memory logs. No RouterOS configuration is changed by
the collector, and automatic remediation remains disabled.
