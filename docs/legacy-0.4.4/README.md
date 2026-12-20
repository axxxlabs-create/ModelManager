# ImageSpider Unified — Image Intelligence Manager + Model CMS

One local-first application that combines ImageSpider's crawler, local media index, search, reverse-image similarity, video support, social download jobs, and persistent queue with Image Intelligence Manager's optional image mirroring, relevance-oriented library workflow, and hybrid upscaling manager.

## Defaults and architecture

- **Upscale backend: hybrid.** The worker tries local Real-ESRGAN first, then a configured remote AI provider, then Pillow as a safe fallback.
- **Default upscale factor: 4×.** 2× remains available per image and in batch mode.
- **One persistent database:** `~/.imagespider/imagespider.sqlite3`.
- **Two Python environments:** `.venv` for the WebUI/crawler and `.venv2` for isolated image processing.
- **One job system:** crawler, indexing, social downloads, and upscale jobs share ImageSpider's existing `jobs` table. The image worker claims only `upscale` jobs.

## Included capabilities

- Same-host website crawling, robots.txt checks, URL/public-address validation, bounded crawl depth and delay.
- Image discovery from HTML, metadata, CSS, embedded JSON, and image links; direct video URL indexing.
- Optional checkbox to download discovered images into `~/.imagespider/discovered/` and register them as local library items. This requires Pillow in the WebUI environment; it is included in the desktop requirements and supplied by Termux's `python-pillow` package.
- Local phone-storage image/video indexing, indexed media search, SQLite FTS, local browser, and video playback.
- Uploaded-image reverse search using cached perceptual hashes, plus local/indexed-image query workflows.
- Public TikTok profile/hashtag jobs through `gallery-dl` (subject to extractor availability and site rules).
- Single and batch (up to 50 images) 2×/4× upscale jobs; outputs are stored in `~/.imagespider/enhanced/` and inserted into the same `images` index.
- Shared queue history, retry/remove controls, worker heartbeat, health checks, and safe source/output limits.

## Hybrid upscaling backends

Hybrid backend selection is deterministic:

1. **Local AI:** use `realesrgan-ncnn-vulkan` if found on PATH or configured by `IMAGESPIDER_UPSCALER_BIN`.
2. **Remote AI:** if local AI is unavailable or fails, use the configured HTTPS endpoint `IMAGESPIDER_REMOTE_UPSCALER_URL`.
3. **Pillow fallback:** if neither AI backend is configured or available (or both AI attempts fail), perform Lanczos resizing with restrained sharpening. This is conventional enhancement, not AI detail regeneration.

The remote adapter uses a small documented contract to avoid guessing a vendor-specific API: ImageSpider sends the source image bytes as the POST body with `Content-Type: application/octet-stream`, `X-ImageSpider-Scale: 2|4`, and optional `Authorization: Bearer <token>`. The endpoint must be HTTPS and return raw image bytes with an `image/*` Content-Type. Redirects are not followed. Configure the token in the environment, not in source code:

```bash
export IMAGESPIDER_REMOTE_UPSCALER_URL="https://your-provider.example/v1/upscale"
export IMAGESPIDER_REMOTE_UPSCALER_TOKEN="your-secret-token"
```

The remote provider receives the source image only when the hybrid worker actually selects that backend. Review its privacy, retention, and billing terms. A failed local or remote attempt is recorded in the job metadata when hybrid fallback succeeds. AI-generated details can be inaccurate; inspect important results.

The status endpoint `GET /api/upscale/status` reports available backends, preferred backend, and the 4× default. The search page exposes per-image upscale and batch controls. The dashboard includes an Image Intelligence Manager backend summary.

## Automatic start after Android reboot (Termux:Boot)

1. Install the separate **Termux:Boot** Android app from the same trusted distribution channel as Termux.
2. Open Termux:Boot once so Android registers it.
3. From this project directory, run:

```bash
bash install_boot.sh
```

The installer creates `~/.termux/boot/10-imagespider`. On device boot, Termux:Boot launches the existing `start.sh` supervisor in the background, starting the WebUI and upscale worker together. Logs are written to `~/.imagespider/logs/boot.log`; a PID file and running-process check help prevent duplicate launches.

Useful commands:

```bash
./boot_status.sh       # inspect supervisor and worker processes
./stop.sh              # stop the supervisor and its child services
 tail -f ~/.imagespider/logs/boot.log
./uninstall_boot.sh    # disable auto-start only; app and data remain
```

Keep the application in Termux's private home, not `/sdcard`. If startup is unreliable, exempt Termux and Termux:Boot from Android battery optimization/background restrictions. Auto-start cannot override Android's force-stop behavior. The boot launcher does not enable a wake lock by default, to avoid unnecessary battery drain.

## Install on Android Termux

Targeted at Termux on Android ARM64. Grant shared storage access once:

```bash
termux-setup-storage
```

Extract the package into Termux's private home (not `/sdcard`), then:

```bash
cd ImageSpider-Unified
bash install_termux.sh
./start.sh
```

Open `http://127.0.0.1:8765` on the device, then open `/cms` for Model CMS.
The app binds to localhost only. `install_termux.sh` installs the Termux Pillow package and builds `.venv` plus `.venv2` with system-site-package access, keeping native Pillow compatibility. The two-process start script runs the web service and the dedicated image worker together.

On desktop/Linux:

```bash
./install.sh
./start.sh
```

## Preserve existing ImageSpider data

The default remains `~/.imagespider/`. Existing `imagespider.sqlite3`, indexed images, pages, videos, perceptual features, and queued jobs are retained. The application creates missing tables/indexes and adds only compatible schema objects; it does not drop or replace the database. New discovered downloads and upscale outputs are added beneath the same data directory and registered in the existing `images` table.

Before upgrading, stop the old ImageSpider process and back up the database (or use SQLite's online backup API if it must remain running):

```bash
mkdir -p "$HOME/.imagespider/backups"
cp "$HOME/.imagespider/imagespider.sqlite3" \
  "$HOME/.imagespider/backups/imagespider-$(date +%Y%m%d-%H%M%S).sqlite3"
```

No separate Image Intelligence Manager `manager.db` is required by this merged build. The supplied manager package contained only its application scaffold, not an existing user database. Its manager-specific tables are replaced by the canonical ImageSpider index and queue; no user records from a separate manager database were present in the supplied archive to migrate.

An alternate data directory can be selected with `IMAGESPIDER_DATA_DIR`, but keep the default when upgrading your existing installation.

## API

- `GET /api/health` — SQLite quick-check, worker heartbeat, and backend status.
- `GET /api/upscale/status` — hybrid backend availability and default factor.
- `POST /api/upscale` — `{ "image_id": 12, "scale": 4, "engine": "hybrid" }`.
- `POST /api/upscale/batch` — `{ "image_ids": [12, 13], "scale": 4, "engine": "hybrid" }` (1–50 IDs).
- `GET /api/jobs` — persistent shared queue.

Supported factors are 2× and 4×. Inputs are capped at 50 MB and 40 MP; outputs at 100 MP and 200 MB. Jobs run sequentially in `.venv2` to limit memory pressure on mobile hardware. Web-discovered URLs can be indexed without downloading; choose the optional download checkbox if you want permitted discovered images mirrored into the local library before upscaling.

## Verification

```bash
.venv/bin/python -m compileall -q app scripts tests
.venv/bin/python -m pytest -q
node --check app/static/search.js
node --check app/static/cms.js
bash -n install.sh install_termux.sh start.sh install_boot.sh stop.sh boot_status.sh uninstall_boot.sh
```

## Operational limits

- Run one WebUI process and one image worker; the persistent queue assumes one owner per job kind.
- Real-ESRGAN binary/model and Vulkan support vary by Android build. Local AI availability and performance must be checked on the actual device.
- Remote AI requires a provider endpoint implementing the documented raw-image contract. No vendor-specific provider is assumed.
- Hybrid mode falls back to Pillow if no AI backend is available; that fallback is not AI super-resolution.
- Crawler redirect following is disabled; redirecting sources may be skipped. DNS validation reduces SSRF risk, but socket-level DNS pinning is not implemented. Keep the service on localhost and crawl only sites you are authorized to access.
- The supplied environment lacks Flask and package-index access, so full live Flask endpoint and on-device Termux installation tests may not be runnable here. These require validation on the target device.

## Project engineering documentation

See `AGENTS.md`, `.codex/`, and `docs/` for project instructions, architecture,
the applied additive CMS schema, security/privacy rules, implementation status and
deferred milestones. The Model CMS is implemented as described above; built-in
face analysis, Name Intelligence, account recovery/deletion, appeals, chatrooms and
remote deployment remain deferred.


## Model CMS (0.4.4)

The Model CMS is integrated into the existing Flask application and canonical
`~/.imagespider/imagespider.sqlite3` database. Open `http://127.0.0.1:8765/cms`.

### Included CMS capabilities

- First-account administrator bootstrap; optional later registration via
  `IMAGESPIDER_CMS_REGISTRATION=1`.
- Scrypt password hashes, signed sessions, CSRF tokens, login throttling,
  role checks, and administrator account suspension/role changes.
- Private-by-default model profiles and galleries, explicit public/unlisted
  visibility, gallery ordering, and references to existing indexed images/videos.
- Anonymous face-candidate records and review decisions (`accepted_as_cluster`,
  `split`, `merged`, `rejected`, `uncertain`). A grouping decision is not an
  identity decision.
- A separate consent/evidence-based identity-claim workflow. Only an
  administrator can approve or revoke a claim; moderators cannot approve identity.
- Metadata evidence with source/provenance, confidence, reviewer and notes.
- Public profile directory, gallery comments, favorites, user reports,
  moderation queue, moderation actions, and audit history.
- CSV importer for the supplied Termux face-grouper `grouping_report.csv`.
  It links paths to existing indexed media and creates anonymous candidates;
  it never copies or alters original media.

### First setup

1. Start ImageSpider normally so its additive CMS migration runs.
2. Visit `http://127.0.0.1:8765/cms`.
3. Create the first account. That account becomes the administrator.
4. Keep registration disabled unless you intentionally want open account creation.
5. Configure `IMAGESPIDER_CMS_COOKIE_SECURE=1` only when HTTPS is correctly
   terminated in front of the app. Keep the app bound to localhost by default.

Unlisted gallery links are bearer secrets: anyone holding the link can view that gallery. The token is in the URL fragment and is sent in a request header, not the server URL path. Changing visibility away from unlisted revokes it.

The first CMS migration creates a private SQLite online backup under
`~/.imagespider/backups/` before adding CMS tables. It does not drop or replace
existing ImageSpider tables. The CMS session signing key is stored in
`~/.imagespider/cms_session_secret` with owner-only permissions where supported.

### Import local face-grouper output

After indexing the source photos and starting ImageSpider once, optionally install
Termux OpenCV support and create an anonymous grouping report without copying media:

```bash
pkg install opencv python-numpy
python scripts/group_faces_termux.py --report-only --confirm-authorized-media
python scripts/import_face_groups.py \
  "$HOME/storage/shared/Pictures/FaceGroups/grouping_report.csv" \
  --owner-id 1 --confirm-authorized-media
```

Only paths already present in the ImageSpider `images` index are imported.
The bundled grouper uses YuNet/SFace locally and supports `--report-only` so
the importer can reference indexed media without copying it. Face clustering is
approximate and may be wrong; review every candidate. Do not
process media unless you are authorized to do so. This workflow does not
identify people or infer names.

### Privacy and deployment boundaries

The CMS adds authorization to CMS endpoints and keeps profile, gallery,
candidate, evidence and claim records private by default. The legacy ImageSpider
media/index endpoints remain part of the pre-existing local application contract.
Do not expose the Flask development server or the legacy media API to the public
internet. For remote deployment, place the whole application behind TLS,
a production WSGI server, a firewall, and a separately reviewed access policy.
Public gallery visibility is an explicit publication choice; only publish media
you have rights and consent to share.

### CMS environment

- `IMAGESPIDER_CMS_REGISTRATION=1` — allow member self-registration after the
  first administrator is created. Default: disabled.
- `IMAGESPIDER_CMS_COOKIE_SECURE=1` — set Secure on session cookies for HTTPS
  deployments. Default: off for localhost Termux use.
- `IMAGESPIDER_DATA_DIR` — existing canonical data-directory override; unchanged.
