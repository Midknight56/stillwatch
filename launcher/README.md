# Stillwatch launch 0.1

Use `parts.conf` for the scripted skeleton check. Use `start.sh` with `release.conf` for live camera input. Both run under the System Launch and Monitor service.

Stage the programs, their local files, `sw-local`, the two release launch files and `room-local.json` in `/tmp/stillwatch`. The camera URL must point to the configured home feed. Keep any reference picture at its private local path. The launcher seeds the writable room file once. Setup and vision use that same file.

```sh
cd /tmp/stillwatch
sh start.sh stock http://10.0.2.2:8081/stream.mjpg
```

Use `typed` instead of `stock` on the secure image. Use the stock mode on the stock image. The launch helper locks the network denial before starting guard, voice or vision in stock mode. The secure image assigns each part a named policy role. Both modes give the camera its own user ID. Camera memory and the frame pipe are private to that user and the local vision reader.

Deploy `build/qnx-x86_64/sw-web` as the executable `sw-web`. Include its page files and Python modules. The release starts web when that executable is staged. Other parts start with or without it.

The guard journal, notify receipts and voice progress stay in their own run folders. Keep those folders between restarts. Use a new folder tree for a new home. Keep the relay contact file at `/etc/stillwatch/contacts.conf`. Give the service user, ID 7102, access to it and keep its mode at 0600.

The monitor stops vision with the camera and restarts both when the frame lock stays busy. The camera clears the old memory and lock before it starts. The new reader then sees the new slot. The guard keeps its current incident and deadline.

Use `SW_VOICE_PLAYER` with a local absolute executable path when testing the fixed audio files. T6 copies the audio to a file.

Run T6 from the repo in WSL. It uses known fall records, a local camera and a local receipt service. It starts and closes a disposable guest. Use the merged web revision if this worktree does not contain the web files.

```bash
SW_T6_WEB_REF=9b842e7 bash tests/target/t6-recovery.sh
```
