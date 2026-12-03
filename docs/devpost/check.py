"""Check the draft's fields, wording and links from any directory."""

import re
from pathlib import Path
from urllib.error import URLError
from urllib.parse import unquote, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener


ROOT = Path(__file__).resolve().parents[2]
FOLDER = ROOT / "docs/devpost"
FIELDS = (
    "Judging criteria at a glance",
    "In short",
    "What it does",
    "How it was built",
    "Challenges",
    "What we learned",
    "What is next",
    "Built with",
    "Upstream project URL",
    "Pull request URL",
    "Codelab",
    "Video guide",
)
FIXED_FIELDS = {
    "Pull request URL": "Pull request URL: N/A until opened",
}
UPSTREAM_PENDING = "N/A. Stillwatch is an original project, not a port."
LINK = re.compile(r"\[([^\]\n]+)\]\(([^)\s]+)\)")
URL = re.compile(r"\bhttps?://[^\s<>)\]]+", re.I)
CRITERION = re.compile(r"\*\*(.+?)\.\*\* (.+)")
NUMBER = re.compile(r"(?<!\w)[+-]?\d+(?:,\d{3})*(?:\.\d+)?\b")
# "AI", "model" and "agent" may describe the product. Tool and vendor names and our process words may not.
BANNED = re.compile(
    r"\b(?:co[d]ex|clau[d]e|chatg[p]t|gem[i]ni|open[a]i|anthrop[i]c|cop[i]lot|workers?|lanes?|lead|"
    r"Playwright|Blender|QEMU|FFmpeg)\b",
    re.I,
)
OPENING_BANNED = re.compile(r"\b(?:simulated|sample|fake|test\s+data)\b", re.I)
WORD_DASH = re.compile(r"[^\W\d_][\-\u2010-\u2015][^\W\d_]")


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def prose(text):
    """Check visible wording without treating file names and URLs as prose."""
    text = re.sub(r"<!--.*?-->", "", text, flags=re.S)
    text = LINK.sub(r"\1", text)
    text = re.sub(r"`[^\s`]+/[^\s`]+`", "", text)
    return URL.sub("", text)


def local_file(target):
    link = urlsplit(target)
    path = unquote(link.path)
    if link.scheme or link.netloc or not path or path.startswith(("/", "\\")):
        return False
    file = (FOLDER / path).resolve()
    return file.is_relative_to(ROOT) and file.is_file()


def paragraphs(section):
    return re.split(r"\n[ \t]*\n", section.strip()) if section.strip() else []


def criterion_rows(section):
    return [CRITERION.fullmatch(" ".join(p.splitlines())) for p in paragraphs(section)]


def check(text, readme):
    if not text.strip():
        return ["draft is empty"]

    errors = []
    parts = re.split(r"^## (.+)$", text, flags=re.M)
    opening = [line for line in parts[0].strip().splitlines() if line.strip()]
    headings = parts[1::2]
    sections = dict(zip(headings, parts[2::2]))
    if headings != list(FIELDS):
        errors.append("fields are missing, repeated or out of order")
    for name in FIELDS:
        if not sections.get(name, "").strip():
            errors.append(f"missing field: {name}")
    if not opening or opening[0] != "# Stillwatch":
        errors.append("title must be Stillwatch")
    tagline = opening[1] if len(opening) > 1 else ""
    if not tagline.strip() or tagline.startswith("<!--") or len(tagline) >= 200:
        errors.append("tagline must have 1 to 199 characters")
    if opening[2:] != [f"<!-- {len(tagline)} characters -->"]:
        errors.append("tagline character count is missing or incorrect")

    criteria = sections.get(FIELDS[0], "")
    block = re.search(r"^## Judging criteria at a glance\n(.*?)(?=^## |\Z)", readme, re.M | re.S)
    expected = [row[1] for row in criterion_rows(block[1]) if row] if block else []
    rows = criterion_rows(criteria)
    if len(expected) != 4 or [row[1] if row else None for row in rows] != expected:
        errors.append("criteria names or order differ from README.md")
    for row in (row for row in rows if row):
        name, paragraph = row.groups()
        links = [target for label, target in LINK.findall(paragraph) if label == "Check it"]
        if len(links) != 1 or not local_file(links[0]):
            errors.append(f"{name}: Check it must link to a file in this repository")
        if not NUMBER.findall(prose(paragraph)):
            errors.append(f"{name}: expected at least one number")

    for label, target in LINK.findall(text):
        scheme = urlsplit(target).scheme.lower()
        if label == "Check it" or not scheme:
            if not local_file(target):
                errors.append(f"missing or invalid repository path: {target}")
        elif scheme not in {"http", "https"}:
            errors.append(f"external link needs HTTP or HTTPS: {target}")

    wording = prose(text)
    for name in expected:
        wording = re.sub(rf"^\*\*{re.escape(name)}\.\*\*", "", wording, count=1, flags=re.M)
    if match := BANNED.search(wording):
        errors.append(f"banned word: {match[0]}")
    if match := OPENING_BANNED.search(prose("\n".join(opening) + "\n" + criteria)):
        errors.append(f"banned opening word: {match[0]}")
    if WORD_DASH.search(wording):
        errors.append("dash between words")

    for name, value in FIXED_FIELDS.items():
        if sections.get(name, "").strip() != value:
            errors.append(f"incorrect placeholder: {name}")
    for name in ("Codelab", "Video guide"):
        link = LINK.fullmatch(sections.get(name, "").strip())
        if not link or not local_file(link[2]):
            errors.append(f"{name}: link to a file in this repository")
    upstream = sections.get("Upstream project URL", "").strip()
    # Stillwatch is original work, so the field says N/A.
    if upstream != UPSTREAM_PENDING:
        upstream_urls = URL.findall(upstream)
        if len(upstream_urls) != 1 or upstream_urls[0] not in URL.findall(readme):
            errors.append("upstream project URL must appear in README.md")

    urls = list(dict.fromkeys(URL.findall(text)))
    if len(urls) > 10:
        errors.append("more than 10 external links")
    if errors:
        return errors

    opener = build_opener(NoRedirect())
    for url in urls:
        try:
            with opener.open(Request(url, method="HEAD", headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}), timeout=15) as response:
                if response.status != 200:
                    errors.append(f"{url}: HTTP {response.status}")
        except (URLError, TimeoutError, ValueError) as error:
            errors.append(f"{url}: {error}")
    return errors


def dead_links(paths):
    """Local links in the pages a judge reads must open a file in the repository."""
    errors = []
    for page in paths:
        for match in re.finditer(r"\]\(([^)\s]+)\)", page.read_text(encoding="utf-8")):
            link = urlsplit(match.group(1))
            if link.scheme or link.netloc or not link.path:
                continue
            target = (page.parent / unquote(link.path)).resolve()
            if not (target.is_relative_to(ROOT) and target.exists()):
                errors.append(f"{page.relative_to(ROOT)}: dead link {match.group(1)}")
    return errors


def main():
    draft = FOLDER / "DRAFT.md"
    text = draft.read_text(encoding="utf-8") if draft.exists() else ""
    errors = check(text, (ROOT / "README.md").read_text(encoding="utf-8"))
    errors += dead_links([ROOT / "README.md", ROOT / "film" / "README.md", draft])
    for error in errors:
        print(f"FAIL: {error}")
    if errors:
        return 1
    print("PASS: draft fields, wording and links")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
