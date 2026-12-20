# TikTok posts in model albums

Robots checks in this guide describe the default behavior. Administrators can change them for the whole workspace in [Web crawling settings](ROBOTS.md).

The seven account connectors are disabled by default, even if the old installation saved credentials. The standard importers ignore provider tokens. To use the separate administrator tools, an operator must explicitly set `MM_ENABLE_PROVIDER_APIS=1` in the private environment for both web and worker processes and restart them. Leave it unset or at `0` for API-free use.

Use [Import TikTok posts](TIKTOK-ALBUMS.md) on a model bio to create or fill a private album. This guide covers the separate administrator account snapshot. Under **View details**, choose **Import TikTok posts** to assign selected saved links to an album.

# TikTok storage in Model Manager 1.3.0

Use **Integrations → TikTok data** as an administrator. Model Manager keeps the
latest profile and the selected number of recent public video records for each
authorized account. The default is 20 videos. The maximum is 100.

## Set up the authorized account

You need a TikTok developer app with approval for the products you use and a
user access token issued after the account holder grants permission. Follow
[TikTok's Display API guide](https://developers.tiktok.com/doc/display-api-get-started/)
to obtain authorization. Model Manager accepts an existing token. It has no
TikTok sign-in callback, automatic refresh or third-party account search.

From the installed project folder, use the same service account and data
directory as the web server and worker. Enter just the token when prompted.
Input stays hidden. Keep credentials out of chat, URLs, shell history and
shared Android storage.

```bash
.venv/bin/python -m modelmanager tiktok configure
.venv/bin/python -m modelmanager tiktok status
```

The default permissions are `user.info.basic,video.list`. For all supported
fields, run the following command instead, only if the account has already
granted all four scopes. This setting selects fields to request. It cannot
grant access.

```bash
.venv/bin/python -m modelmanager tiktok configure --scopes user.info.basic,user.info.profile,user.info.stats,video.list
```

For profile details without videos, omit `video.list`. For just the display
name, app-specific ID and avatar path, use `--scopes user.info.basic`.

| Granted scope | Stored when returned |
| --- | --- |
| `user.info.basic` | App-specific `open_id`, display name and query-free avatar URL |
| `user.info.profile` | Username, bio, profile URL and TikTok verification flag |
| `user.info.stats` | Followers, following, total likes and public video count |
| `video.list` | Public video IDs, titles, descriptions, share links, posting time, dimensions, duration, AI-generated flag, views, likes, comments and shares |

## Import and inspect

1. Start both services with `bash start_v1.sh --auto-port`. If they are already
   running, reload **Integrations → TikTok data** after updating the token file.
2. Choose **Import from TikTok**. The token selects the publishing account.
   A model selection only organizes new library items.
3. Choose the video limit. **Metadata only** leaves the media library alone.
   **Also save links** creates private source links. **Save links and cover
   images** also attempts to download permitted covers. You can assign these
   new items to a model. The import does not change a model's name or bio.
4. Confirm permission and choose **Queue import**. Check **Job queue** and
   return to **TikTok data → View details** when it finishes.

Each successful sync replaces this account's previous snapshot, including
its video list. A smaller limit discards older video rows outside that limit.
A profile-only sync clears the account's prior video rows. A failed or
cancelled sync retains the previous snapshot. A later import for a different
app-specific account ID creates a separate entry. There is one active credential
per installation. The account name is never an identity match.

The worker requests up to five pages of 20 records. More on TikTok means
the API indicated there were additional results. Blank or absent statistics
mean unavailable. Zero is a value. Signed cover links are transient inputs.
The database stores no embedded HTML, raw provider responses or original
TikTok video files. Some avatar URLs may stop working without their signatures.
The admin screen does not automatically load remote images.

## Rotate credentials or remove data

The hidden prompt writes `tiktok-credentials.json` in the private data
directory, normally `~/.imagespider`. It is a plaintext file with owner-only
read and write permissions (0600). Protect the device and exclude this file
from shared backups. The database, job results and status output do not
contain the access token. The file is read again for each import.

An existing `MM_TIKTOK_ACCESS_TOKEN` in the environment or project `.env`
takes precedence over the file. Use `MM_TIKTOK_SCOPES` with that token.
Restart web and worker together after environment changes. For the local
file, repeat the configure command with a fresh user token when the old
one expires. Status reports local configuration only. An API request is
needed to check provider acceptance.

| Action | Effect |
| --- | --- |
| **Clear data** on a TikTok account | Removes the profile and video rows from the active database. Pending connected and saved account imports must be queued again. Public links and ZIP jobs are independent. |
| `.venv/bin/python -m modelmanager tiktok clear` | Removes the local credential file. Environment settings and saved snapshots remain. |
| Disconnect the app through TikTok | Revokes provider access. Separately clear local credentials and retained data as appropriate. |

Previously imported media, evidence, audit entries and backups have separate
lifecycles. Private media and evidence already committed before an interrupted
import remain available for review. Complete any required removal of that
content and backups separately.

## Storage and API

The additive version 2 migration creates `mm_tiktok_accounts` and
`mm_tiktok_videos`. The account has a unique case-sensitive `open_id`.
The video key is the local account ID plus the video ID as text. Counts use
64-bit integer columns. The API encodes counts above JavaScript's safe integer
range as decimal strings. Times shown in the API are Unix seconds.

The endpoints below require an administrator session. Mutations also require
the normal CSRF header. Never submit provider credentials to these endpoints.

| Method and path under `/api/v1/integrations/tiktok` | Purpose |
| --- | --- |
| `GET /accounts` | Saved accounts, configured scopes and credential source |
| `GET /accounts/{id}/videos` | One account and its saved videos |
| `POST /collect` | Queue an authorized import |
| `DELETE /accounts/{id}` | Clear the saved snapshot with JSON body `{"confirm":true}` |

Lists accept `page` and `per_page`. The default page size is 20. An example
metadata-only POST body follows.

```json
{
  "account": "me",
  "limit": 20,
  "metadata_only": true,
  "download": false,
  "model_id": null,
  "rights_confirmed": true
}
```

For older clients that omit `metadata_only`, imports with video permission
still add links. Set `metadata_only` to false to add links and `download`
to true to include covers. Repeated imports use a stable video ID and media
kind per local owner. Existing catalog entries and assignments are preserved.
Jobs queued by earlier releases lack the credential binding and must be
submitted again. The worker will decline a job if the token or scopes change
after queuing.

## Troubleshooting

- **Token configured but job failed.** Check the issuer's expiry, app
  approval and granted scopes. Rotate the token, use the same server settings
  on web and worker, and submit a new job.
- **No videos.** Confirm `video.list` was granted and selected. Check that
  the authorized account has public posts. Profile-only mode sends no video request.
- **No covers.** Select the cover option and retry a fresh import while the
  temporary URLs are usable. The downloader checks network and robots rules.
- **Job stays queued.** Check the queue worker. The combined launcher starts
  both web and worker.

## TikTok references

- [User Info and field permissions](https://developers.tiktok.com/doc/tiktok-api-v2-get-user-info/)
- [Video list and cursor pagination](https://developers.tiktok.com/doc/tiktok-api-v2-video-list/)
- [Video fields and temporary cover links](https://developers.tiktok.com/doc/tiktok-api-v2-video-object/)
- [Server-side access token management](https://developers.tiktok.com/doc/oauth-user-access-token-management/)
