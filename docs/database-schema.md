> Historical ImageSpider 0.4.4 documentation. See current README.md, ARCHITECTURE_V1.md, SECURITY_V1.md and VERIFICATION.md.

# Database schema — additive CMS migration

The existing media tables remain authoritative: `images`, `pages`, `image_features`,
`videos`, `jobs`, and `service_heartbeats`. The CMS does not create a second media
index or copy original media.

## Migration
- Version table: `cms_schema_migrations(version, applied_at, checksum)`.
- First CMS startup takes an SQLite online backup into `~/.imagespider/backups/`
  before applying version 1.
- The migration uses `CREATE TABLE IF NOT EXISTS` and indexes; it does not drop,
  rename, or replace existing ImageSpider tables.
- `PRAGMA foreign_keys=ON` is enabled by the existing connection factory.

## CMS tables
| Table | Purpose |
|---|---|
| `cms_users` | Accounts, scrypt password hash, role, status, session version |
| `cms_profiles` | Owner-controlled display name, bio and visibility |
| `cms_galleries` | Owner, slug, title, description, visibility, unlisted token hash |
| `cms_gallery_items` | References existing image/video IDs |
| `cms_metadata_evidence` | Provenance, confidence, verification, reviewer and notes |
| `cms_face_candidates` | Opaque anonymous candidate code and review state |
| `cms_face_candidate_media` | Existing indexed image references and optional region/similarity |
| `cms_candidate_reviews` | Attributed candidate review decisions and rationale |
| `cms_identity_claims` | Proposed label, consent/adult/public-display attestations, evidence and state |
| `cms_identity_reviews` | Administrator approval/rejection/revocation history |
| `cms_comments` | Gallery comments and moderation state |
| `cms_favorites` | Unique user favorites for public profiles/galleries |
| `cms_reports` | User reports and moderator resolution |
| `cms_moderation_actions` | Reasoned moderation actions |
| `cms_audit_events` | Actor, action, target and minimized structured metadata |
| `cms_auth_limits` | Hashed rate-limit buckets and lockout windows |

## Integrity
- Foreign keys connect CMS ownership/review records to accounts and candidate media to `images`.
- Gallery media references are validated against `images` or `videos` in application code because SQLite cannot express the polymorphic media reference as one FK.
- Candidate codes are opaque; no names are generated from face data.
- Identity approval is a separate administrator-only operation.
- Unlisted gallery tokens are random and only their SHA-256 hashes are stored.
- Audit records exclude passwords, session tokens, face embeddings and private filesystem paths.

## Backup and recovery
Back up both the SQLite database and `cms_session_secret` if session continuity is
required. Restoring without the secret safely invalidates existing sessions.
Restore must be tested against a copy before production recovery.
