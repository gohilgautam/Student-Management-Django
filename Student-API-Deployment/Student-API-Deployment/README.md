# Lesson 19 · Deploy the Student Management API

This copy contains the Django project, migrations, DRF and Simple JWT endpoints, custom commands, pytest suite, Docker configuration, Nginx templates and a manual EC2 release script. It starts with a fresh database. No existing student data, administrator credentials or signing keys are included.

**Start with option A or B.** Both listen on the same port. Stop one before starting the other. All commands assume the directory containing `manage.py`. Use a fresh terminal and Python 3.12. Always keep local and production credentials separate.

| Mode | Runs on | Data store | How to start |
|---|---|---|---|
| Local | Windows, macOS or Linux | SQLite in the project folder | Option A |
| Practice | Docker Desktop or Linux Docker | PostgreSQL 16 in a named volume | Option B |
| Production example | Single Ubuntu EC2 instance | Private RDS PostgreSQL | Follow [AWS.md](AWS.md) |

## A · Run on Windows without Docker

Use PowerShell. Calling the virtual environment's Python directly avoids PowerShell script activation restrictions.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe setup_env.py
.\.venv\Scripts\python.exe manage.py check
.\.venv\Scripts\python.exe manage.py migrate
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe manage.py create_students 5
.\.venv\Scripts\python.exe manage.py createsuperuser
.\.venv\Scripts\python.exe manage.py runserver 127.0.0.1:8000
```

Choose a local username and password when prompted. The terminal hides password characters. On macOS or Linux create the environment with `python3.12 -m venv .venv` and use `.venv/bin/python` instead. Stop the server with Ctrl+C.

`setup_env.py` creates a private `.env` exactly once. The Django key and JWT key are independent. It also generates the practice database password. Exported environment variables take precedence over local file values. Keep the file for later launches. To restart, run only the final command after completing setup.

## B · Run the deployment stack locally

Use Docker Desktop with Linux containers or Docker Engine with the Compose plugin. These instructions assume Docker Compose 2.30 or later. Start Docker and verify that `docker version` reports a server. The following commands also use Python 3.12 on the host for the key generator and HTTP checks.

```powershell
docker compose version
if (!(Test-Path .env)) { py -3.12 setup_env.py }
docker compose config --quiet
docker compose build web
docker compose up -d --wait db
docker compose run --rm web python manage.py migrate --noinput
docker compose up -d --wait web
docker compose exec web python manage.py create_students 5
docker compose exec web python manage.py createsuperuser
docker compose ps
```

The database listens only on the internal Docker network. The web service connects using the Compose service name `db`. On your computer, `127.0.0.1:8000` reaches the web container. Gunicorn uses two workers inside Linux. During the image build Django collects static files, then WhiteNoise serves them with `DEBUG=False`.

The PostgreSQL practice role is created by the official image for local exercises. Use an application-specific database role in RDS. Practice PostgreSQL and local SQLite have separate users and records. Generating a new password file does not change the password already stored in an existing PostgreSQL volume.

```powershell
docker compose logs --tail=60 web
docker compose exec web python manage.py student_report --course Python
docker compose down
```

The last command stops the stack and retains the named database volume. To start it again, run `docker compose up -d --wait`. Avoid `down -v` when data must be preserved. After changing code, rebuild the image, run any pending migrations and recreate the web service.

## Prove it works

Keep the selected server running. In a second PowerShell terminal, use the same folder. These two scripts only use the Python standard library.

```powershell
py -3.12 deploy/smoke.py
py -3.12 deploy/try_api.py
```

The first script makes three read-only requests. The second prompts for the local account, obtains a JWT pair, uses the access token for a filtered GET and prints the names, marks and results. Use it only on your own local practice instance. It never prints the tokens. An ordinary registered account needs the `students.view_student` permission for the management list.

| Request | What success means |
|---|---|
| `GET /healthz/` | 200 means a database query succeeded. A connection failure returns 503 without internal details. |
| `GET /api/v1/students/` without a token | 401 with a Bearer challenge confirms this data requires authentication. |
| `GET /static/admin/css/base.css` | 200 with nonempty CSS confirms static delivery. |
| `POST /api/v1/auth/login/` | 200 with an access and refresh token given valid credentials. |
| `GET /api/v1/students/?course=Python` | 200 for a viewer. A fresh five-record demo returns students 1, 3 and 5. |

The home path `/` can return 404. Start at [the health endpoint](http://127.0.0.1:8000/healthz/) or [the admin login](http://127.0.0.1:8000/admin/). The earlier practice endpoints remain available locally. Only versioned API routes, health, admin and static assets are enabled in production. The Student API uses the existing permissions. A new login has no automatic link to a Student profile. The `/api/v1/students/me/` path returns 404 for an unlinked account.

## What changes during deployment

| File | What to inspect |
|---|---|
| `student_management/settings.py` | Environment selection, secrets, database options, HTTPS, static storage and logging |
| `student_management/urls.py` | Health check and public URL selection |
| `Dockerfile` | Build steps, static collection, non-root runtime and Gunicorn command |
| `compose.yaml` | Local services, database health check and persistent volume |
| `compose.prod.yaml` | Web service only, loopback binding and a read-only RDS certificate mount |
| `deploy/nginx*.conf` | Initial certificate challenge and final TLS reverse proxy |
| `.github/workflows/ci.yml` | Local test suite and Docker smoke checks on GitHub |
| `deploy/release.sh` | Manual release after reviewing the commit, migrations and backup |

### Database and file safety

- Create migrations during development and commit them. Apply the reviewed migrations once per release. `migrate` creates or updates the schema. Moving existing data requires a separate export, validation and import plan.
- `collectstatic` collects application assets. This project has no user-upload API. For uploads, configure separate durable storage, access controls, validation and backups. Never store private documents in `STATIC_ROOT`.
- The smoke check proves database connectivity. It does not prove the schema is current. Use `python manage.py migrate --check` separately.
- The local test suite requires the earlier lesson routes. Run it in the local or practice configuration with an isolated test database. Never point the suite at production.
- A source checkout may include dotfiles. Keep `.gitignore`, `.dockerignore` and `.github` when copying. Keep `.env`, `.env.prod`, SQLite files and private keys out of Git and image layers.

## API request logs

The `students.api` logger writes one console entry per request under `/api/`.
It records the HTTP method, Django view name, status code and elapsed milliseconds.
Responses below 400 use INFO, 4xx use WARNING and 5xx use ERROR.
These entries omit raw URLs, headers and bodies. Django and web server logs are separate.
Use `docker compose logs -f web` to follow the logs in Docker.

## Troubleshooting

| Symptom | First check |
|---|---|
| Python launcher cannot find 3.12 | Check `py -0p` or install the correct interpreter. |
| Missing signing key | Run the generator once in the right project folder and check for stale shell overrides. |
| Port already in use | Stop the other local server or Compose stack. |
| 400 Bad Request | Use the configured hostname. A hostname has no scheme or port. |
| 401 / 403 | Check access token expiry / view and write permissions respectively. |
| 404 on / | Use a defined route such as `/healthz/`. |
| Database error after changing mode | Apply migrations in the selected database. The databases are separate. |
| Missing CSS with debug off | Check image build output and rebuild after changing static files. |
| 502 from Nginx | Check the Gunicorn container logs, the loopback port and Nginx upstream. |
| 503 from health | Check PostgreSQL reachability, credentials, TLS and connection counts. |
| Redirect loop | Verify that the trusted HTTPS proxy overwrites the forwarded protocol header. |

## Verification scope

The Python application passed 112 tests on SQLite and on a temporary PostgreSQL 16 server. Direct Gunicorn checks covered readiness, protected anonymous access, static CSS, JWT login and a filtered authorized request. Production setting checks used a simulated database cursor for readiness. The Windows shell commands, Docker engine, Nginx, GitHub workflow, certificates and AWS infrastructure require their own environment checks. No cloud resources were provisioned.
