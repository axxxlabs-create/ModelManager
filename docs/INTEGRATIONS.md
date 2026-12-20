## Reddit (new in 1.15.0)

See [Reddit bulk download](REDDIT.md). Its separate authorized mode never bypasses robots. Saved files and bookmarks are key-free.

# Integrations and import behavior

Robots checks in this guide describe the default behavior. Administrators can change them for the whole workspace in [Web crawling settings](ROBOTS.md).

**[Start with the Termux guide](../KEYLESS.md)**

23 sources offer **Import URLs → Download media**, **Upload media**, **Import archive** and **Save a link**. The download option reads public HTML or a direct photo or video URL without provider APIs, cookies or a browser session. A site may expose only previews or deny automated access. Use a media ZIP or a saved MHTML page with embedded files when you have permission.

## Public media jobs

In the signed-in CMS, send a CSRF-protected POST to `/api/v1/imports`. The application uses its own local interface. The site receives only public HTTP requests. A sample request body follows.

```json
{
  "mode": "public_media",
  "urls": ["https://example.org/gallery"],
  "rights_confirmed": true,
  "kind": "all",
  "limit": 10
}
```

Omit `platform` for per-URL detection or specify a registry ID. Optional `model_id` must name an active profile you manage. Use `image` or `video` for a filter. Select up to 20 URLs with one job per URL. The filter applies before the 1–50 file limit. Check the job result for created, skipped and failed counts. A URL job can save some files and show warnings for others.

The administrator route `/api/v1/integrations/<platform>/collect` accepts `url` or `urls` for the same public workflow. It also recognizes an HTTP(S) address supplied in the older `account` field. A single input uses the historical `job` envelope. A URL list returns `jobs`. Public links always use the uncredentialed download path.

The HTML limit is 3 MiB. Each public download is limited to 20 MiB, with a 256 MiB budget per URL. Login pages, unsupported media, blocked sites and missing files can fail. A page may include a preview in place of the original file. For image searches, submit the original publisher page or direct media URL.

The seven account connectors are disabled by default, even if the old installation saved credentials. The standard importers ignore provider tokens. To use the separate administrator tools, an operator must explicitly set `MM_ENABLE_PROVIDER_APIS=1` in the private environment for both web and worker processes and restart them. Leave it unset or at `0` for API-free use.

## Model editor lookup

The lookup panel appears after a 400 ms pause, blur or Enter on a usable
display name. It also opens for existing names. Clearing or changing the
name removes pending previews and reverses unedited changes from this
lookup session. Fields typed by hand survive. Numbered temporary labels
stay local. Replace a temporary label with a documented name to use lookup.

The three site buttons run separate single-page requests. They never send
a name while you type. A matching profile link already in the form is
preferred when editing the original name. Otherwise the app tries a
lowercase hyphenated FreeOnes bio URL, an underscore-separated Babepedia
profile or a compact OnlyFans username. These guesses can be wrong.
An exact HTTPS link without a query or fragment is best. Use the
creator’s actual OnlyFans @handle when available. **Look up** retries
with the current address. A green dot indicates a preview in this editor.
Switching sites reuses successful results until the name changes or the
editor closes. The preview indicates a public page or pasted text.

Public lookup uses a bounded HTTPS fetch with checked DNS, a fixed site
allowlist, a robots check and at most one same-profile redirect. It reads
public HTML, including labeled rows, structured data and profile metadata.
It never logs in, executes site JavaScript, supplies cookies or accesses
subscriber content. A blocked request, an incorrect URL or a page with
no usable static metadata can yield an empty preview. The generic URL
importer still saves links for these sites. No images or videos are fetched
by profile lookup. Only use sources you have permission to process.

### Paste text or open a file

Select **Paste text** and enter the public profile URL or creator handle.
Paste one profile, one description, or choose **Open .txt file**. Then
select **Preview text**. Include the profile URL on the first or last line
to fill the address automatically. A UTF-8 text file can contain up to
50,000 characters and 200 KB. Text is parsed on your Model Manager server.
The server sends no provider requests in this mode.

To compare both copied pages in one operation, put the FreeOnes bio URL
first, followed by its Personal Info and Appearance sections, then the
Babepedia profile including the biography heading and Personal section,
with the Babepedia URL on the last line. Preview the text, inspect
FreeOnes, then tap **Babepedia** to compare. Both results remain available
during editing. If a page lacks those headings, paste it separately.

### Review and save

Check that the title and link describe the intended profile. A similar
name alone cannot verify identity. Empty fields are preselected on a
matching name. Different or missing names leave all boxes clear. The
preview shows differences from the current form and from other previews
with matching names. Measurements keep the source units. Height and
weight use explicit metric values where available and otherwise convert
labeled imperial values to one decimal place. No ages or measurements
are inferred from photographs.

**Apply selected** puts the chosen fields into the unsaved form and queues
their original source values for private review. It can also add the source
as a profile link if selected. Links may become public on published models.
**Evidence only** queues just the selected source observations.
Aliases, dates, birthplace, nationality and career details appear under
**Personal and career details**. These optional records always stay in
evidence. Dates keep their original wording to preserve conflicting
accounts. **Undo last** rolls back a selection. **Cancel** discards the draft.

Save the model to store the selected observations as pending evidence.
On an already published profile, saving changed public fields updates
that profile. Use **Evidence only** to keep observations private. No
selection grants rights, establishes adult status, changes consent,
enrolls a face or changes publication settings. Unselected previews and
the full pasted pages are not stored as model records.

## How suggested names reach the inbox

New imports preserve up to six hints per item. A profile or structured
Person name applies to a linked image, a primary preview or an eligible
single item. A complete model label in an image attribute or supported
caption can also supply a name. Examples include `data-model-name` and
a line reading `Model: Example Studio`. Shared URLs retain their first
source during a crawl. Page titles and author metadata remain summary
information. A username or publishing account is context only.

Direct imports to a chosen profile can create up to 30 pending name
assertions per job. Unassigned imports wait until the reviewer chooses a
profile and enables saving name evidence. Conflicting sources remain
available. The CMS does not replace previously reviewed decisions.
For the full workflow, see the [review walkthrough](../RELEASE_NOTES.md).

## Additional provider options and limits

Public URL downloads, local files, archives and bookmarks are available for every row. The table covers additional options. Credentials in the table apply only to the optional API actions.

| Source | Included behavior | Configuration or limitation |
|---|---|---|
| Telegram | Import photo/video references from pending Bot API updates in explicitly allowed chats | Bot token and numeric chat allowlist; no full history, private-user search or user-account login |
| TikTok | Store authorized profile and video metadata, optionally save links and covers | Approved developer app, authorized access token and required scopes; the adapter does not pretend that a share link is a downloadable video |
| Facebook | [Bulk download with model selection](FACEBOOK.md) or optional Page API | Saved files or permitted direct links work without a key. Public scans require provider permission. The Page API requires credentials. |
| Instagram | Read media of the configured professional account using Instagram Login, including bounded carousel items | Professional-account token, numeric ID and Graph API version; missing media URLs become source links |
| Bigo Live | Source links and authorized file uploads | No site-specific automated collector bundled |
| Scoopz | Source links and authorized file uploads | No site-specific automated collector bundled |
| Tinder | Own exported files and source links | No private-profile lookup or scraping |
| Plenty of Fish | Own exported files and source links | No private-profile lookup or scraping |
| OnlyFans | Public profile metadata by handle, pasted text, authorized files and source links | No login automation, paywall bypass or subscriber-content harvesting |
| FreeOnes | Public biography by name or URL, pasted text or authorized uploads | Separate preview in the model editor |
| Babes | Source links and authorized uploads | No site-specific automated collector bundled |
| sex.com | Source links and authorized uploads | No site-specific automated collector bundled |
| Babepedia / Babespedia | Public profile by name or URL, pasted text and source links | Alternative spelling maps to one registry entry; metadata remains reviewable |
| Babology | Source links and authorized uploads | No verified automated adapter bundled |
| Pinterest | Read Pins owned by the configured token account | OAuth token with appropriate read scopes |
| Tumblr | Read one public blog through API v2 | Registered API key; 20 published posts maximum per run |
| Pornhub | Source links and authorized uploads | No site-specific automated collector bundled |
| Eporner | [Import models](EPORNER.md), source links and authorized uploads | Three filtered directory pages online or from HTML / MHTML files |
| xHamster | Source links and authorized uploads | No site-specific automated collector bundled |
| Google Images | Custom Search JSON API image results for existing eligible customers | Existing key and engine ID; closed to new customers and scheduled to end January 1, 2027 |
| DuckDuckGo Images | Model-profile image search and background downloads; browser search link | No key or login required; website blocks stop the job. Configure keywords in the model profile. See [DuckDuckGo](DUCKDUCKGO.md). |
| Yandex Images | Generate a URL-encoded image-search link | No automated scraping; import authorized source URLs individually |
| Authorized public website | Metadata extraction, ordinary or unlimited same-origin crawling | Rights confirmation, public HTTP(S), workspace robots choice and response limits |

## Configuring optional official APIs

The seven account connectors are disabled by default, even if the old installation saved credentials. The standard importers ignore provider tokens. To use the separate administrator tools, an operator must explicitly set `MM_ENABLE_PROVIDER_APIS=1` in the private environment for both web and worker processes and restart them. Leave it unset or at `0` for API-free use.

Set credentials in the private web and worker environment or the protected local `.env` file. Do not enter access tokens in an import URL, browser form, model biography, issue report or source-code file. The API exposes only whether each required variable is present, never its value. Restart the worker after changing credentials. This release accepts operator-provided authorized tokens; it does not host OAuth sign-in, app-review or token-refresh flows.

### Telegram

Required variables:

- `MM_TELEGRAM_BOT_TOKEN`
- `MM_TELEGRAM_CHAT_IDS`: comma-separated numeric chat IDs, for example the IDs of your own test chat and an authorized channel.

The account field can be one allowed chat ID or blank to include all configured IDs. The adapter calls `getUpdates` and filters messages against the allowlist before producing media records. It only inspects photo, video and image/video document messages. It does not send messages or acknowledge updates with an offset. Consequently repeated polls can see the same pending updates; the application deduplicates source references. This bounded polling is for small authorized ingestion workflows, not a complete webhook consumer. If another program uses the same bot, coordinate ingestion; an existing Telegram webhook can block `getUpdates`.

A Telegram media reference is stored as an opaque signed `telegram://` URI containing a chat ID, a file ID and an HMAC. It never contains the bot token. The download function validates the signature and current chat allowlist, resolves the file with `getFile`, and performs the token-bearing request internally. Token rotation invalidates older references. References should remain private and should not be rendered as external links. The download limit is the smaller of the application's limit and 20 MiB.

Telegram documents the update and file APIs, polling/webhook constraints, and file download behavior in its [Bot API reference](https://core.telegram.org/bots/api#getupdates) and [`getFile` reference](https://core.telegram.org/bots/api#getfile).

### TikTok

Open **Import TikTok posts** from a managed model or its private album. [TikTok album imports](TIKTOK-ALBUMS.md) covers public pages, pasted links, media ZIP files and both administrator sources. The first three work without an API credential.

Use the [TikTok setup and storage guide](TIKTOK.md). The local hidden
prompt accepts an authorized user token. Environment configuration is also
supported. An administrator may request only the profile, add optional
profile fields and account counts, or fetch up to 100 recent public video
records with engagement metrics. Saving media links or downloading covers
is optional. Each successful import replaces the previous snapshot for the
same app-specific account ID.

### Facebook

For the separate keyless workflow see [Facebook bulk download](FACEBOOK.md). Only the Page API uses the variables below.

Required variables:

- `MM_FACEBOOK_PAGE_TOKEN`
- `MM_FACEBOOK_PAGE_ID`
- `MM_META_GRAPH_VERSION`

Use `me` or the configured numeric Page ID in the account field. Set a supported Graph version explicitly, in `vNN.0` form; the code does not silently choose a future or obsolete version. The adapter requests the Page's name/link and `/{page-id}/photos?type=uploaded`. It reads a single bounded page and reports when more photos exist. Read access depends on the Page token, account tasks, granted scopes and any applicable app-review requirements.

Meta's [Page Photos reference](https://developers.facebook.com/docs/graph-api/reference/page/photos/) describes uploaded photos and required permissions. The [Page reference](https://developers.facebook.com/docs/graph-api/reference/page/) describes access to Page-owned versus public Page data.

### Instagram

Required variables:

- `MM_INSTAGRAM_ACCESS_TOKEN`
- `MM_INSTAGRAM_USER_ID`
- `MM_META_GRAPH_VERSION`

Use `me` or the configured numeric professional-account ID. This adapter uses Instagram Login at `graph.instagram.com`, not the discontinued Basic Display API. It reads at most 50 media containers in a run and at most 20 children per carousel, with a global 200-media output bound. Missing `media_url` values produce links rather than failed or fabricated video files. Source permalinks are retained; media URLs can expire or become unavailable.

Instagram Login serves professional accounts and uses its own scope requirements. See Meta's [Instagram API with Instagram Login](https://developers.facebook.com/documentation/instagram-platform/instagram-api-with-instagram-login) and [Instagram media reference](https://developers.facebook.com/documentation/instagram-platform/reference/instagram-media/).

### Pinterest

Required variable: `MM_PINTEREST_ACCESS_TOKEN`. Use `me` in the account field.

The adapter calls `GET https://api.pinterest.com/v5/pins`, reads one bounded page of Pins owned by the token account, and retains the Pin URL as provenance. The largest image variant supplied in each response is preferred. The adapter does not scrape the Pinterest website, search other users' secret boards, or expose provider tokens. It reports when the provider returns a pagination bookmark beyond this run's bounded page.

See Pinterest's [List Pins reference](https://developers.pinterest.com/docs/api/v5/pins-list/) and [API call guide](https://developers.pinterest.com/docs/getting-started/make-an-api-call/).

### Tumblr

Required variable: `MM_TUMBLR_API_KEY`. The account field is a public blog name or hostname.

The adapter requests `/v2/blog/{blog-identifier}/posts` with `npf=true`. It supports legacy photo/video fields and Neue Post Format image/video blocks. It reads a single page of up to 20 published posts and reports when additional posts exist. Blog names and titles are source assertions, not a verified model identity. Media reuse rights must be checked independently of API visibility.

Tumblr maintains its official [API reference](https://github.com/tumblr/docs/blob/master/api.md), including [published-post retrieval](https://github.com/tumblr/docs/blob/master/api.md#posts--retrieve-published-posts) and authentication requirements.

### Google Images

Required variables:

- `MM_GOOGLE_API_KEY`
- `MM_GOOGLE_CSE_ID`

The account field is a text search query. The adapter uses `searchType=image`, safe search, and a maximum of ten image results per run. It retains each result's context/source page. Search results do not establish copyright permission or consent.

**Availability checked December 10, 2026:** Google's official documentation says Custom Search JSON API is closed to new customers, and existing customers must transition by January 1, 2027. The registry labels this as an existing-customer-only integration and disables the API path on or after that date. It is not a new-account setup recommendation. See the [official overview](https://developers.google.com/custom-search/v1/overview) and [REST usage guide](https://developers.google.com/custom-search/v1/using_rest).

## Generic public-website importer

Metadata mode reads a single page. An ordinary crawl reads up to 25 pages and discovers up to 200 media records, with a bounded queue and three-minute discovery budget. Administrators can enable [Unlimited crawl](UNLIMITED-CRAWL.md) for a website job to remove those limits. Both modes stay on the exact starting origin (scheme, hostname and port). Requests have a minimum one-second interval per page host. The default robots policy honors a longer delay up to 30 seconds and stops on an excessive delay or unavailable policy. HTTP 404 means the site published no rules. The [workspace robots setting](ROBOTS.md) is separate.

Discovery supports:

- Open Graph and Twitter image metadata;
- normal and common lazy-loaded image elements;
- image source sets;
- HTML video/source elements;
- direct media links;
- JSON-LD image and video references;
- page titles, author/profile metadata, and schema.org `Person.name` as unverified name hints;
- explicit schema.org `Person.height` and `Person.weight` values as pending sourced evidence, with unit conversion only when units are supplied.

Measurements are never estimated from an image or inferred from other attributes. Unitless values retain an unspecified-unit field. `knowsAbout` is not treated as a person's likes/dislikes: knowledge topics are not preferences. See schema.org's [height](https://schema.org/height), [weight](https://schema.org/weight), and [unitCode](https://schema.org/unitCode) definitions.

It does not execute JavaScript, solve CAPTCHAs, authenticate to websites, use session cookies, evade rate limits, or bypass an access restriction. It does not automatically infer age, measurements, occupation or a real person's name from appearance. Approval and publication remain separate CMS actions.

## Network and secret handling

`modelmanager/safe_http.py` is the common transport for all new adapters. The preserved legacy crawler, robots requests, media probes, reverse-image fetches and TikTok hashtag page fetch also use this bounded transport:

1. Accept only public HTTP(S) URLs on ports 80 or 443. Reject embedded credentials, control characters, local names, reserved addresses and unsafe headers.
2. Resolve the target hostname and reject it if **any** returned address is private or reserved.
3. Connect the socket directly to a validated numeric IP, preventing a second DNS lookup from changing the destination. HTTPS still uses the original hostname for SNI and certificate verification.
4. Revalidate redirects; generic crawl redirects must stay on the same origin and pass robots policy. Authenticated provider requests use an exact host allowlist and do not follow redirects.
5. Enforce byte limits, connection/read timeouts and redirect limits. Request identity encoding and reject compressed responses so a decompression bomb cannot bypass byte bounds.
6. Ignore environment proxy settings, netrc and cookies. Never return provider error bodies or token-bearing URLs in user-visible errors.

Media downloads recheck public destinations and robots policy. They do not trust a filename alone: the core media service validates image/video content before storage. SVG is rejected as an image download because it can contain active content. URL query parameters named `access_token`, `api_key`, `apikey`, `client_secret` or `password` are excluded from normalized source results.

## Retained legacy tools

The administrator-only legacy crawler and reverse-image tools now use the same pinned, bounded network transport. Legacy social downloads through `gallery-dl` use that third-party program's own network stack, so they are disabled by default. Their queue endpoint and worker both require `MM_ENABLE_PROVIDER_APIS=1` and `MM_ENABLE_LEGACY_SOCIAL=1`; the application additionally restricts requests to local administrator use. Keep `MM_ENABLE_LEGACY_SOCIAL=0` in production. The official TikTok adapter works independently of this legacy option.

## Tests and limitations

Run:

```bash
python -m pytest -q tests_v1/test_connectors.py
```

The focused suite exercises URL validation, private and mixed DNS answers, numeric-IP connection pinning, TLS hostname use, redirects, credential isolation, size limits, robots denial, crawl scope, source coverage, manual modes, TikTok and Instagram response contracts, Telegram allowlists and signed file references. Network dependencies are replaced at explicit boundaries; there are no live provider assertions.

Real provider acceptance requires valid authorized credentials and any required provider-side application approval. Some adapters deliberately read one bounded page instead of a complete account export. An empty result means no permitted media was returned within that scope; it is not evidence that an account has no media. For larger exports, use provider exports or extend pagination with account-specific verification.
