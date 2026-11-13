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

For an IP-only HTTP deployment, set `FRONTEND_ORIGINS` to the exact public
origin and leave `AUTH_COOKIE_SECURE=false`. Switch it to `true` as soon as
trusted HTTPS is configured. Browser speech recognition may remain unavailable
on plain HTTP because it normally requires a secure context.
