#!/usr/bin/env python3
"""Check generated internal links, page metadata, and accidental source exposure."""
from html.parser import HTMLParser
from pathlib import Path
import sys
from urllib.parse import unquote, urljoin, urlsplit

ROOT = Path(__file__).resolve().parents[1]
SITE = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else ROOT / "_site"


class Page(HTMLParser):
    def __init__(self, text):
        super().__init__()
        self.links = []
        self.ids = set()
        self.canonical = None
        self.title = False
        self.h1 = False
        self.language = False
        self.feed(text)

    def handle_starttag(self, tag, pairs):
        attrs = dict(pairs)
        if attrs.get("id"):
            self.ids.add(attrs["id"])
        if tag == "html":
            self.language = attrs.get("lang") == "en"
        if tag == "title":
            self.title = True
        if tag == "h1":
            self.h1 = True
        if tag == "link" and attrs.get("rel") == "canonical":
            self.canonical = attrs.get("href")
        key = "href" if tag in ("a", "link") else "src" if tag in ("img", "script") else None
        if key and attrs.get(key):
            self.links.append(attrs[key])


def main():
    errors = []
    pages = {p: Page(p.read_text()) for p in SITE.rglob("*.html")}
    if not pages:
        raise SystemExit("No generated HTML; build the site first")
    for path, page in pages.items():
        relative = path.relative_to(SITE).as_posix()
        if not page.title or not page.language or not page.h1:
            errors.append(f"{relative}: missing title, language, or H1")
        if not page.canonical or not page.canonical.startswith("https://www.franglai.com/"):
            errors.append(f"{relative}: incorrect canonical URL")
        base = "/" + relative
        for link in page.links:
            parsed = urlsplit(link)
            if parsed.scheme or parsed.netloc:
                continue
            resolved = urlsplit(urljoin(base, link))
            target = SITE / unquote(resolved.path).lstrip("/")
            if target.is_dir():
                target /= "index.html"
            if not target.exists() and not target.suffix:
                target = target.with_suffix(".html")
            if not target.is_file():
                errors.append(f"{relative}: broken internal link {link}")
            elif resolved.fragment and target in pages and unquote(resolved.fragment) not in pages[target].ids:
                errors.append(f"{relative}: missing anchor {link}")
    for forbidden in ("scripts", "tests", "docs", ".preview", "preview.ps1", "spec.md", "work/introduction.md"):
        if (SITE / forbidden).exists():
            errors.append(f"Source-only content exposed: {forbidden}")
    papers = (SITE / "work/index.html").read_text()
    if "Coming soon" in papers or "Under Construction" in papers:
        errors.append("Research still contains placeholders")
    if errors:
        raise SystemExit("\n".join(errors))
    print(f"Checked {len(pages)} HTML pages: links, metadata, and source exclusions passed.")


if __name__ == "__main__":
    main()
