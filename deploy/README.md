# VPS deployment assets

These files support a single-host Ubuntu deployment:

- Nginx serves `frontend/dist` from `/var/www/vistra` and proxies `/api` and
  `/ws` to FastAPI on loopback.
- `vistra-backend.service` runs the backend as the unprivileged `vistra` user.
- MariaDB runs locally and is reachable only through its loopback socket/TCP
  listener.
- Runtime secrets belong in `/etc/vistra/backend.env` with mode `0640`; they are
  never copied into the repository or frontend build.

Expected paths:

```text
/opt/vistra/backend/          FastAPI source
/opt/vistra/venv/             Python virtual environment
/var/www/vistra/              Built Vue assets
/etc/vistra/backend.env       Runtime configuration and credentials
```

## Free default for Chat and Speak

The VPS uses the authenticated Nous Portal catalog. Set the following in
`/etc/vistra/backend.env` and restart `vistra-backend`:

```dotenv
HERMES_FREE_PROVIDER=nous
HERMES_MODEL=upstage/solar-mini4:free
```

Both modes prefer that model while Hermes lists it as available and free. If
it leaves the catalog (or is marked unavailable), the next request using the
default selects another available free model from the same provider, such as
`stepfun/step-3.7-flash:free`. The default never switches to a paid model or
replays a request already sent to Hermes. If the cached catalog has no free
models for this provider, Vistra refreshes it once to check for cold pricing data.
Administrators can also refresh the picker or choose a specific model manually.
Leave `HERMES_FREE_PROVIDER` empty to use the existing gateway default behavior.

## HTTPS on the public IP

The production Nginx template uses a trusted Let's Encrypt certificate for the
bare IP `43.157.224.59`; no domain is required. Let's Encrypt IP certificates
are valid for only 160 hours, so automated renewal is mandatory. Open inbound
TCP ports 80 and 443 in both the VPS firewall and cloud firewall/security group.
See Let's Encrypt's official
[Certbot IP-certificate guide](https://letsencrypt.org/2026/03/11/shorter-certs-certbot/).

If the server IP changes, replace `43.157.224.59` in both files under
`deploy/nginx/` before continuing.

### 1. Bootstrap HTTP-01

The TLS configuration cannot start before its certificate exists. Install the
challenge-only configuration first:

```bash
sudo install -d -m 0755 /var/www/vistra/.well-known/acme-challenge
sudo install -m 0644 deploy/nginx/vistra-bootstrap.conf /etc/nginx/sites-available/vistra
sudo ln -sfn /etc/nginx/sites-available/vistra /etc/nginx/sites-enabled/vistra
sudo nginx -t
sudo systemctl reload nginx
```

Disable any other Nginx default site that conflicts with this `default_server`
listener. Keep port 80 open permanently because every renewal repeats HTTP-01
validation.

### 2. Request the IP certificate

Install Certbot **5.4 or newer** (webroot support for IP identifiers). On Ubuntu,
the snap is the simplest way to avoid an older distribution package:

```bash
sudo snap install certbot --classic
sudo snap refresh certbot
certbot --version
```

Then set the deployment values:

```bash
PUBLIC_IP=43.157.224.59
ACME_EMAIL=admin@example.com
```

Test against Let's Encrypt staging first. `--dry-run` performs validation but
does not save an untrusted staging certificate into the production lineage:

```bash
sudo certbot certonly --dry-run \
  --preferred-profile shortlived \
  --webroot --webroot-path /var/www/vistra \
  --ip-address "$PUBLIC_IP" \
  --cert-name "$PUBLIC_IP" \
  --email "$ACME_EMAIL" --agree-tos
```

After the dry run succeeds, repeat without `--dry-run` to obtain the trusted
production certificate:

```bash
sudo certbot certonly \
  --preferred-profile shortlived \
  --webroot --webroot-path /var/www/vistra \
  --ip-address "$PUBLIC_IP" \
  --cert-name "$PUBLIC_IP" \
  --email "$ACME_EMAIL" --agree-tos
```

Confirm that Certbot reports certificate files under
`/etc/letsencrypt/live/43.157.224.59/`:

```bash
sudo certbot certificates
```

### 3. Enable HTTPS and microphone permission

Install the production configuration only after the trusted certificate exists:

```bash
sudo install -m 0644 deploy/nginx/vistra.conf /etc/nginx/sites-available/vistra
sudo nginx -t
sudo systemctl reload nginx
```

The HTTPS response sends
`Permissions-Policy: camera=(), geolocation=(), microphone=(self)`. The voice UI
then requests browser permission from a user click. Both the trusted certificate
and this policy are needed for microphone access on a public IP.

Set these values in `/etc/vistra/backend.env`, then restart FastAPI:

```dotenv
FRONTEND_ORIGINS=https://43.157.224.59
AUTH_COOKIE_SECURE=true
```

To enable the admin-only backup download page, add the S3 location (the age
private key must remain offline):

```dotenv
BACKUP_S3_BUCKET=replace_with_backup_bucket
BACKUP_S3_REGION=ap-southeast-1
BACKUP_S3_ROUTINE_PREFIX=routine
BACKUP_S3_EMERGENCY_PREFIX=emergency
BACKUP_S3_LIST_LIMIT=200
```

Attach a copy of `deploy/iam/vistra-backup-read-policy.template.json` to the
backend IAM identity after replacing `BACKUP_BUCKET_NAME`. The policy is
read-only: it permits listing the two backup prefixes and downloading their
encrypted objects, but not upload, overwrite, or deletion.

```bash
sudo systemctl restart vistra-backend
```

### 4. Automate six-day certificate renewal

Install the deploy hook so Nginx validates its configuration and reloads after
each successful renewal:

```bash
sudo install -D -m 0755 deploy/certbot/renew-nginx.sh \
  /etc/letsencrypt/renewal-hooks/deploy/vistra-reload-nginx
sudo certbot renew --dry-run
sudo /etc/letsencrypt/renewal-hooks/deploy/vistra-reload-nginx
systemctl list-timers --all | grep -E 'certbot|snap.certbot'
```

Enable the timer supplied by the Certbot installation if it is not already
active (`certbot.timer` for many packages or `snap.certbot.renew.timer` for the
snap). It must run at least twice daily; `certbot renew` decides when issuance
is due. Do not replace it with a monthly schedule and do not use
`--force-renewal` from cron.

```bash
# Use the unit that exists for your installation:
sudo systemctl enable --now snap.certbot.renew.timer
# sudo systemctl enable --now certbot.timer
```

Validate the final deployment:

```bash
curl --fail --location https://43.157.224.59/api/config
openssl s_client -connect 43.157.224.59:443 -servername 43.157.224.59 </dev/null 2>/dev/null \
  | openssl x509 -noout -issuer -dates -ext subjectAltName
```

Port 80 now serves only ACME challenges and redirects all other requests to the
HTTPS IP URL.

## Login through a Cloudflare domain

If the dashboard loads through Cloudflare but login returns `403 Origin is not
allowed`, FastAPI received a browser origin that is not in `FRONTEND_ORIGINS`.
The public IP and the domain are separate origins even when they reach the same
server. The setting also controls browser WebSocket access.

Edit the live configuration with `sudoedit /etc/vistra/backend.env`. Add your
domain to the existing `FRONTEND_ORIGINS` line. Keep the IP in the comma-separated
list if you still want to log in through it:

```dotenv
FRONTEND_ORIGINS=https://dashboard.example.com,https://43.157.224.59
AUTH_COOKIE_SECURE=true
```

Use the exact origin shown in the browser: scheme, hostname, and any non-default
port. Do not include a path or a wildcard. List `www` and non-`www` hostnames
separately if both serve the dashboard. Restart FastAPI to apply the change:

```bash
sudo systemctl restart vistra-backend
```

Open the domain over HTTPS and sign in again; the IP address's session cookie
does not carry over to the domain. No frontend rebuild is needed. If the domain
does not load over HTTPS at all, check that Nginx serves the hostname with a
matching origin certificate for Cloudflare's **Full (strict)** mode. The IP-only
certificate in the template does not cover the domain.
