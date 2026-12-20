# Model Manager 1.14.0 • Unlimited website crawling

Choose **Unlimited crawl** for a single website job when you want to follow every new eligible link. It starts off for each new form. Existing queued jobs keep their original limits.

## Start a crawl

1. Sign in as an administrator and open **Import media**. Select **Crawl the same website**.
2. Enter the starting public page, one URL per line. Start with one website to keep the worker available for other jobs. Choose a model only if the site belongs in that profile.
3. Check **Unlimited crawl**. The maximum pages field becomes inactive. To save the files, also check **Download discovered media into managed storage**. Leave it off to save private source records.
4. Confirm permission after changing the options and select **Queue import**.
5. Open **Job queue**. Watch pages visited, pages pending, items saved, skips and errors. The pending count can grow as pages reveal new links.

The CMS follows the starting scheme, hostname and port. A page can reference media on a separate public host. Page navigation stays on the original site. Start with the final public address if a site redirects from the bare host to www or from HTTP to HTTPS.

| Setting | Ordinary crawl | Unlimited crawl |
| --- | --- | --- |
| CMS pages | 10 by default, up to 25 | No total cap |
| CMS discovery time | 3 minutes | No overall deadline |
| CMS discovery results | Up to 200 media items | No total cap |
| Pending page URLs | Bounded in memory in the ordinary CMS crawler | Temporary disk queue, no count limit |
| Legacy pages and depth | 200 pages and depth 2 by default, up to 1,000 and 5 | No page or depth cap |
| Legacy media discovery | Up to 100 images and 20 videos per page | No per-page count cap |

If you use **Legacy tools → Website crawler**, enter the URL, check **Unlimited crawl**, choose the delay and optional local image downloads, then select **Start unlimited crawl**. This tool follows the starting hostname and writes to its own index. Its job controls are on the legacy page.

## Stop, retry and check storage

Select **Cancel** in the CMS job queue or **Cancel crawl** in the legacy queue. A request, delay or file operation already in progress can take time to finish. Saved records stay in the catalog. **Retry** starts a fresh scan from the starting URL with the same options. The CMS skips previously saved matching items in the same destination. The legacy index keeps unique URLs. A restart does not restore the temporary list of unvisited pages.

The CMS result preview shows up to 50 saved IDs and 10 warnings. The counters cover the full run. Look in **Media library** for the actual records. Unassigned imports are available for review. If a profile was transferred, archived or had permission withdrawn, start a new job with an eligible destination.

A calendar, filter or search page can keep generating new URLs forever. Follow the counters and cancel when you have enough. Each active crawl occupies a worker. Check available space with `df -h "$HOME"` for a standard installation. The temporary queue lives in private storage and is released when the job ends. Stored media and catalog entries continue to use disk space. The queue checks for 64 MiB of free space, and the CMS requires 128 MiB before a download. Free space before retrying a low-storage failure.

## What still applies

- Each network request has its own timeout and response size limit. The CMS accepts up to 3 MiB per page and 20 MiB per downloaded file. Pathological pages whose URLs expand beyond a 32 MiB parser budget can be rejected. The CMS keeps existing limits on metadata fields and pending profile suggestions.
- Public-address checks, login restrictions, request pacing and the workspace robots choice still apply. HTTP 429 stops the crawl. Wait before retrying. A failed child page can appear as a warning while other pages continue.
- **Administration → Settings → Web crawling → Ignore robots** is independent of **Unlimited crawl**. It starts off and applies to new jobs when they begin. To check the saved value in Termux, run `bash mm.sh robots status` in the configured program folder.
- This release changes recursive website crawling. The separate DuckDuckGo image search, social importers, directory jobs, one-page downloads and archive tools keep their own limits. The generic CMS crawler accepts ordinary website URLs. It requires no provider API key or browser session.

## Upgrade in Termux

Save **ModelManager-1.14.0-Full.sh** to Android Downloads. You can upgrade directly from an earlier Full installation. No intermediate release is required. If Downloads is unavailable, run `termux-setup-storage` once and grant storage access.

Finish uploads and stop the old foreground launcher and separate workers with **Ctrl+C**. For a managed background server, run `bash mm.sh boot stop` in the installation that started it. If the face service is running, run `bash mm.sh faces stop` there. Keep the old folder until the upgrade is verified. Check `bash mm.sh boot status` and `bash mm.sh faces status` before enabling startup in the new folder. If moving an existing startup entry, use `bash mm.sh boot disable` for the web server or `bash mm.sh faces boot-off` for the face service in the **old folder that owns that entry**. A conflict means another file is present. Leave unrecognized boot scripts alone. You can start the new web server manually without enabling a boot entry.

```bash
bash "$HOME/storage/downloads/ModelManager-1.14.0-Full.sh" --no-start &&
cd "$HOME/ModelManager-1.14.0-Full" &&
bash mm.sh start --auto-port
```

Choose the installation containing your **working settings** when setup lists configurations. Choose **p** to enter its actual path if necessary. Verify the displayed data path and database before continuing. The normal catalog is in `~/.imagespider`. Setup checks a SQLite backup. Back up MariaDB separately if you use it. The ZIP contains the same program and can be used instead of the installer.

Open the address printed in Termux. If port 8765 is occupied the launcher can select a free port. Verify the footer shows **1.14.0** and your catalog is present. Run the web server and worker from the same release. Reopen **Import media** if an older cached form is still on screen.

## Local clients

Use the existing authenticated administrator session and CSRF token. For a CMS crawl, send a JSON body to `POST /api/v1/imports`.

```json
{
  "urls": ["https://example.org/gallery"],
  "mode": "crawl",
  "unlimited": true,
  "download": false,
  "rights_confirmed": true
}
```

Set `unlimited` to the boolean `true` to ignore `max_pages`. Omitting it or sending `false` keeps ordinary behavior. A batch accepts up to 20 starting URLs, each creating a separate job. Use `POST /api/v1/jobs/{id}/cancel` or `POST /api/v1/jobs/{id}/retry` for that job.

Legacy form clients can send `unlimited=1` to `POST /api/jobs/crawl` or `POST /api/crawl`, with the existing `url`, `delay` and optional `download_images` fields. Use `POST /api/jobs/{id}/cancel` in the legacy interface.
