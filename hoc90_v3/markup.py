"""Nonexecuting HTML/EPUB parser with structural original-file locators.

No network, archive extraction to disk, scripts, assets, style evaluation,
remote links, HTML-to-PDF conversion or guessed printed pagination.
"""
from __future__ import annotations

import io
import posixpath
from html.parser import HTMLParser
from urllib.parse import unquote, urlsplit
import xml.etree.ElementTree as ET
import zipfile

MAX_FILE = 40 * 1024 * 1024
MAX_ARCHIVE = 80 * 1024 * 1024
MAX_MEMBERS = 10_000
MAX_ITEMS = 20_000

BLOCK_TAGS = {"h1", "h2", "h3", "h4", "h5", "h6", "p", "li", "div", "section",
              "article", "main", "pre", "blockquote", "caption", "figcaption",
              "dt", "dd", "tr", "td", "th", "address", "aside", "header", "footer"}
VOID_SKIP = {"embed", "source", "track", "param"}
SKIP_TAGS = {"head", "script", "style", "iframe", "object", "embed", "template",
             "noscript", "svg", "canvas", "audio", "video"}


class VisibleText(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.buffer = []
        self.units = []
        self.skips = []
        self.active = "body"
        self.start_line = None

    def flush(self):
        text = " ".join("".join(self.buffer).split())
        if text:
            self.units.append((self.active, self.start_line or self.getpos()[0], text))
            if len(self.units) > MAX_ITEMS:
                raise ValueError("Markup paragraph count exceeds bound.")
        self.buffer.clear()
        self.start_line = None

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        if tag in VOID_SKIP:
            return
        if self.skips:
            if tag in SKIP_TAGS:
                self.skips.append(tag)
            return
        if tag in SKIP_TAGS:
            self.flush()
            self.skips.append(tag)
        elif tag in BLOCK_TAGS:
            self.flush()
            self.active = tag
        elif tag == "br":
            self.buffer.append(" ")

    def handle_startendtag(self, tag, attrs):
        # Void/self-closed embedded content never opens a skip scope.
        if tag.lower() == "br" and not self.skips:
            self.buffer.append(" ")

    def handle_endtag(self, tag):
        tag = tag.lower()
        if self.skips:
            if tag == self.skips[-1]:
                self.skips.pop()
            return
        if tag in BLOCK_TAGS:
            self.flush()
            self.active = "body"

    def handle_data(self, data):
        if not self.skips:
            if self.start_line is None and data.strip():
                self.start_line = self.getpos()[0]
            self.buffer.append(data)


def _paragraphs(data):
    if len(data) > MAX_FILE:
        raise ValueError("Markup member exceeds size bound.")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as e:
        raise ValueError("Unsupported markup encoding; preserve original identity and provide UTF-8 copy.") from e
    parser = VisibleText()
    parser.feed(text)
    parser.close()
    parser.flush()
    return parser.units


def html_blocks(data, split):
    blocks = []
    for i, (tag, line, text) in enumerate(_paragraphs(data), 1):
        blocks.extend(split(text, {"type": "doc_section", "section": "HTML structural text unit",
                                   "paragraph": i, "element": tag, "source_line_hint": line,
                                   "extraction": "markup_text_candidate"}))
        if len(blocks) > MAX_ITEMS:
            raise ValueError("Markup chunk budget exceeded.")
    return blocks


def _internal_path(base, href):
    parts = urlsplit(href)
    raw = unquote(parts.path, errors="strict")
    if (not raw or parts.scheme or parts.netloc or parts.query or parts.fragment or "\\" in raw
            or raw.startswith("/") or "\x00" in raw):
        raise ValueError("External/invalid EPUB path.")
    path = posixpath.normpath(posixpath.join(base, raw))
    if path == ".." or path.startswith("../") or path.startswith("/"):
        raise ValueError("EPUB path escapes archive.")
    return path


def _xml(z, name):
    data = z.read(name)
    if len(data) > MAX_FILE:
        raise ValueError("Oversized EPUB XML.")
    text = data.decode("utf-8-sig")
    if "<!DOCTYPE" in text.upper() or "<!ENTITY" in text.upper() or "\x00" in text:
        raise ValueError("Unsafe EPUB XML.")
    return ET.fromstring(text)


def epub_blocks(data, split):
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        infos = z.infolist()
        if (len(infos) > MAX_MEMBERS or sum(i.file_size for i in infos) > MAX_ARCHIVE
                or any(i.file_size > MAX_FILE or i.flag_bits & 1 for i in infos)
                or len({i.filename for i in infos}) != len(infos)):
            raise ValueError("Unsafe/oversized/encrypted EPUB archive.")
        container = _xml(z, "META-INF/container.xml")
        rootfile = next((n for n in container.iter() if n.tag.split("}")[-1] == "rootfile"), None)
        if rootfile is None:
            raise ValueError("EPUB package location unavailable.")
        package_path = _internal_path("", rootfile.attrib.get("full-path", ""))
        package = _xml(z, package_path)
        manifest = next((n for n in package.iter() if n.tag.split("}")[-1] == "manifest"), None)
        spine = next((n for n in package.iter() if n.tag.split("}")[-1] == "spine"), None)
        if manifest is None or spine is None:
            raise ValueError("EPUB manifest/spine unavailable.")
        items = {}
        for item in manifest:
            item_id = item.get("id")
            if not item_id or item_id in items:
                raise ValueError("Duplicate/missing EPUB manifest identity.")
            items[item_id] = (item.get("href", ""), item.get("media-type", ""))
        blocks = []
        for ordinal, ref in enumerate(spine, 1):
            if ref.tag.split("}")[-1] != "itemref":
                continue
            item_id = ref.get("idref")
            if item_id not in items:
                raise ValueError("Unresolved EPUB spine entry.")
            href, kind = items[item_id]
            if kind not in {"application/xhtml+xml", "text/html"}:
                # No silent missing content: a selected EPUB's reading spine
                # must be understood by this parser, or remain a source gap.
                raise ValueError("Unsupported EPUB reading-spine format.")
            member = _internal_path(posixpath.dirname(package_path), href)
            if len(member) > 400:
                raise ValueError("EPUB section path exceeds locator bound.")
            for i, (tag, line, text) in enumerate(_paragraphs(z.read(member)), 1):
                location = {"type": "epub_section", "section": member, "paragraph": i,
                            "spine_position": ordinal, "element": tag, "source_line_hint": line,
                            "extraction": "markup_text_candidate"}
                blocks.extend(split(text, location))
                if len(blocks) > MAX_ITEMS:
                    raise ValueError("EPUB chunk budget exceeded.")
        return blocks
