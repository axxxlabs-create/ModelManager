# Model Manager 1.15.0 verification

18 offline Reddit parser and policy tests passed with the real parser, connector and safe HTTP modules; package initialization and database-backed robots setting were stubbed because Flask is unavailable in the build runtime. Full CMS/SQLite, real Chromium, Reddit access, and Termux tests were not executed. The full CMS integration tests are included in tests_v1/test_reddit_jobs.py. Prior release results below are historical.

---

# Model Manager 1.14.0 verification — December 13, 2026

These checks used Linux x86-64, Python 3.12, disposable SQLite catalogs and simulated HTTP responses.

| Check | Observed result |
| --- | --- |
| Full project checks | 1,283 tests passed in 159.73 seconds. Python compilation, JavaScript syntax and Bash syntax passed. |
| Focused crawler tests | 26 passed. The CMS crossed its previous discovery limits with 524 pages and 221 saved records. The legacy crawler visited 1,001 distinct pages, and a separate fixture indexed 147 images and 22 videos. |
| Parser and queue | Over 1,100 links and media on one page, malformed nested video markup, alternate sources, duplicate URLs, loops and expansive page inputs. A standalone queue exercise inserted and popped 125,000 ordered URLs with marks. Peak process RSS measured 41,052 KiB at both 25,000 and 125,000 entries. This measures only the isolated queue process. |
| Stop and recovery | Queued and running cancellation, retry with duplicate detection, early-page persistence, owner checks, revoked permissions, low storage, restricted destinations, robots settings and HTTP 429. |
| UI interaction | All five scripts below passed under jsdom. The CMS and legacy forms supported explicit opt-in, ordinary limits, queue controls and cancellation. Existing robots, model image search and photo source controls also passed. |
| Direct upgrade | The 1.10.1 SQLite test workspace upgraded through the configuration chooser. Login, secret, test profile, data path and port were preserved. The catalog and backup passed integrity and foreign-key checks. The new UI asset loaded. An administrator queued and cancelled an unlimited job, and the CLI and web interface shared the saved robots value. |

The upgrade exercise used preinstalled dependencies. No physical Android device, live publisher, live MariaDB server or rendered phone layout was tested. The environment blocked the browser launch socket. DOM tests cover controls and requests.

Run these checks in the project directory with the development dependencies and a local jsdom installation.

```bash
PYTHON=.venv/bin/python bash scripts/project_checks.sh
.venv/bin/python -m pytest -q tests_v1/test_unlimited_crawl.py tests_v1/test_unlimited_parser.py tests_v1/test_legacy_unlimited.py
export NODE_PATH=/absolute/path/to/test-tools/node_modules
node tests_v1/dom_unlimited.cjs
node tests_v1/dom_legacy_unlimited.cjs
node tests_v1/dom_robots.cjs
node tests_v1/dom_duckduckgo.cjs
node tests_v1/dom_photo_sources.cjs
```

---

# Model Manager 1.13.0 verification — December 13, 2026

Linux x86-64, Python 3.12.16, isolated SQLite catalogs and simulated publishers.

| Check | Observed result |
| --- | --- |
| `PYTHON=.venv/bin/python bash scripts/project_checks.sh` | 1,257 passed in 145.86 seconds. Python compilation, JavaScript and Bash syntax passed. |
| `tests_v1/test_robots_setting.py` | 13 passed, including strict input, admin permissions, CSRF, audit history, CLI persistence, baseline pacing, snapshots and both legacy operating modes. |
| `tests_v1/test_robots_imports.py` | 13 passed, including a separate worker with already queued work, public import with noimageindex, profile lookup, Eporner caching, Facebook retry, TikTok, DuckDuckGo publisher downloads, generic crawl and photo source refresh. |
| UI scripts under jsdom | Four groups passed in `tests_v1/dom_robots.cjs`. Existing DuckDuckGo and photo editor checks passed. |
| Side-by-side upgrade | A 1.10.1 Full SQLite test catalog upgraded directly to 1.13.0 using the configuration chooser. The old login, private profile, session secret, custom path and port survived. The catalog and backup passed integrity and foreign-key checks. Separate CLI processes and the admin endpoint read each other's changes. |

The 26 focused tests are included in the full total. Cases also exercised a disallowed origin, a private or downgraded redirect, a password form, a challenge page, HTTP 403 and 429 responses, and revoked permissions. The worker skipped robots requests in ignore mode, used normal robots behavior after restoration, and kept the built-in request delay. UI tests covered independent saves, unconfirmed changes, duplicate clicks, restoring the default and eligible job recovery.

The upgrade check ran the configuration and initialization steps with preinstalled dependencies. No actual Android package installation was simulated. The browser smoke script includes a save, reload and restore check. It compiled, but the environment blocked a socket needed for Chrome to start. DOM checks do not establish mobile layout. No physical Termux device, live provider behavior or live MariaDB instance was verified.

To repeat the focused checks with the development requirements and jsdom installed in a separate test directory, run

```bash
.venv/bin/python -m pytest -q tests_v1/test_robots_setting.py tests_v1/test_robots_imports.py
NODE_PATH=/absolute/path/to/test-tools/node_modules node tests_v1/dom_robots.cjs
.venv/bin/python tests_v1/browser_smoke.py --browser-executable /path/to/chromium
```

See [Web crawling settings](ROBOTS.md) for the two controls, the scope of the setting and manual retry behavior.

---

# Model Manager 1.12.0 verification — December 13, 2026

This release adds source attribution and exact-copy results inside the photo editor, and clearer recovery for an invalid previous-installation path. Tests ran on Linux x86-64 with Python 3.12.16 and isolated SQLite catalogs. The new fixtures use generated images and synthetic publisher pages.

| Check | Observed result |
| --- | --- |
| `PYTHON=.venv/bin/python bash scripts/project_checks.sh` | **1,231 passed** in 150.41 seconds; Python compilation, JavaScript syntax and shell syntax passed |
| Focused source lookup suite | **38 passed**; these are included in the full test collection |
| Photo editor DOM regression | Passed using the actual application scripts, fixture responses and jsdom |
| DuckDuckGo DOM regression | Passed again after the photo editor changes |
| Missing `--from` directory | Reproduced exit 2 before setup actions; the diagnostic names the missing folder and gives configuration-chooser recovery |
| Database and dependencies | Existing settings/media tables and installed dependencies; no schema change or new runtime package |

The source lookup tests cover management rights, source privacy for visible copies, CSRF, exact SHA-256 matching, deleted/video/different-digest exclusions, the 50-result bound, cached metadata, saved-URL-only requests, source-policy and provider failures, direct images, unsafe links, page challenges and concurrent source/ownership/account changes. A regression verifies long Unicode descriptions and links survive the bounded cache round trip.

The photo DOM test verifies explicit loading, thumbnail-first rows, metadata lists, source attribution labels, escaped text, protected local image URLs, CSRF refreshes, no-source and empty/error/retry states, truncated-result notices, image-only controls, and normal saving after lookup. It checks that unsaved form values survive source requests and that closed or replaced dialogs reject late responses. Both DOM scripts reported no unhandled runtime errors.

## Limits of this verification

DOM checks do not render a browser viewport. Chromium could not start in this workspace because a required Unix-domain socket was denied; automatic approval review rejected the attempted outside-sandbox run because escalated commands are disabled. No browser screenshot, measured mobile layout or physical Android/Termux result is claimed.

Publisher responses were simulated. Live source-page compatibility, live production-path DuckDuckGo downloads, and a running MariaDB server were not verified. The guarded production HTTP transport cannot resolve external hostnames in this workspace. Its restrictions were retained. A provider or publisher can change markup, require sign-in, deny automated requests or omit useful metadata.

The implemented lookup is source attribution, not web-wide reverse-image search or person identification. It uses exact indexed stored-file hashes and the selected image's saved original URL. Source titles, dates and license links remain attributed page information.

## Repeat the new checks

```bash
PYTHON=.venv/bin/python bash scripts/project_checks.sh
.venv/bin/python -m pytest -q tests_v1/test_photo_sources.py
NODE_PATH=/absolute/path/to/test-tools/node_modules node tests_v1/dom_photo_sources.cjs
NODE_PATH=/absolute/path/to/test-tools/node_modules node tests_v1/dom_duckduckgo.cjs
```

Install jsdom only in the separate test-tools directory for the optional DOM checks. It is not an application dependency. See [release checks](../SETUP-CHECKS.md) for packaging and [the photo source guide](PHOTO-SOURCES.md) for usage, bounds and setup recovery.

---

# Model Manager 1.11.0 verification — December 13, 2026

This release extends Model Manager 1.10.1 Full and incorporates the previously delivered Termux sharing repair. Checks ran on Linux x86-64 with Python 3.12.16 and isolated SQLite databases. Fixtures use fictional model names and generated images.

| Check | Observed result |
| --- | --- |
| `PYTHON=.venv/bin/python bash scripts/project_checks.sh` | **1,189 passed** in 140.26 seconds; Python compilation, JavaScript syntax and shell syntax passed |
| Final focused DuckDuckGo suite | **60 passed** in 3.60 seconds; these are feature checks, not 60 additional unique tests |
| Startup, full setup and Termux sharing subset | **36 passed** in 35.44 seconds; includes receiver install/update with `os.link` unavailable |
| Actual UI scripts under jsdom | Four DOM interaction groups passed with controlled responses and no unhandled runtime errors |
| Browser script syntax | Python compilation passed; Chromium execution could not begin |
| Database compatibility | Feature uses existing settings/jobs/media tables; no schema change |

The feature checks exercise token formats, bounded pagination, fixed-host validation, challenge stopping, missing/invalid results, settings persistence, current-name queries, permissions and CSRF, simultaneous starts/retries, private validated downloads, corrupt images, URL/content deduplication, cancellation, partial progress and renamed/reassigned/revoked destinations. Saved media and their progress counts commit together. A retry does not recreate a media item deleted from that same job.

The DOM test loads the actual application scripts and supplies fixture responses. It verifies profile/editor actions, settings persistence, query previews, save-error recovery, keyword limits, unsaved-edit protection, renamed-model previews, permission-reset behavior, loading controls, duplicate suppression and job navigation. Dialog/scroll behavior uses explicit shims. This verifies JavaScript behavior; it does not render the phone layout.

## Environment limitations

An independent, benign request through the workspace's available HTTP proxy returned DuckDuckGo image results. The production `safe_http` client makes direct connections and could not resolve the external hostname in this environment. The provider parser and download pipeline were tested with controlled HTTP responses. Live image downloads through the production transport, physical Android/Termux and a live MariaDB server were not executed.

The installed Chromium wrapper had no browser payload. An official Chrome package was downloaded and extracted for testing, but the environment denied the Unix-domain socket needed to start Chrome. The session approval system rejected an outside-sandbox browser run because escalated commands are disabled. No rendered browser workflow, screenshot or viewport measurement is claimed.

The ready-to-run `tests_v1/browser_duckduckgo.py` exercises the local CMS API, worker and media pipeline with synthetic provider responses, including intended 320/390/1280 px layout checks. Run it in an environment that permits the browser:

```bash
.venv/bin/python tests_v1/browser_duckduckgo.py --browser-executable /path/to/chromium
```

For the optional DOM test, install jsdom in a separate test-tools directory and run:

```bash
NODE_PATH=/absolute/path/to/test-tools/node_modules node tests_v1/dom_duckduckgo.cjs
```

No new application dependency was introduced. See the release checks for package validation and `docs/DUCKDUCKGO.md` for installation, usage, limits and recovery.

---

# Model Manager 1.10.1 verification

See [release checks](../SETUP-CHECKS.md) for the synthetic folder reproduction, API limits and browser tests. The new tests are tests_v1/test_upload_bulk.py, tests_v1/test_image_diagnostics.py and tests_v1/browser_upload_bulk.py.

# Model Manager 1.10.0 verification

See [the release checks](../SETUP-CHECKS.md). The new parser and API checks are in tests_v1/test_eporner_listing.py and tests_v1/test_eporner_api.py. Run the integrated browser workflow with `python tests_v1/browser_eporner.py --browser-executable /path/to/chromium`. All test subjects and HTTP responses are synthetic.

# Model Manager 1.9.0 verification

See the [release check results](../SETUP-CHECKS.md). The new reproducible checks are in tests_v1/test_shared_routes.py, test_shared_extract.py, test_shared_pages.py, test_mm_share.py and browser_shares.py. Test pages use fictional subjects. See [Shared URLs](SHARED_URLS.md) for the workflow and limits.

# Model Manager 1.8.0 verification

See [release checks](../SETUP-CHECKS.md) for the full suite, installation tests and limitations. The new URL import cases are in `tests_v1/test_public_import.py`, `tests_v1/test_public_jobs.py` and `tests_v1/browser_public_import.py`. Browser, worker and storage checks use simulated public sources.

# Model Manager 1.7.0 verification

See [release checks](../SETUP-CHECKS.md). The default-path tests in `tests_v1/test_keyless_sources.py` exercise each source with provider calls blocked. Run `python tests_v1/browser_keyless.py --browser-executable /path/to/chromium` for the corresponding web flows.

# Model Manager 1.6.0 verification

See [release checks](../SETUP-CHECKS.md) for Linux installation, synthetic OpenCV inference and browser coverage. See [automatic checks](FACE_ENGINE.md) for the on-device diagnostic. Older reports follow.

# Model Manager 1.5.1 verification

See [release checks](../SETUP-CHECKS.md) for the saved-page regression, the 1.4.0 upgrade, 674 automated tests and 58 browser checks. For a failed Facebook job see [recovery steps](FACEBOOK.md#recover-a-job-from-an-earlier-release). The older release reports follow.

# Model Manager 1.5.0 verification

[Results and reproduction steps](../SETUP-CHECKS.md) cover 639 tests, 55 browser checks and an isolated upgrade from 1.4.0. [TikTok album imports](TIKTOK-ALBUMS.md) explains sources, limits and alternatives when the public page is unavailable. Live TikTok access, native Termux and MariaDB were not tested.

# Model Manager 1.4.0 verification

[Full results and reproduction steps](../SETUP-CHECKS.md) cover the 464 automated tests, 48 browser checks and the isolated 1.3.1 upgrade. The [Facebook guide](FACEBOOK.md) describes input requirements and provider limits. The following reports cover previous versions.

# Model Manager 1.3.1 verification

The checks ran locally on Linux x86-64 with Python 3.12.16, SQLite,
Waitress 3.0.2, Pillow 13.0.0 and Chromium 158. Test media used synthetic
colors and temporary files. The original images and the physical phone
were unavailable. These results establish how the app handles an
interruption. The cause of the original interruption remains unknown.

## Reproduction and results

- The 1.3.0 client attempted all eleven POSTs after a connection refusal
  on the second request. The new client stopped after that request, kept
  ten files checked and completed only those ten after reconnection.
- The original launcher shut down the web service after a simulated worker
  kill. The new launcher kept a real Waitress session open, accepted a JPEG
  after the worker stopped, and exited on Ctrl+C.
- All 357 tests passed. One AnyIO pytest plugin deprecation warning remains.
  Python compilation, JavaScript syntax and Bash syntax checks passed.
  Coverage includes concurrent retries, owner isolation, conflicts, deleted
  records, permission checks and simulated full storage and memory failures.
- All 42 browser checks passed across the five test programs. The seven
  upload recovery cases cover connection loss, retry, a dropped reply
  after a real database commit, repeated transfer failures, a legacy server,
  a non-JSON HTTP 503 and a local file deleted after selection.
- In a separate-process test on a synthetic 4000 × 3000 RGB JPEG, peak
  resident memory fell from 190,108 to 108,380 KiB. Normalized bytes matched.
  This single Linux measurement is not a prediction for other files or phones.
- An isolated upgrade from 1.3.0 preserved a login, a private model, a photo
  and the session key. Checked dry run, environment link, private configuration,
  refusal to overwrite, original and new manifests, ten mixed-format uploads,
  an idempotent replay after a real server restart, SQLite integrity and foreign
  keys, ZIP extraction and fresh initialization.

No physical Android device, live MariaDB instance or external provider
credentials were used for this release.

## Repeat the project checks

From the project directory with the development requirements and Chromium
installed, use the full path to your Chromium executable.

```bash
PYTHON="$PWD/.venv/bin/python" bash scripts/project_checks.sh
for test in browser_upload_recovery browser_upload_selection browser_smoke browser_profile_lookup browser_tiktok
do
  .venv/bin/python "tests_v1/$test.py" --browser-executable /path/to/chromium
done
sha256sum -c SHA256SUMS.txt
```

---

# Model Manager 1.3.0 verification

Linux x86-64, Python 3.12.16, temporary SQLite databases and Chromium 158.
The baseline was the 1.2.1 release. Its ZIP SHA-256 matched the embedded
updater digest and its internal file checksums passed.

| Test area | Observed result |
| --- | --- |
| Project checks | 342 tests passed. Python compilation and JavaScript and Bash syntax checks passed. The AnyIO plugin issued one deprecation warning. |
| TikTok data | Tested scope filtering, token handling, redaction, pagination, numeric precision, safe links, duplicate media, replacement, rollback, overlapping workers, permission changes, clear and cancellation. |
| TikTok browser | Five workflow groups passed with a running local application, worker, synthetic user and video responses, and generated test covers. Checked widths of 320, 390 and 1280 pixels. |
| Existing workflows | 15 general browser groups, 9 profile lookup groups and 6 upload selection groups passed. |
| Upgrade | Tested the standalone updater against an isolated 1.2.1 installation. Verified dry run, environment links, private configuration, refusal to overwrite and preservation of an administrator login, private model, image and session secret. |
| Database | Confirmed SQLite migration rollback after an injected failure, subsequent recovery, one new backup on upgrade, no extra backup on restart, integrity and foreign keys. MariaDB DDL compiled. |
| Packaging | ZIP integrity, internal file hashes, new installation initialization and embedded ZIP digest checked. |

These are local tests. Live TikTok credentials, provider approvals, a
physical Android or Termux device and a running MariaDB server were
unavailable. The app expects an operator-provided authorized user token.

## Reproduce

Run from the extracted project after installing the development requirements.
Use an installed Chromium executable. The release upgrade check also used
a separate temporary copy of the original release.

```bash
PYTHON="$PWD/.venv/bin/python" bash scripts/project_checks.sh
for test in browser_tiktok browser_smoke browser_profile_lookup browser_upload_selection
do
  .venv/bin/python "tests_v1/$test.py" --browser-executable /path/to/chromium
done
sha256sum -c SHA256SUMS.txt
```

---

# Model Manager 1.2.1 verification

Checked on Linux x86-64 with Python 3.12.16, temporary SQLite databases,
Chromium 158, Playwright and synthetic media. The original 1.2.0 archive and
updater matched the supplied checksums. The old upload screen failed the new
ten-file checklist test.

| Check | Observed result |
| --- | --- |
| Project checks | 281 tests passed. AnyIO emitted one pytest deprecation warning. Python compilation, JavaScript syntax and shell checks passed. |
| Existing browser checks | All 15 application workflows and 9 profile lookup workflows passed. |
| Upload selection | All 6 new browser checks passed. They cover a ten-file list, mixed checkbox state, permission, empty selection, the exact files and model saved, retry after a simulated failure, folder paging, simulated rate limiting, dropping files, replacing files and cancelling. |
| Large folder | Selecting all on page two included all 102 images. A text file was skipped. A simulated HTTP 429 stopped the batch after one request. The user could narrow it to one file and retry. |
| Mixed media | A separate run cleared and selected all 10 PNG images and one MP4. All 11 were saved privately on the chosen model. |
| Layout | The checklist fit 320, 390 and 1100 px browser widths with long filenames. |
| Side-by-side upgrade | A test upgrade from 1.2.0 preserved the account, private profile and image. Checked dry run, environment links, private configuration, existing destination refusal, release hashes, SQLite integrity and foreign keys. |

The browser checks use local fixtures. Folder support depends on the browser
and device picker. Physical Android, Termux installation and live MariaDB
were not tested. There are no new dependencies or database changes.

## Reproduce the project and browser checks

Run from the extracted project after installing the development requirements.
The mixed-media and upgrade checks were separate packaging checks.

```bash
PYTHON="$PWD/.venv/bin/python" bash scripts/project_checks.sh
.venv/bin/python tests_v1/browser_upload_selection.py --browser-executable /path/to/chromium
.venv/bin/python tests_v1/browser_smoke.py --browser-executable /path/to/chromium
.venv/bin/python tests_v1/browser_profile_lookup.py --browser-executable /path/to/chromium
sha256sum -c SHA256SUMS.txt
```

---

# Model Manager 1.2.0 verification

The baseline was Model Manager 1.1.0. The source ZIP and standalone updater
matched their supplied checksums. Checks ran on Linux x86-64 with Python
3.12.16, temporary SQLite databases and Chromium 158.

| Check | Observed result |
| --- | --- |
| Application and legacy regression suite | 281 tests passed, including 75 profile parser and lookup cases. An AnyIO pytest plugin emitted one deprecation warning. |
| Compilation and syntax | Python, JavaScript and Bash checks passed. |
| Existing browser workflows | 15 groups passed, including private model creation, source review and mobile navigation. |
| Model lookup browser workflows | 9 groups passed, including create, edit, manual changes, corrected handles, stale requests, combined pasted pages, undo, private evidence and 390 px layout. |
| Text file on a 360 px viewport | A two-source file loaded on three fresh databases. The chosen weight stayed on the model, both differently formatted birth dates stayed in pending evidence, and the flow issued zero requests to profile sites. |
| Offline updater | 8 installer checks passed. Checked environment links, private configuration, archive integrity, invalid input rejection and refusal to overwrite an existing installation. |
| Data continuity | A sample 1.1.0 login, private model, evidence, image, schema history and session key survived the upgrade. SQLite integrity and foreign key checks passed. |

The provider simulations use controlled responses at the transport boundary.
The file check used supplied excerpts and omitted unrelated comments and
navigation. Results establish parsing and local workflows. Live site
availability, rendered JavaScript, real provider accounts, physical Android
or Termux, MariaDB and public deployments were not verified in this release.

## Reproduce application checks

Install the development requirements and provide the Chromium executable.
The installer tests were run outside the release using a pre-upgrade copy.

```bash
PYTHON="$PWD/.venv/bin/python" bash scripts/project_checks.sh
.venv/bin/python tests_v1/browser_smoke.py --browser-executable /path/to/chromium
.venv/bin/python tests_v1/browser_profile_lookup.py --browser-executable /path/to/chromium
sha256sum -c SHA256SUMS.txt
```

---


# Model Manager 1.1.0 verification

Local validation used Linux x86-64, temporary SQLite databases and fictional
fixtures. The 1.0.1 ZIP served as the baseline. Its SHA-256 was
`b4d11d50ed541c675259a191d32ba6e63590eda0037591628d5e05bb9dfcd65f`.
The 1.0.1 baseline passed all 12 prior launcher tests.

| Check | Result |
| --- | --- |
| Python 3.12.16 | 206 passed. One AnyIO plugin warning about a deprecated pytest alias |
| Python 3.14.10 | 206 passed |
| Compilation, Node and Bash syntax | Passed on both runs |
| Chromium 158 with Playwright | 15 workflow groups passed, including 390 px mobile layout, with zero browser exceptions or HTTP error responses |
| Startup | 17 tests covering real HTTP, occupied ports, abort conditions, lock release and signals |
| Review | Rollback on unauthorized, missing, deleted or already assigned rows. Concurrent assignment and name approval each had exactly one winner |
| Ingestion | Controlled multi-page and API responses. Two name attribution regressions reproduced against 1.0.1 |
| Data continuity | Existing administrator login worked after switching from a sample 1.0.1 workspace. Five private images, an album with four members, a profile, account rows, schema history and session key were preserved. SQLite integrity and foreign key checks passed |
| Comparison workflow | Synthetic scores only. Consent withdrawal, reference removal, job-history filtering and stale review prevention were tested |

The two Python runs exercise the same suite. Browser checks are separate.
The reference comparison tests use stubs. No real face accuracy, live provider
credentials, Android hardware, Termux installation, MariaDB server, GPU,
containers or public deployment were tested for this release.

## Reproduce

After installing development requirements, use the same interpreter for web
dependencies and tests. Provide an installed Chromium executable or let
Playwright choose one.

```bash
PYTHON="$PWD/.venv/bin/python" bash scripts/project_checks.sh
.venv/bin/python tests_v1/browser_smoke.py --browser-executable /path/to/chromium
sha256sum -c SHA256SUMS.txt
```

The project checks print a skip notice for missing pytest or Node. Both were
available during release checks. Historical results follow for context.

---

# Model Manager 1.0.1 verification

## Startup maintenance release — December 11, 2026

The reported Termux traceback was reproduced against 1.0.0 using a real occupied
TCP listener in the build Linux environment. The old command printed a success
URL, initialized a database and then exited with errno 98. The new command
returns a clear conflict error before database initialization, preserves the
occupied listener and does not start a new worker from the combined launcher.

### Checks executed for 1.0.1

| Check | Observed result |
| --- | --- |
| Full application regression suite | **165 passed**, one dependency-plugin deprecation warning; 27.10 seconds |
| Startup regression cases included above | **12 passed**: occupied port, four invalid-port cases, real Waitress HTTP/readiness, existing marker preservation, no worker after failure, alternate-port launch through environment/CLI with both SIGINT and SIGTERM cleanup |
| Regression relevance | The occupied-port regression fails against unpatched 1.0.0 and passes against 1.0.1 |
| Python/JavaScript/shell verification | `scripts/project_checks.sh` passed compilation, shell/JS syntax and the 163-case suite before the final two SIGINT cases were added; the final 165-case suite also passed |
| Standalone updater | Original/replacement SHA-256 payloads checked; dry-run, update, private backups, permissions, idempotence, local-change refusal, symlink refusal, partial update recovery, rollback and interruption handling tested |
| Preservation | Updater touches only four startup/version files; independent application preserved configuration, database-byte and image-byte test sentinels |
| Version/dependencies | Python 3.12.16, Waitress 3.0.2; direct versions remain in requirements-tested.txt |

The separate updater is stdlib-only. It replaces `modelmanager/cli.py`,
`start_v1.sh`, `modelmanager/__init__.py` and `VERSION`; first it verifies original
or already-patched hashes for every file. It saves originals under a private
`startup-hotfix-backups` subdirectory, replaces files atomically, verifies the
written bytes and attempts restoration if interrupted. Customized source is
refused before replacement. No dependency installation or schema change is part
of the hotfix.

Validation ran on Linux with Python 3.12. **Physical Termux/Android and Python
3.14 were not available**, so these results do not claim execution on the phone
in the error report. The UI did not change; browser workflow results below are
from the 1.0.0 release and were not rerun for this startup-only update. Real HTTP
requests in the new tests exercise Waitress itself.

### Reproduce startup checks

```bash
python -m pytest -q tests_v1/test_startup.py
python -m pytest -q tests tests_v1
PYTHON=python bash scripts/project_checks.sh
```

All test databases and subprocesses are isolated. Occupied-port listeners are
kept alive to verify that the fix does not kill or take over another service.

## Earlier 1.0.0 validation

Release validation performed in the build Linux environment with Python 3.12.16. Direct package versions are in requirements-tested.txt. Browser tests use synthetic artwork and fictional profiles; no real accounts or source-site credentials were used.

## Executed results

| Check | Result |
| --- | --- |
| python3 -m pytest -q tests tests_v1 | 153 passed, 0 failed; 18.86 seconds in the final combined run |
| Real Chromium browser smoke | 12 workflow groups passed; 0 browser exceptions and 0 HTTP error responses |
| Python compileall | Passed for app, modelmanager, scripts and both test directories |
| JavaScript and shell syntax | 18 checks passed |
| Original source regressions | All 39 supplied baseline tests included and passing |
| Legacy migration | Original rows, original image bytes and legacy session secret preserved; old administrator password works; repeat import creates no duplicates |
| Media processing | Real Pillow 2x output dimension check; real FFmpeg video remux/upload/range serving; metadata stripping |
| Access control | Bootstrap/roles/CSRF/origin/session revocation, object ownership, public/private bytes, album privacy, consent/rights withdrawal, malformed identifiers |
| Network integrations | Controlled provider-response contract tests, pinned public networking, unsafe URLs, redirects/limits, manual-source behavior |
| Worker recovery | Exclusive claims, expired/renewed leases, cancellation, permission withdrawal, slow jobs, retries and repeat source import |
| Default combined entry point | Anonymous legacy media/tools blocked; admin legacy tool pages work; CMS redirected; old CMS API archived; legacy social default disabled |
| Database schema | SQLite runtime/foreign-key checks and MariaDB-family DDL compilation/export |
| Package | ZIP CRC/integrity and internal SHA-256 manifest verified; secrets, runtime databases, caches and environments excluded |

The one pytest warning is an installed AnyIO plugin referencing a deprecated pytest alias. It is not an application failure.

## Browser workflows

1. One-time administrator setup and dashboard.
2. Model creation and detail page.
3. Upload and private full-image serving.
4. Favorites, likes, ratings, comments and literal XSS payload escaping.
5. Album creation and owned-media picker.
6. Sourced evidence submission and review.
7. All navigation and administration pages.
8. Account display-name update.
9. Theme and registration settings.
10. 390-pixel mobile layout/navigation without horizontal overflow.
11. No JavaScript exceptions or HTTP errors through the tested workflow.
12. Legacy CSRF bridge and delegated retry/remove controls.

## Reproduction

Install requirements-dev.txt, then run:

    python -m pytest -q tests tests_v1
    python -m compileall -q app modelmanager scripts tests tests_v1
    bash scripts/project_checks.sh
    python tests_v1/browser_smoke.py --browser-executable /path/to/chromium

The optional browser script can use Playwright's installed Chromium without the explicit path. It creates a temporary database, random local port and throwaway account. No provider calls occur.

## Not executed in a target environment

- Physical Termux/Android ARM64 installation, phone storage/background process behavior.
- Live MariaDB server and database-user permissions; DDL compilation is not a live integration test.
- Actual Docker builds/containers, nginx/TLS or systemd service deployment on a droplet. Templates were parsed/syntax-checked; no deployment occurred.
- Live Telegram/TikTok/Meta/Pinterest/Tumblr/Google credentials, account permissions, approvals and quotas.
- OpenCV inference with verified YuNet/SFace weights and a consenting enrolled subject; only consent/authorization/revocation pathways are validated.
- Real-ESRGAN/Vulkan or an external AI upscaler.
- Load testing, independent penetration testing and distributed/multi-host deployment.

These limits are stated in the README and integration/operations guides. The package is a runnable integrated source release, not a claim of universally working platform scraping or completed production deployment.
