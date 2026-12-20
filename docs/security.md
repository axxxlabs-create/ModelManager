> Historical ImageSpider 0.4.4 documentation. See current README.md, ARCHITECTURE_V1.md, SECURITY_V1.md and VERIFICATION.md.

# Security design and deployment boundary

## CMS controls implemented
- Passwords use salted scrypt hashes; plaintext passwords are never stored.
- Session signing key is generated once in the data directory and owner-permissioned.
- Login rotates session/CSRF state; sessions use HttpOnly, SameSite=Lax cookies and
  an eight-hour lifetime. Set `IMAGESPIDER_CMS_COOKIE_SECURE=1` behind HTTPS.
- State-changing CMS API requests require a CSRF header; CMS request bodies are capped.
- Login/registration, comments and reports are rate-limited.
- Roles are checked server-side: members, moderators, administrators. Only admins
  can approve identity claims, manage users and read audit events.
- Last-active-administrator protection prevents accidental lockout.
- User content is escaped in the CMS UI; SQL uses parameterized queries.
- Sensitive actions write minimized audit events without passwords or tokens.
- Unlisted gallery share tokens are random; only their SHA-256 hashes are stored.

## Deployment
The existing Flask development server binds to `127.0.0.1`. Keep it local. Do not
expose it directly to a LAN or the internet. The pre-existing ImageSpider media,
search and local-file routes were not retrofitted with CMS authorization and can
reveal indexed media to a caller who can reach the service.

Remote deployment is therefore not approved by this build. Before remote exposure,
use a production WSGI server behind TLS, firewalling and explicit proxy policy, and
perform an application-wide authorization review of every legacy route.

## Existing and deferred protections
The existing crawler and reverse-search code retains its URL/public-host checks,
timeouts and size limits. This CMS does not implement arbitrary file uploads,
account recovery, chatrooms, or a production reverse-proxy trust configuration.
Do not imply those controls exist. Keep secrets out of source, logs and ZIPs.
