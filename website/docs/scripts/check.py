#!/usr/bin/env python3
"""Check the docs beyond what the build checks: content rules, then the built site.

    python3 scripts/check.py content   # before the build: pages, frontmatter, wording
    python3 scripts/check.py links     # after the build: every link into /docs/ leads to a page
    python3 scripts/check.py csp       # after the build: the CSP of each page allows its scripts

The rules come from WRITING.md. A failed rule prints the file and what to change.
"""

from __future__ import annotations

import base64
import hashlib
import re
import sys
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONTENT = ROOT / "src" / "content" / "docs"
CHANGELOG = ROOT.parent.parent / "CHANGELOG.md"
CHANGELOG_DE = ROOT / "src" / "data" / "CHANGELOG.de.md"
VERSION_HEADING = re.compile(r"^## \[.+?\].*$", re.M)
RELEASE = re.compile(r"^## \[(\d+\.\d+\.\d+)\]", re.M)
SINCE = re.compile(r'^since:\s*"?([\d.]+)"?\s*$|<Since version="([\d.]+)"', re.M)
DIST = ROOT.parent / "dist" / "docs"
SITE = ROOT.parent / "dist"

TITLE_MAX = 65
DESCRIPTION_RANGE = (110, 170)
FAQ_MIN = 3
# Languages below /docs/<code>/: every English page exists in each of them too.
LANGUAGES = {"de": "German", "fr": "French", "it": "Italian"}
# Folders below de/ that exist in German only (GERMAN_ONLY in src/lib/paths.ts): the guides on
# e-invoicing explain the law, and an unchecked translation of legal text is a risk.
GERMAN_ONLY = ("ratgeber",)
# Drafts are not published.
FORBIDDEN = re.compile(r"\b(TODO|TBD|lorem)\b", re.IGNORECASE)


def frontmatter(text: str) -> dict[str, str] | None:
    """The top-level scalar fields of a page's YAML frontmatter (enough for these checks)."""
    match = re.match(r"---\n(.*?)\n---\n", text, re.S)
    if match is None:
        return None
    fields: dict[str, str] = {}
    for line in match.group(1).splitlines():
        top = re.match(r"([a-z_]+):\s*(.*)$", line)
        if top is not None:
            fields[top.group(1)] = top.group(2).strip().strip("\"'")
    fields["faq_count"] = str(len(re.findall(r"^\s+- q:", match.group(1), re.M)))
    return fields


def _outside_quotes(text: str) -> str:
    """The text without «quotations» and > block quotes: a quoted German notice keeps its «ß»."""
    text = re.sub(r"«[^»]*»", "", text)
    return "\n".join(line for line in text.splitlines() if not line.lstrip().startswith(">"))


def check_changelog() -> list[str]:
    """The German release notes carry the same version headings as CHANGELOG.md, in order."""
    if not CHANGELOG_DE.is_file():
        return [f"{CHANGELOG_DE.relative_to(ROOT)}: the German release notes are missing"]
    english = VERSION_HEADING.findall(CHANGELOG.read_text(encoding="utf-8"))
    german = VERSION_HEADING.findall(CHANGELOG_DE.read_text(encoding="utf-8"))
    if english == german:
        return []
    missing = [heading for heading in english if heading not in german]
    extra = [heading for heading in german if heading not in english]
    detail = f"missing {missing}" if missing else f"not in CHANGELOG.md {extra}" if extra else "order differs"
    return [f"{CHANGELOG_DE.relative_to(ROOT)}: version headings differ from CHANGELOG.md, {detail}"]


def check_content() -> list[str]:
    problems: list[str] = check_changelog()
    released = set(RELEASE.findall(CHANGELOG.read_text(encoding="utf-8")))
    pages = sorted(CONTENT.rglob("*.md*"))

    def in_language(lang: str) -> set[Path]:
        return {p.relative_to(CONTENT / lang) for p in pages if p.relative_to(CONTENT).parts[0] == lang}

    english = {p.relative_to(CONTENT) for p in pages if p.relative_to(CONTENT).parts[0] not in LANGUAGES}
    for lang in LANGUAGES:
        translated = in_language(lang)
        for missing in sorted(english - translated):
            problems.append(f"{lang}/{missing}: the {LANGUAGES[lang]} page is missing")
        german_only = {p for p in translated if lang == "de" and p.parts[0] in GERMAN_ONLY}
        for missing in sorted(translated - english - german_only):
            problems.append(f"{lang}/{missing}: the English page is missing")
    for page in pages:
        name = page.relative_to(CONTENT)
        text = page.read_text(encoding="utf-8")
        fields = frontmatter(text)
        if fields is None:
            problems.append(f"{name}: no frontmatter")
            continue
        title, description = fields.get("title", ""), fields.get("description", "")
        if not title or len(title) > TITLE_MAX:
            problems.append(f"{name}: title must have 1 to {TITLE_MAX} characters ({len(title)})")
        low, high = DESCRIPTION_RANGE
        if not low <= len(description) <= high:
            problems.append(f"{name}: description should have {low}–{high} characters ({len(description)})")
        if int(fields["faq_count"]) < FAQ_MIN:
            problems.append(f"{name}: at least {FAQ_MIN} questions in faq")
        elif "<Faq />" not in text:
            problems.append(f"{name}: the faq is not shown, add <Faq /> at the end")
        for match in SINCE.finditer(text):
            version = match.group(1) or match.group(2)
            if version not in released:
                problems.append(f"{name}: since version {version} is no release in CHANGELOG.md")
        if (found := FORBIDDEN.search(text)) is not None:
            problems.append(f"{name}: must not contain «{found.group(0)}»")
        if name.parts[0] == "de" and "ß" in _outside_quotes(text):
            problems.append(f"{name}: Swiss spelling, write «ss» instead of «ß»")
    return problems


class _Links(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.links: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        href = dict(attrs).get("href")
        if tag == "a" and href is not None:
            self.links.append(href)


def check_links() -> list[str]:
    problems: list[str] = []
    if not DIST.is_dir():
        return [f"{DIST}: build the docs first (pnpm build)"]
    for html in sorted(DIST.rglob("*.html")):
        parser = _Links()
        parser.feed(html.read_text(encoding="utf-8"))
        for href in parser.links:
            path = href.split("#")[0].split("?")[0]
            if path.startswith("/docs/"):
                target = DIST / path.removeprefix("/docs/")
            elif path.startswith("/") and (SITE / "index.html").is_file():
                # A page of the landing site, checked once build.py has built it next to the docs.
                target = SITE / path.removeprefix("/")
            else:
                continue
            if not (target / "index.html").is_file() and not target.is_file():
                problems.append(f"{html.relative_to(DIST)}: link to {href} leads nowhere")
    return problems


class _Scripts(HTMLParser):
    """The page's Content-Security-Policy and the inline scripts a browser would run."""

    def __init__(self) -> None:
        super().__init__()
        self.policy: str | None = None
        self.scripts: list[str] = []
        self._inline = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = dict(attrs)
        if tag == "meta" and (values.get("http-equiv") or "").lower() == "content-security-policy":
            self.policy = values.get("content")
        # A <meta> policy governs what follows it. Data (JSON-LD) is no script; a script with
        # src is covered by 'self'.
        self._inline = (
            tag == "script"
            and self.policy is not None
            and "src" not in values
            and "json" not in (values.get("type") or "")
        )
        if self._inline:
            self.scripts.append("")

    def handle_data(self, data: str) -> None:
        if self._inline:
            self.scripts[-1] += data

    def handle_endtag(self, tag: str) -> None:
        if tag == "script":
            self._inline = False


def check_csp() -> list[str]:
    """Each page carries a CSP whose script-src names the hash of every inline script (ADR 0033)."""
    problems: list[str] = []
    if not DIST.is_dir():
        return [f"{DIST}: build the docs first (pnpm build)"]
    for html in sorted(DIST.rglob("*.html")):
        parser = _Scripts()
        parser.feed(html.read_text(encoding="utf-8"))
        name = html.relative_to(DIST)
        if parser.policy is None:
            problems.append(f"{name}: no Content-Security-Policy <meta>")
            continue
        directives = {
            part.split()[0]: part.split()[1:] for part in parser.policy.split(";") if part.strip()
        }
        allowed = directives.get("script-src", [])
        if "'unsafe-inline'" in allowed:
            problems.append(f"{name}: script-src must not allow 'unsafe-inline'")
        for script in parser.scripts:
            digest = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
            if f"'sha256-{digest}'" not in allowed:
                problems.append(f"{name}: no hash for the inline script «{script.strip()[:60]}»")
    return problems


def main() -> int:
    mode = sys.argv[1] if len(sys.argv) > 1 else ""
    checks = {"content": check_content, "links": check_links, "csp": check_csp}
    if mode not in checks:
        print(__doc__)
        return 2
    problems = checks[mode]()
    for problem in problems:
        print(f"✗ {problem}")
    if not problems:
        print(f"✔ docs {mode} ok")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
