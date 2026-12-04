# What leaves the home

The family view receives the newest camera picture, with the body points vision found drawn on it, and states. Posture, object use, a possible fall and the alert level are states. It receives no video and no recorded speech. An alert carries an incident number so the family can acknowledge the right event.

## Where the data goes

| Data | Where it may go | What is kept |
| --- | --- | --- |
| Home camera stream | Camera reader to private frame memory to local vision | One current frame in memory. No video file. |
| Microphone samples | Local voice recognizer | An answer code for the open incident. No speech recording. |
| Pose and state | Local guard to family view | State history and body points. |
| Camera picture | Vision to family view | One picture, a 360 pixel square around the body, replaced at most twice a second and on a fall. No video and no picture history. |
| Alert | Local guard to notify to chosen contact | Incident, level and delivery state. No image attachment. |

A home may use a camera on its own network. The camera reader receives from that source. It must be limited to the configured local camera. The parts serving the family page and relay have no reason to read the frame area. The family page reads only the picture file vision writes.

## Enforcement and proof

The guard device accepts fixed size records. The vision report has 33 pairs of small coordinates and a few state fields. The alert device returns a smaller record with no points or image field. T0 checks a malformed write and an actual alert. It uses no camera frames, sound input, family contacts or external traffic.

The stock launch helper locks the denial of `network/jailroot` before starting vision, voice or guard. This is the guest permission for the default network space. The restriction survives program start. See the [stock launcher test](tests/target/t0-guest.sh) and the [earlier policy probe](evidence/first-checks/E1-C3.md).

The product policy gives vision the frame area and denies network access. The `send` role for notify and web can use the network but cannot open the frame area. The guard can open neither. The camera needs its own role for the local input stream. Vision writes the family picture and gives it to the web user with mode 0600. Only web can read it. On the secure image T6 shows web reading it and notify and camera denied it. Generate and exercise the complete image policy before building with `mkqnximage --secpol=secure --policy=<file>`. The role comments in `launcher/parts.conf` record this design. The stock helper enforces the network restriction only.

T6 belongs to package 1-I. It must show the actual vision process denied a socket and the actual web process denied the frame area, with positive controls for each. Full privacy enforcement on the six part system remains open until those tests pass. Synthetic test assets are separate from the home camera path.
