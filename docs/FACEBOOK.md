# Facebook bulk download

Use this tool to save authorized photos and videos to a model without a Facebook API key. Keep the web server and queue worker running together with `bash mm.sh start`. Administrators can select any eligible model. Model accounts can select profiles they manage. A regular user account cannot run this tool.

## Recover a job from an earlier release

If the queue says the earlier importer skipped a different encoding, choose **Import saved file** on that job. Confirm the preselected model before picking the same .mhtml or .mht file again. Choose **Photos and videos** for the first check. Confirm permission and tap **Queue import**. Each submission creates a new job. The old job remains in history. Its temporary input was removed when the job finished.

When robots rules block a profile scan, **Import saved file** opens the offline importer. If an administrator enables [Ignore robots](ROBOTS.md), an eligible public profile job also offers **Retry**. Changing the setting leaves failed jobs in history until you choose a recovery action. Repeating the same request under the same policy will still fail. A network error that temporarily prevents reading the policy can be retried. No page is fetched while the policy check fails.

| New job message or counter | What to do |
| --- | --- |
| 0 embedded items | No image or video parts were found. Links in the HTML cannot supply the files. Use a ZIP of the authorized originals or direct upload. |
| Filtered out | Check the media type. Page icons, unrelated hosts and unsupported formats are excluded. |
| Unreadable or unsupported encoding | Save a new copy or import original files. A damaged part does not use up the item limit. |
| Sent for validation | The reader extracted media bytes. Check the saved, skipped and failed counts for the outcome. |
| Skipped on repeat | Check the model’s existing media before importing again. |

The counters describe parts examined through the requested limit. A page may contain thumbnails, icons or media from another profile. Review the private results before sharing. If an action is missing, check that the model is active and your account still manages it.

## Choose the destination

1. Open **Models**, choose the profile and tap **Facebook bulk download**. Opening it from **Import media** or **Integrations** also works.
2. Check **Assign batch to**. To find another profile, type part of the name in **Find a model**, then choose a result. The number distinguishes matching names. Each batch has one destination. Submit separate batches for different people.
3. Choose your input below, select photos, videos or both and set an item limit. Confirm you have permission. Tap **Queue import** or **Queue download**.
4. Open **Job queue**. Check the selected model, counts and any warnings. Click the model name to review private media or **Download ZIP** to save a finished batch to your device.

| Input | What to supply | What to expect |
| --- | --- | --- |
| **Saved file** | A media-only ZIP or Chrome MHTML/MHT file from a Facebook page you can use | Offline parsing. Each submission accepts one file up to 64 MiB. The default is 25 items, with up to 100 per file. |
| **Direct links** | One complete HTTPS photo or video URL per line, on a subdomain of `fbcdn.net` or `fbsbx.com` | Up to 100 links in one job. The server needs access without cookies. Links may expire. |
| **Public sources** | Up to 20 usernames, @handles, numeric IDs or supported HTTPS Facebook links, one per line | One job per distinct source. A policy block prevents automated scanning. Use an authorized saved file when this happens. |

**Access limits.** By default the worker checks Facebook’s [crawl policy](https://www.facebook.com/robots.txt) before accessing a profile, including redirects and media hosts. A profile link that opens in your browser can still be unavailable to the worker. An authorization checkbox cannot override a block. There is no automated Facebook sign-in, browser session import or challenge bypass. Use only permitted sources and content you are authorized to store.

## Working with each input

**Saved file.** For an export you own or received with permission, make a ZIP with just the photos and videos for this model. Folders are supported. Leave out messages and unrelated or sensitive files. Avoid submitting a full account archive. Use a standard single-volume ZIP with stored or deflated files, no passwords, links or ZIP64, up to 2,000 entries and 256 MiB uncompressed. Large or unusually compressed archives are rejected. For a larger collection, unpack the files locally and use **Upload media → Choose folder** or **Choose files** on the model profile. That uploader has its own file and rate limits.

A saved page needs an HTTPS Facebook origin and supported embedded media parts with eligible Facebook media locations. Version 1.5.1 reads base64, binary, 7bit, 8bit and quoted-printable. If the transfer header is missing, the importer treats the body as raw bytes. All media still passes through the normal upload checks. A streaming video, unloaded image or external link may have no embedded copy. Saved pages can contain thumbnails or content from other accounts. Review the results. The app does not run saved page code or fetch missing resources.

**Direct links.** Paste direct media addresses you have permission to use. Keep the media signature intact, and exclude account tokens, session cookies and passwords. The app validates the whole submission before queueing it. Duplicate identical lines count once. The limit applies to the first distinct links, and filtering uses the received content type. An expired URL needs a new link. A normal post URL belongs in **Public sources**.

**Public sources.** If the provider permits access, the scanner looks for embedded images, videos, post and gallery links and pagination within the selected profile. A saved Facebook profile link can be added from the form. The scanner reads static HTML, including Open Graph and structured media fields. It does not render dynamic galleries. Default limits are 8 pages and 25 items per source, adjustable to 15 pages and 100 items. Empty or denied scans report failure and do not create placeholder media.

The separate **Facebook Page API** option still uses the configured Page token. The credentials menu applies only to that API path. Submitting a Facebook URL through the generic link importer continues to create a source link.

## Storage and recovery

- The worker handles items sequentially. Network jobs allow 32 MiB per media response and a 256 MiB media budget per job. An unsuccessful request can consume its full allowance. Files are validated through Pillow or FFmpeg. Photos are normalized without EXIF. Animated images use their first frame. Videos are remuxed. A downloaded ZIP contains these processed copies.
- **Saved** counts new private items. **Skipped** includes duplicates for the same importing account and model, and direct links excluded by the type filter. Duplicate detection uses normalized file hashes and does not restore a deleted item or move earlier assignments. **Failed** counts individual errors. Review warnings on partially successful jobs.
- **Download ZIP** streams the files newly saved by that job. Repeating a download of an existing item creates no new ZIP entry. The export requires current permissions and the original assignments. A removed, reassigned or unavailable file can prevent a complete export. A downloaded copy is outside the app's access controls.
- The app keeps a canonical Facebook source page when available. Direct media addresses and saved uploads are staged privately in `facebook-inbox` under the data folder, without storing those URLs in job records. Staged inputs remain until processing or cancellation. After a crash the worker checks for unreferenced inputs older than an hour. Protect any backup containing that folder.
- Cancellation keeps committed items. A running request or codec operation may finish first. Retry temporary public failures from the queue. For policy denials choose **Import saved file**. For saved files and direct links submit the input again. For a partial run, review existing media before resubmitting. If Facebook returns HTTP 429, network jobs stop for at least 15 minutes or the longer requested delay. Saved-file imports stay available.
- Every import stays private. A chosen profile is your assignment decision. Importing does not change a bio, enroll a face, verify identity, grant publication consent or publish media.

## Local endpoints

The existing session and CSRF checks apply. For the two JSON download routes set `rights_confirmed` to true, `model_id` to the managed model ID and `kind` to `both`, `image` or `video`. Use `limit` from 1 to 100. The default for API requests is 25. The direct links form requests 100 by default.

| Method and path | Additional input |
| --- | --- |
| POST `/api/v1/imports/facebook` | JSON `sources` array and optional `max_pages` |
| POST `/api/v1/imports/facebook/direct` | JSON `links` array. Each link is at most 4,096 characters, up to 512 KiB per request. |
| POST `/api/v1/imports/facebook/archive` | Multipart `file`, `model_id`, `kind`, `limit` and `rights_confirmed=1` |
| GET `/api/v1/jobs` | Job progress, counts, warnings, `can_import` and `policy_blocked`. New MHTML results also include `archive_stats` with counts and fixed encoding labels. |
| GET `/api/v1/jobs/{id}/facebook.zip` | Finished job with new media and current access |

The app uses the existing database schema and dependency set. Run `python -m pytest -q tests_v1/test_facebook*.py` for focused tests or `python tests_v1/browser_facebook.py --browser-executable /path/to/chromium` for the browser workflow. These use synthetic network responses.
