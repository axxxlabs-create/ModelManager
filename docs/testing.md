> Historical ImageSpider 0.4.4 documentation. See current README.md, ARCHITECTURE_V1.md, SECURITY_V1.md and VERIFICATION.md.

# Testing and release checklist

## Automated checks performed for this package
- Python compileall for app, scripts and tests.
- CMS schema and password tests.
- Existing ImageSpider regression suite (38 passed) using the project's documented
  minimal Flask import shim because Flask is not installed in the build container.
  This verifies Python helpers/database behavior but is not a real Flask request test.
- CMS migration initialized against a temporary SQLite database; one pre-migration
  backup was created, all CMS tables registered, and `PRAGMA foreign_key_check` passed.
- `node --check app/static/cms.js`.
- Bash syntax checks for install/start/stop/boot scripts.
- ZIP integrity and SHA-256 manifest checks.

## Required before release on Termux
- Install actual dependencies into `.venv` using `requirements-web.txt`.
- Run the app and verify `/cms`, first-admin registration, login/logout, CSRF rejection,
  profile privacy, public/unlisted/private gallery access, media item references,
  candidate split/merge/reject, identity approval/revocation, reports and moderation.
- Verify backup/restore using a copy of a representative existing database.
- Confirm `.venv` and `.venv2` remain separate and existing workers start correctly.
- Test with a large local library and the target Android ARM64 device.
- Confirm the legacy media API is not exposed beyond localhost.
- Re-run all tests after any repair and inspect Git/release cleanliness.

## Known verification limits
This build container has no Flask or Werkzeug installation, no Termux/Android runtime,
and no production database. No real browser/Flask test client, ARM64 install, reboot,
Vulkan, remote provider, or production exposure test is claimed as passed.
