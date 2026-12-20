# Model Manager 1.15.0

For direct upload changes, run `python tests_v1/browser_upload_bulk.py --browser-executable /path/to/chromium` along with the upload selection and recovery scripts.

Keep the public media importer independent of third-party account adapters. The default must ignore previously saved provider credentials. Run `python tests_v1/browser_public_import.py --browser-executable /path/to/chromium` as well as the key-free browser checks.

## Project default for all systems

Every new subsystem and integration must offer a working default without a third-party API key, OAuth token, paid service, bot, vendor application or saved browser session. Keep API connections optional and explicitly selected. A saved integration setting must never silently turn on a provider request for a local workflow. Preserve the local CMS login, access controls, consent and review requirements. Make file imports and bookmarks distinct in the UI. Document what requires network access and test new defaults with provider calls blocked.

See [the key-free guide](KEYLESS.md). Run `python tests_v1/browser_keyless.py --browser-executable /path/to/chromium` as part of browser verification.

Read README.md, docs/ARCHITECTURE_V1.md, docs/SECURITY_V1.md and docs/VERIFICATION.md. Prior release documents are archived under docs/legacy-0.4.4. Run wsgi:app or python -m modelmanager; start.sh delegates to start_v1.sh. Public/private serving uses /api/v1, legacy tools are admin-only, and the old CMS API is superseded. New migrations are additive in the canonical SQLite database; MariaDB is explicit opt-in. Unified face processing is limited to consented known-model references. Do not infer unknown identities.

Verification: python -m pytest -q tests tests_v1; python tests_v1/browser_smoke.py --browser-executable /path/to/chromium; python tests_v1/browser_profile_lookup.py --browser-executable /path/to/chromium; python tests_v1/browser_upload_selection.py --browser-executable /path/to/chromium; python tests_v1/browser_upload_recovery.py --browser-executable /path/to/chromium; python tests_v1/browser_tiktok.py --browser-executable /path/to/chromium; python tests_v1/browser_facebook.py --browser-executable /path/to/chromium; python tests_v1/browser_tiktok_albums.py --browser-executable /path/to/chromium; bash scripts/project_checks.sh.

# ImageSpider project instructions

## Project invariants
- Preserve the canonical data directory `~/.imagespider/` and database `~/.imagespider/imagespider.sqlite3` unless the user explicitly requests a migration.
- Preserve existing crawler, local media index, search, reverse-image similarity, video, queue, and hybrid upscaling behavior.
- Do not drop, replace, or destructively migrate existing tables. New schema changes must be additive, versioned, transactional, and backed up first.
- Keep the WebUI in `.venv` and image worker in `.venv2`; keep memory-intensive work sequential and bounded on Android.
- Bind the WebUI to localhost by default. Any remote exposure requires explicit configuration, authentication, TLS/reverse-proxy guidance, and a threat review.

## Engineering workflow
1. Read `README.md`, `SYSTEM_AUDIT.md`, and the relevant documents in `docs/` before changing architecture or database behavior.
2. Inspect the current implementation; do not assume a specification is implemented.
3. Make the smallest scoped change. Add or update tests with every behavior change.
4. Run compile, unit, JavaScript, shell syntax, migration, and ZIP checks where applicable. Record commands and results; distinguish local checks from on-device tests.
5. Never claim Android/ARM64, Vulkan, provider, or live endpoint validation unless it was performed on the target device/environment.

## Face and identity safety
- Face detection and embedding similarity produce **anonymous candidate clusters**, never verified identities.
- Never infer or assign a real person's name from a face, appearance, or model score. Names must come from user-supplied, documented evidence and explicit human approval.
- Keep identity claims private and pending until reviewed. Preserve provenance, reviewer, timestamps, confidence rationale, and revocation history.
- Do not publish face embeddings or raw biometric templates. Minimize retention; provide deletion/export controls and consent/authorization checks before processing or sharing.
- Metadata is evidence, not proof. Preserve original values and source provenance; conflicting evidence must remain visible.

## Data and security
- Treat crawled pages, filenames, EXIF, URLs, uploaded media, and community content as untrusted input.
- Validate local paths against allowed roots; prevent traversal, symlink escapes, SSRF, unsafe redirects, oversized files, and decompression bombs.
- Hash passwords with a modern password KDF; use secure sessions, CSRF protection, rate limits, and role checks for moderation/admin actions.
- Escape user content and sanitize rendered Markdown/HTML. Log security events without logging passwords, tokens, or biometric vectors.
