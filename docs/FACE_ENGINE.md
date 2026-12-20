# Automatic face checks

The optional service compares a local image with up to five enrolled references on its assigned model profile. It works with the existing private Review inbox. The comparison runs on the device and never changes a name, profile assignment, album, visibility or original file. Unknown and temporary profiles stay in human review.

## Install and start

Stop the previous server, workers and any previous face service. Keep a backup of the data, media and private configuration. Run the Full installer from Termux and choose the existing settings when prompted. For an existing 1.10.0 Full install in the default program directory, use the following commands.

```bash
cd "$HOME"
bash "$HOME/storage/downloads/ModelManager-1.10.1-Full.sh" --from "$HOME/ModelManager-1.10.0-Full" --no-start
cd "$HOME/ModelManager-1.10.1-Full"
bash mm.sh faces setup
bash mm.sh faces test
bash mm.sh faces start
bash mm.sh faces status
bash mm.sh start
```

Use the actual old directory. Omit the `--from` argument and its path for interactive setup. On a new database, create an administrator first with `bash mm.sh create-admin` or the web setup token. Existing credentials still work after an upgrade. The service requires an active administrator.

**Setup** reuses a compatible runtime. Otherwise it enables the X11 repository and installs native OpenCV and NumPy on Termux, or installs the optional Python packages in the application environment on Linux. With no weights configured, it downloads roughly 39 MB of pinned OpenCV Zoo files into the private data directory and verifies both SHA-256 digests before saving configuration. It loads both models without reading your photos. For custom files, use `bash mm.sh compare` and choose option 3 with independently trusted digests. Restart any running web and worker processes after configuration.

**Test** creates a temporary SQLite catalog and background process, uses a computer-drawn synthetic test pattern and a blank image, then verifies withdrawal. It does not access photos from the live catalog or make network requests. Different detector builds or custom weights can reject the fixture. This test measures integration, not recognition accuracy.

**Start** explicitly enables background checks for all existing and future eligible items in this catalog. It does not start the web server. Run `bash mm.sh start` separately for the interface and ordinary job queue. In the default configuration open [Model Manager](http://127.0.0.1:8765).

## Enroll and review

1. On a draft or published model, use **Edit profile** to record the adult subject’s confirmed status, granted consent, source note and separate permission for local biometric comparison. Process only material you are authorized to manage for this purpose.
2. Use **Upload media** on that profile. Select images and confirm rights. Select the separate comparison checkbox only if every selected image has permission. It starts unchecked and resets when the selection or destination changes. For existing or imported images, open **Edit details** and explicitly opt in each image. Source imports never enable the permission automatically.
3. Choose **Enroll reference** on the model page. Review the preview, pick a clearly visible single face, and record the authorization note. Use up to five references. Each reference is excluded from the comparison targets.
4. Check **Settings → Automatic face checks** as an administrator. Eligible counts images available for comparison, including completed ones. Pending includes images waiting for one automatic retry. Similar and Needs review display current outcomes. Failed counts items that still could not be processed after retry. The panel refreshes while visible and running. Tap refresh after starting the service.
5. Open **Review inbox → Comparisons**. YuNet finds face landmarks and SFace compares aligned features. The highest cosine similarity to a reference is shown. The existing 0.363 cutoff separates Similar from Needs review. Scores are not probabilities. No face, multiple faces, or an unusable feature on an otherwise readable target produces Needs review without a score. Check both high and low scores yourself.
6. To revoke an input, clear permission on that image or withdraw media rights. Removing a reference clears prior results for that model. The remaining references can then be used to check the other eligible images again. Turning off the model’s biometric permission removes its enrollments, flags and scores. Historical audit events, originals, and old backups follow the existing retention policy.

The existing manual **Compare media** workflow is independent and can process a selected batch while automatic checks are paused. Manual checks go to Job queue. Automatic checks use the database directly and show in Settings and the Review inbox.

## Service controls

Run commands from the installed directory. The main setup menu also has option **f**.

| Command | Behavior |
| --- | --- |
| `bash mm.sh faces setup` | Install or verify the runtime and weight files. |
| `bash mm.sh faces test` | Run the isolated synthetic test. |
| `bash mm.sh faces start` | Start detached, wait for readiness and prevent duplicate daemons in this data directory. |
| `bash mm.sh faces status` | Check the local process lock and boot entry. |
| `bash mm.sh faces logs` | Read the latest 40 lines in the current private log. |
| `bash mm.sh faces stop` | Request a graceful stop. An active native call can finish before shutdown. |
| `bash mm.sh faces restart` | Reload the process. An administrator’s pause survives restarts. |
| `bash mm.sh faces once` | While stopped, process one bounded pass over currently due items and exit. |
| `bash mm.sh faces run` | Run in the foreground until interrupted. |
| `bash mm.sh faces boot-on` | Add a separate Termux:Boot script for the face service only. |
| `bash mm.sh faces boot-off` | Remove this release’s matching boot script. Running processes are unchanged. |

For reboot startup, install the matching Termux:Boot add-on and launch it once. Configure persistent settings in the private project `.env`. Run `boot-on` after testing. The script lives at `~/.termux/boot/30-modelmanager-faces`. Disable any older entry from its original installation before upgrading. Reboot startup is separate from the main server’s boot control. Android can suspend or terminate background work. If the status becomes stale, check Termux and restart the service. On Ubuntu, an optional foreground unit template is in `deploy/modelmanager-faces.service`. Adjust paths, service account, permissions and environment to the deployment.

## Operation and recovery

- The default idle poll is 15 seconds. Set `MM_FACE_INTERVAL=30` in the private configuration to reduce idle polling. Values are bounded to 5–300 seconds. The daemon handles one image at a time, with batches of up to eight and a short break between full batches. It loads the networks once and uses one OpenCV thread.
- **Pause checks** blocks new automatic work and the final write of an in-flight comparison. **Resume checks** takes effect on the next poll. Stop the process to release the engine’s memory. Stopping the web server leaves the face daemon running.
- On source failure, inspect the image and all references. A retry becomes due after five minutes. After a second failure use **Retry failed** once the source is fixed. Changing an enrolled reference invalidates stale results. Old external legacy paths without a digest need a fresh, explicit media opt-in. Changed files fail their digest check. Reimport changed images and confirm their permissions before using them.
- With zero eligible images, verify active accounts, the model status, the consent note, an enrolled reference, file permissions, and a separate opted-in local target. Videos, links and unassigned media are excluded. A reference alone produces no comparison.
- Changing the project configuration or replacing model files stops the running daemon on its next check. Review settings and restart. Incomplete custom settings and failed checksums stop setup without silently replacing the files. If an existing weight has an unexpected checksum, investigate its origin and use verified files.
- The service writes minimal count and error messages under the data directory in `.mm-faces/service.log`, with up to two rotated files of about 256 KiB each. It stores status and pause in `mm_settings` and review state and cosine scores on managed media rows. It never saves face vectors or crops. Treat database files and backups as private.
- Automatic processing resumes from the current database after interruption. A pending comparison may run again after a crash. Completed outcomes are skipped until their inputs are invalidated. One daemon per installation is supported. Separate installations sharing a MariaDB database must designate a single daemon host.

See [setup details and pinned weight links](../FULL-SETUP.md) and the [OpenCV face comparison tutorial](https://docs.opencv.org/4.x/d0/dd4/tutorial_dnn_face.html).
