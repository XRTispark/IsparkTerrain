#!/usr/bin/env python3
"""Static checks for the GitHub Pages site.

Verifies required anchors, local links/assets, image alt text and duplicate ids.
Run from the repository root: python3 tools/check_site.py
"""

from __future__ import annotations

import sys
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "site"
INDEX = SITE / "index.html"

REQUIRED_IDS = ("top", "features", "engine", "gallery", "download", "compat", "docs")
SKIP_PREFIXES = ("http:", "https:", "//", "mailto:", "tel:", "data:", "javascript:", "#")


class Collector(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.ids: list[str] = []
        self.images: list[tuple[str | None, str | None]] = []
        self.links: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = dict(attrs)
        if values.get("id"):
            self.ids.append(values["id"] or "")
        if tag == "img":
            self.images.append((values.get("src"), values.get("alt")))
        for key in ("href", "src"):
            value = values.get(key)
            if value:
                self.links.append(value)


def local_path(value: str) -> Path | None:
    if not value or value.startswith(SKIP_PREFIXES):
        return None
    clean = unquote(value.split("#", 1)[0].split("?", 1)[0])
    if not clean:
        return None
    return (SITE / clean.lstrip("/")).resolve()


def main() -> int:
    if not INDEX.is_file():
        print(f"check_site: FAIL missing {INDEX}", file=sys.stderr)
        return 1

    parser = Collector()
    parser.feed(INDEX.read_text(encoding="utf-8"))

    errors: list[str] = []
    seen: set[str] = set()
    for item in parser.ids:
        if item in seen:
            errors.append(f"duplicate id: {item}")
        seen.add(item)

    for required in REQUIRED_IDS:
        if required not in seen:
            errors.append(f"missing required id: {required}")

    for src, alt in parser.images:
        if not src:
            errors.append("img without src")
        elif not alt or not alt.strip():
            errors.append(f"img without alt: {src}")

    checked = 0
    for value in parser.links:
        path = local_path(value)
        if path is None:
            continue
        checked += 1
        if not path.exists():
            errors.append(f"missing local file: {value} -> {path}")

    if errors:
        for error in errors:
            print(f"check_site: FAIL {error}", file=sys.stderr)
        return 1

    print(
        f"check_site: PASSED ({len(parser.links)} links checked, "
        f"{checked} local files, {len(parser.images)} images)"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
