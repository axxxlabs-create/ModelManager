# ImageSpider Unified 0.4.4 Model CMS — integration and release audit

## Integration contract
- Preserve `~/.imagespider/imagespider.sqlite3`, existing ImageSpider tables,
  rows, crawler, search, reverse-search, video support, queue and upscaler.
- Do not create a parallel manager database or replace existing virtual environments.
- WebUI/crawler remains in `.venv`; image worker remains in `.venv2`.
- Default bind remains `127.0.0.1`; default upscaling remains hybrid 4×.

## Integrated CMS
- Existing app registers `app.cms` as a blueprint after the baseline database initializer.
- First CMS startup uses SQLite's online backup API before applying the additive
  version-1 CMS schema. Existing media rows remain in place.
- CMS includes scrypt account authentication, first-admin bootstrap, CSRF,
  rate limits, server-side roles, private profiles/galleries, public directory,
  unlisted bearer-token galleries, indexed media references, candidate review,
  consent/evidence identity claims, metadata evidence, comments, favorites,
  reports, moderation and audit.
- The optional CSV importer maps face-grouper source paths to existing indexed
  media IDs and creates anonymous candidate groups. It never copies originals.

## Preservation and resource controls
- No existing table is dropped or replaced.
- Gallery items reference existing image/video IDs; originals are not mutated.
- Candidate media references point to existing `images` rows; no embeddings are
  persisted by the CMS.
- CMS JSON request bodies are capped; login/registration, candidate creation,
  gallery creation, evidence, comments and reports have rate limits.
- Share tokens are random; only SHA-256 hashes are stored. Tokens are carried in
  URL fragments and request headers, not server URL paths.
- Existing upscaler's HTTPS-only remote configuration, source-root checks,
  output validation and subprocess timeouts remain unchanged.

## Verification performed in the 0.4.3 packaging pass
- Python `compileall`: passed for app, scripts, and tests.
- CMS schema/password/request-policy tests: 4 passed.
- CMS request-body regression in the 0.4.3 pass: bodyless GET/HEAD allowed;
  mutation length checks and the 16 KiB ceiling tested. The 0.4.4 correction
  below additionally permits bodyless DELETE requests.
- JavaScript syntax checks: `cms.js` and `search.js` passed Node.
- Shell syntax checks: all shipped shell scripts passed `bash -n`.
- HTML/JS ID audit: all non-dynamic CMS DOM references resolve; five IDs are
  intentionally created inside the gallery editor at runtime.
- ZIP integrity and checksum manifest: verified after packaging.

## Release blockers / unverified
- Full application regression collection is blocked because Flask is not installed
  in the build container. Installing requirements was attempted, but package-index
  DNS/network access was unavailable. Only the 4 dependency-independent CMS schema
  and request-policy tests are claimed as run in this pass.
- Real Flask test-client, browser, CSRF/session-cookie, and end-to-end route tests
  remain unverified. Install the declared dependencies and run the complete suite.
- No Termux/Android ARM64 runtime was available. Install/upgrade, boot, image worker,
  Vulkan, and large-library memory tests are not claimed as passed.
- Legacy ImageSpider media/search routes remain unauthenticated and remote exposure
  is not approved. Keep the entire application localhost-only.
- Built-in face analysis worker, Name Intelligence, account recovery/deletion/export,
  appeals, chatrooms, and remote deployment remain deferred.
- No Git repository metadata was present in the supplied ZIP; commit/diff cleanliness
  cannot be verified from this archive.

## 0.4.4 follow-up finding
- Fixed the request-size middleware so bodyless DELETE requests are not rejected with HTTP 411. POST, PUT, and PATCH still require Content-Length, and all declared request bodies remain capped at 16 KiB.
- Added regression assertions for POST/PUT/PATCH without Content-Length, DELETE without Content-Length, DELETE with zero bytes, and oversized DELETE payloads.
- Full Flask integration and Android/Termux runtime validation remain blocked by unavailable package-index DNS in this build environment and lack of access to the target device.
