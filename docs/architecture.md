> Historical ImageSpider 0.4.4 documentation. See current README.md, ARCHITECTURE_V1.md, SECURITY_V1.md and VERIFICATION.md.

# Architecture — ImageSpider Unified 0.4.2 Model CMS

## Preserved foundation
The existing Flask app remains the primary runtime. It retains the crawler,
local image/video index, SQLite/FTS search, reverse-image similarity, TikTok
jobs, persistent queue, separate upscale worker and hybrid upscaler. The WebUI
uses `.venv`; image processing uses `.venv2`; both use the canonical
`~/.imagespider/imagespider.sqlite3`.

## CMS component boundary
- `app/cms.py`: additive migration, authentication, session/CSRF policy,
  role authorization, profile/gallery/evidence/candidate/identity/community/
  moderation/audit routes.
- `app/static/cms.html`, `cms.css`, `cms.js`: responsive CMS interface.
- `scripts/import_face_groups.py`: maps a local grouper CSV to existing indexed
  image records and creates anonymous candidate groups.
- `docs/model-cms.md`: route, role, migration and privacy contracts.

The CMS registers a Flask blueprint on the existing app and reuses its SQLite
connection factory. It does not create a parallel database or replace existing
routes. Heavy media work remains outside request handlers.

## Data flow
Existing indexed media → private gallery references and/or anonymous candidate
records → human candidate review → separately submitted consent/evidence claim
→ administrator decision. A candidate review does not establish identity.
Metadata evidence remains a sourced assertion until a reviewer changes its
verification state.

## Trust boundaries
Crawled pages, filenames, URLs, EXIF, user submissions, and CSV imports are
untrusted. Public profiles/galleries are explicit opt-in. Unlisted galleries use
a random bearer token in the URL fragment and a request header; only the token
hash is stored. Keep share URLs confidential.

## Termux constraints
No CUDA, Windows service, systemd, or remote AI is required for the CMS. SQLite
migration/backup is performed by the WebUI process before the worker starts.
Candidate CSV import references existing local media and does not copy originals.

## Deployment limitation
The CMS API has authentication and authorization, but legacy ImageSpider media
and search endpoints predate CMS auth. The complete application must remain
localhost-only until a separate application-wide access-control review and
production WSGI/TLS deployment plan are completed.
