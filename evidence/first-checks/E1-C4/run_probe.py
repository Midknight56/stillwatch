import csv
import subprocess
import sys
from pathlib import Path
from time import monotonic

from classify import classify

model = sys.argv[1]
with Path("sentences.csv").open(newline="") as manifest:
    rows = list(csv.DictReader(manifest))

writer = csv.writer(sys.stdout, lineterminator="\n")
writer.writerow(["id", "expected", "actual", "seconds", "transcript"])
for row in rows:
    clip = Path(f"{row['id']}.wav")
    prefix = clip.with_suffix("")
    transcript = prefix.with_suffix(".txt")
    transcript.unlink(missing_ok=True)
    started = monotonic()
    result = subprocess.run(["whisper-cli", "-m", model, "-f", str(clip), "-t", "4", "-l", "en",
                             "-ng", "-otxt", "-of", str(prefix)],
                            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True, timeout=60)
    elapsed = monotonic() - started
    if result.returncode or not transcript.is_file():
        print(f"{clip}: exit {result.returncode}; transcript exists: {transcript.is_file()}", file=sys.stderr)
        print(result.stderr, file=sys.stderr)
        sys.exit(2)
    speech = " ".join(transcript.read_text(encoding="utf-8").split())
    writer.writerow([row["id"], row["expected"], classify(speech), f"{elapsed:.3f}", speech])
    sys.stdout.flush()
