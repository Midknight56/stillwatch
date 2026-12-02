# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Adrian Ferguson
import re
import sys
from pathlib import Path

transcript = Path(sys.argv[1]).read_text(encoding="utf-8")
words = " ".join(re.findall(r"[a-z]+", transcript.casefold()))
expected = ("are you okay or do you need help can you tell me if you are fine or need help "
            "do you feel fine or do you need help are you all right or do you need help")
assert words.replace("alright", "all right") == expected, repr(transcript)
print("PASS speech recognition heard all four recorded fallback questions exactly once")
