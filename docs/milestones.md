> Historical ImageSpider 0.4.4 documentation. See current README.md, ARCHITECTURE_V1.md, SECURITY_V1.md and VERIFICATION.md.

# Model CMS milestones

## Delivered in 0.4.2 Model CMS
- Additive migration and pre-migration SQLite online backup.
- Authentication, first-admin bootstrap, scrypt passwords, sessions, CSRF, throttling.
- Private profiles, public directory, galleries and unlisted token links.
- Existing indexed media references, comments, favorites and reports.
- Anonymous candidate CRUD/review, split/merge and grouper CSV import.
- Consent/evidence identity claims with adult/public-display confirmation and admin review.
- Metadata evidence, moderation actions, account role/status management and audit events.
- Responsive CMS interface and deployment/privacy documentation.

## Deferred
- Built-in face detector worker and incremental queue scan.
- EXIF/IPTC/XMP extraction, evidence conflict UI and Name Intelligence.
- Account recovery/email delivery, account export/deletion, uploads, activity feed,
  appeals and chatrooms.
- Application-wide authorization of legacy media routes and remote deployment.

Every deferred item requires its own design, migration where applicable, tests,
privacy/security review and Termux validation. Do not enable public community rollout
or remote exposure until the deferred release gates are satisfied.
