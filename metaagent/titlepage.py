"""Identify bounded title clues from visible lines in an opening XHTML document."""

import re
from html.parser import HTMLParser

BLOCKS = {"p", "div", "section", "h1", "h2", "h3", "h4", "li", "center", "br"}
IGNORE = {"head", "style", "script", "nav"}
BOILERPLATE = re.compile(
    r"^(?:chapter|part|section|contents|copyright|dedication|acknowledg[e]?ments|"
    r"also by|books by|other books|about the author|excerpt|preview|sample|by)\b", re.I,
)


def plausible_name(text):
    words = text.split()
    return 2 <= len(words) <= 8 and all(
        word[0].isupper() and re.fullmatch(r"[^\W\d_]+(?:[’'-][^\W\d_]+)*\.?", word)
        for word in words
    )


class TitlePageParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ignored = None
        self.parts = []
        self.lines = []
        self.line_count = 0
        self.characters = 0
        self.images = 0
        self.marked_page = False
        self.excluded = False

    def flush(self):
        line = " ".join("".join(self.parts).split())
        self.parts.clear()
        if line:
            self.line_count += 1
            self.characters += len(line)
            if len(self.lines) < 16:
                self.lines.append(line[:161])

    def handle_starttag(self, tag, attrs):
        if self.ignored:
            return
        if tag in IGNORE:
            self.ignored = tag
            return
        attrs = dict(attrs)
        roles = set((attrs.get("epub:type") or "").lower().split())
        self.marked_page |= "titlepage" in roles
        self.excluded |= bool(roles & {"toc", "copyright-page", "bibliography", "backmatter"})
        if tag in {"img", "image", "svg:image"}:
            self.images += 1
        if tag in BLOCKS:
            self.flush()

    def handle_endtag(self, tag):
        if self.ignored:
            if tag == self.ignored:
                self.ignored = None
        elif tag in BLOCKS:
            self.flush()

    def handle_data(self, text):
        if not self.ignored:
            self.parts.append(text)

    def candidates(self):
        self.flush()
        if self.excluded or self.characters > 700 or self.line_count > len(self.lines):
            return []
        if any(re.match(r"^(?:also by|books by|other books|contents|excerpt|preview|sample|copyright)\b",
                        line, re.I) for line in self.lines):
            return []
        pairs = []
        for title, credit in zip(self.lines, self.lines[1:]):
            if not 1 <= len(title) <= 120 or not any(c.isalpha() for c in title):
                continue
            if len(title.split()) > 15 or BOILERPLATE.match(title) or title.endswith((".", ";")):
                continue
            explicit = credit[:3].casefold() == "by "
            if not explicit and not (self.marked_page and self.line_count == 2):
                continue
            author = credit[3:] if explicit else credit
            if plausible_name(author):
                pairs.append({
                    "title": title, "author": author,
                    "basis": "adjacent byline" if explicit else "marked title page",
                })
        return pairs
