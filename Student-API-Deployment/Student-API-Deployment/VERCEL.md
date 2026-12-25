# Vercel with laptop-hosted MySQL

Use the deployed API project on the main branch of Student-Management-Django.
The separate local dashboard has a different migration history. Do not apply
its migrations to the API database.

## Project settings for a future deployment

- Root Directory: `Student-API-Deployment/Student-API-Deployment` (the folder containing manage.py).
- Framework Preset: **Container** with `Dockerfile.vercel`. Clear custom build, start and output overrides.
- Set `PORT=8000` in the Vercel project. The app listens on this port.
- Set production-only `DJANGO_SECRET_KEY`, `JWT_SIGNING_KEY`, `ALLOWED_HOSTS`,
  `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `MYSQL_TAILSCALE_IP` and `TS_AUTHKEY`.
  Use the application account, never the MySQL root account. Do not share
  production credentials with preview builds. A preview needs independent settings.
- The container selects production MySQL automatically. Remove stale
  `SQLITE_PATH`, `DB_HOST`, `DB_PORT`, `DB_SSLMODE` and `APP_ENV` overrides
  in Vercel. The tunnel listens only inside the container on 127.0.0.1:3306.
- ALLOWED_HOSTS is a comma-separated list of exact hostnames without schemes.
  The current production hostname is student-management-django-xi.vercel.app.
  Django also accepts the deployment aliases provided by Vercel.

## Private connection

Keep Docker Desktop running and Windows awake. Run the following from the
original laptop folder containing the existing `.env.mysql.local` file.

```powershell
docker compose -f compose.mysql.yaml ps
docker compose -f compose.mysql.yaml exec tunnel tailscale --socket=/tmp/tailscaled.sock ip -4
docker compose -f compose.mysql.yaml exec tunnel tailscale --socket=/tmp/tailscaled.sock serve status
```

The IPv4 address must match MYSQL_TAILSCALE_IP. Check that private TCP 3306
forwards to 127.0.0.1:3306. Keep the port closed to the public internet.
Revoke any previously disclosed key and review devices enrolled with it.
Create a fresh reusable, ephemeral Tailscale key tagged for this application,
with access restricted to this database node on TCP 3306. Save it as a
sensitive Vercel environment variable. Rotate it before expiry.

The container starts a new private client per instance. If the laptop sleeps
or the key expires, the service may fail to start. Never run migrations at
each cold start. Back up MySQL and apply new migrations once from a trusted
laptop session using the matching API image before deploying schema changes.

## Local checks

Build in the API project root with `docker build -f Dockerfile.vercel -t student-vercel:check .`.
With the laptop MySQL container running, use the absolute path to the private
environment file in place of ENV_FILE below. This bypasses Tailscale for a
local read-only migration check.

```powershell
docker run --rm --network container:student-laptop-mysql-1 --env-file ENV_FILE student-vercel:check python manage.py migrate --check
```

After deployment check `/healthz/` for HTTP 200 and `{"status":"ok"}`.
The API project's home page redirects to `/admin/login/`.

[Vercel Container Runtime](https://vercel.com/docs/functions/runtimes/container)
