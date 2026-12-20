> Historical ImageSpider 0.4.4 documentation. See current README.md, ARCHITECTURE_V1.md, SECURITY_V1.md and VERIFICATION.md.

# Model CMS

## Route and application boundary

The CMS is registered as a Flask blueprint in `app/cms.py`; it reuses the existing
`app` instance, `conn()` factory, canonical database and indexed `images`/`videos`
tables. The user interface is `/cms`. API routes are namespaced under `/api/cms`.
Existing crawler, search, queue, reverse-search, and upscaling route definitions
are not replaced.

## First-run and authentication

The first registered account becomes administrator. After that, registration is
closed unless `IMAGESPIDER_CMS_REGISTRATION=1`. Passwords use Python's scrypt
KDF with a random per-user salt. Flask's signed session cookie contains only the
user ID, session version, and CSRF token. Login rotates the session and CSRF
token. Login and registration are rate-limited by a one-way hash of the request
address/account bucket. Passwords and tokens are never written to audit records.

The session signing key is generated once in the data directory and permissioned
owner-only where supported. Back up `cms_session_secret` with the database if
you need existing sessions to remain valid after restore; otherwise sessions
will be invalidated. For HTTPS deployments set `IMAGESPIDER_CMS_COOKIE_SECURE=1`.

## Roles

- `member`: own profile, galleries, candidates, claims, evidence, comments, reports.
- `moderator`: member permissions plus report and comment moderation.
- `administrator`: moderator permissions plus account administration, audit access,
  and identity-claim approval/rejection/revocation.

Moderator role does not grant identity approval. Authorization is enforced in
server route decorators, not by UI visibility.

## Privacy model

Profiles and galleries default to `private`. Public profile directory and public
gallery APIs return only deliberately published records; unlisted galleries use
a random one-time share token whose hash is stored in the database and omit owner IDs,
filesystem paths, EXIF location and evidence notes. Gallery items reference
existing ImageSpider media IDs; they do not copy, move, rename, edit or delete
source media.

Candidate groups use opaque `Candidate-...` identifiers. Candidate review means
only that a visual grouping is accepted or rejected. It is not a claim about
identity, age, occupation, relationship or other attributes. No face-to-name
lookup or automatic identity naming exists.

Identity claims are a separate table and workflow. A claim requires a user-supplied proposed label, consent basis, explicit consent
confirmation, adult-subject confirmation backed by documented evidence, and
evidence text. Public identity visibility additionally requires a separate
public-display confirmation. Claims remain pending until an administrator records
a reasoned decision. Revocation is an explicit review decision. A similarity score cannot
satisfy the consent/evidence requirement.

## Migration and backup

On first CMS startup, the application takes an SQLite online backup to
`~/.imagespider/backups/before-cms-v1-<timestamp>.sqlite3`, then applies an
additive, idempotent schema and records its SHA-256 checksum. Existing ImageSpider
tables are not dropped or renamed. Restore should be tested against a copy before
production recovery.

## API surface

- Authentication: `/api/cms/session`, `/register`, `/login`, `/logout`.
- Workspace: `/dashboard`, `/profile`, `/galleries`.
- Gallery items: `/galleries/<id>`, `/galleries/<id>/items`.
- Public content: `/directory`, `/public/<username>`,
  `/public/galleries/<id>`.
- Community: gallery comments, favorites, and reports.
- Face review: `/candidates`, candidate detail and review actions.
- Identity: `/identity-claims` and administrator review action.
- Metadata: `/evidence` and subject evidence retrieval.
- Moderation/admin: report queue, comment moderation, user roles/status, audit.

All state-changing `/api/cms` requests require the session CSRF token in
`X-CSRF-Token` and a declared Content-Length. API request bodies are capped at 16 KiB. POST, PUT, and PATCH require Content-Length; bodyless GET, HEAD, and DELETE requests may omit it. User text is rendered escaped in the UI.

## Known boundaries

This release does not include a built-in detector/embedding worker, account
recovery/email delivery, direct upload of arbitrary media, or public real-world
identity search. Face candidate records can be created from indexed media IDs or
imported from the supplied grouper CSV. The existing standalone grouper is an
optional local analysis tool and must only be used on authorized media.

The legacy ImageSpider media endpoints predate CMS authentication. Keep the
service bound to localhost; do not treat private CMS galleries as a security
boundary for a publicly exposed legacy media API. A remote deployment requires
a full application access-control review before exposure.
