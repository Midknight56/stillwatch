import argparse
from datetime import date
from pathlib import Path
import re
from urllib.parse import unquote, urlsplit


TITLE = "# A guard process that still calls for help when the AI dies"
LAB = "a-guard-process-that-still-calls-for-help-when-the-ai-dies"
FIELDS = ("summary", "id", "categories", "tags", "status", "published", "authors")
LEVELS = {"beginner", "intermediate", "advanced"}
FENCE = re.compile(r"^[ ]{0,3}(`{3,}|~{3,})[^\n]*\n.*?^[ ]{0,3}\1[ \t]*$", re.M | re.S)
LINK = re.compile(r"\]\(\s*(?:<([^>]+)>|([^\s)]+))[^\n)]*\)|^\[[^\]\n]+\]:\s*(\S+)", re.M)
WORD_DASH = re.compile(r"[^\W\d_][\-\u2010-\u2015][^\W\d_]")
RESTRICTED = re.compile(
    r"\b(?:ai|helper|helper|helper|gpt|helper|l\d+(?:[ -][a-z0-9]+)+|"
    r"lane[ -]*(?:\d+|lead)|worker[ -]+(?:name|[a-z0-9]+-[a-z0-9-]+)|"
    r"\d+-z\d+)\b", re.I
)


def metadata_errors(metadata, lab):
    for field in FIELDS:
        if not metadata.get(field):
            yield f"missing metadata: {field}"
    if metadata.get("id") != lab.parent.name or metadata.get("id") != lab.stem:
        yield "id must match the folder and file name"
    tags = [tag.strip() for tag in metadata.get("tags", "").split(",")]
    if sum(tag in LEVELS for tag in tags) != 1:
        yield "tags must include exactly one level"
    if metadata.get("status") != "Published":
        yield "status must be Published"
    if metadata.get("authors") != "Adrian Ferguson":
        yield "authors must be Adrian Ferguson"
    published = metadata.get("published", "")
    try:
        if date.fromisoformat(published).isoformat() != published:
            raise ValueError
    except ValueError:
        yield "published must be a date in YYYY-MM-DD form"


def check(lab):
    header, _, body = lab.read_text(encoding="utf-8").partition("\n\n")
    metadata = {}
    for line in header.splitlines():
        field, sep, value = line.partition(":")
        if not sep or field not in FIELDS or field in metadata:
            yield f"invalid metadata line: {line}"
        metadata[field] = value.strip()
    yield from metadata_errors(metadata, lab)

    visible = re.sub(r"<!--.*?-->", "", FENCE.sub("", body), flags=re.S)
    if not visible.startswith(TITLE + "\n"):
        yield "missing required title"
    steps = re.split(r"^##[ \t]+([^\n]+)\n", visible, flags=re.M)
    if len(steps) == 1:
        yield "no steps found"
    for name, step in zip(steps[1::2], steps[2::2]):
        if not re.search(r"^Duration: [0-9]{2}:[0-5][0-9][ \t]*$", step, re.M):
            yield f"missing Duration in step: {name}"

    for match in LINK.finditer(visible):
        link = next(value for value in match.groups() if value is not None)
        url = urlsplit(link.strip("<>"))
        if url.scheme or url.netloc or not url.path:
            continue
        target = unquote(url.path)
        path = lab.parents[2] / target.lstrip("/") if target.startswith("/") else lab.parent / target
        if not path.exists():
            yield f"missing repo file: {target}"

    prose = LINK.sub("]", visible.removeprefix(TITLE))
    prose = re.sub(r"`[^`\n]+`", "", prose)
    for field in ("summary", "categories", "tags", "authors"):
        prose += "\n" + metadata.get(field, "")
    for label, pattern in (("dash between words", WORD_DASH), ("restricted name", RESTRICTED)):
        for line in prose.splitlines():
            if pattern.search(line):
                yield f"{label}: {line.strip()}"


def main():
    parser = argparse.ArgumentParser(description="Check the Stillwatch lab.")
    parser.add_argument("lab", nargs="?", type=Path,
                        default=Path(__file__).resolve().parent / LAB / f"{LAB}.md")
    args = parser.parse_args()
    try:
        errors = list(check(args.lab.resolve()))
    except OSError as error:
        errors = [str(error)]
    for error in errors:
        print(f"FAIL {error}")
    if errors:
        return 1
    print("PASS codelab metadata, steps, links and wording")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
