# Reddit r/ and u/ bulk download — 1.15.0

The Reddit source is available under Integrations and on a managed model's page. No Reddit API keys, OAuth, cookies, or account credentials are needed. Reddit prohibits automated scraping without prior written authorization: https://redditinc.com/policies/user-agreement. The online mode is for operators with that authorization and rights to the selected media. If you don't have authorization, use Import archive, Upload media, or Save a link. The online mode respects robots policy even when the workspace's ignore setting is enabled.

## Upgrade in Termux

Back up your catalog and media. Finish existing uploads and jobs, then stop the old web and worker services. Keep the old program folder and private settings. Save the new installer to Android Downloads.

```bash
cd "$HOME"
bash "$HOME/storage/downloads/ModelManager-1.15.0-Full.sh" \
  --from "$HOME/ModelManager-1.14.0-Full" --no-start &&
cd "$HOME/ModelManager-1.15.0-Full" &&
bash mm.sh start
```

For a new installation use `--defaults --no-start` instead of `--from`. Do not run both versions against the same catalog. Check the data path and port printed during installation. If using boot-managed services, use the existing version's boot controls to stop and disable its entry before enabling a replacement. The installer preserves the catalog and uses the existing backup/setup mechanism; no migration or new Python dependencies are introduced.

## Online import

1. Open Integrations → Reddit → Reddit bulk download (or open a model and use the same action).
2. Enter one source per line: `r/example`, `u/example`, `https://www.reddit.com/r/example/`, `https://www.reddit.com/user/example/`. Up to 10 sources per batch. Duplicate normalized roots are collapsed; each unique source is one job. The user route is normalized to submitted posts, the subreddit route to new posts.
3. Choose a managed model or leave unassigned; select photo, video or both. Set 1–100 files and 1–10 listing pages per source. Up to 60 post cards are inspected; a post detail page may be read when listing media is absent. Direct files are capped at 20 MiB and the aggregate request budget is 256 MiB per job.
4. Confirm both Reddit's written permission for automated access and rights to store the media and associate it with the chosen model. Queue the import. Progress and results are shown in Job queue. Media is private, normalized and deduplicated by content per owner, source and destination. Post URLs and titles are saved; account handles do not establish a person's identity.
5. If blocked, don't repeatedly retry. Select Import archive on the job or source card. Use a ZIP containing permitted image/video files or a Chrome-saved MHTML page with embedded media. Keep only files you have permission to use. The offline path does not contact Reddit. Original post attribution is available for the online mode; generic archive imports may retain only the page origin.

## Limitations

The HTML parser supports visible post cards, explicit same-listing pagination links, directly exposed `i.redd.it` images and `v.redd.it` video files. It does not execute JavaScript, request unofficial JSON endpoints, reconstruct streaming manifests, download third-party embeds, access private/deleted or gated posts, bypass login or age gates, or guarantee complete histories. Explicitly adult-flagged cards are skipped in online mode. Reddit may deny all automated HTML requests, including those for public pages. Offline media imports remain available. Review and remove any content that no longer has permission to be retained.

## Verification

Run in an installed environment:

```bash
.venv/bin/python -m pytest -q tests_v1/test_reddit_bulk.py tests_v1/test_reddit_jobs.py
```

18 isolated offline parser/policy cases passed. The Flask-based integration tests and Android install have not been executed in the build environment.
