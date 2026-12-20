> Historical ImageSpider 0.4.4 documentation. See current README.md, ARCHITECTURE_V1.md, SECURITY_V1.md and VERIFICATION.md.

# Profiles, galleries, community, and moderation

## Implemented accounts and profiles
The first CMS account becomes administrator. Registration after that is closed
unless `IMAGESPIDER_CMS_REGISTRATION=1`. Passwords use scrypt hashes; sessions
are signed, CSRF-protected, time-limited and revocable by session-version changes.
Profiles are private by default and expose only display name/bio when the owner
sets visibility to public.

Account recovery, email verification/delivery, account deletion and export are
not implemented.

## Implemented galleries
Galleries support private, unlisted and public visibility. Unlisted galleries
use a random share token; only its SHA-256 hash is stored. Treat the share URL
as a bearer secret. Gallery items reference existing indexed images/videos and
never duplicate or modify originals. CMS endpoints enforce owner/admin access.
Legacy media endpoints remain local-only and are not protected by CMS auth.

## Implemented community interactions
Authenticated users can comment on accessible galleries, favorite public profiles
and galleries, and submit reports. Comment and report submissions are rate-limited.
Moderation actions include hide, restore and delete for comments, and reasoned
report resolution/dismissal. Moderator and administrator actions are audited.

## Deferred community controls
Activity feeds, block/mute, appeals/reversal workflow, chatrooms, email notifications,
and emergency disable switch are not implemented. Do not describe the current
release as a complete public community platform.

## Roles
- `member`: own profile, galleries, candidates, evidence, claims, comments, favorites and reports.
- `moderator`: member permissions plus report and comment moderation.
- `administrator`: moderator permissions plus identity-claim review, user management and audit access.

Moderators cannot approve identity claims. Every protected action is authorized
server-side; hiding a UI control is not an authorization mechanism.
