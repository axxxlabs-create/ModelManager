# Model Manager 1.14.0 — Photo sources and exact copies

Open **Media library → a photo → Edit details → Find image sources**. The results load inside the editor. Each row places a local thumbnail on the left and a list of information on the right.

This feature provides source attribution: exact copies already indexed in your accessible collection and metadata from the photo's saved original page. It does not search the internet for a person's identity, perform face recognition, or infer who appears in a photo.

## What is displayed

| Result | Information |
| --- | --- |
| Selected image | Local thumbnail, catalog title, dimensions, format, size, source platform and original source link when available |
| Exact copies | Up to 50 active, accessible images with the same indexed SHA-256 digest, each with its own local thumbnail and saved metadata |
| Original source page | Page title, description, publisher, publication date, original URL, final URL, canonical URL and page license link when those fields are published |

Copies are matched using the saved full-image SHA-256 digest. Uploaded images are normalized by the existing media pipeline, so this is the digest of the stored file. A crop, edit or recompression may have a different digest and will not match. The lookup excludes the selected item, deleted items and images the signed-in account cannot access.

An exact copy shows another occurrence of the same stored file. It does not establish a person's identity, the photographer, copyright ownership or a license. Page titles, dates, captions and license links are attributed to the page that published them. They are not verified facts about the selected photo.

## Use the panel

1. Open a photo you manage and choose **Edit details**.
2. Choose **Find image sources**. This first step uses only the existing catalog and cached source information.
3. Review the selected image and exact-copy rows. Their metadata is displayed beside the thumbnails.
4. If an original public source URL is saved, choose **Load source page info**. This requests that page and displays its published metadata in the same editor. Your photo is not uploaded to a search provider.
5. Use the source links to review context. Loading results does not save or replace edits to the photo's title, description, tags or profile assignment.
6. Use the editor's normal save button when you are ready to save your own changes.

Loading/error/empty states remain inside the panel. Closing the editor prevents late responses from updating another dialog. The panel is available for image records, not videos or bookmarks.

## When information is unavailable

- **No saved source:** The panel can still show exact local copies. A local upload without an original URL cannot load publisher-page metadata.
- **No indexed digest:** The panel reports that exact-copy matching is unavailable. It does not silently switch to facial or appearance matching.
- **No matching copies:** The selected image and any available source information remain visible.
- **Direct image URL:** The source is reported as an image file; it may have no page title, description or publication metadata.
- **Blocked page:** A login wall, CAPTCHA, access restriction, source-host robots rule in the default mode, oversized response or network error is reported. The application does not work around those restrictions.
- **Changed photo or permissions:** A source refresh is rechecked before saving its cache. A removed or reassigned image, changed original source or changed account access prevents a stale cache write.

## Privacy and bounds

The lookup is available only to users who can manage the selected photo. Exact-copy results still use the existing visibility checks. A public result does not expose manager-only original-source details to another account.

Thumbnails come from the application's existing protected image endpoints. The panel does not load third-party image URLs. The explicit source-page action sends a normal request for the previously saved public page URL; it does not send the selected photo's bytes. It uses the existing guarded client, including public-address validation, redirect checks, [configurable source-host robots checks](ROBOTS.md) and bounded reads.

Page responses are limited to 1 MiB. Source refreshes are limited to twelve per account per hour. Only a small set of normalized text fields and safe URLs is cached, with a 64 KiB storage limit per entry. Raw HTML is not stored by this feature. Cache entries use the existing settings table and are bound to the original source URL and image digest, so no database migration or new application package is needed.

## Install and recover from the earlier setup error

The earlier message `Use --from followed by your old project directory` meant the supplied old installation directory did not exist. The program extraction completed, but setup stopped before copying configuration or initializing the database. Use the configuration chooser instead of assuming the old folder name.

Download `ModelManager-1.14.0-Full.sh` into Android **Downloads**. Finish active uploads and stop the previous Model Manager server and workers with **Ctrl+C**. If you use separately managed boot or face services, stop them using that installation's controls.

```bash
bash "$HOME/storage/downloads/ModelManager-1.14.0-Full.sh" --no-start &&
cd "$HOME/ModelManager-1.14.0-Full" &&
bash mm.sh start --auto-port
```

When prompted:

1. Choose the numbered entry for your actual existing Model Manager installation. The chooser lists matching program folders directly under Termux home that contain configuration.
2. If the old installation is elsewhere, choose **p** and enter its real full path.
3. Press **Enter** only if the existing installation uses the standard `~/.imagespider` data directory or the current shell settings.
4. Check the printed data/database path before accepting reuse. An existing SQLite database receives a checked backup. Back up MariaDB separately using the instructions in `FULL-SETUP.md`.

To locate old program entry points without printing configuration secrets:

```bash
find "$HOME" -maxdepth 4 -type f -name start_v1.sh -print
```

The parent directory of the relevant old entry point is the folder to enter after selecting **p**. A previously extracted folder with no saved configuration is not a substitute for the old installation's settings.

`--auto-port` selects a nearby free port for this launch. Open the exact address printed in Termux, then reload the browser and check that the footer shows **1.14.0**. Stop the old Model Manager first: selecting a different port does not remove the shared data-directory lock or authorize running two versions against one catalog.

If 1.14.0 is already extracted, continue directly with:

```bash
cd "$HOME/ModelManager-1.14.0-Full" &&
bash full_setup.sh --no-start &&
bash mm.sh start --auto-port
```

If you want to finish the earlier 1.11.0 installation instead, the same commands work after changing the directory to `ModelManager-1.11.0-Full`. The inline source panel was introduced in 1.12.0 and uses the workspace crawl setting from 1.14.0 onward.

## API and files

| Endpoint | Behavior |
| --- | --- |
| `GET /api/v1/media/<id>/source-lookup` | Local exact-copy results and valid cached page information; no source request |
| `POST /api/v1/media/<id>/source-lookup/refresh` | Load the record's saved original URL; empty JSON body and existing CSRF token required |

Both responses contain `query`, `items`, `source_info`, `can_refresh`, `notice`, `truncated` and a method description. The refresh endpoint does not accept a replacement URL in its body. The source remains bound to the image's existing catalog record.

Implementation: `modelmanager/photo_sources.py`, the registered application blueprint and the existing editor's JavaScript/CSS. Tests and actual verification results are in the full ZIP and `docs/VERIFICATION.md`.
