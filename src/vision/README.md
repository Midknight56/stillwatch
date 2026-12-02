# Stillwatch vision 0.1

Live input uses the private camera slot. Vision copies the newest matching image under the slot lock. It releases the lock before looking for a body. It writes a 152 byte report with posture, fall, object use, confidence and up to 33 points. No camera image is written to disk. The empty room reference stays on the device.

## Local setup

Install the packaged pose model. Place `sw-vision.py`, `frame_slot.py`, `crops.py`, `pose_vision.py`, `room.py` and `sw_msgs.py` in the same directory. Start the real camera and guard first. Run:

```sh
python3 -B sw-vision.py --config room-local.json
```

Use `tests/room.json` as a setup example. Set `background` to a picture of the empty room in the same light, with the same size and camera position as the incoming frames. The path is relative to the setup file. Supply the angle of the camera in degrees below horizontal. Draw the floor and furniture as lists of polygons. Coordinates use 0 to 1 from the top left. Put a calibrated object point at the center of each visible object at rest. Vision looks for a color match near the wrist when the object leaves that point. This works with calibrated items and light.

Vision uses the bed, sofa and chair zones to rule out a floor fall. These zones stay local. A floor event needs a recent upright pose, a move to a lying pose on the floor and at least 300 milliseconds of stillness. Unclear body positions return UNKNOWN. The scripted playback still takes the same single CSV path.

## T3

Run from this checkout in WSL. Render the clips with the simulation first. `SW_T3_VIDEOS` can point to an existing set of rendered clips. The empty room pictures can be made with the existing reference renderer.

```bash
source ~/qnx800/qnxsdp-env.sh
bash evidence/first-checks/E1-C5b/render_all.sh /tmp/stillwatch-empty --empty
SW_T3_REFERENCES=/tmp/stillwatch-empty bash tests/target/t3-vision.sh
```

T3 sends the first standing frame, an empty frame and a broken picture through the private slot. It then runs each full clip through the same pose and report code inside the guest. Vision receives only images and room setup. The scorer checks the report fields, posture, object use, fall events and false alarms against the labels. The guest uses four CPUs. T0 exercises the separate scripted path.
