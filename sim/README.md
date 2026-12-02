# Stillwatch test clips

The room, furniture, and movements are made by the scene scripts. One adult with a fitted skeleton wears textured clothes. The same camera records every clip. The day setup uses window light. The evening setup uses the floor lamp and a soft ceiling light.

## Render and check

From the repository root, run these commands in Ubuntu 24.04 under WSL. The launcher starts the Windows install of Blender 5.2 in background mode and writes silent videos. Rendering took 2 minutes 53 seconds on the build PC. The first run also fetches about 288 MB of assets.

```bash
sim/render_all.sh
python3 sim/test_labels.py
```

The default executable is `C:\Program Files\Blender Foundation\Blender 5.2\blender.exe`. Set `STILLWATCH_BLENDER` to the WSL path to the executable if it is installed elsewhere. The launcher uses `curl`, `unzip`, and `sha256sum`. It verifies both the archive and each used asset. Run `sim/fetch_assets.sh` to fetch and check assets without rendering. The assets live in `sim/assets/`.

Run `sim/render_all.sh --preview` for one frame per clip in `clips/out/preview.png`. The full run puts 20 videos in `clips/out/`. Each is 640 × 480 at 15 frames per second. The clips run for 8 or 9 seconds. Each video is an AVI file with one JPEG image per frame.

## Read the labels

`clips/index.json` lists each video, its label file, its action and light setup, and the frame used in the contact sheet. Read the sheet left to right and then top to bottom. It follows the same order as the index.

Frame zero is the first frame. The start and end frames in each range both count. `object_use` is `null` or `CUP`. A fall starts when the actor leaves the initial pose, ends at floor contact in the scripted motion, and records the first frame of the declared still period. A clip with recovery can have a still period before the actor gets up.

`joints_2d` holds 17 `[x, y, visibility]` values per frame in the order listed in the index. Coordinates are in pixels from the upper left corner. The skeleton supplies the body joints and eyes. Markers attached to the head supply the nose and ears. Visibility `0` means outside the frame. Visibility `1` means behind tracked furniture. Visibility `2` means in the frame with an open ray past that furniture. Furniture is the only source of occlusion checked.

## Assets and licences

| Asset | Upstream source | Licence |
| --- | --- | --- |
| Body mesh, skeleton, and skinning weights | [MakeHuman Community source at the pinned revision](https://github.com/makehumancommunity/mpfb2/tree/d9648f3257a0b9712281d466245f30d656250154/src/mpfb/data) | “These assets have been released under CC0 1.0 Universal.” [Licence](https://github.com/makehumancommunity/mpfb2/blob/d9648f3257a0b9712281d466245f30d656250154/LICENSE.md#c-the-license-for-the-bundled-assets) |
| Casual outfit 03, short hair 03, low detail eyes, brown eye texture, and young male skin | [MakeHuman system pack](https://static.makehumancommunity.org/assets/assetpacks/makehuman_system_assets.html). The exact zip URL is in `fetch_assets.sh`. | “System assets, shared under CC0:” [Pack licence list](https://static.makehumancommunity.org/assets/assetpacks.html#available-asset-packs) |

`assets.sha256` records the SHA256 fingerprints of the source files and archive. `system-files.sha256` records the fingerprint of every file used from the archive. Each archive entry can be found at its listed path inside the zip. The scene scripts create every motion.
