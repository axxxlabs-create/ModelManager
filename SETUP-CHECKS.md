# 1.15.0 verification scope

See [the new verification entry](docs/VERIFICATION.md). The following 1.14.0 checks are historical, not rerun for this build.

---

# Model Manager 1.14.0 release checks

All 1,283 tests passed, including 26 new cases for recursive crawling, along with compilation and JavaScript and shell syntax checks. The five DOM interaction scripts passed. Direct upgrade checks used a 1.10.1 test workspace and preinstalled dependencies. See [verification details](docs/VERIFICATION.md) for commands and the environment limits. The source package uses the same dependencies and catalog schema as 1.13.0.

---

# Model Manager 1.13.0 release checks

All 1,257 tests passed, including 26 new robots cases. Python compilation, JavaScript syntax, Bash syntax, admin control interaction tests and an isolated upgrade from 1.10.1 passed. The CLI and the web settings endpoint persisted changes to the same SQLite catalog. The setting defaults to following robots rules. See [verification details](docs/VERIFICATION.md) for commands and the limits of browser and device testing.

The release checks cover the archive CRC, internal file digests, the installer's embedded archive, `--verify`, the version returned by the app and the included web assets. Existing software dependencies and schema version 3 still apply.

---

# Model Manager 1.12.0 release checks

The full project gate passed **1,231 tests** in 150.41 seconds, Python compilation, JavaScript syntax and shell syntax. The focused photo-source suite passed 38 tests. The actual photo editor and DuckDuckGo scripts passed their DOM interaction checks with simulated responses. See [verification details](docs/VERIFICATION.md) for commands, scope and environment limits.

The invalid previous-folder failure was reproduced. It now reports the missing path and directs the operator to run `full_setup.sh --no-start` without `--from`, so setup can offer existing configurations. The guide uses this chooser and `mm.sh start --auto-port`; it does not assume a particular previous release folder. Existing setup and startup tests cover configuration preservation, occupied-port selection and duplicate launcher prevention.

Release validation checks ZIP CRCs, each internal SHA-256 entry, the installer's embedded ZIP digest, Bash syntax and `--verify`. A smoke check imports the packaged application with an isolated database, checks version 1.12.0, the protected source lookup route and the new UI asset. Runtime environments, databases, downloads and browser binaries are excluded from the source package.

These checks do not establish physical Android operation, rendered phone layout, live publisher availability or live MariaDB behavior. The new feature reads exact local copies and previously saved source pages; it does not identify people in photos.

---

# Model Manager 1.11.0 release checks

The full project checks passed 1,189 tests, compilation, JavaScript syntax and shell syntax. The final DuckDuckGo-specific run passed 60 tests. DOM behavior checks passed against the real scripts. See [verification details](docs/VERIFICATION.md) for commands, environment limits and browser approval rejection.

Package validation checks ZIP CRCs, every internal SHA-256 entry, the self-contained installer's embedded archive hash, Bash syntax and `--verify`. Application code, source docs and tests are packaged; local environments, runtime databases, test downloads and browser binaries are excluded. The installer is intended for private Termux home or a local Linux project folder.

---

# Model Manager 1.10.1 Full verification

Linux x86-64, Python 3.12.16, Pillow 13, SQLite and headless Chromium 158. Synthetic fixtures only.

| Check | Observed result |
| --- | --- |
| Original folder upload | A test selection of 206 entries saved 74, rejected 46 and paused on request 121. The old dialog showed 132 selected. Immediate retry began with a rejected file. |
| Updated browser | A folder of 206 entries with 74 pre-existing records produced 86 new uploads, 74 matches and 46 skipped files. The database held 160 private records. The text report covered all matched and skipped files. |
| HTTP 429 | Tested exact reset delays for all three roles. A synthetic timed response retried the same ID, a repeated limit paused, and closing the dialog during the countdown prevented replay. |
| Project suite | 1,132 tests passed with one AnyIO pytest deprecation warning. Python compilation, JavaScript and Bash syntax passed. All 14 browser scripts passed. |

Run `PYTHON=$(command -v python) bash scripts/project_checks.sh` in the development environment and `python tests_v1/browser_upload_bulk.py --browser-executable /path/to/chromium` to repeat the folder check. The selection browser test explicitly disables matching for its intentional extra copy.

Physical Termux, the user's original media and live MariaDB were outside these tests. Previous results follow.

# Model Manager 1.10.0 Full verification

All new directory tests used fictional profile labels and simulated public HTTP responses. The supplied live directory could not be reached from the build environment. These results establish the local workflow, including error handling. They cannot confirm current Eporner markup, access, or profile counts.

| Check | Observed result |
| --- | --- |
| Project suite | 1,110 passed on Linux x86-64 with Python 3.12.16 and SQLite. One AnyIO deprecation warning. Python compilation and JavaScript and Bash syntax checks passed. |
| Directory tests | 35 parser tests and 9 API tests passed. These cover the exact query and page numbers, MHTML encodings, untrusted links, page and filter changes, blocked sites, sign-in and role checks, concurrent imports and source review. |
| Batch size | Three simulated pages of 500 distinct entries produced 1,500 drafts, 1,500 pending name records and 120 optional archive jobs. The next import created zero additional drafts or jobs. |
| Browser | All 13 browser scripts passed on headless Chromium 158. The new flow checked a failed second page, Chrome file recovery, selection, field review, the worker, profile visibility and rescanning at 320, 390, 768 and 1280 px. |
| Installation | A Linux fresh setup and a side-by-side upgrade from 1.9.0 passed with cached packages. The previous settings, administrator login and private draft survived. Both installed copies imported a sample profile and passed SQLite integrity and foreign key checks. The upgrade snapshot was checked separately. |
| Startup | The installed combined launcher on a custom port returned the expected version and static assets, and its queue worker reported ready. |
| Packaging | ZIP CRC, embedded installer digest, extracted files and the SHA-256 manifest were checked. |

To repeat the project suite, install requirements-dev.txt in a separate test environment and run `PYTHON=$(command -v python) bash scripts/project_checks.sh`. Run `python tests_v1/browser_eporner.py --browser-executable /path/to/chromium` for the new browser workflow.

Physical Android and Termux operation, live MariaDB and remote deployment were outside these checks. Earlier results follow.

# Model Manager 1.9.0 Full verification

Linux x86-64, Python 3.12.16, SQLite and headless Chromium 158. Public responses were simulated. The CMS, worker, database, inbox, admin session and HTML viewer ran locally.

| Check | Result |
| --- | --- |
| `PYTHON=$(which python) bash scripts/project_checks.sh` | 1,066 tests passed with one AnyIO deprecation warning. Python compilation, shell syntax and JavaScript syntax passed. |
| URL routing | 157 offline cases covering the seven requested route patterns, variants, custom rules, validation and unsafe inputs |
| Extraction | 16 cases for structured and visible profile data, name conflicts, inert rendering and complexity limits |
| Receiver and application | 6 Termux CLI tests on Linux and 8 API/worker cases including concurrent duplicate arrivals, removal during retry and role withdrawal |
| Browser | All 12 browser scripts passed. The share workflow covered rules, URL intake, saved HTML, private draft creation, linking to an existing profile and deletion. No unexpected remote requests or active preview content. The new workflow was checked at 320, 390, 768 and 1280 pixels. |
| Installer | Linux fresh setup and side-by-side upgrade from a separate 1.8.0 database passed using locally cached dependencies. The old login, configuration and profile survived, and the pre-migration backups, foreign keys and SQLite integrity were checked. The installed receiver queued a test URL while the server was stopped. |
| Restart | The installed combined launcher served the saved source over loopback after restart and the worker processed a private bookmark. |
| Archive | ZIP CRC, embedded payload digest, extracted checksums and SQLite and MariaDB schema exports checked. |

Run `python tests_v1/browser_shares.py --browser-executable /path/to/chromium` to repeat the new browser flow. Use a separate test directory and the packages in requirements-dev.txt. The Python runtime in the test environment uses a user package directory. For that layout, export PYTHONUSERBASE from `python -m site --user-base` before running subprocess tests with isolated home directories.

The tests do not establish live site availability or complete extraction from every page. Physical Android and Termux, a live MariaDB server and external deployment were not tested. Earlier reports follow.

# Model Manager 1.8.0 Full verification

Checked locally on Linux x86-64 with Python 3.12.16, SQLite, Chromium, Pillow and FFmpeg. The network fixtures used synthetic posts, HTML and direct file responses.

- **879 tests passed** with one AnyIO pytest deprecation warning. Python compilation and Bash and JavaScript syntax checks passed. The suite includes 64 public discovery tests and 51 public queue tests.
- **All 11 browser scripts passed** with 74 reported groups. The public media flow exercised the 23 integration links, filters, role and permission controls, a saved private image, a robots denial, the archive fallback, and layout at 320, 390, 768 and 1280 px.
- The Flask and SQLite tests verified source labels, normalized images, a real generated MP4, scoped duplicate handling, blocked and missing media, withdrawn permissions, inactive credentials and older jobs. A link saved before a file download no longer suppresses that file.
- Fresh setup and a side-by-side 1.7.0 upgrade ran in separate temporary home directories. The upgrade retained a test login, private model and photo, custom data path and port, settings and session key. SQLite integrity, foreign keys and a setup snapshot were checked. Repeating extraction preserved the configuration. The source ZIP and embedded payload were checked against their manifests.

These results cover controlled responses. They cannot establish availability on live websites, support for every profile or gallery, physical Android/Termux behavior, or a live MariaDB deployment.

## Reproduce the application checks

Install the development requirements in an isolated copy. Set the path to Chromium for the local browser scripts.

```bash
PYTHON="$PWD/.venv/bin/python" bash scripts/project_checks.sh
export MM_TEST_CHROMIUM=/path/to/chromium
for test in tests_v1/browser_*.py
do
  .venv/bin/python "$test" || exit 1
done
sha256sum -c --quiet SHA256SUMS.txt
```

Earlier release reports follow.

# Model Manager 1.7.0 Full verification

Linux x86-64 with SQLite. All 764 tests passed with the optional local OpenCV runtime installed. The checks in `scripts/project_checks.sh` also covered compilation, JavaScript parsing and shell syntax. All ten Chromium browser scripts passed using local fixtures.

The tests covered all 23 sources with the provider network paths blocked for uploads, archive imports and bookmarks. Browser checks covered 320, 390 and 1280 px layouts, role visibility, Telegram source labels, Instagram ZIPs, Facebook saved files, TikTok album links and optional connections. The legacy upscaler tests covered local defaults even with a remote endpoint configured.

These checks do not establish live provider access, device-specific Android or Termux compatibility, MariaDB deployment, GPU behavior or accuracy of face comparisons. Historical test reports follow.

# Model Manager 1.6.0 Full verification

Linux x86-64, Python 3.12.16, SQLite, Chromium 158 and OpenCV 4.14.0. All test subjects were synthetic.

- **739 automated tests passed.** The project check also compiled Python and ran Bash and JavaScript syntax checks. The environment reported one deprecation warning in an external AnyIO pytest plugin.
- **63 browser checks passed.** The nine browser scripts cover the prior workflows and five checks for the face service. The latter use simulated vectors and a heartbeat, a real temporary Flask/SQLite app, and 320, 390 and 1440 pixel widths.
- **Live local inference passed.** Setup downloaded and verified both pinned models. The diagnostic enrolled a synthetic pattern through the local test catalog’s web API. A separate daemon checked a resized copy and blank image. The resized copy scored approximately 0.986, the blank image had no score and went to review, and revocation cleared the stored result. The original pattern is a procedural test image, not a photograph. These checks establish integration only. No accuracy or false match rate was measured.
- **Upgrade passed.** A 1.5.1 Full installation with a synthetic login, uploaded image, custom data directory and custom port was upgraded in a separate program directory. The checked SQLite snapshot, account, photo and configuration were present. The service started and stopped independently. One-pass mode left unapproved media untouched.
- **Lifecycle and failure checks** include duplicate starts, stop and restart, stale state recovery, SIGTERM, private log rotation, pause, consent withdrawal, changed enrollments, source digest mismatch and retry. The Termux boot script was checked in a disposable home. No physical Android device, reboot, live MariaDB server or installed systemd unit was tested.

Run from an isolated development copy with the development and optional face dependencies installed. The browser scripts use the absolute Chromium path from `MM_TEST_CHROMIUM`.

```bash
PYTHON=.venv/bin/python bash scripts/project_checks.sh
for script in tests_v1/browser_*.py; do .venv/bin/python "$script" || exit 1; done
bash mm.sh faces test
```

The diagnostic can also run after normal setup, without pytest or Chromium. It uses an isolated temporary database. Older release reports follow.

# Model Manager 1.5.1 Full verification

Tests ran on Linux x86-64 with Python 3.12.16, SQLite, Pillow, FFmpeg and Chromium 158. The input media and profiles were synthetic. Network tests simulated allowed, denied and unavailable policies. No live Facebook profile, original user archive, physical Termux device or MariaDB instance was tested.

| Check | Observed result |
| --- | --- |
| Regression | Both 1.4.0 and 1.5.0 failed 12 of 25 encoding tests. All 25 passed after the change. A valid binary PNG reproduced the earlier warning and empty result. |
| Media | A mixed saved page contained five images using base64, binary, 8bit, quoted-printable and a missing transfer header. A real local Waitress server with a separate worker imported and exported one image using 1.5.0 and all five using 1.5.1. A separate job verified a binary MP4 through FFmpeg. |
| Recovery | Content checks, limited ZIP reading, eligible sources, duplicate handling, private access and deletion of temporary inputs passed. A denied policy stopped the scan before profile access. A simulated temporary error did not bypass the policy. |
| Upgrade | An isolated 1.4.0 configuration with a custom path containing spaces retained the administrator login, session cookie and key, profile, previous image and both failed jobs. The verified SQLite snapshot and the live catalog passed integrity and foreign key checks. Resubmitting the same binary page saved one image. A repeat skipped the duplicate. |
| Project | 674 tests passed including 35 new cases. Python compilation and Bash and JavaScript syntax checks passed. The test environment reported one AnyIO deprecation warning. |
| Browser | 58 checks passed across eight programs. Facebook checks included five viewport widths from 320 to 1200 pixels, blocked scans, earlier failures, a fresh permission check, correct destination, link-only archives, binary imports, a private ZIP export and revoked permissions. |

## Repeat the checks

From an isolated extracted copy with development dependencies and Chromium installed, run the following commands.

```bash
sha256sum -c --quiet SHA256SUMS.txt
PYTHON="$PWD/.venv/bin/python" bash scripts/project_checks.sh
for test in tests_v1/browser_*.py
do
  .venv/bin/python "$test" --browser-executable /path/to/chromium || break
done
```

Earlier results follow.

# Model Manager 1.5.0 Full verification

Checks ran on Linux x86-64 with Python 3.12.16, SQLite, FFmpeg, Pillow and Chromium 158. All TikTok profile, file and API responses were simulated. No live account, device or production database was used.

| Check | Observed result |
| --- | --- |
| Project checks | 639 tests passed, including 175 new tests. Python compilation, JavaScript syntax and Bash syntax passed. The installed AnyIO plugin produced one pytest deprecation warning. |
| Browser workflows | 55 checks passed across eight programs. The seven new album workflows covered model and album entry points, saved selections, public discovery, ZIP, connected links and covers, and a partial download. Layout checks covered 320, 390 and 1280 px. |
| Live-mode simulation | Five pages of 20 links were imported in order. The earlier snapshot remained unchanged. Credential rotation, replacement and clearing were exercised separately. |
| File processing | Synthetic MP4 and image bytes passed through FFmpeg and Pillow. Checks included ordered slides, tracking removal, invalid files, disallowed URLs, missing attachments, staged ZIP cleanup and cancellation. |
| Catalog | Duplicate submissions, concurrent jobs, album changes, lost privileges, missing rights, conflicting assignments, capacity failure and an injected database write failure were exercised. |
| Upgrade | The installer copied a 1.4.0 configuration with a custom path containing spaces, verified a SQLite backup and kept the previous session key, login, model, private album and image. Real Waitress and a separate worker appended three links, skipped all three on repeat and appended two slides. SQLite integrity and foreign keys passed. |

Live TikTok availability, native Termux on Android, MariaDB and third-party account approval remain unverified. See [TikTok album imports](docs/TIKTOK-ALBUMS.md) for the difference between links, covers and media files.

## Reproduce the project and browser checks

In an isolated copy, install the development dependencies and choose your Chromium executable.

```bash
.venv/bin/python -m pip install -r requirements-dev.txt
sha256sum -c --quiet SHA256SUMS.txt
PYTHON="$PWD/.venv/bin/python" bash scripts/project_checks.sh
for test in tests_v1/browser_*.py
do
  .venv/bin/python "$test" --browser-executable /path/to/chromium || break
done
```

Earlier checks follow for reference.

# Model Manager 1.4.0 Full verification

Checks ran on Linux x86-64 with Python 3.12, SQLite, FFmpeg and Chromium 158. Facebook HTTP responses and media were synthetic. No private accounts were used.

| Check | Result |
| --- | --- |
| Project suite | 464 tests passed, including 96 new Facebook tests. One existing AnyIO pytest plugin deprecation warning. Python compilation, JavaScript and shell syntax passed. |
| Browser workflows | 48 checks passed across seven programs, including five new Facebook workflows at widths from 320 to 1200 px. |
| Sources | Tested allowed and denied robots responses, redirects, sign-in requirements, rate limits, responsive media, metadata, discovery limits and expired links with controlled responses. |
| Saved files | Tested a Chromium-generated synthetic Facebook MHTML snapshot, ZIP path and compression restrictions, actual image decoding, video remuxing, duplicate handling and cleanup. |
| Model routing | Confirmed model preselection and search beyond 50 recent entries, private assignment, permission changes, cancellation and denied anonymous access. |
| Export | A browser downloaded a real ZIP with two normalized pictures. A separate streaming test checked multiple chunks, CRC, image decoding and permission changes. |
| Installer upgrade | In an isolated home the installer copied 1.3.1 Full settings, verified a backup and preserved a custom SQLite path with spaces, session key, account, model and private photo. Both virtual environments installed. |
| Combined launcher | Real Waitress and a separate worker imported a three-file ZIP, saved two unique images and returned both in a ZIP. The old photo remained available. SQLite integrity and foreign keys passed. |

Live Facebook downloads, mobile device storage access, native Termux installation and a live MariaDB deployment remain unverified. Public scanning depends on provider policy. See [Facebook bulk download](docs/FACEBOOK.md) for working inputs and limits.

## Reproduce in an isolated copy

Install the development dependencies and use your Chromium executable.

```bash
.venv/bin/python -m pip install -r requirements-dev.txt
sha256sum -c --quiet SHA256SUMS.txt
PYTHON="$PWD/.venv/bin/python" bash scripts/project_checks.sh
for test in browser_smoke browser_dialog_focus browser_profile_lookup browser_upload_selection browser_upload_recovery browser_tiktok browser_facebook
do
  .venv/bin/python "tests_v1/$test.py" --browser-executable /path/to/chromium || break
done
```

The following sections are historical records for earlier releases.

# Verification · Model Manager 1.3.1 Full

December 12, 2026. Linux x86-64, Python 3.12.16, SQLite and Chromium 158.

## Included changes

This is the 1.3.1 application with an additional full-install workflow. The application version remains 1.3.1. This edition adds the setup menu, optional verified OpenCV downloads, private credentials configuration, database snapshots, local diagnostics, a separate legacy-worker launcher, background and boot controls and a regression test for a dialog focus correction. The first control in a dialog receives focus immediately so a delayed callback cannot take the cursor away from a field the user has already selected. The original version failed the new focus regression.

## Results

| Check | Observed |
| --- | --- |
| Original 1.3.1 source | ZIP CRC and 138 internal SHA-256 checks passed. |
| Application and setup tests | 368 passed, including 11 setup tests. One deprecation warning from the AnyIO pytest plugin. |
| Browser programs | 43 passed across six programs. 15 general workflows, 9 profile lookups, 6 upload selections, 7 interruption and recovery tests, 5 TikTok workflows and 1 dialog focus test. |
| Interactive installer | Clean dependency install, both environments, first setup prompt, alternate saved port, hidden test credential, private settings permissions, setup token and real Waitress sign-in passed. |
| Upgrade from 1.3.0 | Isolated custom data path with a space, private configuration, existing login, model, album, four private images, session key and verified backup survived. |
| End-to-end media check | A synthetic JPEG sent twice with one upload ID returned 201 then 200. Only one item was added. Anonymous file access was denied. The worker produced a separate 246 × 106 output from 123 × 53 input. |
| Operations | Started and stopped the actual combined service, checked HTTP health, queue heartbeat, separate legacy worker and duplicate-process guard. Boot entry enable/disable tested in a temporary home. |
| Rerun behavior | Existing matching program reused. Modified program refused without overwriting it. |
| Native package branch | Simulated Termux package-manager calls on Linux only. Real virtual environment creation, Python dependencies, SQLite startup and diagnostics passed in that simulation. |
| Static checks | Python compilation, Bash and JavaScript syntax, and lint checks of the new setup modules passed. |

## Reproduce

In a clean test copy with no production settings, install the development requirements on Linux and use an available Chromium binary.

```bash
.venv/bin/python -m pip install -r requirements-dev.txt
sha256sum -c --quiet SHA256SUMS.txt
PYTHON="$PWD/.venv/bin/python" bash scripts/project_checks.sh
for test in browser_smoke browser_dialog_focus browser_profile_lookup browser_upload_selection browser_upload_recovery browser_tiktok
do
  .venv/bin/python "tests_v1/$test.py" --browser-executable /path/to/chromium || break
done
```

The original release's `docs/VERIFICATION.md` describes earlier baseline tests. No phone was accessed. Actual Android packages, storage grants, reboot behavior, background process retention, provider authorization, live site availability, a running MariaDB installation, GPU/remote image processing, real biometric inference and production deployment remain unverified. Test credentials, generated media and mock network responses were used locally.
