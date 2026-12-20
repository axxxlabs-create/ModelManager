# Receive Android links in Model Manager

## Enable sharing once

Set up the application and create your CMS administrator first. In a Termux session, open your current installation and run

```bash
cd "$HOME/ModelManager-1.10.1-Full" &&
bash mm.sh share install
```

Check the administrator shown, then answer **y** if you have permission to save the public pages and media you share. With multiple active administrators, select one by username, for example `bash mm.sh share install --admin alex`. For unattended installation, `--allow-public` gives the same permission as answering **y**.

The receiver writes to the configured database directly. It uses the same routes as **Administration → Shared URLs**. It stores no password, website cookies or API keys. Each new share records the chosen account and the Termux origin. Any app that sends a URL to your Termux receiver can submit a link while sharing is enabled. Enable this on your own trusted device.

## Share a page

1. Open the public profile in your browser. Choose **Share → Termux** and send the address by itself.
2. Start Model Manager with `bash mm.sh start` if the server and worker are stopped. The default local SQLite database can queue links while they are stopped. If you use MariaDB, that database must be reachable.
3. In [Administration → Shared URLs](http://127.0.0.1:8765/#/admin/shares), open the item to see the matched route, job status and results. Use the address printed at startup if you changed the port. Review captured details before linking them to a bio.

If Termux offers to save a text file, cancel and share only the URL or paste the text into **Shared URLs**. [Termux checks whether the whole message is a URL](https://github.com/termux/termux-app/blob/master/app/src/main/java/com/termux/app/api/file/FileReceiverActivity.java) before running the URL opener. This setup leaves your file editor alone.

To send a link from the project directory without placing it in your shell history, run the following, then paste one public URL at the prompt.

```bash
read -r -p 'Public URL? ' url
bash mm.sh share send -- "$url"
unset url
```

A literal example for a fictional profile is `bash mm.sh share send 'https://example.org/U/Demo_User/'`. Replace the example with an actual profile for extraction. The receiver reports a queue entry. The worker fetches and processes the page later. Never share account links, passwords or signed URLs.

## Reconnect or remove

- **Share authorization expired** — Signing out of the CMS invalidates the receiver. Run `bash mm.sh share install` again after sign-out, a password reset, a session-key or database change, or an upgrade. Use an active administrator.
- **Another opener exists** — Setup preserves existing or edited scripts and refuses symbolic links. Keep your current opener and paste URLs in the CMS, or move the existing opener to a safe unused backup name before enabling Model Manager. The private [Termux URL opener](https://github.com/termux/termux-tools/blob/master/doc/termux.1.md.in#files) lives at `~/bin/termux-url-opener`.
- **Upgrading** — Run the install command in your new program folder. A previous unedited Model Manager receiver can be replaced in place.
- **Disable sharing** — Run `bash mm.sh share uninstall` from the active program directory. It removes only that installation’s unedited receiver. Queued jobs and saved pages remain available. Restore any earlier opener you backed up if desired.
