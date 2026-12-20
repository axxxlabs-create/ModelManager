# Model Manager 1.14.0 • Ignore robots

Use one setting for everyone who uses the same Model Manager catalog. It starts **off**, so an upgrade preserves the previous behavior.

## Switch from the web interface

1. Sign in as an administrator. Open **Administration → Settings → Web crawling**.
2. Turn on **Ignore robots** and select **Save crawl settings**.
3. Wait for **Robots rules are ignored.** To restore checks, switch it off and save again.

The General form has a separate Save button. Saving the site name or theme has no effect on crawling. If a save is unconfirmed, reload the settings page to verify the value or retry the save.

## Switch from Termux

Run one of these commands in the configured 1.14.0 project folder. They use the same database setting as the web interface.

| Purpose | Command |
| --- | --- |
| Show the current value | `bash mm.sh robots status` |
| Turn on Ignore robots | `bash mm.sh robots ignore` |
| Restore robots checks | `bash mm.sh robots respect` |

Both controls save the choice across restarts. Reload a settings tab that was already open when you made a change in Termux. The activity log records each change and whether it came from an administrator or the local command.

## What it changes

When enabled, Model Manager skips fetching and applying `robots.txt`, including its crawl delay. The public media importer and the unlimited website crawler also ignore the `noimageindex` directive in a page's robots meta tag. The built-in delay between requests, job limits, login checks, access responses, download limits and private network restrictions still apply. A site can still require sign-in, return HTTP 403 or 429, or present a challenge.

| Workflow | Where the setting applies |
| --- | --- |
| Import URLs, generic crawls and media downloads | Initial pages, supported redirects and file hosts |
| Facebook and TikTok public imports | Public pages and supported media hosts |
| Profile lookup and Eporner | Public previews, listing pages and profile captures |
| Termux shares and photo details | Online page capture and **Load source page info** |
| DuckDuckGo image jobs | Original image downloads from publisher sites |
| Legacy ImageSpider | Web crawling, auxiliary pages and mirrored images |

The setting applies to robots checks performed by Model Manager. Other tools and external providers control their own behavior. Local files, offline archives, bookmarks and local exact-copy lookups require no robots request.

Each request, worker job or legacy crawl takes a snapshot when it first needs the setting. New work uses the saved value without a restart. Work already using a snapshot finishes under that choice. Queued jobs pick up the value when they run, even if they were queued earlier.

**Failed jobs stay in the queue history.** Open **Job queue → Retry** for the job you want to run again. A Facebook profile job that failed on a robots denial can show **Retry** beside **Import saved file** once the setting is enabled and the destination is still available. Saved archives and expired direct links still need fresh input.

## Upgrade directly from an earlier Full installation

There is no need to install 1.12 first. Save `ModelManager-1.14.0-Full.sh` in Android Downloads. Finish active uploads. Stop the old foreground launcher and any separate workers with **Ctrl+C**. For a managed background launcher, use `bash mm.sh boot stop` in the installation that started it. If the face service is running, use `bash mm.sh faces stop` from the current configured installation.

The face service's **Boot entry conflict** message concerns the folder used after a reboot. You can stop the running service separately. To transfer face auto-start, use `bash mm.sh faces boot-off` from the old folder that reports **Boot entry enabled**. Once the new installation and face setup are working, use `bash mm.sh faces boot-on` there if you want it to start after a reboot. This release leaves existing boot scripts in place.

Run the installer in Termux.

```bash
bash "$HOME/storage/downloads/ModelManager-1.14.0-Full.sh" --no-start &&
cd "$HOME/ModelManager-1.14.0-Full" &&
bash mm.sh start --auto-port
```

Choose the existing installation that holds your working settings. Choose **p** to enter its actual path if it is elsewhere. Press **Enter** for the default only if you use the standard `~/.imagespider` catalog or your current shell configuration. Check the displayed data and database paths before reuse. Setup takes a checked SQLite snapshot. Back up a MariaDB catalog separately.

Open the exact address printed by the launcher and check the footer for **1.14.0**. Run the web server and queue workers from the same release. Older workers cannot read the new option. To enable the option before starting the server, run `bash mm.sh robots ignore` in the new folder after setup and before the start command.

## Local interface

Administrators can use `GET /api/v1/admin/settings` to read the boolean `ignore_robots`. A CSRF-protected `PATCH /api/v1/admin/settings` with `{"ignore_robots":true}` enables it. Use `false` to restore the default checks. Omitting this field leaves the setting alone. Individual import requests cannot override it.

The setting uses the existing `mm_settings` table. It needs no new runtime dependency or schema migration. Each separate catalog has its own value.
