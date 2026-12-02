import re


def classify(transcript):
    words = " ".join(re.findall(r"[a-z]+", transcript.casefold().replace("’", "'").replace("'", "")))
    if re.search(r"\bhelp\b", words):
        return "HELP"
    if re.fullmatch(r"(?:i am |im )?(?:fine|okay|ok)(?: thank you| thanks)?", words):
        return "FINE"
    return "NONE"
