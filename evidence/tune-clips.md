# Stillwatch tuning clips

2 December 2026

The tuning set has 40 clips. Each of the 16 T3 actions has a day take and an evening take. Four more actions also have both lights. These are a long sofa rest, a sip that starts seated, a standing sip, and sitting at the table.

Each take has its own seed from 3100 to 3139. The seed adds a pause before the motion and sets its speed. Positions and turns use room space. The chairs move with the actor when the action needs a chair. The table and cup move as a group for the cup scenes. The person and asset hashes come from the existing set.

| Check against source take | Lowest | Highest |
| --- | --- | --- |
| Start position shift | 0.328 m | 0.898 m |
| Start turn | 21.41 degrees | 25.91 degrees |
| Motion speed increase | 13.56 percent | 22.99 percent |
| Opening pause | 5 frames | 14 frames |

## Run

Use Ubuntu 24.04 through WSL from the project root.

```bash
bash sim/render_all.sh --set tune
python3 sim/test_tune.py
```

Read `clips/tune/index.json` for the clip order. The contact sheet follows the same order, left to right then top to bottom. Video paths in the index are relative to the index file. The render writes videos to `clips/out/tune/` and makes the contact sheet at `clips/tune/contact-sheet.png`.

## Test before the change

```text
FAIL: test_rendered_corpus (__main__.TuneTest.test_rendered_corpus)
AssertionError: False is not true : Missing clips/tune/index.json
FAILED (failures=1)
```

The motion check also caught takes which kept the first timing mark or had too little turn. A check for an opening pause then caught cases that began moving before the seeded delay. Both checks ran before their fixes.

## Test after the change

```text
[40/40] tune_sip_standing_evening
Ran 2 tests
OK
```

The tests checked the motion settings, both lights for every action, video frame counts, the labels and all joint positions. They also checked that the last 120 frames in each long sofa rest were still.

## Picture review

I opened the final contact sheet and inspected its 40 pictures. I also checked larger samples from the sofa, bed, chair, cup and fall clips in both lights. The actor stayed inside the picture. The seated poses rested on the chair or sofa. The lying poses rested on the sofa cushions, bed or floor. I saw no obvious floating or sinking in the resting poses. The two chair slides now fit in the picture, including the feet. The sofa still hides part of the actor in the clips that test this. The table hides some of the legs during cup use.

The contact sheet is a local render artifact. The clip index and labels are in Git. The picture checks covered samples from the clips.

## T3 label proof

`sha256sum clips/*.labels.json` listed the same 20 hashes before and after. Both lists had the hash below. The paths are relative to the project root.

```text
02974561cf253eaa5f65bd637098b08ea010c12b149dcc74bf6d05cb92e99535  clips/out/t3-before.sha256
02974561cf253eaa5f65bd637098b08ea010c12b149dcc74bf6d05cb92e99535  clips/out/t3-after.sha256
```

I ran the default render in a scratch copy. It produced 20 videos. All 20 label files, the index and the contact sheet matched the files stored in Git byte for byte. The existing label tests passed there.

I also compared the videos from the original and updated default runs. All 2,490 compressed pictures matched after removing the JPEG comment fields. Fresh renders record the date and render time in those fields, so the video file hashes differ between runs.
