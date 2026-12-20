# Model Manager 1.15.0 — Reddit bulk import

See [Reddit instructions](docs/REDDIT.md) and the new verification entry. The following release notes are retained from 1.14.0.

---

# Model Manager 1.14.0 Full

[Unlimited website crawling](docs/UNLIMITED-CRAWL.md) is now available in the CMS and legacy crawler. Select **Unlimited crawl** for a particular run. Follow counts in the corresponding job queue and cancel at any time. A retry starts from the original URL. Standard limits remain in place for other runs. No new runtime package or catalog migration is required.

# Model Manager 1.13.0 Full

[Web crawling settings](docs/ROBOTS.md) apply across the catalog. Use **Ignore robots** in Settings or run `bash mm.sh robots ignore`. Run `bash mm.sh robots respect` to turn checks back on. New jobs and requests pick up changes without a restart. Earlier failures remain available for manual retry. You can upgrade directly from an earlier Full installation.

# Model Manager 1.12.0 Full

[Photo sources and exact copies](docs/PHOTO-SOURCES.md) now load inside Edit media details. Results show a local thumbnail beside title, source links, dimensions, format and size. An explicit action fetches metadata from the image's saved original publisher page. This is source attribution and exact-file matching; no person identification or external image upload is added.

The upgrade instructions use the existing configuration chooser, so they do not assume an old installation directory. After stopping the previous Model Manager, `bash mm.sh start --auto-port` can choose an available port. The feature reuses existing tables and packages.

# Model Manager 1.11.0 Full

[Search DuckDuckGo images from a model profile](docs/DUCKDUCKGO.md). Use the saved model name and configurable keyword phrases, preview the queries, save settings or start a background import. Imported images remain private and unreviewed. The queue reports saved, skipped and failed files and supports cancellation and retry.

This release extends 1.10.1 and includes the separate Termux sharing repair. It requires no new Python dependencies, provider API credentials or database migration. Follow the side-by-side upgrade commands in the feature guide.

# Model Manager 1.10.1 Full

[Upgrade and finish a folder upload](docs/UPLOADS.md). Rejected files leave the retry queue. The browser supports a server countdown, manual pause, duplicate checks and a local report. Administrators have 240 attempts per minute. Other accounts keep 120 per hour. No new dependencies or database migration are needed.

# Model Manager 1.10.0 Full

[Import the Eporner directory](docs/EPORNER.md) through Administration or Integrations. The preset retains every supplied filter on pages 1, 2 and 3. Preview names, review matching names and add selected profiles as private drafts. Optional profile jobs link to their draft for field review. This upgrade from 1.9.0 needs no new tables or packages.

# Model Manager 1.9.0 Full

[Upgrade and enable Android sharing](docs/SHARED_URLS.md). Open **Administration → Shared URLs** for automatic profile detection, a searchable page archive and editable routes. **Markup** isolates a static preview and **HTML source** shows the saved document. Review details before linking a model. URLs outside the built-in patterns go to the page inbox. No provider login is required.

Stop older workers before installing. Migration 3 adds a table to the existing database. SQLite backups include the stored HTML. Use the new program folder for startup.

# Model Manager 1.8.0 Full

[Install and import media](KEYLESS.md)

All 23 source cards offer **Import URLs → Download media**, **Upload media**, **Import archive** and **Save a link**. The download option reads public HTML or a direct photo or video URL without provider APIs, cookies or a browser session. A site may expose only previews or deny automated access. Use a media ZIP or a saved MHTML page with embedded files when you have permission.

A bookmark no longer prevents downloading a file from the same URL. An unsuccessful public download gives a reason in the queue with an archive fallback. Existing settings and records remain in place. Historical account sync jobs stop when API connections are disabled. See [release checks](SETUP-CHECKS.md).

# Model Manager 1.7.0 Full

Start with [the Termux upgrade and import guide](KEYLESS.md). All 23 entries now work without third-party credentials. Existing settings are preserved. Use **Integrations** for files, archives and private links. Use **Job queue** for results. No universal account synchronization is included.

Legacy upscaling defaults to local execution. Review old queued jobs if you have a remote upscaler. The 1.6.0 FaceFix2 changes are included. Local comparison remains optional. See [release checks](SETUP-CHECKS.md).

# Model Manager 1.6.0 Full

Use the [automatic face service guide](docs/FACE_ENGINE.md) for Termux installation and control. The service is optional and starts only when requested. It compares opted-in images within a known model’s enrollment. The full edition retains the CMS, importers, queue and previous SQLite schema. Stop older services and preserve your existing data settings when upgrading.

# Model Manager 1.5.1 Full

The 1.4.0 and 1.5.0 saved-page importers required base64. This release also reads binary, 7bit, 8bit, quoted-printable and raw media without an encoding header. Existing profile scan restrictions remain in place.

Use [Full setup](FULL-SETUP.md) with your previous project folder. Keep the original data path. The installer takes a verified SQLite snapshot before initialization. It does not copy media into the snapshot. Back up media separately. The 1.4.0 and 1.5.0 schema and dependencies still apply.

After launch, refresh the browser and open **Job queue**. Select **Import saved file** on an affected job. Confirm the model, reselect the original MHTML/MHT file or an authorized media ZIP and confirm permission. This creates a new job. Earlier records remain in the queue. The [Facebook guide](docs/FACEBOOK.md) explains the new counters and fallback options.

# Model Manager 1.5.0 Full

## Bulk TikTok album import

Go to **Models → choose a model → Import TikTok posts**. Choose a source, select or name a private album, confirm permission and queue up to 100 posts. Open the result from **Job queue → Open album**.

Public profiles and pasted links can attempt authorized file downloads. Use a ZIP of local media for reliable video and photo imports. Administrators can also choose stored posts or use a connected account for recent video links and optional covers. See [TikTok album imports](docs/TIKTOK-ALBUMS.md) for limits and file naming.

Stop the old server and workers before following [Full setup](FULL-SETUP.md). This release uses the existing 1.4.0 database and dependencies. Use the same private data directory. Earlier releases are documented below.

# Model Manager 1.4.0 Full

Use [Full setup](FULL-SETUP.md) for installation or an upgrade from 1.3.1. Stop the prior web and worker processes before switching. No database schema or dependency changes are needed from 1.3.1.

[Facebook bulk download](docs/FACEBOOK.md) saves media privately to a selected model and offers a ZIP in the job queue. The public URL option respects site restrictions. Saved exports and direct links use no Facebook API credentials.

The following notes describe earlier releases. Use the new Full installer for this version.

# Model Manager 1.3.1

## Upload recovery

Version 1.3.1 fixes repeated upload failures after an interruption.
It needs no new dependencies or schema changes from version 1.3.0.
Before switching versions, check which files were already saved. A
batch started in an earlier release has no retry IDs.

## Resume an interrupted upload

Keep the upload dialog open. In a new tab, open
[the health page](http://127.0.0.1:8765/api/v1/health) on the same host and port
shown in the upload tab. A healthy response includes `"status":"ok"` and the
server version. Version 1.3.1 also reports `"upload_retries":true`.

- **No reply**. Return to Termux. If Model Manager has stopped, run
  `bash start_v1.sh --host 127.0.0.1 --port 8765` from the same project
  folder. Replace 8765 with the port in the upload tab. Wait for the health
  page to respond, then tap **Upload media** in the original dialog.
- **Server online, file unreadable**. Check **Media library** in a separate
  tab. Copy missing files to a local folder you can open, choose just those
  files again, and confirm permission. A moved or deleted file can cause this.
- **Server online, transfer failed twice**. Try one small local JPEG. Check
  Termux for a process exit and use `df -h "$HOME"` to check free storage.
  Save the message, version and last few relevant lines from Termux for support.
  Remove passwords, setup tokens and private paths before sharing them.
- **Worker stopped**. Direct uploads can continue in 1.3.1. Queued imports
  and processing wait for a worker. After uploads finish, press Ctrl+C and
  start the launcher again.
- **Upload limit reached**. Wait for the rate limit to reset. Each POST
  counts toward the default 120 attempts per account per hour. The server
  accepts up to 64 MiB per file and 32 million pixels per image.

The upload dialog keeps failed and unattempted selections checked. Confirmed
successes leave the list. For a transfer failure the browser checks the server
and retries the affected file once if safe. If the server cannot answer, the
batch pauses. The app checks for a previous save when you retry from the same
dialog. Closing it, refreshing, or choosing a new batch discards those retry
IDs. Check the library before reselecting files or retrying a batch started
in an older release. A check of server health cannot tell you whether a
particular image was saved.

## TikTok data

Administrators can save the authorized account’s profile and up to 100
recent public video records. In the installed project, run
`.venv/bin/python -m modelmanager tiktok configure` and enter a user access
token at the hidden prompt. Use **Integrations → TikTok data → Import from TikTok**.
The default metadata-only import leaves the media library unchanged.

Each successful import replaces that account’s saved profile and video list.
See [TikTok setup and storage](docs/TIKTOK.md) for optional profile and stats
permissions, private token storage, and how to clear data.

## Select files for a model

1. Open the model and tap **Upload media**. Use **Choose files** or, if your
   browser offers it, **Choose folder**. Folder selection includes supported
   media in subfolders. Choosing again replaces the current list.
2. The files start checked. **Clear selection** keeps the list so you can
   pick individual files. **Select all** includes every page in the batch.
   The count and size reflect what will be sent.
3. Check the model, confirm permission separately and tap **Upload media**.
   A single file can have a custom title. A batch uses the filenames.

The app sends checked files one at a time. If a request fails, successful
uploads leave the list and unsent files stay selected for retry. A rate limit
pauses the batch. The default server limit is 120 attempts per hour per account
and 64 MiB per file. Closing the dialog drops the remaining queue. An upload
already in progress may still finish.

## Look up a model

1. As an administrator or model, open **Create a model** or **Edit profile**.
   Enter a display name and pause, press Enter or tap outside the field.
2. Choose **FreeOnes**, **OnlyFans** or **Babepedia**. To supply the exact
   address first, choose **Use a link or @handle**. For OnlyFans, prefer
   the creator’s actual handle. A name can point to the wrong account.
3. Check the name and source. Select the fields you want and choose
   **Apply selected**. Existing values stay unchecked, including conflicts.
   **Evidence only** keeps the selected observations out of the form.
4. Choose **Create model** or **Save profile**. Sources stay in private
   evidence. A profile link appears in the profile only if you add it.

**Paste text** accepts a copied public profile and its source link, or a
UTF-8 text file. It works without contacting a provider. See the
[lookup guide](docs/INTEGRATIONS.md#model-editor-lookup) for supported
formats, comparison, and access limitations.

## Upgrade from 1.0.0, 1.0.1, 1.1.0, 1.2.0, 1.2.1 or 1.3.0 on Termux

Stop the old web server and workers with Ctrl+C. Back up your data directory
and any media stored elsewhere. Keep the old project folder where it is.

From the old project directory, run the following commands after downloading
the standalone updater to Android Downloads.

```bash
.venv/bin/python -I "$HOME/storage/downloads/ModelManager-1.3.1-upgrade.py" &&
cd ../ModelManager-1.3.1 &&
bash start_v1.sh --auto-port --host 127.0.0.1
```

Use the actual download name if Android changed it. Append `--dry-run` to
the Python command alone to check the upgrade without writing any files.
The updater includes the release ZIP, checks its SHA-256 and validates the
internal file list. It creates a sibling directory, links to your existing
Python environments and makes a private copy of a standard local `.env`.
It leaves custom edits in the previous folder. Your existing environments
must work, and moving or deleting that folder will break the links.
A later change to one copy of `.env` does not change the other copy.

The updater can follow environment links created by the previous updater.
Keep every older project that hosts an environment. If you have a linked
or multiline configuration file,
relative storage paths, or a customized installation, use the full ZIP.
Preserve your own settings and use absolute data paths. See [installation](docs/INSTALL.md).
The default data directory remains `~/.imagespider`. For upgrades from releases before 1.3.0, the first launch adds two
TikTok tables and automatically backs up existing SQLite data before migration.
For MariaDB, make a separate database dump first. No new Python dependencies
are required. Both installations use the same data with the same configuration.
Returning to
the older app does not undo edits you saved in the new one.

## Start the server

Use the address printed when the web server starts. The optional
`--auto-port` flag tries the requested port and up to nine higher ports if
another service already holds it. The search stops at 65535. The setting
only applies to this launch. Omit the flag to require a fixed port.
On POSIX systems the combined launcher locks the data directory so
a second combined launcher cannot start against it. Previous versions,
separate web and worker commands and other data directories are outside
that guard. Stop old processes before upgrading.

## Organize your first group

1. Sign in as an administrator or model and open **Review inbox → Unassigned**.
2. Check the original source. Select individual items or use the shortcut
   for items with the same single suggested name, owner and source on this
   page. The shortcut replaces your selection. Page changes clear it.
3. Select **Organize**. Create a temporary profile or search your managed
   profiles. To create a private album at the same time, enter an album title.
4. Confirm after checking the selection. All selected items become private.
   The profile owner gains management access. Original file ownership,
   media rights and any existing album memberships stay in place.
5. Return to **Temporary profiles** or **Evidence**. Check the source and
   select **Use this name** to save a private draft. You can also add a
   documented name manually as evidence on the profile. Publishing requires
   a separate action and the normal permissions.

A conflict on any selected item cancels the entire batch. Refresh the inbox
if another reviewer assigned an item first. To correct an assignment, open
the media and choose **Assign a model**. You can clear that assignment.
Remove any unwanted album memberships separately.

## Earlier review inbox changes in 1.1.0

The inbox now pages through unassigned media, temporary profiles, pending
evidence, ownership claims and authorized comparison results. The interface
shows 24 items at a time. The batch endpoint accepts 1–50 distinct items.
Unassigned searches match title, source URL or platform. The profile picker
can search beyond the first 50 managed profiles.

New imports tie explicit source text to individual media. Account names
identify publishers. Older suggestions remain visible for context and cannot
be applied directly to temporary profiles. Duplicate imports keep their
original metadata. Source text requires review before a profile is renamed.
No unknown person is identified by a face. Temporary labels are generated
when you confirm a selection. Comparisons require a known consenting model
and separately authorized input images.

New comparison jobs retain only the number checked in job history. Previously
stored job results are filtered when displayed. Removing consent clears current
scores, and removing a reference invalidates dependent comparisons. Historical
database snapshots and backups retain their original contents.

See [verification](docs/VERIFICATION.md) for tested environments and limitations.
