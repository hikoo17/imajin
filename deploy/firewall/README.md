# Web firewall controls

Admins can open or close preapproved inbound **IPv4 TCP/UDP** rules in the
**Firewall ports** panel on VPS Monitoring and Network Monitoring. `pegawai`
accounts keep their read-only monitoring access. This optional feature is off
by default and is separate from the read-only collectors and AWS IoT.

**Open** adds a UFW allow rule on the Ubuntu host serving FastAPI or enables a
preinstalled MikroTik input accept rule. **Close** removes or disables that same
allow rule; it does not add a deny rule. Use a default-deny/deny-by-fallback
policy and check for overlapping rules before enrolling a port. The panel
reports managed rule status, not whether a service is listening or reachable.
It does not change existing connections, cloud firewalls, Docker-published
ports, IPv6, forwarding, NAT, or RouterOS `/ip service` settings.

## Configure the allowlist

Use the same Ubuntu host as `vistra-backend.service`. Have console or other
out-of-band access and test noncritical ports on staging first. Reserve SSH,
dashboard HTTPS/HTTP, database and router management ports outside the allowlist,
including custom port numbers. The broker rejects standard management ports and
the configured RouterOS REST port.

The [example configuration](config.example.json) uses documentation-only source
addresses. Replace them with the narrowest authorized IPv4 CIDRs and remove any
unused target. Each target can have up to 32 unique protocol/port pairs; ranges,
IPv6 and `0.0.0.0/0` are not accepted. Ports, sources, and credentials are set on
the host, not entered into the web UI.

### VPS: UFW

1. Check `sudo ufw status verbose`. UFW must already be active with an incoming
   `deny` or `reject` default. Do not change these policies just to enable the
   web controls without reviewing your firewall.
2. For each approved pair, reserve a dedicated application profile
   `Vistra-<protocol>-<port>` that contains exactly one `ports=<port>/<protocol>`
   entry. Adapt [the example](ufw-applications.example) and install it as
   `/etc/ufw/applications.d/vistra-ports` (root-owned, mode `0644`). Check it with
   `sudo ufw app info Vistra-tcp-8443` for the sample pair. Do not use these
   profiles for any other rules.
3. Do not add those allow rules by hand during setup. The broker appends or
   deletes only its exact profile rule, tagged `vistra-port-<protocol>-<port>`.
   It checks both UFW's saved configuration and the live IPv4 rule in
   `ufw-user-input`. A mismatch must be reconciled manually. UFW can reload its
   user chains during deletion, so don't keep live-only iptables rules in those
   chains.

### MikroTik: RouterOS 7 REST over HTTPS

1. Configure `www-ssl` on a private management address reachable from the VPS.
   Restrict access to the VPS management IP in both the service settings and
   firewall. Do not expose the REST service to the WAN. Use a certificate whose
   SAN includes the configured management IP. Install its trusted CA as
   `/etc/vistra-firewall/router-ca.pem`; the broker verifies TLS and does not use
   HTTP or follow redirects.
2. Create a dedicated RouterOS user with a group limited to `read,write,rest-api`
   and restrict the account to the VPS management IP. Do not reuse the read-only
   collector credentials or `admin`. RouterOS `write` is not per-rule: keep the
   password only in the root-only broker configuration.
3. Preinstall a **disabled** IPv4 input accept rule for each approved pair. For
   the example, use `chain=input`, `action=accept`, `protocol=udp`,
   `dst-port=51821`, `src-address=192.0.2.10/32`, and the unique comment
   `vistra-port-udp-51821`. Place it where it respects existing safeguards but
   precedes the reviewed input drop/reject rule that should take effect when
   the accept is disabled. Check that other accepts do not override this
   fallback. The broker never creates or reorders rules on the router.

## Install and turn on

From the repository root on the Ubuntu VPS, install the separate socket-activated
broker. These instructions are for first-time setup; preserve the existing
`config.json` on upgrade.

```bash
sudo install -d -m 0755 /usr/local/libexec
sudo install -o root -g root -m 0755 deploy/firewall/firewall_broker.py \
  /usr/local/libexec/vistra-firewall-broker.py
sudo install -d -o root -g root -m 0700 /etc/vistra-firewall
sudo install -o root -g root -m 0600 deploy/firewall/config.example.json \
  /etc/vistra-firewall/config.json
sudoedit /etc/vistra-firewall/config.json
sudo install -m 0644 deploy/systemd/vistra-firewall.socket \
  'deploy/systemd/vistra-firewall@.service' /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now vistra-firewall.socket
```

Only the separate broker has firewall privileges in Vistra. Its socket is
available to the `vistra` service group, so do not add unrelated accounts to it.
Keep FastAPI unprivileged; do not grant it `sudo` or firewall capabilities.
Set the following in `/etc/vistra/backend.env` and restart `vistra-backend`:

```dotenv
FIREWALL_CONTROL_SOCKET=/run/vistra-firewall/control.sock
```

Keep `AUTH_COOKIE_SECURE=true` and configure `FRONTEND_ORIGINS` with the exact web
origin. All `/api/admin/ports/*` routes require an admin session; changes also
require an allowed `Origin`. FastAPI logs the requesting account ID, target,
port, requested state and outcome to the backend journal, not the credentials.

## Verify and roll back

As an admin, verify the listed source and closed state for each test rule.
Open and then close it, checking the live UFW or RouterOS rule and testing new
connections from the approved source. Verify a `pegawai` account cannot see the
controls. If a request times out or shows an unverified rule, reload the panel
and check the firewall before retrying. Review diagnostics with
`sudo journalctl -u 'vistra-firewall@*.service'` and audit entries with
`sudo journalctl -u vistra-backend -g 'Firewall'`.

Close managed rules before removing them from the allowlist. To turn off web
control, stop and disable `vistra-firewall.socket`, let any in-flight changes
finish, unset `FIREWALL_CONTROL_SOCKET`, and restart FastAPI. This does **not**
undo firewall changes. To roll back an open rule, delete its exact tagged UFW
profile rule with `ufw delete allow in from <source> to any app <profile> comment
<tag>`, or disable only the corresponding MikroTik rule. Stop web control first
when editing the allowlist or changing managed profiles/rules outside Vistra.
