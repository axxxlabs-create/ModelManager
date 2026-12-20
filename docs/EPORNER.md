# Import Eporner models into Model Manager 1.10.1

Robots checks in this guide describe the default behavior. Administrators can change them for the whole workspace in [Web crawling settings](ROBOTS.md).

**Use Administration → Eporner import.** The three page links on that screen contain the supplied female directory search and all its original filters. Use your local administrator account. No Eporner API key or account is needed.

## Upgrade in Termux

Save the single installer to Downloads. If Termux cannot read that folder, run `termux-setup-storage` and grant access. Stop the old server and separate workers before upgrading. Keep the old program folder, private settings and a backup of your data. Setup takes a SQLite snapshot. Back up MariaDB separately if you use it.

Set `old` to the folder you currently start Model Manager from.

```bash
old="$HOME/ModelManager-1.10.0-Full"
bash "$HOME/storage/downloads/ModelManager-1.10.1-Full.sh" --from "$old" --no-start &&
cd "$HOME/ModelManager-1.10.1-Full" &&
bash mm.sh start
```

A fresh installation can use `--defaults` in place of `--from "$old"`. Create the first administrator with the setup token printed in Termux. See [Full setup](../FULL-SETUP.md) for the ZIP option and custom settings. If you have Android sharing or automatic services enabled, point those launchers at the new folder using the instructions in [Shared URLs](SHARED_URLS.md) and [Full setup](../FULL-SETUP.md).

## Add every model from the three pages

1. Sign in as administrator at the printed address. The default [Eporner import screen](http://127.0.0.1:8765/#/admin/eporner) is also available under **Integrations → Eporner → Import models**.
2. Open **View filters** or the three page links to check the search. Confirm you have permission to import these records and tap **Scan all 3 pages**.
3. Wait for **3 of 3 pages read**. Each page shows its own count. If there is a failure, retry that page or use the saved-page steps below. A partial preview includes only the pages that succeeded.
4. Review the names and links. All new profiles are checked by default, including those on later result screens. The search box and filter change what you see. **Clear selection** and **Select all new** affect the entire preview. A **Same name** warning lets you check for someone already in Models under another source.
5. Tap **Add selected**. Follow **Open models** to see the Eporner tag or open any newly added draft by number. Rescanning the same addresses skips existing profiles. The preview expires after two hours or when you leave the page.

Each new private draft contains the display name, the profile link, an Eporner tag and a pending name record. A missing label falls back to the readable part of the profile URL. Two different profile links can have the same name. Existing records are never overwritten. Directory filters are search conditions and are never copied into a person's profile. The import does not download photos or videos, enroll faces, confirm ages or consent, or publish anything.

## Recover a missing page

Open its numbered link in your browser. Check that the filters and model cards are visible and that you have permission to save the public directory. Save the loaded page as HTML or a Chrome MHTML file. Use **Saved pages**, choose that file for its corresponding page number, and tap **Read saved pages**. Only pages with a chosen file are read, so you can keep successful results from the public scan. You can also load all three saved files together.

- Use HTML up to 4 MiB or MHTML up to 32 MiB with a root HTML document up to 4 MiB. Embedded images and frames are ignored. Keep account pages and session information out of the files.
- The reader checks the saved address and filters in Chrome archives and in HTML with a saved-from marker. For plain HTML without origin metadata, check the page and filters yourself. The importer reads profile links present in the file without executing scripts.
- If a page is empty, blocked, or has no recognizable profile links, the screen flags the page. Compare the reported counts and preview to the cards in your browser. A changed page layout, a regional restriction or content loaded by JavaScript can affect coverage. The importer reads up to 500 distinct profiles per page and reports an error if that limit is exceeded.

## Optional profile details

Before **Add selected**, select **Also fetch profile HTML** to queue online requests for the newly created drafts. Leave it off for a completely offline file import. The worker saves supported public profile HTML under **Shared URLs** and extracts available fields. Open **Review fields** on a completed page, check the subject and select the empty fields you want to fill. Private information already entered in the CMS stays unchanged. Unconfirmed source claims remain pending.

The existing Shared URLs quota is 120 submissions per administrator per hour, shared with other incoming links. This limits optional page requests only. All selected new drafts still get their links. If the quota is full, the result states how many drafts received no new job. You can submit those links later through Shared URLs and choose **Existing profile**. Failed requests can be retried from **Job queue**. Use the same working folder for your web server and worker.
