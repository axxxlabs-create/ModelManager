# Install and run Model Manager 1.10.1 Full

The seven account connectors are disabled by default, even if the old installation saved credentials. The standard importers ignore provider tokens. To use the separate administrator tools, an operator must explicitly set `MM_ENABLE_PROVIDER_APIS=1` in the private environment for both web and worker processes and restart them. Leave it unset or at `0` for API-free use.

The [default workflows](../KEYLESS.md) require no third-party credentials. The default is a local application at **http://127.0.0.1:8765**. The new application
uses the existing `~/.imagespider/imagespider.sqlite3` database and adds `mm_`
tables. Existing ImageSpider tables, media files, and CMS accounts are retained.
Do not run the old and new web servers on the same port.

## Existing projects

For a side-by-side installation with a settings copy and SQLite backup, see
[Full setup](../FULL-SETUP.md). The instructions below install the full ZIP.
With either installation, you can start locally with
`bash start_v1.sh --auto-port --host 127.0.0.1`.
Use the URL printed by the server. Fixed-port deployments should omit that flag.

## Termux on Android

Keep the application itself under Termux home. Android shared storage can hold
media and the downloaded ZIP, but cannot reliably hold a Python virtual
environment. Allow storage access when Android asks:

```bash
pkg update -y
pkg install -y unzip
termux-setup-storage
cd "$HOME"
unzip -n "$HOME/storage/downloads/ModelManager-1.10.1-Full.zip"
cd ModelManager-1.10.1-Full
bash install_termux_v1.sh
bash start_v1.sh
```

Use the actual download filename if Android renamed it. The installer prints a
one-time setup token. Open the local address, paste that token, and choose your
administrator username and a password of at least 12 characters. The setup flow
is disabled once an administrator exists. Ordinary registration starts closed;
the administrator can open it in Settings.

The installer uses Termux's `python-pillow` and `python-greenlet` packages and
virtual environments with `--system-site-packages`. A build toolchain
handles Python packages that have no Android wheel; SQLAlchemy's optional C
extensions are disabled. It does not replace Termux's patched pip. The
web app and new queue worker use `.venv`; the retained image-processing tools
use `.venv2`. The queue runs one job at a time. Press **Ctrl+C** in the running
terminal to stop both new processes.

If an existing `.venv` was created without system packages and cannot import
Pillow, move that environment aside and rerun the installer. Keep
`~/.imagespider` and all original media unchanged.

Android may stop long-running background processes. Keep Termux active for
large imports; unattended availability is best handled by the Ubuntu service.
On-device Android/ARM64 installation is not claimed as tested in this package.

## Ubuntu local installation

Python 3.10 or newer is required. The release is designed for Ubuntu 24.04 LTS
with its Python 3.12 installation. Install system prerequisites, extract the
ZIP into a new directory, then install as your normal user:

```bash
sudo apt update
sudo apt install -y python3 python3-venv python3-pip unzip ffmpeg
unzip -n ModelManager-1.10.1-Full.zip
cd ModelManager-1.10.1-Full
bash scripts/install_v1.sh
bash start_v1.sh
```

The installer changes only the project environments and the configured data
directory. It does not install a service, open a firewall, or expose a public
port. `--skip-init` installs dependencies without initializing the database.

## Daily commands

Run these from the project directory:

```bash
# Start the web application and new job worker together.
bash start_v1.sh

# Start them individually in separate terminals.
.venv/bin/python -m modelmanager serve --host 127.0.0.1 --port 8765
.venv/bin/python -m modelmanager worker

# Process at most one queued job, useful for diagnostics.
.venv/bin/python -m modelmanager worker --once

# Initialize an installation or display its pending first-admin setup token.
.venv/bin/python -m modelmanager init

# Import legacy metadata and accounts without deleting the old records.
.venv/bin/python -m modelmanager import-legacy

# Write a database backup using the supported CLI.
.venv/bin/python -m modelmanager backup

# See administrative and optional demo commands.
.venv/bin/python -m modelmanager --help
```

The retained original tools are separate from the new queue. When using legacy
upscaling, start its dedicated image worker in another terminal after database
initialization:

```bash
.venv2/bin/python -m app.upscale_worker
```

Legacy tools use SQLite and local administrator access. They are unavailable
when the new application is configured for MariaDB. The `start.sh` compatibility entry point also starts Model Manager; the retained
legacy tools are available to administrators at `/legacy`.
Run only one legacy upscale worker for a given data directory.

## Resume an interrupted upload

Keep the upload dialog open. In a new tab, open
[the health page](http://127.0.0.1:8765/api/v1/health) on the same host and port
shown in the upload tab. A healthy response includes `"status":"ok"` and the
server version. Version 1.3.1 also reports `"upload_retries":true`.

- **No reply**. Return to Termux. If Model Manager has stopped, run
  `bash start_v1.sh --host 127.0.0.1 --port 8765` from the same project
  folder. Replace 8765 with the port in the upload tab. Wait for the health
  page to respond, then tap **Upload media** in the original dialog.
- **Server online, file unreadable**. Check **Media library** in a separate
  tab. Copy missing files to a local folder you can open, choose just those
  files again, and confirm permission. A moved or deleted file can cause this.
- **Server online, transfer failed twice**. Try one small local JPEG. Check
  Termux for a process exit and use `df -h "$HOME"` to check free storage.
  Save the message, version and last few relevant lines from Termux for support.
  Remove passwords, setup tokens and private paths before sharing them.
- **Worker stopped**. Direct uploads can continue in 1.3.1. Queued imports
  and processing wait for a worker. After uploads finish, press Ctrl+C and
  start the launcher again.
- **Upload limit reached**. Leave the dialog open during the countdown.
  Each POST counts toward 240 attempts per minute for administrators or
  120 per hour for model and user accounts. The server accepts up to 64 MiB
  per file and 32 million pixels per image.

[Recover a folder upload](UPLOADS.md) with **Skip matching files**. Confirmed
saves and rejected files leave the selection. For skipped files, download
the report before closing the dialog. For a transfer failure the browser checks the server
and retries the affected file once if safe. If the server cannot answer, the
batch pauses. The app checks for a previous save when you retry from the same
dialog. Closing it, refreshing, or choosing a new batch discards those retry
IDs. Check the library before reselecting files or retrying a batch started
in an older release. A check of server health cannot tell you whether a
particular image was saved.

## Startup troubleshooting

`OSError: [Errno 98] Address already in use` means the configured web address is
already occupied. Open http://127.0.0.1:8765 first to see whether Model Manager is
already running. The traceback alone cannot identify which process owns it.
The database does not need reinstalling to resolve a port conflict.

If you launched the worker separately and it is still in the foreground, press
Ctrl+C in that terminal before using the combined launcher. Then choose a free
port, for example:

```bash
MM_PORT=8766 bash start_v1.sh
```

Open http://127.0.0.1:8766. This command starts both web and worker. To make the
port persistent, change or add the single `MM_PORT=8766` entry in this project's
`.env`. An exported `MM_PORT` overrides `.env`; an explicit `--port` overrides
both. Do not start a second combined launcher while the first is still running.

If you intentionally keep the worker in one terminal, run only the web service in
another terminal:

```bash
.venv/bin/python -m modelmanager serve --port 8766
```

The worker waits quietly between jobs. Starting it does not open a browser port.
Version 1.0.1 prints `Worker ready; waiting for jobs.` after initialization.

The corrected launcher uses a private per-launch readiness marker. An existing
service responding on the chosen port cannot satisfy that readiness check. If
web initialization fails, no new worker starts; the launcher leaves existing
services untouched. Its startup wait is bounded to 60 seconds. Ctrl+C or SIGTERM
cleans up the two child processes it launched.

### Historical 1.0.1 hotfix for 1.0.0 only

Download the standalone startup hotfix to Android Downloads. Stop the affected
installation's foreground processes with Ctrl+C, then run:

```bash
cd "$HOME/ModelManager-1.0.0"
.venv/bin/python "$HOME/storage/downloads/ModelManager-1.0.1-startup-hotfix.py" --project "$PWD"
MM_PORT=8766 bash start_v1.sh
```

Use the actual downloaded filename if Android renamed it. The updater verifies
all four startup/version files before making changes, backs up originals, and
refuses to overwrite customized source. It does not modify `.env`, installed
packages, the database or media. The folder can remain named `ModelManager-1.0.0`;
the application reports 1.0.1 after the patch. No installer rerun is required.

## Configuration

The CLI and WSGI application read `.env` in the project directory. Existing
process environment variables take priority. Keep that file private, and never
put API keys into browser forms, source control, screenshots, or shared exports.

| Variable | Purpose |
| --- | --- |
| `MM_DATA_DIR` | Data directory; defaults to `~/.imagespider` |
| `IMAGESPIDER_DATA_DIR` | Legacy tools' directory; set to the same path when overriding |
| `MM_DATABASE_URL` | Optional SQLAlchemy database URL; omit for canonical SQLite |
| `MM_HOST`, `MM_PORT` | Web bind address and port; default `127.0.0.1`, `8765` |
| `MM_COOKIE_SECURE` | `1` behind HTTPS; `0` for localhost HTTP |
| `MM_TRUST_PROXY` | `1` only behind the controlled single reverse proxy |
| `MM_REGISTRATION_OPEN` | `1` to allow new user/model registrations initially |
| `MM_SECRET_KEY` | Optional secret of at least 32 characters; otherwise a private persistent key is generated |

Proxy trust preserves incoming forwarding headers and uses exactly one proxy
hop. Enable it only when the application's listener is isolated behind your
own proxy, as in the loopback-bound service/Compose examples. Never expose a
proxy-trusting application port directly to untrusted clients.

Keep `mm_session_secret` private and backed up if you want sessions to survive a
restore. Keep exactly one source of application configuration for the web,
worker, and administrative CLI. Source-specific credentials and supported modes
are documented in [INTEGRATIONS.md](INTEGRATIONS.md).

## Ubuntu server with systemd and nginx

The files under `deploy/` are templates. They are not installed automatically.
Use an actual hostname and a valid TLS certificate before making the app
public. The included web service binds only to `127.0.0.1`; nginx handles HTTPS.

1. Create a dedicated service account and directories:

   ```bash
   sudo useradd --system --user-group --home-dir /var/lib/imagespider --create-home imagespider
   sudo install -d -o imagespider -g imagespider -m 0750 /opt/modelmanager /var/lib/imagespider
   sudo install -d -o root -g imagespider -m 0750 /etc/imagespider
   ```

2. Copy the extracted project contents into `/opt/modelmanager`. Give
   `imagespider` temporary write access to that directory to create the virtual
   environments, then install:

   ```bash
   sudo chown -R imagespider:imagespider /opt/modelmanager
   sudo -u imagespider bash /opt/modelmanager/scripts/install_v1.sh --skip-init
   sudo install -o root -g imagespider -m 0640 /opt/modelmanager/deploy/modelmanager.env.example /etc/imagespider/modelmanager.env
   sudo ln -s /etc/imagespider/modelmanager.env /opt/modelmanager/.env
   ```

   If `.env` already exists, edit that existing configuration deliberately instead
   of replacing it with the symlink. Set `MM_DATA_DIR` and
   `IMAGESPIDER_DATA_DIR` to `/var/lib/imagespider`. Set secure cookies and proxy
   trust to `1` for the HTTPS deployment.

3. Initialize interactively as the service user, then protect the application
   code from the runtime account:

   ```bash
   cd /opt/modelmanager
   sudo -u imagespider .venv/bin/python -m modelmanager init
   sudo chown -R root:imagespider /opt/modelmanager
   sudo chmod -R g+rX,g-w /opt/modelmanager
   ```

4. Install and start the service definitions:

   ```bash
   sudo install -m 0644 deploy/modelmanager-web.service /etc/systemd/system/
   sudo install -m 0644 deploy/modelmanager-worker.service /etc/systemd/system/
   sudo systemctl daemon-reload
   sudo systemctl enable --now modelmanager-web modelmanager-worker
   sudo systemctl status modelmanager-web modelmanager-worker
   ```

5. Configure nginx with `deploy/nginx.conf.example`. Replace every
   `manager.example.com` occurrence and the certificate paths. Obtain the
   certificate for that hostname using your chosen certificate manager before
   enabling the HTTPS block. Test with `sudo nginx -t` and reload nginx only
   after the test succeeds. Allow SSH and HTTPS in the droplet/network firewall;
   keep port 8765 private. Visit the HTTPS hostname and complete administrator
   setup with the token from step 3.

The unit files allow writes only under `/var/lib/imagespider`. A deployment that
needs additional media directories must explicitly grant those paths and their
filesystem permissions. The app is served by Waitress, not Flask's development
server. Do not start additional legacy servers on public interfaces.

## Docker Compose

Use Docker Compose v2.24 or newer. Run these commands from the project
root. Containers run as a dedicated non-root application user. A named volume
holds media, SQLite, the session secret, and setup state. The host port is bound
to loopback.

```bash
docker compose -f deploy/compose.yaml build
docker compose -f deploy/compose.yaml run --rm --no-deps web python -m modelmanager init
docker compose -f deploy/compose.yaml up -d
docker compose -f deploy/compose.yaml ps
```

For HTTPS with a host reverse proxy, set `MM_COOKIE_SECURE=1` and
`MM_TRUST_PROXY=1` in the private `deploy/.env` file and pass
`--env-file deploy/.env` to each Compose command. For plain local HTTP, leave
those values at `0`. Do not use `docker compose down -v` unless you intend to
delete the persistent data volume.

Put optional source API credentials and `MM_SECRET_KEY` in a private
`deploy/app.env` file (mode `0600`), which is passed only to the application
containers. `deploy/.env` is used for Compose interpolation. Database root
credentials in `deploy/.env` are passed only to the database container.

### Optional MariaDB deployment

The MariaDB overlay initializes a separate database; it does not migrate an
existing SQLite installation automatically. Preserve and back up the original
database before choosing another backend. Legacy SQLite tools remain separate.

Create `deploy/.env` with mode `0600`, using different strong database user and
root passwords. There are no default database passwords. Generate secrets locally,
then fill in these entries:

```dotenv
MARIADB_PASSWORD=YOUR_GENERATED_DATABASE_PASSWORD
MARIADB_ROOT_PASSWORD=YOUR_DIFFERENT_GENERATED_ROOT_PASSWORD
MM_DATABASE_URL=mysql+pymysql://imagespider:YOUR_URL_ENCODED_DATABASE_PASSWORD@db:3306/imagespider?charset=utf8mb4
MM_COOKIE_SECURE=0
MM_TRUST_PROXY=0
```

The application URL must contain the same password as `MARIADB_PASSWORD`;
percent-encode reserved URL characters in that URL. The database's root
password is never used by the application. The database service exposes no
public host port.

```bash
docker compose --env-file deploy/.env -f deploy/compose.yaml -f deploy/compose.mariadb.yaml build
docker compose --env-file deploy/.env -f deploy/compose.yaml -f deploy/compose.mariadb.yaml up -d --wait db
docker compose --env-file deploy/.env -f deploy/compose.yaml -f deploy/compose.mariadb.yaml run --rm --no-deps web python -m modelmanager init
docker compose --env-file deploy/.env -f deploy/compose.yaml -f deploy/compose.mariadb.yaml up -d
```

Web and worker startup wait for healthy dependencies. Use the same two Compose
files and environment file for subsequent operations. Database major-version
upgrades require a separate tested backup and migration plan.

## Backups, upgrade, and restore

Before upgrading, stop new uploads/imports and finish or stop active workers.
Run the database backup command. Retain the whole data directory and original
media outside it; a database snapshot alone does not copy external files.
For MariaDB use `mariadb-dump` with a least-privilege backup account and test the
restore into an isolated database. Never place passwords directly in command
arguments or commit backups with credentials to source control.

Extract a new release beside the old one, use the same explicit data-directory
configuration, install dependencies, then initialize. Additive migrations leave
legacy rows intact. Keep your previous release and pre-upgrade backup until the
new release has been exercised. Restore and rollback are manual operations:
stop both services, restore into an isolated copy, validate that copy, then
switch the configured directory/database. Never overwrite a live database.

## Verification and troubleshooting

```bash
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python -m pytest -q tests tests_v1
curl --fail http://127.0.0.1:8765/api/v1/health
```

If imports remain queued, check that the new worker is running and uses the
same configuration as the web application. An unconfigured optional API connection leaves uploads, archives and links available. If login succeeds
but cookies disappear on local HTTP, use `MM_COOKIE_SECURE=0`; public HTTPS
requires `1`. Setup tokens belong to the same database/data directory as the
web application. Provider access, TLS installation, Termux hardware, and a
live MariaDB/Docker/systemd deployment require validation in your environment.

## Primary deployment references

- [Flask: deploying with Waitress](https://flask.palletsprojects.com/en/stable/deploying/waitress/)
- [Waitress: using a reverse proxy](https://docs.pylonsproject.org/projects/waitress/en/stable/reverse-proxy.html)
- [Flask: trusting proxy headers](https://flask.palletsprojects.com/en/stable/deploying/proxy_fix/)
- [Docker Compose: dependency startup and health](https://docs.docker.com/compose/how-tos/startup-order/)
- [Docker Compose: required environment interpolation](https://docs.docker.com/reference/compose-file/interpolation/)
- [Python packaging: virtual environments](https://packaging.python.org/en/latest/guides/installing-using-pip-and-virtual-environments/)
- [SQLAlchemy: optional C extension builds](https://docs.sqlalchemy.org/en/20/intro.html#building-the-cython-extensions)
- [Termux: Python package dependency behavior](https://github.com/termux/termux-packages/issues/28271)
