# Model Manager 1.15.0 Full

**[Reddit r/ and u/ bulk download](docs/REDDIT.md)**: authorized key-free import of directly exposed media, with offline archives and job queue support.

**[Unlimited website crawling](docs/UNLIMITED-CRAWL.md)** is available for each administrator crawl. Open **Import media → Crawl the same website** or **Legacy tools → Website crawler**. Select **Unlimited crawl** and use the corresponding queue to monitor or cancel it. Ordinary limits remain the default.

**[Web crawling settings](docs/ROBOTS.md)** let an administrator switch **Ignore robots** on or off for the entire catalog. Open **Administration → Settings → Web crawling** or run `bash mm.sh robots status` in Termux. The default follows robots rules.

**[Photo source details and exact copies](docs/PHOTO-SOURCES.md)** appear inside Edit media details, with a thumbnail on the left and metadata on the right.

**[DuckDuckGo image scraping from a model profile](docs/DUCKDUCKGO.md)** uses the model name and saved keyword phrases, without an API key.

**[Recover a paused folder upload and skip matching files](docs/UPLOADS.md)**

[Import Eporner models](docs/EPORNER.md) from three filtered directory pages. Sign in as administrator and open **Eporner import**.

**[Share a URL, upgrade on Termux and review saved HTML](docs/SHARED_URLS.md)**

Use **Administration → Shared URLs** to route public profiles, save original HTML and review page details before linking a bio. To enable **Share → Termux** after administrator setup, run `bash mm.sh share install`.

[Media import guide](KEYLESS.md)

23 sources offer **Import URLs → Download media**, **Upload media**, **Import archive** and **Save a link**. The download option reads public HTML or a direct photo or video URL without provider APIs, cookies or a browser session. A site may expose only previews or deny automated access. Use a media ZIP or a saved MHTML page with embedded files when you have permission.

Use [Full setup](FULL-SETUP.md) for Android, upgrades, SQLite and MariaDB, optional connections, face comparison and boot controls. In a fresh extracted directory under Termux home, run `bash full_setup.sh`. Use `bash mm.sh menu` to return to the options later and `bash mm.sh start` for daily use.

See [Workspace and feature guide](FEATURES.md) for all 24 source entries and [Full setup checks](SETUP-CHECKS.md) for validation. Schema migration 3 adds the shared page archive. No additional Python dependencies are needed.

## Automatic face checks

Open the [daemon guide](docs/FACE_ENGINE.md) for setup, controls and recovery. From the installed directory, run `bash mm.sh faces setup`, then `bash mm.sh faces test`. After creating an administrator, run `bash mm.sh faces start`. Start the web server separately with `bash mm.sh start`.

Record consent for a known adult profile and for each image. Use **Enroll reference**, then open **Settings → Automatic face checks** and **Review inbox → Comparisons**. Unknown people stay unassigned. No face vectors are saved.

## Recover a failed Facebook import

Open **Job queue → Import saved file** on the failed job. Check the selected model and choose the original MHTML/MHT file again. Version 1.5.1 added support for raw and quoted-printable media as well as base64. A page containing only links needs a different input. Use a ZIP containing the authorized photos or videos, or choose **Upload media** on the model.

## Bulk TikTok album import

Go to **Models → choose a model → Import TikTok posts**. Choose a source, select or name a private album, confirm permission and queue up to 100 posts. Open the result from **Job queue → Open album**.

Public profiles and pasted links can attempt authorized file downloads. Use a ZIP of local media for reliable video and photo imports. Administrators can also choose stored posts or use a connected account for recent video links and optional covers. See [TikTok album imports](docs/TIKTOK-ALBUMS.md) for limits and file naming.

## Facebook bulk download

Open a model and choose **Facebook bulk download**. Use a saved Facebook MHTML page, a media-only ZIP or authorized direct media links. Confirm the destination and permission. **Job queue** shows counts, errors and a **Download ZIP** button for new files. No Facebook API key is needed. A provider policy denial stops the profile scan. See [Facebook inputs and limits](docs/FACEBOOK.md).

---

# Model Manager Scraper & CMS 1.15.0

A runnable web system for model bios, authorized imports, images/videos, albums,
accounts, review and public publishing. It extends the supplied ImageSpider 0.4.4
foundation with a unified responsive UI and application-wide access controls.

**Local address:** http://127.0.0.1:8765  
**Default database:** `~/.imagespider/imagespider.sqlite3`

## Upload recovery

Keep the dialog open if a batch pauses. Check the server in a new tab
and retry the checked files. Follow [upload troubleshooting](docs/INSTALL.md#resume-an-interrupted-upload)
for connection, storage or file-access problems. This version uses less
memory for large images and keeps direct uploads available if the queue
worker stops.

## Optional TikTok account data

The seven account connectors are disabled by default, even if the old installation saved credentials. The standard importers ignore provider tokens. To use the separate administrator tools, an operator must explicitly set `MM_ENABLE_PROVIDER_APIS=1` in the private environment for both web and worker processes and restart them. Leave it unset or at `0` for API-free use.

Administrators can save the authorized account’s profile and up to 100
recent public video records. In the installed project, run
`.venv/bin/python -m modelmanager tiktok configure` and enter a user access
token at the hidden prompt. Use **Integrations → TikTok data → Import from TikTok**.
The default metadata-only import leaves the media library unchanged.

Each successful import replaces that account’s saved profile and video list.
See [TikTok setup and storage](docs/TIKTOK.md) for optional profile and stats
permissions, private token storage, and how to clear data.

## Select files for a model

1. Open the model and tap **Upload media**. Use **Choose files** or, if your
   browser offers it, **Choose folder**. Folder selection includes supported
   media in subfolders. Choosing again replaces the current list.
2. The files start checked. **Clear selection** keeps the list so you can
   pick individual files. **Select all** includes every page in the batch.
   The count and size reflect what will be sent.
3. Check the model, confirm permission separately and tap **Upload media**.
   A single file can have a custom title. A batch uses the filenames.

The app sends one file at a time. Folder and multiple-file selections
start with **Skip matching files** checked. Rejected and matched files
appear in a downloadable report. Keep the tab open during a countdown.
Only pending files remain selected. Closing the dialog drops the queue
and a request already in progress may finish. Administrators have 240
attempts per minute. Model and user accounts retain 120 per hour.
Each file can be up to 64 MiB. See [upload recovery](docs/UPLOADS.md).

## Look up a model

1. As an administrator or model, open **Create a model** or **Edit profile**.
   Enter a display name and pause, press Enter or tap outside the field.
2. Choose **FreeOnes**, **OnlyFans** or **Babepedia**. To supply the exact
   address first, choose **Use a link or @handle**. For OnlyFans, prefer
   the creator’s actual handle. A name can point to the wrong account.
3. Check the name and source. Select the fields you want and choose
   **Apply selected**. Existing values stay unchecked, including conflicts.
   **Evidence only** keeps the selected observations out of the form.
4. Choose **Create model** or **Save profile**. Sources stay in private
   evidence. A profile link appears in the profile only if you add it.

**Paste text** accepts a copied public profile and its source link, or a
UTF-8 text file. It works without contacting a provider. See the
[lookup guide](docs/INTEGRATIONS.md#model-editor-lookup) for supported
formats, comparison, and access limitations.

## Upgrading from an earlier version

Follow the [side-by-side upgrade instructions](FULL-SETUP.md). Stop the previous
server and workers first. Keep the same data and database settings.

## Termux installation

Extract into Termux home, not Android shared storage. Grant the storage prompt.

```bash
pkg update -y
pkg install -y unzip
termux-setup-storage
cd "$HOME"
unzip -n "$HOME/storage/downloads/ModelManager-1.15.0-Full.zip"
cd ModelManager-1.15.0-Full
bash full_setup.sh
```

Open the local address in your Android browser. Use the one-time setup token
printed by the installer to create your administrator. Choose your own username
and password; no default credentials are included. An existing CMS administrator
can sign in with their previous password after upgrade. If Android renamed the
download, use its actual filename. Press Ctrl+C to stop web and worker.

The installer uses Termux's native Pillow/greenlet and FFmpeg, keeps `.venv` and
`.venv2`, and avoids replacing the patched Termux pip. Physical Android/ARM64
installation was not available for validation.

## Choosing a port

Run `bash start_v1.sh --auto-port` for a local launch that can use a nearby
free port. Open the address printed after startup. Stop any previous version
and separately started workers first. The new combined launcher prevents
duplicate combined launches on the same POSIX data directory.

## Fixed-port startup

The web listener now binds before database initialization or a success message.
An occupied port produces a clear error and leaves the existing service running.
The combined launcher waits for its own web process to initialize before starting
the queue worker. Both processes stop when the launcher receives Ctrl+C.

If port 8765 is occupied, first check whether your existing application is already
available there. To use another free port for this installation:

```bash
MM_PORT=8766 bash start_v1.sh
```

Open **http://127.0.0.1:8766**. The launcher also accepts `--port 8766`.
A standalone worker prints `Worker ready; waiting for jobs.` and then waits for
queue work; it does not serve the web interface. See [startup troubleshooting](docs/INSTALL.md#startup-troubleshooting).

## Ubuntu installation

```bash
sudo apt update
sudo apt install -y python3 python3-venv python3-pip unzip ffmpeg
unzip -n ModelManager-1.15.0-Full.zip
cd ModelManager-1.15.0-Full
bash scripts/install_v1.sh
bash start_v1.sh
```

For a droplet, follow [docs/INSTALL.md](docs/INSTALL.md): a dedicated service
account, Waitress, systemd, nginx and TLS. Docker Compose and optional MariaDB
templates are included. The local installer does not expose a public port or
change firewall rules.

## Implemented capabilities

| Area | Behavior |
| --- | --- |
| Accounts | Admin bootstrap; user/model registration; login/logout; scrypt passwords; CSRF; rate limits; session revocation; profile/password changes; export and local recovery |
| Roles | Administrator control; model ownership and approved claims; user-owned media/albums and community actions |
| Bios | Create/edit/archive; biography, appearance, height/weight/measurements, likes/dislikes, links, profile photo, tags and categories |
| Media | Upload, validation, metadata stripping, thumbnails, full-image/video views, search/filtering, assignment, visibility and soft deletion |
| Albums | Create/edit/delete; owned media selection; model association; independent visibility |
| Community | Likes/dislikes, 1–5 stars, favorites, comments, reports and moderation |
| Imports | Source registry, authorized page discovery/crawling, optional downloads, API adapters, manual links, URL deduplication and provenance |
| Review | Unassigned media, sourced name hints, explicit measurement assertions, evidence approval/rejection and ownership claims |
| Processing | Durable queue, retries/cancel, atomic leases/renewal, heartbeat, 2×/4× conventional enhancement and perceptual image similarity |
| Optional faces | Consent-gated local comparison with a known model's enrolled references; review scores; revocation; no stored embeddings |
| UI | Desktop/mobile dashboard, individual model/media/album pages, violet/ocean/rose themes, light/dark mode, accessible forms and useful empty/error states |
| Operations | Additive migration, legacy account/media import, backups, SQLite/MariaDB DDL, install/deployment templates and tests |

Imports are private. Publishing a model requires recorded consent and adult-status
confirmation; media needs explicit rights. A public album never overrides an
image's privacy. Consent withdrawal hides the model/media and removes enrollment.
Media-rights withdrawal immediately makes the item private.

## Integration coverage

Open **Integrations** to import up to 20 public URLs per submission. Choose photos, videos or both. Each URL has its own queue job, a 10-file default, a maximum of 50 files, a 20 MiB file limit and a 256 MiB download budget. The source label, selected model and visibility travel with each file. If nothing is accessible the job explains the problem. Only **Save a link** deliberately stores bookmarks offline.

| Source | Other workflows |
| --- | --- |
| Eporner | [Directory import](docs/EPORNER.md) and optional profile captures for review |
| Facebook | [Bulk downloads](docs/FACEBOOK.md) with a managed model and downloadable results |
| TikTok | [Album imports](docs/TIKTOK-ALBUMS.md) from public profiles, post links or a local ZIP |
| FreeOnes, OnlyFans and Babepedia | Preview a bio or paste permitted text in the model editor |
| Google Images, DuckDuckGo Images and Yandex Images | Open a search in the browser, then import the original publisher page or file |
| Other social, dating, blog and media sites | Use an accessible public page, a direct media link or files from an authorized export |
| Authorized public websites | Read metadata or run a same-origin administrator crawl with an optional unlimited mode |

See [integration details](docs/INTEGRATIONS.md) for limits and the optional administrator tools. The standard workflow does not sign into private accounts or fetch entire account histories.

## Names and face workflow

Names come from sourced text/structured metadata, never facial appearance.
Suggestions remain unverified until reviewed. Explicit source height/weight
values can become pending evidence; units are converted only when specified.
Preferences and measurements are never estimated from an image.

The review inbox supports paging, source searches and batch assignment.
Select a group, create a numbered private profile and an optional album,
then review name evidence before promoting the profile to a private draft. The system does not identify unknown scraped people.
Optional YuNet/SFace processing requires reviewed weights/digests, an adult known
model, a consent note, model biometric consent and separate consent on each input.
It compares only that same model's references. See [docs/FACE_ENGINE.md](docs/FACE_ENGINE.md).

## Upgrade and first use

Back up your existing data and extract into a new project directory. Startup
backs up SQLite before adding `mm_` tables, imports old accounts, and leaves old
rows/passwords/files unchanged. Legacy moderators map to ordinary users until an
administrator explicitly changes the role.

After administrator setup, bring old indexed media into the private catalog:

```bash
.venv/bin/python -m modelmanager import-legacy
```

Re-running this does not duplicate references. Files stay in their original
locations. New references are administrator-owned/private. Original galleries,
evidence and candidate tables remain preserved; old sharing is not automatically
republished. Review imported media and organize new secure albums.

The original crawler/local browser/search/upscaler are available to administrators
at `/legacy` and `/search`, protected by CSRF. The old CMS API/UI is superseded by
the unified CMS. Legacy AI upscaling uses the optional `.venv2` worker in the
install guide; new UI enhancement is clearly labeled conventional Pillow resizing.
Legacy gallery-dl downloads require explicit local-only
`MM_ENABLE_LEGACY_SOCIAL=1`, `MM_ENABLE_PROVIDER_APIS=1` and `requirements-legacy-social.txt`; proxy deployments
block them. Use the dedicated source controls in Integrations.

Choose the site/theme in Settings, optionally enable registration, create/approve
model accounts, upload or import authorized media, review source evidence, organize
albums and deliberately publish selected content. Optional fictional demo data:

```bash
.venv/bin/python -m modelmanager seed-demo
```

This creates a private fictional profile, album and four abstract color studies,
with no real people's photographs or preconfigured login.

## Maintenance and verification

```bash
.venv/bin/python -m modelmanager serve
.venv/bin/python -m modelmanager worker
.venv/bin/python -m modelmanager backup
.venv/bin/python -m modelmanager reset-password your_username
.venv/bin/python -m modelmanager schema --dialect mariadb --output schema.sql
```

Use identical private configuration for web/worker/CLI. Database backups exclude
media and session keys; back up the complete data directory and referenced legacy
files. Deletion archives/hides data and revokes access; it does not automatically
erase storage blobs, old source tables, audit records or backups. See
[docs/SECURITY_V1.md](docs/SECURITY_V1.md) for retention and deployment boundaries.

Limits: 64 MiB/file; 32 million image pixels; 20 URLs/submission; 500 album items;
100 entries/list page; perceptual comparison of up to 2,000 visible images.
Images are normalized without EXIF; animated input currently uses its first frame.
FFmpeg validates/remuxes MP4/MOV/WebM; playback depends on browser codec support.

Live MariaDB, Docker/systemd deployment, physical Android, GPU/Vulkan, real face
inference and provider credentials were not available for target validation.
Executed checks are recorded in [docs/VERIFICATION.md](docs/VERIFICATION.md).

```bash
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python -m pytest -q tests tests_v1
.venv/bin/python -m playwright install chromium
.venv/bin/python tests_v1/browser_smoke.py
.venv/bin/python tests_v1/browser_upload_selection.py
```

Pass `--browser-executable /absolute/path/to/chromium` for a system browser. The
browser test uses temporary data, synthetic artwork and no external API calls.

Core source is in `modelmanager/`, UI in `modelmanager/static/`, retained tools in
`app/`, tests in `tests/` and `tests_v1/`, and deployment templates in `deploy/`.
Schema files and guides are in `docs/`; original release documentation is archived
under `docs/legacy-0.4.4/`. This is a source distribution with online dependency
installation, not an offline binary bundle or native Android APK.
