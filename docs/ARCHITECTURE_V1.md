## Recursive discovery in 1.14.0

The administrator's per-job boolean selects either the original finite path or the streaming worker in `modelmanager/website_crawl.py`. The CMS worker walks same-origin pages breadth first and imports each page through `jobs.import_result`. Only the first 50 media IDs and 10 warnings go in the result preview. The stored counters cover the job. A media transaction rechecks the lease, actor and selected model owner and writes the new saved count atomically. Duplicate keys include the destination.

Both recursive crawlers use `CrawlQueue` for unlimited jobs. SQLite holds page order, depth, URL uniqueness and per-purpose digests. On Linux and Termux an unlinked, open private temporary file lives for the crawl. The queue is disposable. A retry starts over from the seed. See [Unlimited website crawling](UNLIMITED-CRAWL.md).

## Workspace crawl setting in 1.13.0

The signed-in admin settings endpoint and local CLI share `modelmanager.robots`. The `ignore_robots` key in `mm_settings` is enabled only by the stored string `true`. Each Flask request and worker job gets a short database read on first use. The resulting boolean lives on that application context. The legacy background thread takes its own snapshot per crawl. Standalone ImageSpider can read an existing setting from the same SQLite catalog.

The policy lookup precedes the per-host robots cache so turning ignore mode on or off works with persistent readers. The ignore choice never populates the site cache. Request pacing continues in both modes. See [Web crawling](ROBOTS.md) for scope and the default behavior described in prior release notes.

## Photo sources in 1.12.0

The `photo_sources` blueprint serves management-only source information under `/api/v1/media/<id>/source-lookup`. GET performs an indexed SHA-256 query with the existing media visibility filter and returns bounded exact-copy results with local protected thumbnails. POST `/refresh` fetches only the image's saved public original URL through the guarded source client, outside a catalog transaction, then locks/rechecks the image and actor before caching limited page metadata in `mm_settings`. Cache validity binds source URL and digest. No schema migration is required.

## DuckDuckGo image searches in 1.11.0

The manager-only blueprint `modelmanager.duckduckgo_jobs` exposes settings and enqueue actions beneath `/api/v1/models/<id>/duckduckgo`. Settings use an existing private `mm_settings` row per model. A model-row write serializes settings/start/retry checks. No schema change is required.

The queue snapshots the current model name, owner and search settings. `Context.check` verifies the actor, destination, name and lease before work and during commits. The public browser-search adapter in `duckduckgo_images` obtains a temporary token and follows a bounded, same-host image cursor. Tokens and raw image download addresses are kept in memory. Original publisher URLs and search phrases are retained with private, unreviewed media. Downloads reuse the existing public media client and validated image storage.

## Folder uploads in 1.10.1

Direct uploads use the existing authenticated multipart endpoint and the same upload IDs. A 429 returns a Retry-After header and an integer retry_after field in seconds. The browser waits once per file per submission when the delay is usable. The wait is separate from transport recovery. File rejections with status 413, 415 or 422 leave the pending list and appear in a local report. Manual pause stops before starting the next request.

The optional field skip_existing=1 enables a second check after validation and upload ID handling. A matching active record returns HTTP 200 with already_saved=true. The existing uploader, destination, platform, kind, normalized digest, storage path, storage rights and comparison permission must agree. This check helps sequential re-selection. Concurrent uploads with different IDs can still both save. See [folder uploads](UPLOADS.md).

## Eporner directory in 1.10.0

An administrator reads the three preset addresses from GET /api/v1/admin/eporner. POST /scan under that path accepts a number from 1 to 3 with rights_confirmed set to true, or a multipart file with the same page number and rights_confirmed=1. Each preview row has a time-limited signature bound to the login. POST /import accepts tokens, confirmed=true and optional capture=true. A serialized write rechecks administrator access and the normalized URL index. The transaction records private drafts with a stable unique slug, pending evidence and audit entries. The shared-page queue can add model-bound review jobs. A draft can be created even when the hourly archive quota is exhausted. No schema change is required. See [the workflow](EPORNER.md).

## Shared URLs in 1.9.0

The [inbox](SHARED_URLS.md) and the local Termux command share one ingestion function. Every submission uses an active administrator, an ordered routing decision and a durable job. Custom routes live in the share_routes setting. Migration 3 adds mm_shared_pages. Source bytes and extracted JSON are deferred columns. A queue entry for a saved page starts with its uploaded bytes. A live capture uses the existing bounded HTTP and robots client. Completion rechecks the lease and administrator before committing extracted data, original bytes and job success together.

The administrator endpoint is /api/v1/admin/shares. GET lists entries. POST takes url, rights_confirmed and an optional action or a multipart HTML file. POST /match previews routes offline. GET and PUT /routes read or replace the ordered list. GET /<id> shows details, /<id>/source and /<id>/markup return JSON strings in content. POST /<id>/apply links one reviewed snapshot. DELETE /<id> removes the capture. The original CMS session and CSRF protections apply.

## Public media in 1.8.0

The [URL import contract](INTEGRATIONS.md#public-media-jobs) uses existing import jobs. The browser selects `public_media`. Explicit download requests from earlier clients on recognized sites also use this path. Metadata-only clients retain their prior behavior. A job-local session shares robots checks, pacing and a byte budget between page discovery and candidate downloads. Direct file imports go through the same media validation. Access, consent and the model owner are checked again in the commit transaction. An owner, source, destination and normalized content digest form the new media key. No schema migration is needed.

The seven account connectors are disabled by default, even if the old installation saved credentials. The standard importers ignore provider tokens. To use the separate administrator tools, an operator must explicitly set `MM_ENABLE_PROVIDER_APIS=1` in the private environment for both web and worker processes and restart them. Leave it unset or at `0` for API-free use.

## Default integration paths in 1.7.0

The web and Termux menus share `connectors.registry()`. Use `default_mode`, `requires_credentials`, `keyless_actions` and `keyless_description` for normal use. The older `mode` and `configured` describe the specialized adapter. `api_status`, `api_configured` and `api_requires_credentials` refer only to an optional connection. API collection is a separate administrator action.

In the signed-in local CMS, POST `/api/v1/imports/archive` accepts multipart `platform`, `file` and `rights_confirmed=1` with optional `model_id`, `kind` and `limit`. The queue reads the staged file through the bounded archive reader and sends each item through normal managed-media validation. Set `source_platform` on direct uploads. Use `mode=bookmark` and `platform` on URL imports to save private references without network access. Older clients that omit the URL mode retain metadata behavior.

The new release reuses the existing schema. The legacy upscaler defaults to offline processing. Only explicit remote and hybrid requests may use a configured remote endpoint.

## Automatic face checks in 1.6.0

A separate process runs the [local service](FACE_ENGINE.md) without a web listener or legacy workers. The eligible worklist is a bounded query on existing media, model, reference and account records. A transaction rechecks the enrollment set, authorization and input identity before committing each result. Admin-only GET and CSRF-protected POST at `/api/v1/face-daemon` expose status and control pause or retry. Database backups and existing data paths are unchanged.

## TikTok album imports in 1.5.0

The [album endpoint](TIKTOK-ALBUMS.md) creates a tiktok_album job in the existing queue. Live imports use the credential binding and leave the admin snapshot intact. Saved selections are pinned to their account revision and the clearing generation. Network and codec work precede a short database transaction. That transaction revalidates the worker lease and destination, resolves existing media, enforces capacity and commits album membership, media rows, audits and success together. File moves and database commits are separate operations. A crash or database failure during commit can leave unreferenced private files.

## Facebook jobs in 1.4.0

The dedicated [Facebook endpoints](FACEBOOK.md) reuse the existing job table and authorization checks. The public scanner and media downloader share one robots cache within a job. Local ZIP and MHTML readers yield one media item at a time. Direct links and saved files use private temporary inputs on the shared data volume. Each media commit checks the worker lease, actor, active model, current management rights and consent state within its transaction. Completed jobs retain normalized media IDs for ZIP streaming.

# Architecture

Flask runs on Waitress; the build-free browser calls `/api/v1`. A separate Python
worker handles persistent jobs. SQLAlchemy uses canonical SQLite (WAL/foreign
keys) by default or configured MariaDB/PyMySQL. SQLite deployments retain the
ImageSpider tools behind administrator/CSRF guards; MariaDB omits SQLite-only routes.

| Records | Purpose |
| --- | --- |
| Users/settings/rate limits | Roles, status, session versions and configuration |
| Models/media/albums/items | Owned bios, private media paths, hashes, source, review and collections |
| Evidence/claims | Sourced assertions and reviewed model ownership |
| Reactions/comments/reports | Community interactions and moderation |
| Jobs | Payload/result, attempts, cancellation, lease token and renewal |
| Face enrollments | Known-model reference images and consent, no vectors |
| TikTok accounts/videos | Latest admin-only snapshot by app-scoped account ID, with video IDs kept as text |
| Audit/migrations | Event attribution and additive schema history |

The model editor calls `POST /api/v1/models/profile-lookup` with a name,
provider, optional target and optional pasted text. Public calls make a
bounded request on the server without a worker or API token. Pasted text
stays on the configured server. The response contains unverified fields,
a source link, a name comparison and per-field signatures. Signatures bind
the editor, display name, source, method, field and original value. They
prevent accidental reassignment and do not certify the site's accuracy.
The normal model POST or PATCH accepts selected `profile_sources` and
writes them as pending evidence in the same transaction. Existing evidence
with an identical URL, field and value keeps its prior review status.

The private review UI uses `GET /api/v1/review/inbox` for the selected
section, counts and pages, and `GET /api/v1/review/targets` for managed profile
search. `POST /api/v1/review/assign` checks management rights and conditionally
claims all selected unassigned rows in one transaction. An optional private
album and pending names share the same transaction. `POST /api/v1/review/adopt-name`
requires confirmation and pending sourced evidence for a private temporary
profile. The original `GET /api/v1/review` remains available to older clients.

Generated SQL describes constraints. An additive migration backs up existing SQLite data first. Accounts
and media map through legacy IDs, allowing repeated import without moving files.
Public queries require published consenting models, active owners and media
rights. Byte/thumbnail serving uses the same checks as metadata.

The network layer validates all resolved addresses and connects to a vetted IP
while verifying the original TLS hostname. Redirects revalidate and remove
credentials/body data. Generic CMS crawls are same-origin and follow the configured robots policy. They are finite by default.
Known provider URLs do not silently fall back to scraping.

Jobs use atomic compare-and-set, periodic renewal and conditional completion.
Stale workers cannot finalize another lease; cancellation wins. Running codec/
network calls finish within their timeouts before the next cancellation boundary.
Partial media imports are durable and keyed by owner and source URL, or by
owner, video ID and kind for TikTok. The TikTok snapshot commits atomically
with job success. A keyed credential check binds the job to the configured
token and scopes. Clearing saved data changes the generation used by this
check. See [TikTok storage](TIKTOK.md).

Images are normalized without metadata; videos are validated/remuxed. Content
hash paths deduplicate normalized bytes within an owner. Filenames never select
storage paths. Private thumbnails remain behind authorization.

Start with one server, one web process and one new worker. Keep SQLite on local
storage. Multiworker queue ownership has tests, but no distributed/load capacity
claim is made. Legacy workers remain single-instance. No object-storage backend,
email delivery, OAuth account login, payments, chat, CDN or native APK is included;
Android uses the responsive web app under Termux.

## Recovery for direct uploads

The picker sends one request at a time. Each selected entry gets a random
128-bit identifier in the optional `X-Upload-ID` header, encoded as 32
lowercase hexadecimal characters. The server scopes this to the signed-in
user in the existing unique media import key. Authentication, CSRF, model
permissions, rights, validation and rate limiting apply to every attempt.
The first successful save returns HTTP 201. A matching retry returns HTTP 200
and the original active record, without a second upload audit event. A
conflicting normalized digest, title, model, deleted record or revoked rights
returns HTTP 409. The unique index resolves concurrent retries. Clients
without the header retain the prior behavior.

A transport error or three-minute request timeout triggers a five-second
same-origin health check. When the server confirms retry support, the client
rebuilds files up to 8 MiB as a temporary Blob or samples the first byte
of larger files and keeps them file-backed. It makes at most one automatic
retry for that entry per submission. The ID stays with the in-memory entry
until the user replaces or closes the selection. An independent selection
can intentionally create another record when matching is disabled. The launcher leaves the web
process up if its worker stops. The worker must be restarted for queued jobs.
