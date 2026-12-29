"""Parse display-only Markdown. Keep the Core transcript untouched."""

from markdown_it import MarkdownIt
from markdown_it.tree import SyntaxTreeNode

_parser = MarkdownIt("commonmark", {"html": False}).enable(["table", "strikethrough"])


def _element(node):
    if node.type in ("text", "image"):
        return node.content  # Show image descriptions without remote requests.
    if node.type in ("softbreak", "hardbreak"):
        return ["br"]
    if node.type in ("fence", "code_block"):
        return ["pre", [["code", [node.content]]]]
    if node.type == "code_inline":
        return ["code", [node.content]]
    children = [_element(child) for child in node.children]
    if node.type == "link":
        url = node.attrs["href"]
        if url.lower().startswith(("https://", "http://")):
            return ["a", children, url]
        return ["span", children]
    if node.tag == "ol":
        return ["ol", children, node.attrs.get("start", 1)]
    if node.type == "inline" or node.hidden:
        return ["", children]
    return [node.tag, children]


def markup(text):
    if not text:
        return []
    tree = SyntaxTreeNode(_parser.parse(text))
    return [_element(child) for child in tree.children]
