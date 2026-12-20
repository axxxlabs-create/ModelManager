# Model Manager 1.15.0 • Workspace setup and feature guide

**[Unlimited website crawling](docs/UNLIMITED-CRAWL.md)** is available for each administrator crawl. Open **Import media → Crawl the same website** or **Legacy tools → Website crawler**. Select **Unlimited crawl** and use the corresponding queue to monitor or cancel it. Ordinary limits remain the default.

**[Web crawling settings](docs/ROBOTS.md)** let an administrator switch **Ignore robots** on or off for the entire catalog. Open **Administration → Settings → Web crawling** or run `bash mm.sh robots status` in Termux. The default follows robots rules.

**[Photo source details and exact copies](docs/PHOTO-SOURCES.md)** appear inside Edit media details, with a thumbnail on the left and metadata on the right.

**[DuckDuckGo image scraping from a model profile](docs/DUCKDUCKGO.md)** uses the model name and saved keyword phrases, without an API key.

[Import Eporner models](docs/EPORNER.md) from three filtered directory pages. Sign in as administrator and open **Eporner import**.

See [Shared URLs](docs/SHARED_URLS.md) for the Termux receiver, custom routing, archived source and profile review.

Use the address printed by the Termux launcher. On a phone, open the menu at the top left to see the sidebar. These instructions describe the controls in the bundled release. All sources offer [key-free imports](KEYLESS.md). Optional account access depends on provider permissions.

## Facebook bulk download

Choose **Facebook bulk download** on a model, under Imports or under Integrations. The [Facebook guide](docs/FACEBOOK.md) covers saved MHTML pages, media ZIPs, direct links, restricted public page scanning and saving the results to your phone.

## Check the installation with a private collection

1. On first use, enter the **Setup token** from Termux. Choose a username of 3–32 letters, digits, dots, underscores or hyphens, an optional email and a password of 12–256 characters. Tap **Create administrator account**. On an existing installation, sign in with the existing administrator account.
2. In **Settings → System health**, check the version, application, database and worker. Refresh after startup. The worker indicator uses a heartbeat from the last 45 seconds.
3. Choose **Overview → Create a model**. Use a fictional label like `Studio Test`. Leave the status at **Draft**, visibility at **Private** and consent unconfirmed. Save with **Create model**.
4. Tap **Upload media** and select a small JPEG you own, such as a landscape. Confirm permission and submit it. Check that **Full size** opens the image.
5. From the profile, tap **New album**, enter a title and keep it private. Open the album, tap **Add media**, check the image and choose **Add selected media**.
6. On that image, choose **Enhance image → 2× larger → Queue enhancement**. Verify a successful job and a second item in **Media library**. This exercises the worker without using a provider or face engine.
7. Open the same address in a private browser tab while signed out. Verify the test profile, media and album stay hidden.

## Access and appearance

- **Settings → General** controls the workspace name, accent theme (Violet, Ocean or Rose) and **Open registration**. Tap **Save changes**. Registration is closed on a default fresh installation. Open it only when you want visitors with access to the server to create accounts.
- **Sign in → Create an account** offers **User** and **Model** when registration is open. A model account can create profiles immediately. Assigning an existing profile requires ownership or an approved claim. Close registration again after onboarding if desired.
- **People & roles → Manage** changes a role or sets an account to **Active** or **Suspended**. This invalidates the affected account’s previous sessions. To add an administrator, register the account first, then promote it from the original administrator account.
- **Your account** is under your avatar. Edit your display name, supply the current password to change email, change your password, switch light/dark mode or sign out. The light/dark choice stays on that browser. **Export my account** downloads JSON. Back up original media separately.

| Access | Available actions |
| --- | --- |
| Signed out | Browse public models, media and albums. |
| User | Upload and organize owned items, create albums, import permitted URLs, view personal jobs, react, comment, save and report. |
| Model | Also create and manage own profiles, organize private review batches and request ownership of visible profiles. |
| Administrator | Manage the whole catalog, roles, claims, moderation and settings. Run API imports, website crawls and enabled legacy tools. |

**Transfer a profile carefully.** The profile owner can manage associated media and albums, including private items. A model account can open a visible profile and tap **Claim this profile**, then provide verifiable ownership evidence without passwords or document numbers. In **Review inbox → Claims** or **Moderation**, the administrator checks it and selects **Approve ownership** or **Reject**. Approval transfers the profile and rejects competing pending claims. For a private profile, an administrator can enter the active model’s numeric **Owner account ID** in **Edit profile**. To check that ID, open `/api/v1/admin/users` on the same local address while signed in as administrator and match the username to its `id`. Keep the returned account list private.

## Profiles and sourced details

1. Choose **Models → New model** or open a profile and tap **Edit profile**. Enter the documented display name, then pause or leave the field. A numbered temporary label keeps lookup hidden.
2. Under **Look up profile details**, choose **FreeOnes**, **OnlyFans** or **Babepedia**. A site button requests a public page. For a specific account, select **Use a link or @handle**, enter a clean HTTPS profile URL or the actual OnlyFans handle, then tap **Look up**. Check the source, especially if a name could match several people.
3. If the page requires JavaScript or offers no usable public details, choose **Paste text**. Supply the source URL or handle, then paste authorized profile text or use **Open .txt file → Preview text**. Text previews run on your server without a provider request. Use UTF-8, up to 50,000 characters and 200 KB.
4. Compare the preview against the form. On a matching name, empty fields may already be checked. **Apply selected** fills the draft and stages source evidence. **Evidence only** stages the selected observations privately. **Undo last** reverses the last selection. Changing the display name resets pending previews and unedited lookup changes.
5. Review **Bio**, **Appearance**, **Height (cm)**, **Weight (kg)**, **Measurements**, **Likes** and **Dislikes**. Preserve measurement units and leave undocumented details blank. Enter comma-separated tags and categories. Enter one profile link per line, for example `Portfolio | https://example.org/portfolio`. Profile links can become visible to visitors.
6. Tap **Create model** or **Save profile**. Review pending details under **Profile evidence**. **Add** records a field, reported value, source URL and note. **Approve** and **Reject** record review decisions. Edit the profile separately to change displayed fields. Saving an edit to an already public profile can make it visible immediately.

**Profile photo.** Upload or assign the local image first. Open its media page. For an address ending in `#/media/42`, enter `42` in **Edit profile → Profile photo media ID**. The photo must belong to that model. A private image stays hidden from visitors even if selected as the profile photo.

## Uploads, library and albums

- From a model, **Upload media** selects that model in the form. From **Media library → Upload media**, choose a managed model or leave the batch **Unassigned** for later review.
- **Choose files** accepts multiple files. **Choose folder** appears on compatible browsers and includes supported media in subfolders. Picking again replaces the selection. **Clear selection** keeps the list and unchecks it. **Select all** includes every page of the batch. Verify the count, size and model, then confirm permission separately. A single item can have a custom title. Batches use filenames.
- Uploads run one at a time. The limit is 64 MiB per file and 32 million pixels per image. Administrators have 240 attempts per minute. Other accounts retain 120 per hour. Start with a few small files. JPEG, PNG, WebP, GIF, BMP, TIFF and AVIF require appropriate Pillow decoder support. Images are normalized to JPEG or PNG with metadata removed. Animated input keeps the first frame. MP4, M4V, MOV and WebM use FFmpeg and FFprobe. Playback depends on the browser codec.
- In **Media library**, search title or description and filter by type, assignment or tag. Tap a tag or category from an item to browse its group. Use **Full size** to open a stored file or **Open source** for a link. **Edit details** changes title, description, model, visibility, tags, category and individual comparison consent.
- Choose **Assign a model** for one item. If a large library hides a profile in the short picker, use **Review inbox → Unassigned → Organize → Existing profile** to search managed profiles.
- Choose **Albums → New album** to set a title, description, model and visibility. Add up to 100 items per batch and 500 per album. The picker shows recent items. For an older photo, open it and use **Add to an album**. **Remove from album** and **Delete album** leave the media in the library.
- **Find visually similar images** checks the overall appearance of up to 2,000 recent visible images and returns up to 50 close matches. **Enhance image** creates a separate resized and sharpened JPEG using Pillow. Both dimensions scale, so 2× accepts up to 8 million source pixels and 4× up to 2 million. The original stays in place.

### If a batch pauses

Keep the original dialog open. Check `/api/v1/health` on the same address and port in a second tab. Expect `"status":"ok"` and `"upload_retries":true`. If the server stopped, restart it on the original port. Return to the same dialog and tap **Upload media**. Successfully acknowledged items leave the list. Remaining files keep their retry IDs while the dialog stays open.

If the browser lost access to a file, check the library first, then reselect only missing local files. Refreshing, closing or replacing the selection discards its retry IDs. For HTTP 429, leave the countdown open. See [reselecting a folder and checking skipped files](docs/UPLOADS.md). For 413, check the size and pixel limits. If transfers repeatedly fail, try one small local JPEG and check free space with `df -h "$HOME"`.

## Import URLs and crawl a site

In **Import media → Import from URLs**, enter 1–20 public HTTP or HTTPS addresses, one per line. Each queues a separate job. Choose a model only if the entire submission belongs there. Confirm permission and tap **Queue import**.

| Import mode | What to expect |
| --- | --- |
| Download media | Default. Save matching files from one public page or a direct link. Filter by type and select 1–50 files per URL. |
| Save source links only | Keep private bookmarks without fetching any files. |
| Single page metadata | Read a permitted website page. Recognized platform pages are kept as links unless you request a download. |
| Crawl the same website | Administrator only. Scan the same origin for 10 pages by default, up to 25, or select **Unlimited crawl**. |

For website metadata or crawling, use **Download discovered media into managed storage** to save permitted files. For social downloads, choose **Download media**. Public media jobs deduplicate normalized files by owner, platform and target model independently of bookmarks. Each job has a 20 MiB file limit and 256 MiB download budget. The ordinary website crawl has a three-minute discovery budget and 200-item cap. **Unlimited crawl** removes both and streams results to the catalog. Each page and file still has its own size and time limits.

## Integrations by source

Open **Integrations** and choose a source. **Import URLs** opens the public media downloader. **Upload media** stores local files. **Import archive** accepts media-only ZIPs and saved MHTML pages up to 64 MiB and processes up to 100 items per job. **Save a link** records a private bookmark. Use **Job queue** to review imports and **Media library** to check the source label.

### Optional administrator connections

The seven account connectors are disabled by default, even if the old installation saved credentials. The standard importers ignore provider tokens. To use the separate administrator tools, an operator must explicitly set `MM_ENABLE_PROVIDER_APIS=1` in the private environment for both web and worker processes and restart them. Leave it unset or at `0` for API-free use. If enabled, open **Advanced account connections → Connection setup**. Keep credentials out of usernames, URL fields, screenshots and reports. Once configured, reload after restarting the web service and worker. A configured indicator confirms local settings. Verify access with one small authorized import.

For configured API cards, choose **Import via API**, fill **Account or source identifier**, set **Maximum items**, optionally assign a model, confirm permission and tap **Queue import**. The standard browser dialog creates private source links. TikTok has its own storage choices. A single page of results may cover only part of an account.

| API card | Setup and browser input | What is read |
| --- | --- | --- |
| Telegram | Configure the bot token and allowed numeric chat IDs. Enter one allowed chat ID, including a minus sign if present. | Pending bot updates with photos, videos or media documents. An existing webhook may prevent polling. No historical chat export. |
| TikTok | Configure an authorized user access token using the hidden prompt below. | Authorized profile, granted account statistics and recent public video metadata. |
| Facebook Page API | Configure a Page token, numeric Page ID and supported Graph version. Enter `me` or that Page ID. | One page of photos uploaded by the configured Page. Personal profiles are outside this adapter. |
| Instagram | Configure the professional account token, numeric ID and Graph version. Enter `me` or that ID. | Up to 50 media containers, including up to 20 children per carousel. |
| Pinterest | Configure the token for the account’s own Pins. Enter `me`. | One page of owned Pins. |
| Tumblr | Configure the API key. Enter a public blog name or hostname such as `yourblog.tumblr.com`. | Up to 20 published posts with their media references. |
| Google Images | Existing eligible Custom Search credentials and engine ID required. Enter a search phrase. | Up to 10 image results. This release disables the API path from January 1, 2027. |

| Other cards | How to use them |
| --- | --- |
| FreeOnes, OnlyFans, Babepedia / Babespedia | Use the profile editor for public biography previews or pasted text. For media, save permitted links or upload authorized files. |
| Bigo Live, Scoopz | Choose **Save a link** or upload authorized local media. |
| Tinder, Plenty of Fish (POF) | Choose individual permitted files from your own export or retain authorized links. |
| Eporner | [Import models](docs/EPORNER.md) from the three filtered pages or from saved HTML and MHTML. |
| Babes, sex.com, Babology, Pornhub, xHamster | Choose **Save a link** or upload permitted media. These cards have no site-specific crawler. |
| DuckDuckGo Images | Open a model profile, choose **DuckDuckGo images**, save keyword phrases and start a private background image import. |
| Yandex Images | Search in the browser, open the original source and save authorized individual links. Search-result pages are outside automated collection. |
| Authorized public website | Choose **Import URLs** and one of the generic modes above. |

### Bulk TikTok album import

Go to **Models → choose a model → Import TikTok posts**. Choose a source, select or name a private album, confirm permission and queue up to 100 posts. Open the result from **Job queue → Open album**.

Public profiles and pasted links can attempt authorized file downloads. Use a ZIP of local media for reliable video and photo imports. Administrators can also choose stored posts or use a connected account for recent video links and optional covers. See [TikTok album imports](docs/TIKTOK-ALBUMS.md) for limits and file naming.

### Optional TikTok profile and video records

Run these from the installed project directory. Enter the authorized user token only at the hidden prompt. Model Manager expects an existing token and requires manual renewal.

```bash
.venv/bin/python -m modelmanager tiktok configure
.venv/bin/python -m modelmanager tiktok status
```

The default scopes are `user.info.basic,video.list`. For profile-only access, append `--scopes user.info.basic` to the configure command. If all four scopes are already granted, the following alternative also requests profile details and account totals.

```bash
.venv/bin/python -m modelmanager tiktok configure --scopes user.info.basic,user.info.profile,user.info.stats,video.list
```

1. As administrator, reload **Integrations → TikTok data**. Check the credential source and scopes. An environment token takes precedence over the private local token file. The configured token determines the account.
2. Choose **Import from TikTok**. With video access, set **Maximum recent videos** from 1 to 100, default 20. Choose **Metadata only** to keep the library unchanged, **Also save links** for private video references, or **Save links and cover images** to attempt permitted cover downloads. These options do not download video files. Optional model assignment applies to new library items.
3. Confirm permission, choose **Queue import**, then check **Job queue**. Once complete, return to **TikTok data → View details** to inspect the profile, saved videos and available metrics.
4. Each successful import **replaces the previous snapshot for that account**. A smaller limit drops older video rows outside that limit. A profile-only import clears the prior video list. If you rotate the credential, submit a new import.

**Clear data** deletes the selected local snapshot and invalidates pending connected and saved account imports across accounts. The command `.venv/bin/python -m modelmanager tiktok clear` removes only the local credential file. Provider authorization, imported library items and backups require separate management.

## Review unknown items and names

1. As a model or administrator, open **Review inbox → Unassigned**. Search by title, platform or source URL. Check **Original** and **Source**. An account name can identify the publisher without establishing who appears in an image.
2. Select individual items, **This page**, or **Select … with this name and source** when available. The shortcut groups matching source and subject hints on the current page. Verify every selection.
3. Tap **Organize**. Choose **New temporary profile** for a numbered private label such as `Unidentified #000042`, or **Existing profile** to search profiles you manage. Optionally enter a new private album title and save sourced names as pending evidence. Confirm the destination owner may manage the files, then tap **Save assignment**. This makes the selected items private.
4. Review **Temporary profiles** and **Evidence**. For a supported name with a reliable source, choose **Use this name**, verify the source, confirm and tap **Save as draft**. If the name is wrong, choose **Reject**. Add missing evidence on the profile with **Profile evidence → Add**.

A source can supply a name, height or weight for review. The CMS does not derive names, ages, measurements or preferences from appearance. The numbered profile is created when you save an assignment.

## Optional comparison for a known model

Use only with a consenting adult whose profile and images you are authorized to manage. **Settings → Automatic face checks** reports whether the local components are present. The first enrollment also checks the model-file digests and the OpenCV runtime.

1. On a known **Draft** or **Published** profile, record **Consent granted**, the consent record and documented adult status. Enable the separate enrollment and local face-comparison checkbox only with explicit permission. Save.
2. Assign the authorized local images to that model. Opt in an authorized image batch during upload, or for each reference and comparison image, open **Edit details**, enable consent for that media and save.
3. On the model page under **Consented face matching**, select **Enroll reference**. Choose one image with exactly one detectable face and supply the explicit enrollment consent note. The maximum is five references per model.
4. Start the [automatic service](docs/FACE_ENGINE.md) to check all eligible photos. For a manual check, tap **Compare media**, select up to 50 opted-in images for this same model and choose **Queue comparison**. Open **Review inbox → Comparisons** for current results. Missing or multiple faces can require manual review.
5. To withdraw permission, clear the relevant media or profile consent and save. Clearing the model’s biometric consent removes enrollment and comparison scores.

Similarity scores support human review. The tool neither identifies unknown people nor automatically attaches them to real biographies. It uses temporary in-memory embeddings. The standalone face-grouping script is separate from this CMS workflow.

## Publish, moderate and withdraw

1. For the selected model, verify adult status, consent and the consent record. Choose **Published** and **Public**, then **Save profile**.
2. For each authorized media item, select **Edit details → Visibility → Public**. Check the profile photo separately. For an album, use **Edit album → Visibility → Public**. A public album still hides private items. For assigned content, the associated model must also be publicly visible.
3. Check the result from a signed-out private tab. Public means visible to anyone who can reach the app. The default local address is on the phone.
4. Signed-in members can like, dislike, rate from one to five stars, comment, **Save** to **Favorites** or report content. Under **Moderation**, use **View content**, take any necessary action on the item, then choose **Resolve** or **Dismiss** and record a moderation note. Review changes in **Activity log**.
5. To hide an item, make it private and verify from the signed-out tab. **Consent revoked** returns the model to a private draft, makes assigned media private and removes face enrollment. Deleting a profile archives it. Removing media from the catalog can leave stored bytes, legacy originals and backups.

## Queue and legacy tools

**Job queue** refreshes while visible. Expand **View result** to check created, skipped and failed items plus warnings. A completed import can still have skipped or failed files. **Cancel** requests a stop for queued or running work. Previously saved items may remain. Correct the cause before selecting **Retry** on a failed or cancelled job. If the worker stops, direct uploads can continue while queued work waits.

**Legacy tools** is available to administrators when enabled with SQLite. Its **ImageSpider job queue** and index are separate from the CMS queue and library.

- **Scan phone media → Index folder** recursively indexes a folder such as `/storage/emulated/0/Pictures` after Android grants access. Start with a small authorized subfolder. Leave originals in place. Search the results with **Open Image & Video Search**.
- To bring those indexed records into the CMS, run `.venv/bin/python -m modelmanager import-legacy` from the project directory after administrator setup. It adds private references, skips prior imports and leaves originals in place. The command covers the legacy index, including previously indexed folders. Legacy references start without confirmed media rights. For publishable copies, upload the files with appropriate permission.
- **Website crawler** accepts a public URL, page limit, depth, delay and images per page. For a short check, start with one page and depth zero. Select **Unlimited crawl** to continue until the queue empties or you stop it. Only enable **Download discovered images to local library** when authorized. Tap **Start recursive crawl** or **Start unlimited crawl** and inspect the legacy queue.
- In **Open Image & Video Search**, filter by type, source, discovery method and sort order. **Search by image** accepts a local query image up to 8 MB or an image from the phone or index.
- **Upscale selected 2×** and **Upscale selected 4×** use the separate legacy image worker. Hybrid processing can try local Real-ESRGAN, a configured remote endpoint, then Pillow. A remote endpoint receives source image bytes. Leave it unconfigured for local-only processing.
- **TikTok bulk downloader** links to API-free imports. The separate `gallery-dl` tool requires the advanced setting above and explicit activation. If enabled, enter allowed public profiles or hashtags one per line, choose the post limit and save folder, then **Queue TikTok downloads**. Check its own progress and output files. Extractor availability varies. It is independent of the authorized TikTok data import above.
