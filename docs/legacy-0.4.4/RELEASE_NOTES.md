# ImageSpider Unified 0.4.2 Model CMS — Release Notes

## Delivered
- Integrated Model CMS into the existing ImageSpider Flask app and canonical SQLite database.
- First-account administrator setup, optional member registration, password change, signed sessions, CSRF, rate limits, role management and session revocation.
- Private-by-default profiles; public directory; private/public/unlisted galleries; unlisted bearer-token links.
- Existing image/video index references, gallery item management, comments, favorites and reports.
- Anonymous face candidates with review, split, merge and rejection states.
- Bundled memory-conscious Termux YuNet/SFace grouper with report-only output; importer maps CSV paths to indexed media without copying originals.
- Consent/evidence identity claims, adult-subject confirmation, separate public-display confirmation, and independent administrator approval.
- Metadata evidence, reviewer decisions, moderation and audit records.
- Responsive Model CMS UI, docs, additive SQLite migration and pre-migration backup.

## Upgrade
1. Stop the existing ImageSpider processes.
2. Back up the current database and session key: `bash scripts/backup_database.sh`.
3. Extract this package into the existing project directory without deleting `~/.imagespider/`.
4. Run the appropriate installer if dependencies need updating.
5. Start with `./start.sh`. The first CMS startup backs up the database before applying the CMS migration.
6. Open `http://127.0.0.1:8765/cms` and create the first administrator account.

Do not expose the development server or legacy media/search endpoints outside localhost.

## Verification
- 38 regression tests passed using a minimal Flask/Werkzeug import shim because those packages are unavailable in the build container.
- CMS schema/password tests passed.
- SQLite migration/restart, foreign keys, source-row preservation and backup were smoke-tested.
- Route-handler smoke tests used real temporary SQLite with a lightweight Flask boundary shim.
- CSV importer, JavaScript syntax, Python compilation, HTML parsing, Bash syntax and local Markdown links passed.
- A real Flask test-client/browser test and target-device Termux installation remain unverified.

## Deferred
Built-in detector/embedding worker, Name Intelligence, account recovery/deletion/export, email delivery, activity feed, appeals, chatrooms and remote deployment remain out of scope. Legacy ImageSpider media endpoints remain unauthenticated; keep the full app local-only.


## 0.4.3 validation correction
The CMS API middleware now applies the missing-Content-Length check only to state-changing requests. Bodyless reads are allowed; POST, PUT, and PATCH require a declared length, while DELETE may be bodyless. All declared API payloads remain capped at 16 KiB.

## 0.4.4 validation correction
A further request-boundary audit found that bodyless DELETE requests could be rejected by the CMS content-length guard. DELETE requests now permit an absent or zero-length body; any declared body remains subject to the 16 KiB limit. POST, PUT, and PATCH continue to require Content-Length.
