# Import TikTok posts into a model album

Robots checks in this guide describe the default behavior. Administrators can change them for the whole workspace in [Web crawling settings](ROBOTS.md).

The seven account connectors are disabled by default, even if the old installation saved credentials. The standard importers ignore provider tokens. To use the separate administrator tools, an operator must explicitly set `MM_ENABLE_PROVIDER_APIS=1` in the private environment for both web and worker processes and restart them. Leave it unset or at `0` for API-free use.

Open **Models**, select a bio you manage and choose **Import TikTok posts**. Starting from a private album attached to that model preselects the album. Administrators can also open a saved account under **Integrations → TikTok data → View details** and choose the model there.

1. Choose a source from the table below. A single TikTok profile link on the model can prefill the username. Verify the handle and model before importing.
2. Select an existing private album or enter a name. The default is **TikTok posts**. If you own a private album with the same title on this model, the importer reuses it. Select the album explicitly when several have the same name.
3. Select up to 100 posts or set **Max posts**. Enable file downloads if you need them and have authorization. Confirm permission and choose **Queue import**.
4. Open **Job queue** and check the warnings. Use **Open album** to see the result. Select a saved link and then **Open source** to visit the original TikTok post. Open a local image or video to view the imported copy.

| Source | What to supply | What to expect |
| --- | --- | --- |
| Public TikTok profile | A handle such as `@studio` or a full HTTPS profile URL | Saves links from one public page. Some profiles show only a few posts, require JavaScript or block access. |
| Paste post links | One full HTTPS video or photo post URL per line, all from one profile | Saves links in input order. With file downloads off, no network request is needed. Short and mixed-profile URLs are rejected. |
| Upload a media ZIP | Your authorized local copies and the profile handle | Imports playable video files and ordered photos. No TikTok access or API credential is needed. |
| Connected account | An administrator with the configured account's `user.info.basic` and `video.list` permissions | Reads up to five pages of recent public video links. The optional file choice saves available covers. This leaves the existing admin snapshot unchanged. |
| Saved post links | An administrator with a saved TikTok snapshot containing share links | Choose individual posts or **Select all**. This works offline without a current token. Sync first under [TikTok data](TIKTOK.md) if new posts are missing. |

## Public downloads

In public profile and pasted link modes, **Try to save public videos and photos** retains the post links and attempts to save files separately. A supported public video needs an explicit download address on the matching post. A photo post can have multiple numbered images. The importer checks the post ID, author, availability flags, public network destinations, crawl policy and file contents. It does not use cookies, enter sign-in challenges or use playback streams as download URLs. Restricted requests stop additional downloads. If the profile itself is unavailable, paste the full post links or use a ZIP.

The public scanner cannot guarantee a complete timeline. Website markup, robots policies, account restrictions and temporary CDN links affect availability. The connected option uses TikTok's [video list](https://developers.tiktok.com/docs/en/tiktok-api-v2-video-list) and [video fields](https://developers.tiktok.com/docs/en/tiktok-api-v2-video-object). It supports links and optional cover images. To import full files you already have, use a ZIP.

## ZIP example

Use a standard stored or deflated ZIP containing authorized files for a single profile. Each post needs a 15–20 digit ID from its TikTok URL. A post can contain one video or numbered photos. Archive folders are optional. An explicit `@handle` folder must match the submitted handle. The examples below represent one video and two slides from a second post.

```text
7123456789012345678.mp4
7123456789012345679_1.jpg
7123456789012345679_2.webp
```

A numeric folder with slides such as `7123456789012345679/2.jpg` is also accepted. Image formats include JPEG, PNG and WebP. Video formats include MP4, MOV, M4V and WebM. Pillow normalizes images and removes embedded metadata. FFmpeg checks and remuxes video. Keep original copies elsewhere. This is a media ZIP format. Account activity JSON or a link history alone does not contain the files.

## Limits and recovery

- Allow up to 100 posts per batch and 500 items per album. A link, a cover, a video and each photo count as separate items. If the batch would overflow, no catalog changes are committed. Choose fewer posts or another album.
- The ZIP can contain up to 500 entries including folders, 64 MiB compressed in total and 256 MiB expanded. Individual files are limited to 64 MiB. No encrypted, split or ZIP64 archives. Unsupported entries may be skipped. Review warnings for bad files.
- The optional public download path allows up to 200 file attempts with a 256 MiB response budget, up to 32 MiB per video and 12 MiB per image. Profile HTML, post pages, robots and redirects use separate bounded requests. Keep the queue worker running during long jobs.
- **Added to album** includes reused items. **New in library** counts only newly created records. **Skipped** covers duplicates and conflicting assignments. **Failed** can include unavailable attachments even when the links succeeded. If every item is unusable, the job fails without creating an empty album.
- Repeating a batch reuses eligible items by local importing user, post ID, media type and photo number. A matching private unassigned source from that user can be assigned to this model. Items assigned to a different model, deleted items and items with withdrawn rights are skipped. Existing assignments and titles are preserved. Importing a URL as a link does not verify its authorship.
- Jobs check current permissions, album and model before writing. If an account snapshot changes, select the posts again. After cancelling or fixing an error, reopen **Import TikTok posts**, select your source again and confirm the destination. Re-select local files when needed.
- Newly imported media is private. No profile bio, name, profile picture or publication setting changes. Only use posts you have permission to store. The existing model manager and administrators can see private model media.

## API for local clients

Send a signed-in request with the existing CSRF header to `POST /api/v1/imports/tiktok`. The server returns HTTP 202 with a job object. Check `GET /api/v1/jobs` for progress and `result.album_id`. An example for two link-only posts follows.

```json
{
  "model_id": 7,
  "album_title": "TikTok posts",
  "mode": "links",
  "links": [
    "https://www.tiktok.com/@studio/video/7123456789012345678",
    "https://www.tiktok.com/@studio/photo/7123456789012345679"
  ],
  "limit": 100,
  "download": false,
  "rights_confirmed": true
}
```

Use `album_id` in place of `album_title` to select a specific private album. The `profile` mode takes a `profile` string. The `live` mode uses the installation's configured account. The `saved` mode takes `account_id` and optionally `video_ids` as an array of text IDs. Keep IDs as strings to avoid rounding. For `archive`, send multipart form fields with `mode=archive`, `profile`, `file`, `model_id`, `album_id` or `album_title`, `limit` and `rights_confirmed=1`. Keep credentials out of import requests.
