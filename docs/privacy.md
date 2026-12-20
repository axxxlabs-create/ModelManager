> Historical ImageSpider 0.4.4 documentation. See current README.md, ARCHITECTURE_V1.md, SECURITY_V1.md and VERIFICATION.md.

# Privacy and data governance

## Defaults
- Model profiles and galleries default to private. Public publishing is explicit.
- Unlisted galleries use an unguessable share token; the database stores only its hash.
- Face candidates and identity claims are private and owner-scoped.
- Similarity is approximate visual grouping evidence only, not proof of identity,
  age, relationship, occupation or any other attribute.
- No automated face-to-name resolution or public face search is implemented.
- Minors are excluded from identity claims and public identity profiles.

## Data minimization
- Gallery items reference existing indexed media; original files are not copied,
  renamed, edited or deleted.
- CMS candidate records store indexed image IDs and optional face-region/similarity
  metadata; no raw embeddings are persisted by the CMS.
- Public profile/gallery responses omit owner IDs, private filesystem paths,
  EXIF location and identity evidence notes.
- Audit records omit passwords, tokens, face vectors and private local paths.

## External providers
The existing optional remote upscaler and reverse-search URL workflows are separate
from CMS identity handling. External providers must remain opt-in; disclose the
destination, data sent, retention and billing before any upload. Do not claim a
provider deletes data without checking its current terms.

## Retention and limitations
The current build does not yet provide full account deletion/export, recovery
emails, retention automation for reports/audit records, or face-embedding storage
and deletion because the CMS does not persist embeddings. Backups may retain
historical database state until their retention policy is applied. Keep the
application local-only and review applicable consent/privacy requirements before
processing other people's media.
