# 1.15.0 — Reddit bulk import

- Added a dedicated Reddit source, r/ and u/ bulk input, private queued imports and offline archive fallback.
- Requires written Reddit authorization for live automated access; strict robots checks and bounded requests. No new schema or dependencies.

# Changelog

## 1.14.0 — Unlimited website crawls

- Add an administrator option to run a CMS or legacy website crawl without fixed page, depth, discovery time or media count limits. Keep ordinary jobs and saved robots choices unchanged.
- Store queued links and duplicate markers in a temporary SQLite file. Commit CMS results as they arrive and show live counts in the job queue.
- Support cancellation of queued and running legacy crawls. Preserve saved discoveries when stopped. Respect storage, per-request and HTTP 429 safeguards.

## 1.13.0 — System-wide robots option

- Add **Ignore robots** under **Administration → Settings → Web crawling** and the local `mm.sh robots` command. Default to following robots rules.
- Share one persisted setting across online imports, page lookups, media hosts, redirects, worker jobs and the legacy crawler. The public importer also uses it for the robots meta tag's noimageindex directive.
- Allow manual online retry alongside the offline option for eligible Facebook URL jobs previously denied by robots rules.
- Record changes in the activity log. The feature reuses the current schema and dependencies.

## 1.12.0 — Inline photo source details

- Add source attribution and exact-copy results inside Edit media details, with each thumbnail on the left and metadata on the right.
- Find accessible local copies by stored SHA-256 and load bounded, attributed metadata from the existing original source page on explicit request.
- Keep photo edits intact while results load; protect cached results with source, file and permission checks.
- Improve missing `--from` error recovery and make the upgrade guide use the configuration chooser and supported automatic port selection.
- Keep DuckDuckGo profile searches, prior importer/upload/sharing fixes, dependency requirements and schema version 3.

## 1.11.0 — DuckDuckGo image searches from model profiles

- Add a DuckDuckGo images action to manageable model profiles and the existing profile editor.
- Save each model's keyword phrases, result limit and Safe Search choice, with a live query preview.
- Queue bounded, API-key-free image searches using the model's saved name; show progress, warnings and private imported images in the existing queue.
- Skip repeated image URLs and matching normalized files for the same model. Keep publisher provenance and query context; mark results unreviewed.
- Stop on challenges/rate limits and preserve partial results. Recheck ownership, active status, model name and cancellation while processing.
- Retain the separate Termux URL sharing repair for Python builds without hard-link support.
- Keep schema version 3 and the existing dependency requirements.

## 1.10.1 — Folder upload recovery

- Show upload reset times and resume the same request once. Use a short quota window for administrators.
- Keep rejected files out of retries, offer a full local text report and distinguish common invalid downloads and missing image decoders.
- Skip equal normalized content for the same uploader and destination on request. Preserve custom titles and existing permissions.

## 1.10.0 — Eporner directory

- Preview pages 1 through 3 with the original filters or read saved HTML and Chrome MHTML.
- Select all new profile URLs across pages, flag matching names and import private drafts without modifying any existing bios.
- Optionally queue linked pages for field review in Shared URLs. The existing database schema and dependency set are unchanged.

## 1.9.0 — Shared URLs and page archive

- Receive URLs via Android or admin paste, preview route decisions, and save ordered overrides.
- Capture public HTML or a saved file and retain source, details, provenance and static markup for admins.
- Review and link to private drafts or existing profiles without replacing populated fields.
- Add migration 3 for shared pages and reuse existing import jobs for optional media and bookmarks.

## 1.8.0 — API-free URL downloads

- Added public media downloads from all 23 source cards, including type and quantity controls, model selection, source attribution, duplicate detection and archive recovery.
- Disabled provider account connections and third-party legacy downloads by default, including on upgrades with saved keys.
- Preserved local files, bookmarks, dedicated Facebook and TikTok imports and the previous schema.

## 1.7.0 — Key-free integrations by default

- Added private uploads, media ZIP and saved-page imports, and bookmarks across all 23 sources. The source remains attached to imported media.
- Separated seven optional API connections from everyday imports in the web interface and Termux.
- Kept default upscaling local and made remote fallback an explicit choice.
- Included the 1.6.0 FaceFix2 startup fixes. The database schema is unchanged.

## 1.6.0 — Automatic local face checks

- Added a separate local process with start, stop, restart, status, single-pass, boot and diagnostic controls.
- Added image upload opt-in, reference previews, enrollment links and admin pause, resume and retry controls.
- Recheck authorization during processing, skip references, invalidate stale results and reject changed source bytes.
- Added a synthetic on-device test for detection, comparison, review and revocation.

## 1.5.1 — Facebook saved pages and job recovery

- Accept binary, 7bit, 8bit, quoted-printable and unlabelled raw media alongside base64.
- Preserve binary line endings and skip malformed or unsupported parts without losing subsequent valid items.
- Explain empty pages, format and source filters, type mismatches and decoding failures.
- Open a fresh saved-file import from blocked scans and failed archive jobs, including 1.4.0 history. Keep the destination and require fresh permission.
- Keep network restrictions, private media validation, the database schema and dependencies unchanged.

## 1.5.0 — TikTok posts in model albums

- Import up to 100 posts from a profile, pasted links, local media ZIP, connected account or saved list.
- Reuse private media and existing albums, preserve photo order and show counts plus an album link in the job queue.
- Recheck account, model, worker and album permissions before committing. Share private upload staging with Facebook jobs.
- Keep the existing schema and dependencies.

## 1.4.0 — Facebook bulk download

- Added a managed model selector with profile preselection and saved links.
- Added private saved-page, ZIP, direct link and policy-checked public page jobs.
- Added per-model deduplication, staged input cleanup and ZIP downloads from job results.
- Kept the optional Page API, database schema and dependencies.

## 1.3.1 — interrupted uploads

- Pause the remaining batch after a connection or server failure and retain checked files.
- Check server health, retry a failed transfer once when supported, and protect against duplicate saves in the open dialog.
- Distinguish unreadable selections, failed transfers, disk space errors and HTTP errors.
- Reduce full-size image copies and keep web uploads available after a queue worker exit.
- Preserve existing file limits, account permissions, database schema and dependencies.

## 1.3.0 — TikTok API storage

- Added private profile and video snapshots, account totals, engagement metrics and admin controls.
- Added local credential management and permission selection for the authorized account.
- Added an SQLite backup and versioned migration, plus MariaDB-compatible tables.
- Kept metadata-only import separate from optional links and cover images.

## 1.2.1 — select all during model uploads

- Review a batch with individual checkboxes, Select all, Clear selection and a live count and size.
- Choose files, drop them or pick a folder on supported browsers. Review up to 100 rows per page.
- Upload only selected files to the chosen profile. Keep permission separate and skip confirmed successes on retry.
- Retain existing database structure, dependencies and server limits.

## 1.2.0 — profile lookup after name entry

- Added source choices to create and edit forms, including exact profile links,
  OnlyFans handles and a local text preview for inaccessible pages.
- Added optional personal and career evidence, differences between sources,
  selective replacement, undo and stale-response protection.
- Saved selected evidence and the profile in the same transaction.
- Kept existing dependencies, database tables, media permissions and queue behavior.

## 1.1.0 — review inbox and Termux startup

- Add item-specific source hints, paged review queues, numbered private profiles, optional albums and reviewed name adoption.
- Make assignments atomic and invalidate comparisons on consent changes.
- Add an opt-in port search and a duplicate combined launcher guard.
- Retain the 1.0.1 database schema and dependency set. See [release notes](RELEASE_NOTES.md).

## 1.0.1 — startup fix

- Reserve the selected web listener before database initialization and only print
  its URL after successful startup; report port conflicts without a traceback.
- Wait for the newly started web process before launching the queue worker.
- Keep readiness files private and clean up only the launcher's child processes.
- Accept explicit launcher `--host`/`--port`; reject invalid configured ports.
- Print a worker-ready message so an idle foreground worker is recognizable.
- Add real socket/process regressions for conflicts, successful alternate ports,
  readiness files and Ctrl+C/SIGTERM cleanup. No database schema changes.

## 1.0.0

See RELEASE_NOTES.md. The earlier changelog is archived in docs/legacy-0.4.4/CHANGELOG.md.
