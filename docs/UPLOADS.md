# Recover a folder upload in Model Manager 1.10.1

## Upgrade an existing Termux installation

1. Save the Full installer in Android Downloads. Check the current model and which files have arrived. Keep your original folder and a backup of your private configuration, database and media.
2. Stop the old foreground launcher with Ctrl+C. Stop separately running workers. For managed background services use `bash mm.sh boot stop` and, if active, `bash mm.sh faces stop` from the old project. See [Full setup](../FULL-SETUP.md) for boot configuration and backup instructions.
3. Set `old` to the **program folder you currently run** and use the following commands. If Downloads is unavailable, run `termux-setup-storage` once and grant access.

```bash
old="$HOME/ModelManager-1.10.0-Full"
bash "$HOME/storage/downloads/ModelManager-1.10.1-Full.sh" --from "$old" --no-start &&
cd "$HOME/ModelManager-1.10.1-Full" &&
bash mm.sh start
```

The installer copies the old settings and uses the same data path. It checks a SQLite snapshot before setup. Back up MariaDB separately if you use it. Check the printed data path and port. If you had auto-start or Android sharing enabled, update them to use this program folder. Only run one version against the database.

## Finish the upload

1. Reload [Model Manager](http://127.0.0.1:8765) on the printed port and verify **1.10.1**. Use the same account, model, source and comparison permission as before. Review the folder for unrelated media before assigning it to a profile.
2. Open **Upload media → Choose folder**. You can select the original folder again. Leave **Skip matching files** checked. Confirm storage permission and start the upload.
3. Keep the tab open. If the server gives a reset time, the browser counts down and retries the same file once. **Pause upload** preserves the remaining selection in this tab. **Cancel**, closing the dialog or refreshing clears it. An in-flight request may complete.
4. Check the totals. **Uploaded** counts confirmed saves, **already saved** counts matching records and **skipped** counts files the app could not use. Open **File details** or use **Download file report (.txt)** before closing. The report includes local relative filenames and reasons. Keep it private. The app leaves originals in place.
5. For an HTML or text response, get the actual media from an authorized source. Renaming a web page to JPG cannot turn it into a photo. For damaged images, try a fresh copy. If another viewer opens a format the server cannot decode, export it as JPEG or PNG. Upload just the corrected copies.

## How matching works

Folder and multiple-file selections start with matching enabled. Single-file selections can enable it manually. The server still receives and validates the file, then compares its normalized SHA-256 digest and managed path in the same account, destination, source and comparison permission. A match must be active with storage rights confirmed. It keeps its existing title, visibility and albums. The filename and file size alone never establish a match. Visually similar files with different normalized bytes can be saved separately. Turn matching off to intentionally keep an additional record. The check leaves existing duplicates untouched.

## Limits

| Account | Direct upload attempts |
| --- | --- |
| Administrator | 240 per minute |
| Model or user | 120 per hour |

Each upload request counts, including rejected requests and repeat selections. Obvious HTML pages, common text errors, empty files and files above 64 MiB can be skipped before the request. The server still validates every submitted file. The image limit is 32 million pixels. A small image can be valid.

A 429 response without a usable delay, a second 429 on the same file, an account problem or a server outage pauses the batch. Correct the problem and tap **Upload media** in the same dialog. Only the pending selection is sent. See [connection and storage troubleshooting](INSTALL.md#resume-an-interrupted-upload) for more help.
