"""Bounded, read-only EPUB evidence collection."""

import hashlib
import posixpath
from html.parser import HTMLParser
from urllib.parse import unquote, urlsplit
from xml.etree import ElementTree
from zipfile import ZipFile

from .isbn import extract
from .titlepage import TitlePageParser, plausible_name

MAX_MEMBER = 512 * 1024
MAX_SPINE_ITEMS = 8


def member_path(base, href):
    url = urlsplit(href)
    path = posixpath.normpath(posixpath.join(base, unquote(url.path)))
    if url.scheme or url.netloc or path.startswith(("/", "../")) or path == "..":
        raise ValueError("EPUB reference escapes the archive")
    return path


def read_member(archive, name):
    if archive.getinfo(name).file_size > MAX_MEMBER:
        raise ValueError(f"EPUB member exceeds the evidence limit: {name}")
    with archive.open(name) as member:
        data = member.read(MAX_MEMBER + 1)
    if len(data) > MAX_MEMBER:
        raise ValueError(f"EPUB member exceeds the evidence limit: {name}")
    return data


def read_xml(archive, name):
    return ElementTree.fromstring(read_member(archive, name))


class FrontMatterParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.headings = []
        self.bylines = []
        self.text = []
        self.active_tag = None
        self.parts = []

    def handle_starttag(self, tag, attrs):
        if tag in {"h1", "h2", "h3", "p"}:
            self.active_tag = tag
            self.parts = []

    def handle_data(self, data):
        self.text.append(data)
        if self.active_tag is not None:
            self.parts.append(data)

    def handle_endtag(self, tag):
        if tag != self.active_tag:
            return
        phrase = " ".join("".join(self.parts).split())
        if tag in {"h1", "h2", "h3"} and phrase:
            self.headings.append(phrase[:200])
        if tag == "p" and 3 < len(phrase) <= 120 and phrase[:3].casefold() == "by ":
            name = phrase[3:]
            if plausible_name(name):
                self.bylines.append(name)
        self.active_tag = None
        self.parts = []


def collect(path):
    with path.open("rb") as source:
        fingerprint = hashlib.file_digest(source, "sha256").hexdigest()
        source.seek(0)
        with ZipFile(source) as archive:
            container = read_xml(archive, "META-INF/container.xml")
            rootfile = container.find(".//{*}rootfile")
            if rootfile is None:
                raise ValueError("missing EPUB package reference")
            package_path = member_path("", rootfile.attrib["full-path"])
            package = read_xml(archive, package_path)
            metadata = package.find("{*}metadata")
            if metadata is None:
                raise ValueError("missing EPUB package metadata")
            manifest = {
                item.attrib["id"]: item
                for item in package.findall("{*}manifest/{*}item")
            }
            headings = []
            bylines = []
            isbn_candidates = []
            title_pages = []
            image_only_members = []
            xhtml_count = 0
            cover_id = next(
                (item.get("content") for item in metadata.findall("{*}meta") if item.get("name") == "cover"),
                None,
            )
            cover_item = next(
                (item for item in manifest.values() if "cover-image" in item.get("properties", "").split()),
                manifest.get(cover_id),
            )
            cover = None
            if cover_item is not None:
                name = member_path(posixpath.dirname(package_path), cover_item.attrib["href"])
                if name in archive.namelist():
                    with archive.open(name) as image:
                        data = image.read(4 * 1024 * 1024 + 1)
                    cover = {"member": name, "sha256": (
                        hashlib.sha256(data).hexdigest() if len(data) <= 4 * 1024 * 1024 else None
                    )}
            spine = package.findall("{*}spine/{*}itemref")
            if not spine:
                raise ValueError("missing EPUB reading order")
            for ref in spine[:MAX_SPINE_ITEMS]:
                item = manifest[ref.attrib["idref"]]
                if item.get("media-type") not in {"application/xhtml+xml", "text/html"}:
                    continue
                name = member_path(posixpath.dirname(package_path), item.attrib["href"])
                parser = FrontMatterParser()
                document = read_member(archive, name).decode("utf-8-sig")
                page = TitlePageParser()
                page.feed(document)
                page.close()
                title_pages.extend({"member": name, **pair} for pair in page.candidates())
                xhtml_count += 1
                if page.images and not page.characters:
                    image_only_members.append(name)
                parser.feed(document)
                parser.close()
                headings.extend({"member": name, "heading": h} for h in parser.headings)
                isbn_candidates.extend({"member": name, "isbn13": isbn} for isbn in extract(" ".join(parser.text)))
                bylines.extend({"member": name, "author": author} for author in parser.bylines)
    return {
        "sha256": fingerprint,
        "embedded_title": metadata.findtext("{*}title"),
        "embedded_authors": [author.text for author in metadata.findall("{*}creator")],
        "embedded_identifiers": [item.text for item in metadata.findall("{*}identifier")],
        "isbn_candidates": isbn_candidates,
        "cover": cover,
        "headings": headings,
        "title_pages": title_pages,
        "image_only_members": image_only_members,
        "xhtml_members_examined": xhtml_count,
        "bylines": bylines,
        "spine_items_examined": min(len(spine), MAX_SPINE_ITEMS),
        "spine_items_total": len(spine),
    }
