"""Conservative edits to text leaves in a ProseMirror document."""

from copy import deepcopy
from difflib import SequenceMatcher

from app.documents import plain_text, validate_doc


def text_spans(document: dict) -> list[tuple[int, int, dict]]:
    """Offsets use the same separators as plain_text."""
    spans = []
    position = 0

    def visit(node):
        nonlocal position
        kind = node["type"]
        if kind == "text":
            start = position
            position += len(node["text"])
            spans.append((start, position, node))
        elif kind == "hardBreak":
            position += 1
        else:
            for index, child in enumerate(node.get("content", [])):
                if index and kind not in {"paragraph", "heading"}:
                    position += 1
                visit(child)

    visit(document)
    return spans


def apply_text_edit(document: dict, before: str, after: str, *, selection: bool) -> dict:
    """Reject structural changes and edits spanning differently marked text leaves."""
    result = deepcopy(document)
    original = plain_text(result)
    if selection:
        if not before or original.count(before) != 1:
            raise ValueError("选区必须在章节中唯一出现")
        start = original.index(before)
        changes = [(start, start + len(before), after)]
    else:
        if before != original:
            raise ValueError("原文已变化")
        changes = [
            (a, b, after[c:d])
            for tag, a, b, c, d in SequenceMatcher(None, before, after).get_opcodes()
            if tag != "equal"
        ]
    spans = text_spans(result)
    edits = []
    for start, end, replacement in changes:
        if "\n" in replacement or "\r" in replacement:
            raise ValueError("建议涉及段落结构，请在编辑器中手动合并")
        matches = [(a, b, node) for a, b, node in spans if a <= start and end <= b]
        if len(matches) != 1:
            raise ValueError("建议跨越文本格式边界，请在编辑器中手动合并")
        a, _, node = matches[0]
        edits.append((node, start - a, end - a, replacement))
    for node, start, end, replacement in reversed(edits):
        node["text"] = node["text"][:start] + replacement + node["text"][end:]

    # Empty text nodes are invalid in ProseMirror.
    def prune(node):
        if "content" in node:
            node["content"] = [
                child for child in node["content"] if child["type"] != "text" or child["text"]
            ]
            for child in node["content"]:
                prune(child)

    prune(result)
    return validate_doc(result)
