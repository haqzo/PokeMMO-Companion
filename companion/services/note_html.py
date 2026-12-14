"""Read bounded HTML as local text. No browser, URLs, CSS or file access."""
from html.parser import HTMLParser
import re

from .library import LibraryError


class _Reader(HTMLParser):
    hidden = {"head", "script", "style", "iframe", "object", "svg", "math", "template", "noscript"}
    blocks = {"p", "div", "article", "section", "li", "tr", "br", "hr", "pre", "blockquote",
              "h1", "h2", "h3", "h4", "h5", "h6"}

    def __init__(self):
        super().__init__()
        self.parts = []
        self.skip = []
        self.images = 0

    def handle_starttag(self, tag, attrs):
        if tag in self.hidden:
            self.skip.append(tag)
        elif not self.skip:
            if tag in self.blocks:
                self.parts.append("\n")
            if tag == "li":
                self.parts.append("- ")
            elif tag in ("td", "th"):
                self.parts.append("\t")
            elif tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
                self.parts.append("#" * int(tag[1]) + " ")
            elif tag == "img":
                self.images += 1
                self.parts.append(dict(attrs).get("alt") or "")

    def handle_endtag(self, tag):
        if self.skip and self.skip[-1] == tag:
            self.skip.pop()
        elif not self.skip and tag in self.blocks:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.skip:
            self.parts.append(data)


def preview_html(source):
    if not isinstance(source, str) or len(source) > 200_000 or "\0" in source:
        raise LibraryError("Choose HTML text with at most 200,000 characters")
    parser = _Reader()
    try:
        parser.feed(source)
        parser.close()
    except (AssertionError, ValueError):
        raise LibraryError("Unable to read this HTML document") from None
    body = re.sub(r"\n{3,}", "\n\n", "".join(parser.parts)).strip()
    if not body or len(body) > 200_000:
        raise LibraryError("HTML conversion produced empty or oversized text")
    return {"body": body, "images": parser.images}
