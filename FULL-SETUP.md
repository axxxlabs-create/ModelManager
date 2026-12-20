# Model Manager 1.15.0 Full · Install and configure

**[Unlimited website crawling](docs/UNLIMITED-CRAWL.md)** is available for each administrator crawl. Open **Import media → Crawl the same website** or **Legacy tools → Website crawler**. Select **Unlimited crawl** and use the corresponding queue to monitor or cancel it. Ordinary limits remain the default.

**[Web crawling settings](docs/ROBOTS.md)** let an administrator switch **Ignore robots** on or off for the entire catalog. Open **Administration → Settings → Web crawling** or run `bash mm.sh robots status` in Termux. The default follows robots rules.

**[Recover a paused folder upload and skip matching files](docs/UPLOADS.md)**

[Import Eporner models](docs/EPORNER.md) from three filtered directory pages. Sign in as administrator and open **Eporner import**.

**Android with Termux • December 13, 2026**

Use the single installer for a fresh install or an upgrade. The ZIP contains the same program, setup menu, documentation, tests and deployment templates. Choose one download. Internet access is required for dependencies. The program runs locally in Termux. A synthetic detector fixture is included. No account, API key, private database, personal photo or model weight is bundled.

For the [automatic face service](docs/FACE_ENGINE.md), use menu **f** after setup. The daemon runs independently from the foreground web server.

For the new Android URL receiver, see [Shared URLs](docs/SHARED_URLS.md). Enable it after creating the administrator with `bash mm.sh share install`.

## 1. Prepare the phone

Save `ModelManager-1.15.0-Full.sh` in Android **Downloads**. Finish any uploads first. In a paused upload from an earlier release, check which items reached the library before closing the dialog. Stop the existing server and any separately launched workers with Ctrl+C. If you use an older boot launcher, stop that installation and disable its older boot entry before enabling the new one.

Keep the old program directory, its private `.env` if present, the complete data folder and any originals outside it. The standard SQLite path is `~/.imagespider/imagespider.sqlite3`. A full backup example appears in section 7. Custom paths and MariaDB require their own backup. Check the free space before starting.

```bash
cd "$HOME"
df -h "$HOME"
test -d "$HOME/storage/downloads" || termux-setup-storage
```

Allow Android access if prompted. Wait for it to finish. The downloaded file can stay in Downloads. The program and virtual environments install under your private Termux home.

```bash
bash "$HOME/storage/downloads/ModelManager-1.15.0-Full.sh"
```

If Android renamed the file, use `ls -1 "$HOME/storage/downloads"/ModelManager*` and quote the exact filename. If Python is already installed, the optional `--verify` flag checks the internal ZIP digest and integrity without extracting. The installer also checks the extracted file manifest. These checks detect corruption. Use an installer from a trusted source.

### ZIP alternative

Use this path only if you chose the ZIP. Start with a new program directory. If the Full directory exists already, use the existing menu or the single installer, which checks for changed files.

```bash
pkg update -y && pkg install -y unzip
cd "$HOME"
unzip -n "$HOME/storage/downloads/ModelManager-1.15.0-Full.zip" &&
cd "$HOME/ModelManager-1.15.0-Full" &&
bash full_setup.sh
```

The installer uses Termux Python, pip, native Pillow and greenlet, FFmpeg, the Python venv wheels and build dependencies. It supplies Flask, Waitress, SQLAlchemy, PyMySQL, HTTPX, Beautiful Soup and python-dotenv in `.venv`. The legacy worker uses `.venv2` with native Pillow. Keep Termux's packaged pip. A compiler step can take time on a phone.

## 2. Select data and sign in

| Initial prompt | Choose |
| --- | --- |
| New installation or existing standard SQLite | Press Enter. This uses the data settings in your shell or the standard `~/.imagespider`. |
| Older installation with custom settings | Select the number next to its program folder, or enter `p` and its full directory path. The installer copies the old regular `.env` and leaves the original in place. |
| MariaDB | Read section 8 first. Choose `m` only when a dedicated local database and application user are ready. |
| Existing Full directory | Its own `.env` is kept. A changed program file stops re-extraction. Reopen the menu directly if already installed. |

**Read the printed data path before continuing.** If an existing SQLite file is found, confirm the path. The installer verifies a SQLite snapshot in the data folder's `backups` directory before initializing. Existing accounts and media stay in the same database and storage locations. The initial schema changes are additive. Shell variables override `.env`. If the path is unexpected, stop and correct those settings. Exported values from another shell are unavailable after a reboot unless saved in your private configuration.

1. On first use, copy the **one-time setup token** printed in Termux. Keep it private. A previously configured installation prints an existing-account message instead.
2. At the main menu press **Enter** to launch the web service and CMS queue worker. Keep Termux running. Wait for the server address and `Worker ready` message.
3. Open [Model Manager](http://127.0.0.1:8765) on the same phone, using the printed port if it differs. Enter the token, username and a 12–256 character password. Tap **Create administrator account**. Existing administrators sign in normally.
4. Open **Settings → System health**. Check the worker and database. Use **Settings → General** to choose the workspace name, theme and registration. Registration begins closed on a new default installation.
5. Use the private collection test in `FEATURES.md` before a large import. It checks one image, an album, visibility and a queued enhancement.

If preferred, use menu **6 → 2** to create the administrator privately in Termux before starting. This consumes a pending first-admin token. There is no default login.

### Recover a missing previous-folder argument

If extraction succeeded but setup reports that the old `--from` directory does not exist, continue from the extracted program folder without that argument:

```bash
cd "$HOME/ModelManager-1.15.0-Full" &&
bash full_setup.sh --no-start &&
bash mm.sh start --auto-port
```

Choose the previous installation from the configuration menu. If it is not listed, `p` accepts its actual full path. To locate older entry points without showing any configuration secrets:

```bash
find "$HOME" -maxdepth 4 -type f -name start_v1.sh -print
```

Use the parent directory of the relevant old entry point. Stop the previous Model Manager web/worker sessions before setup. Automatic port selection resolves a port held by another application, while the data-directory lock still prevents a duplicate combined Model Manager launch.

### Existing custom installation by command

To import a previous program's configuration directly, use its actual path in place of the example. This is an alternative to choosing the folder from the prompt. Run it on the first install of Full.

```bash
bash "$HOME/storage/downloads/ModelManager-1.15.0-Full.sh" --from "$HOME/ModelManager-1.10.1-Full"
```

`--defaults --no-start` installs using existing settings or the standard SQLite library, backs up an existing SQLite file and stops after initialization. `--extract-only` only unpacks the program. Explicit `--from` and `--defaults` skip the interactive SQLite confirmation. Keep the data path the same across the web process, CLI and workers. Avoid running two versions against one database.

### After upgrading from 1.4.0 or 1.5.0

Refresh the browser and check for **Model Manager 1.15.0**. Open **Job queue** and choose **Import saved file** on a failed Facebook archive or a blocked profile scan. The dialog keeps the model selection. Reselect the original file and confirm permission. The previous job stays in history. If the page has no embedded media, use a ZIP of the original files. See the [Facebook recovery steps](docs/FACEBOOK.md#recover-a-job-from-an-earlier-release).

## 3. Control the system

Run the remaining commands from the installed folder. For example, reopen the main menu with the following commands.

```bash
cd "$HOME/ModelManager-1.15.0-Full"
bash mm.sh menu
```

| Menu | What it does |
| --- | --- |
| Enter | Start localhost web server and CMS worker. Ctrl+C stops both foreground processes. |
| 1 | Check local components, free space, database, queue heartbeat, API configuration and the default web health URL. |
| 2 | Show the API-free import options for all 24 sources. |
| 3 | Install optional OpenCV, verify model files, or turn off comparisons. |
| 4 | Configure ImageSpider, media roots, gallery-dl, upscaling and the separate legacy image worker. |
| 5 | Manage background operation and the Termux boot entry. Start and enable are separate actions. |
| 6 | Redisplay a pending token, add an administrator or reset an account password. |
| 7 | Save a new local port. Finish ongoing uploads before changing it. |
| 8 | Save and verify a database-only SQLite snapshot. |
| 9 | Add private references from the legacy index. Requires an active administrator. |
| f | Configure and control the optional automatic face service, including boot and one-pass modes. |
| d | Add one private fictional model, one album and four abstract images for testing. |
| q | Leave the menu. |

Daily startup works from any directory.

```bash
bash "$HOME/ModelManager-1.15.0-Full/mm.sh" start
```

Use another Termux session for these commands while the server runs. Run only the command you need.

```bash
cd "$HOME/ModelManager-1.15.0-Full"
bash mm.sh check
bash mm.sh integrations
bash mm.sh --version
```

If you lose the token before first sign-in, `bash mm.sh init` displays it again. To recover an account, run `bash mm.sh reset-password YOUR_USERNAME`. To create an administrator on a database with no active admin, use `bash mm.sh create-admin`. Password input remains hidden.

## 4. Use all 24 sources without API keys

Open **Integrations** and find a source. 23 sources offer **Import URLs → Download media**, **Upload media**, **Import archive** and **Save a link**. The download option reads public HTML or a direct photo or video URL without provider APIs, cookies or a browser session. A site may expose only previews or deny automated access. Use a media ZIP or a saved MHTML page with embedded files when you have permission. See [step-by-step instructions and limits](KEYLESS.md). Use `bash mm.sh integrations` to inspect your options without contacting providers.

### Dedicated model imports

Go to **Models → choose a model → Import TikTok posts**. Choose a source, select or name a private album, confirm permission and queue up to 100 posts. Open the result from **Job queue → Open album**.

Public profiles and pasted links can attempt authorized file downloads. Use a ZIP of local media for reliable video and photo imports. Administrators can also choose stored posts or use a connected account for recent video links and optional covers. See [TikTok album imports](docs/TIKTOK-ALBUMS.md) for limits and file naming.

**Facebook bulk download** works without this menu. From a model, choose **Facebook bulk download** and select a saved file or direct media links. See [Facebook inputs, permissions and limits](docs/FACEBOOK.md). Only the separate Page API connector requires the Facebook credentials below.

### Optional provider APIs

The seven account connectors are disabled by default, even if the old installation saved credentials. The standard importers ignore provider tokens. To use the separate administrator tools, an operator must explicitly set `MM_ENABLE_PROVIDER_APIS=1` in the private environment for both web and worker processes and restart them. Leave it unset or at `0` for API-free use. If enabled, open menu **2 → A**. Choose a service and enter only the permissions and credentials already issued to you. API keys and tokens are entered at hidden prompts. The operator must obtain access from each service. The app does not issue OAuth grants or automatically renew tokens.

| Choice | Credential names or command |
| --- | --- |
| 1 Telegram | `MM_TELEGRAM_BOT_TOKEN` and `MM_TELEGRAM_CHAT_IDS` for an explicit numeric allowlist |
| 2 TikTok | `bash mm.sh tiktok configure` writes a private local token file. Select only granted scopes. |
| 3 Facebook Page API | `MM_FACEBOOK_PAGE_TOKEN`, `MM_FACEBOOK_PAGE_ID` and `MM_META_GRAPH_VERSION` |
| 4 Instagram | `MM_INSTAGRAM_ACCESS_TOKEN`, `MM_INSTAGRAM_USER_ID` and the same Meta Graph version |
| 5 Pinterest | `MM_PINTEREST_ACCESS_TOKEN` |
| 6 Tumblr | `MM_TUMBLR_API_KEY` |
| 7 Google Images | `MM_GOOGLE_API_KEY` and `MM_GOOGLE_CSE_ID`. This release disables the API option on January 1, 2027. |

For a non-TikTok API, Enter preserves a field and a single hyphen clears it. The Meta version applies to both adapters. Use the version your application supports, in `vNN.0` form. TikTok uses a dedicated prompt. Menu **2 → A → 9** removes the local TikTok credential file. A token in `MM_TIKTOK_ACCESS_TOKEN` takes precedence over this file. Supply `MM_TIKTOK_SCOPES` alongside an environment token.

Restart the web server and workers after changing `.env`. Check **Integrations** and try a small import to verify permissions. A configured indicator alone cannot validate a token. The full source matrix, browser inputs, manual source links, search tools, profile lookup and private review steps are in `FEATURES.md`. The 24 entries include seven optional API adapters, three browser searches, three profile previews and a generic website importer.

## 5. Optional local media processing

**CMS enhancement** works immediately with Pillow. It creates a separate 2× or 4× image. Large inputs may need a smaller scale. FFmpeg and FFprobe handle supported videos. No API token is needed for this workflow.

**Consented face checks** are optional. Choose **3 → 1** to install the runtime. On Termux this asks before enabling the X11 package repository and adding OpenCV and NumPy. Then choose **3 → 2** to fetch the pinned OpenCV Zoo files, approximately 39 MB, from the OpenCV organization on Hugging Face. Setup checks SHA-256 and opens both models before saving the configuration. Choose **3 → 3** for reviewed local files and their independently trusted digests. Restart after configuration. Follow the enrollment instructions in `FEATURES.md`. No media is sent to download weights. The CMS uses same-profile comparisons for enrolled, consenting adults. Unknown items remain in private human review.

- [YuNet detector and checksum](https://huggingface.co/opencv/opencv_zoo/blob/d4938dfc9d4ec5d098bfa33e98b3f3345a236586/models/face_detection_yunet/face_detection_yunet_2023mar.onnx)
- [SFace recognizer and checksum](https://huggingface.co/opencv/opencv_zoo/blob/d4938dfc9d4ec5d098bfa33e98b3f3345a236586/models/face_recognition_sface/face_recognition_sface_2021dec.onnx)
- [Termux OpenCV Python bindings](https://github.com/termux/termux-packages/blob/master/x11-packages/opencv/opencv-python.subpackage.sh)

**Legacy tools** use SQLite. As administrator, open [ImageSpider](http://127.0.0.1:8765/legacy) or [search](http://127.0.0.1:8765/search) after signing in. Menu **4 → 3** can restrict the directories used when serving imported legacy references in the CMS. This setting does not sandbox the entire legacy admin browser. The optional local `gallery-dl` tool under **4 → 4** stays disabled unless `MM_ENABLE_PROVIDER_APIS=1` and you explicitly enable the tool. The launcher adds the web virtual environment to PATH. Its third-party extractor can change or stop working.

For original ImageSpider upscaling, start the normal web service first, then run one separate worker in another Termux session.

```bash
cd "$HOME/ModelManager-1.15.0-Full"
bash mm.sh legacy-worker
```

This worker reads the configured path and backend before launching with `.venv2`. It is independent of CMS enhancement. Menu **4 → 6** sets an installed Real-ESRGAN NCNN Vulkan executable. GPU support depends on the device and binary. Use **4 → 7** only for an approved remote service. The service receives raw source image bytes over HTTPS, an `X-ImageSpider-Scale` header of 2 or 4 and an optional bearer token. It must return raw image bytes. The default stays local even with a provider configured. The Search checkbox allows remote fallback for one job. Explicit hybrid processing tries local AI, then the remote service, then Pillow. Existing queued jobs keep their selection. Use **4 → 8** to clear the remote settings and restart the separate worker.

## 6. Background start and reboot

Use these commands after first-admin setup. Finish uploads and stop the foreground launcher first. The background control manages only processes it launched.

```bash
cd "$HOME/ModelManager-1.15.0-Full"
bash mm.sh boot start
bash mm.sh boot status
bash mm.sh check
```

To stop the background service, run `bash mm.sh boot stop`. Inspect `.mm-background/server.log` privately if it exits. The file is local and can grow over time. Review logs and remove personal paths, URLs and credentials before sharing excerpts.

For reboot startup, install [Termux:Boot](https://github.com/termux/termux-boot) from the same signing source as Termux and open the app once. Then run `bash mm.sh boot enable`. It creates `~/.termux/boot/20-modelmanager`. The launcher starts the web service and standard queue worker. A separate legacy upscale worker or database server needs its own startup plan. A conflicting older `10-imagespider` entry is reported and left intact. Keep only one active boot launcher for this data directory. After a reboot, verify health. Android can stop background processes.

To remove the managed reboot entry use `bash mm.sh boot disable`. This does not stop a running service. Use `boot stop` separately. For this edition prefer `mm.sh boot` over the older ImageSpider boot scripts.

## 7. Backup, verify and recover

Make a database-only snapshot with `bash mm.sh snapshot`. It uses SQLite's backup API and a consistency check. Database snapshots exclude managed media, keys, configuration and referenced originals. Each snapshot needs space for another database copy.

For a complete local copy of a standard SQLite install, stop the foreground or background server, the legacy worker and any imports. If you use a custom data directory, point `data` to that exact folder. For a pre-upgrade backup, run from the old project directory. Keep the backup outside the source tree and use private storage with sufficient free space.

```bash
umask 077
data="$HOME/.imagespider"
backup="$HOME/mm-backup-$(date +%Y%m%d-%H%M%S)"
du -sh "$data"
df -h "$HOME"
mkdir -m 700 "$backup" &&
cp -a "$data" "$backup/data" &&
if test -f .env; then cp .env "$backup/project.env"; fi
```

Copy any originals referenced outside the data folder separately. Protect backups because they may include tokens and private media. Retain an encrypted copy off the phone. For recovery, stop all services and test a copy of the backup in a separate private data directory. Verify the old login, images and albums before switching. Preserve the current directory until the restored one has passed those checks. A directory rename alone does not rewrite absolute media paths in existing rows.

## 8. Database and advanced deployment

For the full local feature set use **SQLite**. This shares the established ImageSpider database and legacy tools. A MariaDB installation is a separate CMS catalog. Changing the URL does not copy a SQLite library, its uploads or accounts. The app can use an already provisioned server. Use your existing configuration for an established MariaDB project.

### Optional MariaDB on Termux

For a new instance only, install the package and start a local foreground server in a dedicated session. Do not initialize an existing database directory again. If MariaDB is running already, use it directly.

```bash
pkg install -y mariadb
mariadbd --basedir="$PREFIX" --datadir="$PREFIX/var/lib/mysql" --bind-address=127.0.0.1 --port=3306
```

In a second session, use `mariadb-secure-installation` for a new instance and follow its prompts. Protect the database administrator account. For an existing service keep its authentication configuration and use your authorized database administrator. Open a database console with history disabled for the following setup.

```bash
MYSQL_HISTFILE=/dev/null mariadb -u root -p
```

Use a fresh, unique application password in place of the placeholder. These SQL statements are for a **new, unused** database and account. If either exists, stop and review the existing setup.

```sql
CREATE DATABASE modelmanager CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE USER 'mmapp'@'127.0.0.1' IDENTIFIED BY 'REPLACE_WITH_YOUR_UNIQUE_PASSWORD';
GRANT SELECT, INSERT, UPDATE, DELETE, CREATE, ALTER, INDEX, REFERENCES
ON modelmanager.* TO 'mmapp'@'127.0.0.1';
EXIT
```

Verify the same TCP host, application user and database before running setup.

```bash
mariadb -h 127.0.0.1 -P 3306 -u mmapp -p modelmanager -e 'SELECT 1'
```

Select **m** at the initial configuration prompt, then supply `mmapp`, `modelmanager`, `3306` and the same password. Setup tests a connection and formats the SQLAlchemy URL. It sets a separate local data folder and disables the SQLite-only legacy routes. The database daemon must be running whenever the application starts. For backups, run `mariadb-dump` with an authorized backup account, save the output privately and back up the media and session files separately.

References include the [Termux MariaDB package](https://github.com/termux/termux-packages/blob/master/packages/mariadb/build.sh) and [MariaDB setup utility](https://mariadb.com/docs/server/clients-and-utilities/deployment-tools/mariadb-secure-installation).

### Ubuntu and deployment templates

For a private local Ubuntu install use the ZIP. Run as an ordinary account.

```bash
sudo apt update
sudo apt install -y python3 python3-venv python3-pip unzip ffmpeg
unzip -n ModelManager-1.15.0-Full.zip
cd ModelManager-1.15.0-Full
bash full_setup.sh
```

For a server deployment, read `docs/INSTALL.md` and `docs/SECURITY_V1.md`. The `deploy` directory includes systemd, nginx, Compose and MariaDB templates. Use the Full folder name when following stock release examples. The phone launcher explicitly uses loopback, plain local cookies and no proxy trust. It does not publish a website, configure a domain or install TLS. Use the separate deployment templates for HTTPS.

| Advanced configuration | Meaning |
| --- | --- |
| `MM_DATA_DIR` and `IMAGESPIDER_DATA_DIR` | Use matching, absolute private paths. Defaults point to `~/.imagespider`. |
| `MM_DATABASE_URL` | Omit for canonical SQLite. For a custom MariaDB URL use `mysql+pymysql` with credentials encoded for a URL. |
| `MM_HOST`, `MM_PORT` | Local launcher forces 127.0.0.1. Default port is 8765. |
| `MM_TRUST_PROXY`, `MM_COOKIE_SECURE` | For a dedicated HTTPS deployment only. Local launcher sets both to 0. |
| `MM_SECRET_KEY` | Optional persistent key of at least 32 random characters. The default key is generated in the data folder. Preserve it. |
| `MM_REGISTRATION_OPEN` | Initial setting on a new database. Use administrator Settings on an established database. |
| `MM_ENABLE_PROVIDER_APIS` | Leave unset or at 0 for all normal imports. |
| `MM_ENABLE_LEGACY`, `MM_ENABLE_LEGACY_SOCIAL` | SQLite admin tools default on. The third-party downloader defaults off. |
| `MM_LEGACY_MEDIA_ROOTS` | Colon-separated paths for CMS access to legacy files. The data folder is also allowed. |
| `MM_FACE_DETECTOR`, `MM_FACE_RECOGNIZER` | Paths to reviewed weights. Each also needs the corresponding `_SHA256` field. |
| `IMAGESPIDER_UPSCALER_BIN`, `IMAGESPIDER_REMOTE_UPSCALER_URL`, `IMAGESPIDER_REMOTE_UPSCALER_TOKEN` | Optional legacy worker backend settings. |

## 9. Troubleshooting

| Symptom | Next action |
| --- | --- |
| Cannot reach server during upload | Keep the original dialog open. Check [health](http://127.0.0.1:8765/api/v1/health) in another tab on the same port. Restart on that port if needed. Retry only the remaining items. |
| Address already in use | Check for an active server first. After stopping the previous installation, use `bash mm.sh start --auto-port` if a different service occupies the port. Open the printed address. |
| Web works but jobs wait | Check worker status in Settings. Finish direct uploads, then restart the combined launcher. A separate legacy worker handles old upscale jobs. |
| Unexpected empty catalog or new setup token | Stop before making a new account. Check the old data directory, database URL and shell overrides. |
| Password or setup issue | Use menu 6. If the setup token was consumed, sign in with the established account. Never share your token. |
| Permission or virtual environment error | Keep the project under Termux home. Run `bash full_setup.sh` there. After a Python upgrade, move only incompatible virtual environments aside and reinstall. Preserve the database, media, configuration and keys. |
| Access denied by MariaDB | Verify the server, port, user, host-specific grant and password with the TCP command above. Keep the database user separate from the CMS administrator. |
| Unavailable profile or API | Check credentials, scopes, supported account type and site restrictions. Use permitted pasted profile text or an authorized upload where supported. |

Use `docs/INTEGRATIONS.md`, `docs/TIKTOK.md` and `docs/FACE_ENGINE.md` for underlying API details. `SETUP-CHECKS.md` records what was tested for the Full edition.
