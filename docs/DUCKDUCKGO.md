# Model Manager 1.14.0 — DuckDuckGo image scraper

Open **Models → choose a model → DuckDuckGo images** to search with the model's saved name and a configurable keyword set. The same action is available inside **Edit profile**. It uses public website requests and needs no DuckDuckGo API key, OAuth token, provider account, saved browser session or new Python package.

## Install or upgrade on Termux

Download `ModelManager-1.14.0-Full.sh` into Android **Downloads**. Run `termux-setup-storage` and grant access if your Downloads folder is not yet available in Termux.

Finish active uploads, then stop the previous web server and queue worker with **Ctrl+C** in their Termux sessions. Stop any separately managed boot or face services using the existing installation's controls. Keep the current data directory and configuration.

For an existing installation, use the configuration chooser:

```bash
bash "$HOME/storage/downloads/ModelManager-1.14.0-Full.sh" --no-start &&
cd "$HOME/ModelManager-1.14.0-Full" &&
bash mm.sh start --auto-port
```

Choose your actual old installation from the numbered menu. If it is elsewhere, choose `p` and enter its real directory path. Press Enter only when the existing setup uses the default `~/.imagespider` data directory or current shell settings. The installer copies private configuration, takes an online SQLite backup when an existing database is present, and uses the configured data directory. This feature needs no new schema migration. For MariaDB, make the database backup described in `FULL-SETUP.md` first.

For a fresh installation:

```bash
bash "$HOME/storage/downloads/ModelManager-1.14.0-Full.sh" --defaults --no-start &&
cd "$HOME/ModelManager-1.14.0-Full" &&
bash mm.sh start
```

The installer needs internet access for existing dependencies. Open the address printed in Termux, usually `http://127.0.0.1:8765`, and sign in. Reload the browser and check that the footer shows **1.14.0**. The new launcher starts both the web server and the queue worker.

The full ZIP is an alternative to the self-contained shell installer:

```bash
cd "$HOME" &&
unzip -n "$HOME/storage/downloads/ModelManager-1.14.0-Full.zip" &&
cd "$HOME/ModelManager-1.14.0-Full" &&
bash full_setup.sh --no-start &&
bash mm.sh start --auto-port
```

Use one installation method. Keep the old program folder for recovery, and run one version against a given data directory at a time. Existing upload fixes, importers, galleries and the separate Termux sharing repair are included.

## Configure the search

1. Sign in as an administrator, or as a model account that manages the profile.
2. Open an existing model and choose **DuckDuckGo images**. When using **Edit profile**, save outstanding profile changes before opening the search panel.
3. Enter one keyword phrase per line. Each line creates a separate query by adding that phrase to the quoted model name. A phrase can contain several words. Leave the field empty to search only the name.
4. Check the displayed query preview. Set **Results to check** and the **Safe Search** preference.
5. Use **Save settings** to remember the configuration for that model. Saving alone makes no provider request.
6. To download results, confirm permission to store the images and choose **Start scraping**. This also saves the settings, so a separate save is optional.

For a fictional model named **Alex Morgan**, this keyword set:

```text
portrait
photoshoot
editorial photography
```

creates these queries:

```text
"Alex Morgan" portrait
"Alex Morgan" photoshoot
"Alex Morgan" editorial photography
```

The server reads the saved model name itself. A caller cannot substitute another name through the request body. Renaming or transferring a profile after queuing invalidates that search; start a new search from the updated profile.

| Setting | Default | Accepted values |
| --- | --- | --- |
| Keyword phrases | `portrait`, `photos` | Up to 8 lines, at most 100 characters per line; empty means name only |
| Results to check | 25 | Whole number from 1 to 100, total across all keyword queries |
| Safe Search | Moderate | Strict, Moderate or Off |

Repeated keyword lines are combined without regard to capitalization. Whitespace is normalized. The result budget is divided between keyword queries so the first query does not consume the whole batch. Fewer images may be saved than the selected limit because results can be duplicates, invalid, unavailable or blocked. The Safe Search setting is a provider preference; the application does not classify image content.

## Follow results

The button opens **Job queue** after a job is accepted. Its card shows the destination model, saved/skipped/failed counts, query list, warnings, progress and error messages. **Review model images** opens the destination media list. You can also reopen the model profile to see newly saved photos.

Images are associated with the chosen model, stored privately and marked **unreviewed**. The original publisher page is retained as the source. The media description records the query. The search does not verify that a person in a result is the selected model. Review the source and image before changing assignment or publication settings. Imported images do not opt into face comparison.

Repeated downloads skip an image URL already saved for the same model. The normalized image hash also skips matching content from another URL on that model. Existing media titles, privacy and permissions are preserved. No bookmark is created in place of a failed image download.

## Cancellation and retry

- **Cancel** stops a queued job or requests that a running worker stop at its next check. Completed images remain available, and saved progress is retained.
- **Retry** is available for failed or cancelled jobs while the destination, ownership and saved model name still match. The worker skips existing files.
- If you deleted an image from a partially completed job, retrying that same job preserves your deletion.
- A changed model name or owner requires a fresh search from the model profile. Archiving the profile, revoking consent, suspending its owner or removing management rights stops further work.
- Only one search can be queued or running for a model. Repeat clicks are rejected on the server as well as disabled in the interface.

## Limits and recovery

Search requests run sequentially, with at least one second between provider requests. Each keyword query reads at most three result pages. Responses are bounded to 3 MiB, each image download to 20 MiB, and the shared download batch to 256 MiB. Search discovery has a five-minute deadline; the import checks a ten-minute overall deadline. Each actor can have at most four active searches and start twelve per hour.

The scraper stops when DuckDuckGo returns a challenge, access restriction or rate limit. It records a shared cooldown, normally 15 minutes, honoring a bounded `Retry-After` value when supplied. It does not solve CAPTCHA challenges or switch identities to continue. Saved partial results remain in the model's media list.

| Symptom | Next step |
| --- | --- |
| Search stays queued | Keep `bash mm.sh start` running. Run `bash mm.sh check` from the new program folder in a second session. |
| Search already queued/running | Open Job queue to follow or cancel the existing search. |
| Challenge, HTTP 403 or HTTP 429 | Wait for the reported pause, then retry. Repeated immediate submissions do not remove the restriction. |
| No results | Use fewer or broader keywords, or leave keywords empty for the saved name alone. Check spelling. |
| Some images fail | Read the job warnings. Publisher robots rules, access restrictions, invalid files and file size limits can prevent downloads. |
| Hostname could not be resolved | Check the device's internet and DNS connection. The downloader makes direct public connections and ignores environment proxies. |
| The old UI remains | Confirm the new server is running, reload the browser and check the version footer. |

DuckDuckGo's image-search endpoint is an unofficial browser interface and can change. The implementation keeps all requests on the fixed provider host, validates pagination and uses the existing guarded downloader for source images. Source-host robots checks use the [workspace setting](ROBOTS.md) and are active by default. DuckDuckGo's search endpoint itself is not documented here as robots-permitted.

## API and maintenance

These endpoints use the existing CMS authentication and CSRF token:

| Method and path | Effect |
| --- | --- |
| `GET /api/v1/models/<id>/duckduckgo` | Read manager-only settings, model name, queries and active job |
| `PUT /api/v1/models/<id>/duckduckgo` | Save settings without requesting DuckDuckGo |
| `POST /api/v1/models/<id>/duckduckgo/scrape` | Save settings and enqueue a search; requires `rights_confirmed: true` |
| `POST /api/v1/jobs/<id>/cancel` | Use the existing cancellation control |
| `POST /api/v1/jobs/<id>/retry` | Retry after validating the original destination snapshot |

Settings use `keywords`, `limit` and `safesearch` in a JSON body. Omitted fields retain saved settings. Settings live in existing `mm_settings` rows keyed by the model ID. Job kind is `duckduckgo_images`. Provider tokens and temporary image URLs remain in worker memory.

Code lives in `modelmanager/duckduckgo_images.py`, `modelmanager/duckduckgo_jobs.py`, the existing application/worker/API integration points and `modelmanager/static/app.js`/`app.css`.

Primary implementation references, checked December 13, 2026:

- [DuckDuckGo URL settings](https://duckduckgo.com/duckduckgo-help-pages/settings/params)
- [DDGS DuckDuckGo image adapter](https://github.com/deedy5/ddgs/blob/main/ddgs/engines/duckduckgo_images.py)
- [SearXNG DuckDuckGo engine documentation](https://docs.searxng.org/dev/engines/online/duckduckgo.html)

## Verification

See `docs/VERIFICATION.md` for the release's actual test results and environment limitations. The focused tests use fictional profiles and generated images; they require no third-party credentials.

```bash
.venv/bin/python -m pytest -q tests_v1/test_duckduckgo_images.py tests_v1/test_duckduckgo_jobs.py
PYTHON=.venv/bin/python bash scripts/project_checks.sh
.venv/bin/python tests_v1/browser_duckduckgo.py --browser-executable /path/to/chromium
```

The optional `tests_v1/dom_duckduckgo.cjs` regression verifies interface behavior using jsdom and controlled responses. Install jsdom separately from the application's Python dependencies, then run it with that installation's `node_modules` path in `NODE_PATH`. It does not render or measure the layout.

Physical Termux, live provider downloading through the production transport and rendered browser validation were not completed in the build environment. The full browser test is supplied for an environment that permits Chrome's local control sockets.
