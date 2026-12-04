# Stillwatch vision 0.1

Live input uses the private camera slot. Vision copies the newest matching image under the slot lock. It releases the lock before looking for a body. It writes a 152 byte report with posture, fall, object use, confidence and up to 33 points. Vision also writes the family page picture: a 360 pixel square around the body from the newest frame, with the points drawn on it, to `/tmp/stillwatch/run/picture/camera.jpg` (`--picture` sets the path). Each picture replaces the last. Vision gives each picture to the web user with mode 0600, so only web can read it. No video is kept. The empty room reference stays on the device.

## Local setup

Install the packaged pose model. Place `sw-vision.py`, `frame_slot.py`, `crops.py`, `pose_vision.py`, `camera_picture.py`, `room.py` and `sw_msgs.py` in the same directory. Start the real camera and guard first. Run:

```sh
python3 -B sw-vision.py --config room-local.json
```

Use `tests/room.json` as a setup example. Set `background` to a picture of the empty room in the same light, with the same size and camera position as the incoming frames. The path is relative to the setup file. Supply the angle of the camera in degrees below horizontal. Draw the floor and the tops of furniture as lists of polygons. Coordinates use 0 to 1 from the top left. Measure the seat and bed heights in meters for `support_heights_m`.

Put an `objects` point at the center of each object at rest. Use an `object_surfaces` point on a clear nearby patch of the same support surface. For a cup, vision learns the resting position by matching its shape and contrast near the point. It looks for a missing cup and a nearby hand or face.

Vision checks hip height and leg bend near seats. It compares the body outline with the pose for a person stretched across the sofa or lying face down. A floor event needs a drop from a recent upright or seated pose and a short stretch of steady floor contact. It sends one event and can report another after the person gets up. A second rule reads the whole picture: a fast drop of the hips from an upright torso to a flat torso, held for half a second, is a fall unless the body rests in a bed or sofa zone. Either rule can report a fall; one fall gives one report. Held out scores on real clips are in `tests/real-heldout.md`. If the first pose is unclear, the model tries the crop with room clutter masked out. If the pose stays unclear, the report says UNKNOWN. Scripted playback takes a CSV path.

## T3 and tuning

Run from this checkout in WSL. Render the clips with the simulation first. `SW_T3_VIDEOS` can point to an existing set of rendered clips. The empty room pictures can be made with the existing reference renderer.

```bash
source ~/qnx800/qnxsdp-env.sh
bash evidence/first-checks/E1-C5b/render_all.sh clips/out/empty --empty
bash tests/target/t3-vision.sh
```

T3 sends the first standing frame, an empty frame and a broken picture through the private slot. It then runs each full clip through the same pose and report code inside the guest. Vision receives only images and room setup. The scorer checks the report fields, posture, object use, fall events and false alarms against the labels. Quiet bed and sofa examples also need the right support zone inside vision. The guest uses four CPUs. T0 exercises the separate scripted path.

All 20 T3 clips are held out from rule tuning. Copy the 40 tuning videos to the ignored `clips/out/tune/` folder and run the same checks with the tuning labels.

```bash
bash tests/target/t3-vision.sh --tune
```

Set `SW_TUNE_DIAG=1` to print body points and reported states for tuning clips.
