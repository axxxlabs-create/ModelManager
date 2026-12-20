# Model Manager 1.15.0 for Termux

**[Unlimited website crawling](docs/UNLIMITED-CRAWL.md)** is available for each administrator crawl. Open **Import media → Crawl the same website** or **Legacy tools → Website crawler**. Select **Unlimited crawl** and use the corresponding queue to monitor or cancel it. Ordinary limits remain the default.

**[Web crawling settings](docs/ROBOTS.md)** let an administrator switch **Ignore robots** on or off for the entire catalog. Open **Administration → Settings → Web crawling** or run `bash mm.sh robots status` in Termux. The default follows robots rules.

**[Photo source details and exact copies](docs/PHOTO-SOURCES.md)** appear inside Edit media details, with a thumbnail on the left and metadata on the right.

**[DuckDuckGo image scraping from a model profile](docs/DUCKDUCKGO.md)** uses the model name and saved keyword phrases, without an API key.

[Import Eporner models](docs/EPORNER.md) from three filtered directory pages. Sign in as administrator and open **Eporner import**.

For Android shares, [enable the URL receiver](docs/SHARED_URLS.md) after setup.

**23 sources offer Import URLs → Download media.** Paste a public post, page or direct file link to save photos and videos privately. You can also upload files, import an archive or save bookmarks offline. Reddit has a separate authorized bulk import and saved-file options. No provider keys, OAuth tokens, bots, cookies or third-party account setup are required. Your local CMS login still protects the library.

## Upgrade your existing installation

1. Save **ModelManager-1.15.0-Full.sh** in Android **Downloads**. If needed, run `termux-setup-storage` once, grant access and wait for it to finish.
2. Let active uploads finish. Stop the old server and any separate workers with **Ctrl+C**. For managed services, run `bash mm.sh boot stop` and `bash mm.sh faces stop` in the old project if you started them. If you used automatic startup, disable old entries with `bash mm.sh boot disable` and `bash mm.sh faces boot-off`.
3. Keep the old installation and back up your media and settings. Setup takes a checked SQLite snapshot and reuses your data folder. Back up MariaDB separately if you use it.
4. Run the installer without an assumed `--from` folder. Select the actual previous installation from its configuration menu, or choose `p` and enter its full path.

```bash
bash "$HOME/storage/downloads/ModelManager-1.15.0-Full.sh" --no-start &&
cd "$HOME/ModelManager-1.15.0-Full" &&
bash mm.sh start --auto-port
```

Press Enter at the configuration menu only if your existing installation uses the standard `~/.imagespider` data directory or the current shell settings. Read the printed data/database path before confirming. `--auto-port` chooses an available port for this launch after the old Model Manager processes have stopped.

Check the data path in Termux and sign in with your existing login. Open the printed address, usually [127.0.0.1:8765](http://127.0.0.1:8765). Reload the browser and check for 1.15.0. The installer copies existing private settings into the new program folder and leaves the old installation in place. Only run one version against your data.

**Previously saved tokens stay inactive by default.** The separate administrator account connections and third-party legacy downloader are disabled. Old queued jobs that require an account stop with a message. Start a new import with a public URL or files. Previous local TikTok snapshots remain available to administrators. The shared URL archive uses one new database table.

## First installation

For a fresh installation use this command instead. Installation needs internet access for software packages.

```bash
bash "$HOME/storage/downloads/ModelManager-1.15.0-Full.sh" --defaults --no-start &&
cd "$HOME/ModelManager-1.15.0-Full" &&
bash mm.sh start
```

Use the private one-time token printed by Termux to create your local CMS administrator. If you already have an installation with custom paths, follow the upgrade instructions above.

## Import photos and videos

1. Choose **Integrations → a source → Import URLs**. For mixed sources, open **Import media** and let the app detect each source by domain. A CDN file may be labeled as a website unless you choose a source first.
2. Keep **Download media** selected. Paste up to 20 public HTTP or HTTPS addresses, one per line. Use a direct media URL or the original post or page. For Google and Yandex Images, open a search result first and copy the original image or publisher page URL. For DuckDuckGo automatic search, use **DuckDuckGo images** inside the model profile; the generic URL importer still expects original image or publisher URLs.
3. Choose **Photos and videos**, **Photos only** or **Videos only**. The default is 10 files per URL. Set 1–50 as needed. The worker reads one page per URL, up to 3 MiB of HTML, up to 20 MiB per file and a 256 MiB download budget per URL. Use local uploads for larger files up to 64 MiB.
4. Choose a model you manage or leave **Unassigned**. Confirm that you have permission to store the content, then choose **Queue import**. Each URL gets a separate job.
5. Open **Job queue** and review saved, skipped and failed counts. Tap **Open first item** to check the file, or open **Media library**. Files start private. Repeating a download skips matching normalized content for the same user, source and destination. A bookmark never blocks a public media download. Names found in the page remain unverified suggestions.

## If the site blocks a download

The importer reads ordinary HTML and direct media files. It respects site rules, does not sign into websites or execute page scripts, and cannot retrieve restricted content or a complete account history. A page may expose only a cover image. Check the saved files before assigning or publishing them. If no matching files are available, the job reports a failure without saving a bookmark.

| What you have | What to choose |
| --- | --- |
| Photos or video files on your phone | **Upload media** on the integration card |
| A permitted export, including a Telegram chat or Instagram export | Put the photos and videos you want into a media-only ZIP, then choose **Import archive** |
| A saved Chrome page | **Import archive** with an MHTML or MHT file containing embedded media |
| A public link you want to keep without making a network request | **Save a link** or **Save source links only** |
| A blocked public URL job | **Import archive** on the failed job keeps the source and selected model |
| A Facebook batch or TikTok album | Open the model and choose **Facebook bulk download** or **Import TikTok posts** |
| A public bio from FreeOnes, OnlyFans or Babepedia | Use **Look up profile** or paste permitted text and review the suggestions |

A ZIP or saved page can be up to 64 MiB and contain up to 100 media files per job. Use a standard unencrypted ZIP with stored or deflated entries, at most 2,000 entries and 256 MiB expanded. Exclude private messages, credentials and unrelated files. The offline importer uses only embedded media. A bookmark or saved HTML link does not include a copy of the file.

## Daily startup

```bash
cd "$HOME/ModelManager-1.15.0-Full" && bash mm.sh start
```

The launcher starts the server and the queue worker. If jobs stay queued, run `bash mm.sh check` from that folder in another session. Restore optional boot and local face services only if you used them previously. Run `bash mm.sh faces doctor` before restarting that separate service.
