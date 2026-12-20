## Unlimited crawl in 1.14.0

The administrator opts in per job. The CMS requires explicit authorization and a regular public website seed, checks page origins and redirects, and revalidates cancellation, lease, active permissions and the original destination owner when committing each item. The legacy crawler stays on the starting hostname for page traversal. File hosts are checked separately. An unbounded set of unique URLs can occupy a worker, consume bandwidth and fill storage. Use the job queue to cancel. Request pacing, individual size limits, disk checks and the separately configured robots choice still apply.

## Crawl settings in 1.13.0

The [Ignore robots option](ROBOTS.md) is off by default. Changes require an authenticated administrator with CSRF protection or local access to the installed CLI. Individual job fields have no effect on the setting. Each change is recorded in the activity log. In the following sections, robots checks describe the default mode.

Ignore mode skips robots.txt and its site-specified delay, plus the public importer's noimageindex check. Existing public-address validation, redirect checks, built-in pacing, size limits, login and challenge handling, cooldowns, job authorization and media permissions remain active.

## Photo source information in 1.12.0

The photo editor's source lookup requires permission to manage the selected image. Exact-copy results use the indexed full-file SHA-256 and the existing visibility rules; a public copy does not reveal its manager-only original source URL. Image previews use protected local endpoints. The lookup does not upload photos, compare faces, infer identities, or assign model profiles.

Loading source-page information is an explicit, CSRF-protected action. It accepts only an empty JSON object and requests the URL already saved for that photo through the existing public-address and source-policy checks. HTML/image responses are bounded to 1 MiB, and refreshes are limited to twelve per account per hour. Login or access challenges stop the request. Page text is escaped in the UI, URL fields are validated, and raw HTML is not retained by this feature.

The request releases the catalog transaction before accessing the source. Before caching, it rechecks the active account/session, management permission and the photo's source/file state. Cache entries are capped at 64 KiB and bound to the saved source URL and image digest. Invalid or stale cache entries are hidden. Published metadata remains attributed to its page; it is not verified image identity, ownership or licensing evidence. Loading the panel does not overwrite unsaved editor fields.

## DuckDuckGo searches in 1.11.0

Settings, start and retry actions require the existing CMS session, role/ownership checks and CSRF protection. A completed settings form alone does not download images. Search requests need explicit permission to store the selected material. Each model can have one active search; each actor can have four active searches and up to 12 starts per hour.

DuckDuckGo search requests use its public browser endpoint without account credentials, a saved browser session or challenge solving. This is an unofficial interface, not a supported public API. Image downloads keep the existing source-host robots checks, DNS pinning, redirect checks, byte caps and image decoding. No automatic face identification or biometric enrollment is triggered. Settings are management-only; new media remain private for review. A provider challenge or refusal stops the search and starts a shared cooldown.

## Folder uploads in 1.10.1

Administrators have a per-account quota of 240 direct upload attempts per minute. Other accounts keep 120 per hour. All submitted files are subject to server validation and authorization. The browser can reject obvious text and HTML before sending a file. Existing file checks are scoped to the uploader and never change permissions. Keep downloaded reports private because they include relative file names.

## Directory preview in 1.10.0

Access requires an administrator and mutations require CSRF. The public scanner builds its own HTTPS URLs, checks the destination and filters on redirects, uses the existing public IP checks and respects robots rules. Offline scans parse the supplied file only. The server signs each preview row for the current login for two hours. No source page is persisted in a directory preview. Optional profile captures are separate online requests that retain original HTML under Shared URLs. Display labels remain pending and the filters are never used as individual facts.

## Saved HTML in 1.9.0

All archive reads and writes require an active administrator. Treat even local HTML as untrusted. Use the JSON-only source endpoint and textContent. The preview constructs a restricted document and displays it inside a sandbox with network access disabled. Keep database backups private. Original bytes can contain unrelated information. Removing an archive does not purge evidence, copies or backups. A Termux receiver accepts shared links from local applications under an explicitly configured administrator. See [receiver authorization](TERMUX_SHARE.md).

## Public downloads in 1.8.0

Use only public sources you have permission to archive. Source URLs persist in private jobs. Keep tokens and temporary access links out of imports. The downloader validates public destinations and redirects, honors robots and fetches no browser sessions. It retains page provenance and treats discovered file URLs as temporary inputs. Captions are untrusted source data. Review source claims before adopting any names or publishing content. A crash or cancellation can leave unreferenced normalized media files on disk.

The seven account connectors are disabled by default, even if the old installation saved credentials. The standard importers ignore provider tokens. To use the separate administrator tools, an operator must explicitly set `MM_ENABLE_PROVIDER_APIS=1` in the private environment for both web and worker processes and restart them. Leave it unset or at `0` for API-free use.

## Local sources in 1.7.0

Local import actions have no dependency on provider tokens. Keep the CMS session, permission confirmation and CSRF checks. Treat a chosen platform as a label only. A private job stages a single file under the data directory. The worker rechecks assignment rights, reads embedded bytes without requesting external resources and validates media before saving. Cleanup removes the staged file on completion or cancellation. Keep private exports out of shared storage and backups where possible.

Configured provider APIs require an explicit administrator action. Verify already queued jobs before enabling a worker on upgraded installations. Legacy Search requires an explicit choice for each new hybrid job.

## Local processing in 1.6.0

The [face service](FACE_ENGINE.md) requires explicit activation. Image and profile opt-in, rights, active owners and a current enrollment are required. Vectors exist only during computation. Scores and audit events are private database records. Protect the operator account, model weights and backups. Changing comparison permissions and pausing checks are distinct operations.

## TikTok album imports in 1.5.0

Only a model owner with the model role or an administrator can use the [album importer](TIKTOK-ALBUMS.md). Saved and connected account sources are restricted to administrators. A model manager can see private media assigned to that model. Verify the destination before confirming. A profile or post link is source information, never proof of identity.

The private tiktok-inbox contains temporary ZIP files. The worker removes them after completion, cancellation or failure. It periodically checks for abandoned uploads. Temporary normalized media can be present under managed-media during a job. Exclude temporary inputs from shared archives. As with uploads, never remove a hashed file without checking all database references.

## Facebook imports in 1.4.0

[Facebook jobs](FACEBOOK.md) require a managed model and authorization. Credentials and browser cookies are excluded. The worker checks public network destinations and crawl policy, validates content and keeps imports private. Temporary archives and direct links may contain sensitive information. Keep the data directory private and exclude the temporary facebook-inbox directory from routine archives when possible. A downloaded result ZIP is a separate copy under the recipient's control.

# Security and retention

Passwords use salted scrypt. Requests check active status/session versions; login
rotates sessions. Every mutation needs CSRF; cross-origin mutations are denied.
Administrator setup requires a private one-time token or local CLI access.
Registration cannot request the administrator role.

Ownership applies to metadata and file bytes. Albums cannot override media
privacy. Imports stay private, sourced facts stay pending, and publication needs
rights/consent. Revocation removes public access and biometric enrollment.

Requests, uploads, pixel counts and codec execution are bounded. Crawls are finite by default. Network requests pin
validated public IPs, recheck redirects, restrict credential hosts, and ignore
ambient proxy/cookie/netrc credentials. Telegram references contain no bot token.
Images are decoded without EXIF; SVG/HTML previews are rejected. Video container
signatures and file-only FFmpeg protocols prevent playlist-based local file reads.
User filenames never select storage destinations.

The UI escapes text and uses CSP/framing/MIME protections. Legacy filesystem and
crawler endpoints are administrator-only. The old CMS API is archived rather than
mixing incompatible authentication. Queue claims/renewals/finalization are atomic
and constrained by ownership, lease and cancellation.

Editor lookups require an administrator or model role and a valid CSRF token.
The server allows 24 public previews per editor per five minutes and 30
per site per client address per minute. Pasted text is limited to 60 previews
per editor per five minutes. Network lookups use a 256 KiB robots limit and
2 MiB profile limit. They carry no user cookies or API credentials.
Changing the name invalidates previous suggestions in the UI. The model
save verifies source signatures, but all selected evidence is still subject
to human review. Anyone authorized to view the published profile can see
fields deliberately added to that profile.

## Deployment and operation

Use localhost until a controlled HTTPS proxy is configured. Set secure cookies
for HTTPS. `MM_TRUST_PROXY=1` trusts one hop: isolate that listener from untrusted
clients and never expose it directly. Do not run the service as root. Provider
collection is admin-only because tokens belong to the installation.

Legacy browsing has broad authority within home/data/Android roots. Configure
`MM_LEGACY_MEDIA_ROOTS` and service permissions on servers. Use one legacy
web/upscale worker per SQLite directory. Optional legacy remote upscaling can
send image bytes to the configured provider; new CMS enhancement is local Pillow.

## TikTok data

Only administrators can inspect or delete saved TikTok snapshots. The
[credential guide](TIKTOK.md) describes the separate 0600 plaintext token
file. Protect it in full-directory backups. Database-only backups contain
profile and video records. Removing the local token, removing snapshots and
revoking the provider grant are separate operations.

## Deletion and recovery

Media deletion is a catalog soft-delete with immediate API removal. It removes
album/enrollment references but retains storage blobs. Model deletion archives
the bio/hides media. Account deletion revokes sessions, disables login, removes
reactions, redacts comments and hides related content.

Audit history, original legacy rows, blobs and backups are not automatically
erased. Operators must define physical retention. Do not delete a shared hashed
file without checking remaining references. Original legacy files are never
deleted by this application.

Back up database, managed-media, mm_session_secret and referenced legacy files.
SQLite online backup includes committed WAL data; make raw file copies only with
services stopped. Use the MariaDB dump procedure for that backend. Restore into
an isolated copy and verify integrity/sample media before use.

Executed API/media/migration/network/queue/browser tests are documented separately.
There is no independent penetration-test, provider approval, load certification,
biometric-accuracy, physical Android or droplet-deployment assurance claim.
