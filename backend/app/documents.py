import io
import re
from pathlib import Path
from typing import Annotated
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile, ZipFile

from defusedxml.ElementTree import fromstring
from docx import Document
from docx.opc.exceptions import PackageNotFoundError
from docx.text.run import Run
from fastapi import HTTPException, UploadFile
from lxml.etree import XMLSyntaxError
from markdown_it import MarkdownIt
from markdown_it.tree import SyntaxTreeNode
from pydantic import AfterValidator

MARKS = {"bold", "italic", "underline", "strike"}
BLOCKS = {"paragraph", "heading", "blockquote", "bulletList", "orderedList", "horizontalRule"}
CHILDREN = {
    "doc": BLOCKS,
    "blockquote": BLOCKS,
    "listItem": BLOCKS,
    "paragraph": {"text", "hardBreak"},
    "heading": {"text", "hardBreak"},
    "bulletList": {"listItem"},
    "orderedList": {"listItem"},
}
MAX_SIZE = 4 * 1024 * 1024


def empty_document() -> dict:
    return {"type": "doc", "content": [{"type": "paragraph"}]}


def validate_doc(doc: dict) -> dict:
    def check(node, allowed, depth):
        if depth > 20 or not isinstance(node, dict) or not isinstance(node.get("type"), str):
            raise ValueError("文档结构无效")
        kind = node["type"]
        if kind not in allowed or node.keys() - {"type", "attrs", "content", "text", "marks"}:
            raise ValueError("文档包含不支持的节点")
        attrs = node.get("attrs", {})
        if not isinstance(attrs, dict) or any(not isinstance(key, str) for key in attrs):
            raise ValueError("节点属性无效")
        if kind == "heading":
            if (
                attrs.keys() != {"level"}
                or type(attrs["level"]) is not int
                or not 1 <= attrs["level"] <= 6
            ):
                raise ValueError("标题层级无效")
        elif kind == "orderedList":
            if attrs.keys() - {"start", "type"} or attrs.get("type") is not None:
                raise ValueError("列表样式无效")
            start = attrs.get("start", 1)
            if type(start) is not int or not 0 <= start <= 999999:
                raise ValueError("列表起始值无效")
        elif attrs:
            raise ValueError("不支持的节点属性")
        if kind == "text":
            value = node.get("text")
            if (
                not isinstance(value, str)
                or not value
                or re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]", value)
            ):
                raise ValueError("文本无效")
            marks = node.get("marks", [])
            if not isinstance(marks, list) or any(
                not isinstance(m, dict)
                or m.keys() != {"type"}
                or not isinstance(m["type"], str)
                or m["type"] not in MARKS
                for m in marks
            ):
                raise ValueError("文本格式无效")
        elif "text" in node or "marks" in node:
            raise ValueError("节点格式无效")
        children = node.get("content", [])
        if not isinstance(children, list) or (
            kind in CHILDREN and kind not in {"paragraph", "heading"} and not children
        ):
            raise ValueError("节点内容无效")
        for child in children:
            check(child, CHILDREN.get(kind, set()), depth + 1)
        if kind == "listItem" and children[0]["type"] != "paragraph":
            raise ValueError("列表项须以段落开头")

    check(doc, {"doc"}, 0)
    return doc


RichText = Annotated[dict, AfterValidator(validate_doc)]


def plain_text(node: dict) -> str:
    kind = node["type"]
    if kind == "text":
        return node["text"]
    if kind == "hardBreak":
        return "\n"
    separator = "" if kind in {"paragraph", "heading"} else "\n"
    return separator.join(plain_text(child) for child in node.get("content", []))


def count_words(text: str) -> int:
    return len(re.findall(r"[\u3400-\u9fff\uf900-\ufaff]|[^\W_\u3400-\u9fff\uf900-\ufaff]+", text))


def markdown_nodes(tree, marks=()):
    types = {
        "paragraph": "paragraph",
        "heading": "heading",
        "blockquote": "blockquote",
        "bullet_list": "bulletList",
        "ordered_list": "orderedList",
        "list_item": "listItem",
        "hr": "horizontalRule",
    }
    styles = {"strong": "bold", "em": "italic", "s": "strike"}
    underline = False
    for child in tree.children:
        kind = child.type
        if kind == "html_inline" and child.content.lower() in {"<u>", "</u>"}:
            underline = child.content.lower() == "<u>"
            continue
        active = (*marks, "underline") if underline else marks
        if kind in styles:
            yield from markdown_nodes(child, (*active, styles[kind]))
        elif kind in {"inline", "link"}:
            yield from markdown_nodes(child, active)
        elif kind in {"text", "code_inline", "image"} and child.content:
            yield {"type": "text", "text": child.content, "marks": [{"type": m} for m in active]}
        elif kind in {"html_inline", "html_block"}:
            raise ValueError("Markdown 仅支持下划线 HTML 标签")
        elif kind in {"hardbreak", "softbreak"}:
            yield {"type": "hardBreak"}
        elif kind in {"code_block", "fence"}:
            yield (
                {"type": "paragraph", "content": [{"type": "text", "text": child.content}]}
                if child.content
                else {"type": "paragraph"}
            )
        elif kind in types:
            node = {"type": types[kind]}
            if kind != "hr":
                node["content"] = list(markdown_nodes(child))
            if kind == "heading":
                node["attrs"] = {"level": int(child.tag[1:])}
            if kind == "ordered_list":
                node["attrs"] = {"start": int(child.attrs.get("start", 1))}
            if kind == "list_item" and (
                not node["content"] or node["content"][0]["type"] != "paragraph"
            ):
                node["content"].insert(0, {"type": "paragraph"})
            yield node


def read_docx(data: bytes):
    with ZipFile(io.BytesIO(data)) as archive:
        entries = archive.infolist()
        if len(entries) > 500 or sum(e.file_size for e in entries) > 16 * 1024 * 1024:
            raise ValueError("DOCX 解压后过大")
        for entry in entries:
            if entry.filename.lower().endswith((".xml", ".rels")):
                fromstring(archive.read(entry), forbid_dtd=True)
    document = Document(io.BytesIO(data))
    pending = None
    for paragraph in document.paragraphs:
        node = {"type": "paragraph", "content": []}
        style = paragraph.style.name
        heading = re.fullmatch(r"Heading ([1-6])", style)
        if heading:
            node.update(type="heading", attrs={"level": int(heading[1])})
        for run in paragraph._p.xpath(".//w:r"):
            run = Run(run, paragraph)
            marks = [{"type": name} for name in MARKS if getattr(run.font, name)]
            for index, part in enumerate(run.text.split("\n")):
                if index:
                    node["content"].append({"type": "hardBreak"})
                if part:
                    node["content"].append({"type": "text", "text": part, "marks": marks})
        if style in {"List Bullet", "List Number"}:
            kind = "bulletList" if style == "List Bullet" else "orderedList"
            if pending and pending["type"] != kind:
                yield pending
                pending = None
            if pending is None:
                pending = {"type": kind, "content": []}
                if kind == "orderedList":
                    pending["attrs"] = {"start": 1}
            pending["content"].append({"type": "listItem", "content": [node]})
            continue
        if pending:
            yield pending
            pending = None
        if style == "Quote":
            yield {"type": "blockquote", "content": [node]}
        else:
            yield node
    if pending:
        yield pending


def import_file(file: UploadFile) -> tuple[str, dict]:
    path = Path(file.filename or "")
    data = file.file.read(MAX_SIZE + 1)
    if len(data) > MAX_SIZE:
        raise HTTPException(413, "文件超过 4 MiB")
    try:
        if path.suffix.lower() == ".md":
            parser = MarkdownIt("commonmark", {"html": True}).enable("strikethrough")
            nodes = list(markdown_nodes(SyntaxTreeNode(parser.parse(data.decode("utf-8-sig")))))
        elif path.suffix.lower() == ".docx":
            nodes = list(read_docx(data))
        else:
            raise HTTPException(415, "请选择 Markdown 或 DOCX 文件")
        return path.stem, validate_doc(
            {"type": "doc", "content": nodes} if nodes else empty_document()
        )
    except (
        ValueError,
        KeyError,
        BadZipFile,
        PackageNotFoundError,
        ParseError,
        XMLSyntaxError,
        RuntimeError,
        IndexError,
        AttributeError,
        TypeError,
    ) as exc:
        raise HTTPException(422, "无法解析文稿，请检查文件格式和内容") from exc


def markdown(node: dict) -> str:
    kind = node["type"]
    if kind == "text":
        text = re.sub(r"([\\`*_{}\[\]()#+.!|~<>-])", r"\\\1", node["text"])
        for mark in node.get("marks", []):
            left, right = {
                "bold": ("**", "**"),
                "italic": ("*", "*"),
                "strike": ("~~", "~~"),
                "underline": ("<u>", "</u>"),
            }[mark["type"]]
            text = f"{left}{text}{right}"
        return text
    if kind == "hardBreak":
        return "  \n"
    if kind == "horizontalRule":
        return "---"
    children = [markdown(child) for child in node.get("content", [])]
    if kind == "heading":
        return "#" * node["attrs"]["level"] + " " + "".join(children)
    if kind == "paragraph":
        return "".join(children)
    if kind == "blockquote":
        return "> " + "\n\n".join(children).replace("\n", "\n> ")
    if kind in {"bulletList", "orderedList"}:
        start = node.get("attrs", {}).get("start", 1)
        lines = []
        for index, item in enumerate(children):
            prefix = "- " if kind == "bulletList" else f"{index + start}. "
            lines.append(prefix + item.replace("\n", "\n" + " " * len(prefix)))
        return "\n".join(lines)
    return "\n\n".join(children)


def export_docx(doc: dict) -> bytes:
    document = Document()

    def visit(node, style=None):
        kind = node["type"]
        if kind == "horizontalRule":
            document.add_paragraph("———")
        elif kind in {"paragraph", "heading"}:
            if kind == "heading":
                style = f"Heading {node['attrs']['level']}"
            paragraph = document.add_paragraph(style=style)
            for child in node.get("content", []):
                run = paragraph.add_run(plain_text(child))
                for mark in child.get("marks", []):
                    setattr(run.font, mark["type"], True)
        else:
            style = {
                "blockquote": "Quote",
                "bulletList": "List Bullet",
                "orderedList": "List Number",
            }.get(kind, style)
            for child in node.get("content", []):
                visit(child, style)

    visit(doc)
    stream = io.BytesIO()
    document.save(stream)
    return stream.getvalue()
