> Historical ImageSpider 0.4.4 documentation. See current README.md, ARCHITECTURE_V1.md, SECURITY_V1.md and VERIFICATION.md.

# Requirements and implementation status — 0.4.2 Model CMS

## Preserved ImageSpider capabilities
- Existing crawler, local image/video indexing, search/FTS, reverse-image similarity, queues, TikTok job support, and hybrid upscaling remain in the existing application.
- The canonical database remains `~/.imagespider/imagespider.sqlite3`; CMS changes are additive.
- Termux remains the target local-first environment; external upscaling is opt-in and HTTPS-only.

## Implemented CMS capabilities
- First-account administrator bootstrap; optional member self-registration.
- Password hashing, signed sessions, CSRF checks, login throttling, and server-side role enforcement.
- Private-by-default model profiles and galleries; public and token-shared unlisted galleries.
- Existing indexed image/video references; gallery operations never duplicate or mutate originals.
- Anonymous face-candidate records with review, split, merge, reject, and uncertain states.
- Separate consent/evidence identity claims, adult-subject attestation, public-display consent, administrator approval and revocation.
- Metadata evidence with provenance, confidence, verification state, reviewer and notes.
- Public profile directory, gallery comments, favorites, reports, moderation queue/actions, user role/status management, and audit records.
- Additive schema migration with SQLite online backup; CSV importer for local face-grouper reports.

## Deferred / not implemented
- Built-in face detector/embedding worker, incremental scanning, pause/resume and automatic candidate generation.
- EXIF/IPTC/XMP ingestion pipeline, conflict-resolution UI, Name Intelligence segments and generated labels.
- Account recovery/email delivery, user account deletion/export, avatar uploads, direct media uploads, activity feed, appeals and chatrooms.
- Production remote deployment and internet-facing access control. The existing media endpoints predate CMS authentication and must remain localhost-only until separately secured.

## Acceptance and privacy rules
- Face grouping is an organizational aid only. It must never identify a person or infer a name.
- Candidate IDs are anonymous. Similarity is not identity evidence.
- Identity claims require user-submitted consent/evidence, adult-subject confirmation and administrator review. Public identity display requires separate confirmation.
- Minors must not be processed for identity claims or profiles.
- Private profiles, galleries, candidates, claims and evidence are not listed publicly.
- External uploads remain opt-in and must disclose the receiving provider.
