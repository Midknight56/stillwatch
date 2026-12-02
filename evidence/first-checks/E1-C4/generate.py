import audioop
import csv
import random
import struct
import subprocess
import sys
import wave
from pathlib import Path

RATE = 16000
folder = Path(sys.argv[1])
with Path(__file__).with_name("sentences.csv").open(newline="") as manifest:
    rows = list(csv.DictReader(manifest))

for row in rows:
    path = folder / f"{row['id']}.wav"
    engine = row["engine"]
    if engine == "espeak":
        temporary = folder / "espeak-source.wav"
        subprocess.run(["espeak-ng", "-v", row["voice"], "-s", row["rate"],
                        "-w", str(temporary), row["text"]], check=True)
        with wave.open(str(temporary)) as source:
            assert (source.getnchannels(), source.getsampwidth()) == (1, 2)
            samples, _ = audioop.ratecv(source.readframes(source.getnframes()),
                                        2, 1, source.getframerate(), RATE, None)
    elif engine == "silence":
        samples = bytes(2 * RATE * int(row["rate"]))
    elif engine == "noise":
        rng = random.Random(row["id"])
        peak = int(row["rate"])
        samples = b"".join(struct.pack("<h", rng.randint(-peak, peak)) for _ in range(RATE))

    if engine != "windows":
        with wave.open(str(path), "wb") as target:
            target.setparams((1, 2, RATE, 0, "NONE", "not compressed"))
            target.writeframes(samples)
    with wave.open(str(path)) as actual:
        assert (actual.getnchannels(), actual.getsampwidth(), actual.getframerate()) == (1, 2, RATE), path
        assert actual.getnframes() > 0, path

print(f"Checked {len(rows)} audio files: mono, 16 bit, 16000 Hz")
