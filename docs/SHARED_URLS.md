# Shared URLs in Model Manager 1.10.1

Robots checks in this guide describe the default behavior. Administrators can change them for the whole workspace in [Web crawling settings](ROBOTS.md).

Send a public profile from Android or paste one address in **Administration → Shared URLs → Add URL**. The queue stores the address and route immediately. The worker fetches one page and saves the HTML with its extracted record. No provider credentials are needed.

## Upgrade on Termux

Save the single installer to Downloads. Let active work finish and stop the previous web server and workers. If you used managed services, stop those in the old project too. Keep the old folder, settings, media and a database backup. Allow storage access with `termux-setup-storage` if Downloads is unavailable.

For an existing 1.10.0 Full installation with a CMS administrator, use the following commands. Substitute your actual previous folder on the first line if necessary.

```bash
old="$HOME/ModelManager-1.10.0-Full"
bash "$HOME/storage/downloads/ModelManager-1.10.1-Full.sh" --from "$old" --no-start &&
cd "$HOME/ModelManager-1.10.1-Full" &&
bash mm.sh share install &&
bash mm.sh start
```

Confirm the administrator and the one-time permission prompt when enabling sharing. If you have several administrators, use `bash mm.sh share install --admin USERNAME`. Setup copies the original configuration and backs up SQLite before adding a table. Make your own MariaDB backup first if you use it. Only run one version against your data.

For a new installation run the following instead. Create the administrator at the prompt.

```bash
bash "$HOME/storage/downloads/ModelManager-1.10.1-Full.sh" --defaults --no-start &&
cd "$HOME/ModelManager-1.10.1-Full" &&
bash mm.sh create-admin &&
bash mm.sh share install &&
bash mm.sh start
```

The receiver is optional. For web-only use, skip the share install command. Once enabled, the Termux opener can receive addresses from other Android apps. It keeps unrelated URL openers intact. To remove it use `bash mm.sh share uninstall`. Reinstall after a CMS sign-out, password reset or installation change. For more detail see [Termux sharing](TERMUX_SHARE.md).

## Share and review

1. In a browser, choose **Share → Termux**. Share the URL alone. If Android offers to save a file, paste the address or shared text into **Add URL**. The sender can queue a URL with the web server stopped if the local database is available.
2. Open [Shared URLs](http://127.0.0.1:8765/#/admin/shares) with an administrator login. Use the port printed at startup. Check the route, URL name hint, job status and capture date. An active duplicate from the same administrator opens the existing job. Later submissions keep separate snapshots.
3. **Details** shows suggested profile fields, additional facts, links, image addresses, extracted text and capture metadata. **Markup** shows a static reconstruction. **HTML source** shows the decoded original response, including scripts as text. Copy the source from this view if needed.
4. Use **Link to model** after checking the identity. Pick a new private draft or search existing profiles. Select which empty fields to fill. An existing name or filled field is never replaced. For public profiles only pending evidence is added. Confirm and choose **Save and link**. Open the model and choose **Shared pages** to find the linked capture.
5. To remove the archive, open its detail page and choose **Remove share**. Cancel active work first. This clears the saved HTML, extracted record and queue payload. It leaves profiles, evidence, separately imported media, previous backups and audit entries in place.

## Route matching

The default profile route recognizes case variations, common prefixes and suffixes, URL-encoded names, language prefixes, plurals, numeric IDs, @handles, common social profiles and named query parameters. Always include the host. A bare domain with a path defaults to HTTPS.

| Example address | Destination |
| --- | --- |
| example.org/U/river_ash/ | Profile review |
| example.org/user/river-ash | Profile review |
| example.org/en/models/River%20Ash/ | Profile review |
| example.org/model/river_ash/ | Profile review |
| example.org/actress/river_ash/ | Profile review |
| example.org/star/river_ash/ | Profile review |
| example.org/pornstar/river_ash/ | Profile review |
| example.org/bio/river_ash/ | Profile review |
| example.org/river-ash/bio/ | Profile review |
| example.org/profile.php?name=River+Ash | Profile review |
| example.org/catalog/834 | Page inbox with the same archive and extraction |

Open **Routing rules → Add rule** for site-specific paths. For example, use domain `studio.example.org`, path `/roster/{name}/**` and destination **Profile review**. Test with `studio.example.org/roster/river_ash/info`. **Test route** works offline and uses unsaved rules. Choose **Save rules** to activate them. Move specific rules above broader ones. The first match takes priority over the built-ins. Each submission can also override routing.

| Pattern | Matches |
| --- | --- |
| `example.org` | Only that host |
| `*.example.org` | Subdomains of that host |
| `*` in the domain box | Any public host |
| `{name}` | One path segment treated as a name hint |
| `*` in a path | One segment |
| `**` at the end | Zero or more segments |

Use up to 50 rules. **Profiles** and **Pages** store HTML. A **Media library** route instead sends the URL to the private media importer for up to 10 public files. A **Bookmark** stores the link offline. Choose a page route to retain HTML.

## What can be extracted

The app reads the public HTML response. It checks JSON-LD Person and ProfilePage records, microdata, headings, metadata, labeled rows, tables, lists and bio sections. It can store names, biography, measurements, height, weight, appearance, preferences, aliases, other site-specific labels, page text, canonical URL, social links and image references. References are URLs. It does not download image files on a page route. A name from a URL is a hint. Conflicting or ambiguous subjects can leave the suggested fields blank.

The archive holds the original bytes, SHA-256 digest, character encoding, submitted and final URLs, route, time and source of the share. The worker accepts a single HTML document up to 3 MiB. The extracted summary covers up to 150 labeled facts, 100 links, 100 image references and 50,000 characters of readable text. Very complex pages can retain source only. The static preview omits scripts, forms, external resources and site styling. The database and backups contain the original page, which can include content unrelated to the model. Keep these private.

Use public pages you have permission to save. Site rules, access restrictions, login requirements and JavaScript-only content can limit results. No browser cookies are used and scripts are never run. When a public source cannot be fetched, **Import HTML** accepts a permitted .html or .htm file and its original public address. It runs the same extraction offline. Exclude private account pages, access tokens and session data.

## Daily start

```bash
cd "$HOME/ModelManager-1.10.1-Full" && bash mm.sh start
```

If jobs stay queued, run `bash mm.sh check` from another session in that folder. Review any error in Shared URLs and use **Retry**, **Route again** or **Import HTML** as appropriate.
