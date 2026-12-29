"""Read supported ebooks without running document markup or extracting files."""

import posixpath
import re
from dataclasses import dataclass
from html.parser import HTMLParser
from io import BytesIO
from urllib.parse import unquote, urlsplit
from xml.etree import ElementTree
from zipfile import BadZipFile, ZipFile
from zlib import error as DeflateError

FORMATS = {".pdf": "pdf", ".epub": "epub", ".txt": "txt", ".md": "md", ".markdown": "md"}
TEXT_LIMIT = 3_000_000
SECTION_SIZE = 18_000
EPUB_LIMIT = 80 * 1024 * 1024
EPUB_ENTRY_LIMIT = 2 * 1024 * 1024
MAX_CHAPTERS = 300
HEADINGS = {"h1", "h2", "h3", "h4", "h5", "h6"}
BLOCKS = HEADINGS | {"p", "div", "section", "article", "li", "br", "blockquote", "pre", "tr"}
SKIP = {"head", "script", "style", "svg", "template", "noscript"}


class BookFormatError(ValueError):
    pass


@dataclass
class ParsedBook:
    title: str = ""
    creator: str = ""
    sections: list[tuple[str, str]] | None = None


def _decode(data: bytes) -> str:
    encodings = ("utf-16",) if data.startswith((b"\xff\xfe", b"\xfe\xff")) else ("utf-8-sig", "gb18030")
    for encoding in encodings:
        try:
            text = data.decode(encoding)
        except UnicodeDecodeError:
            continue
        if any(ord(char) < 32 and char not in "\r\n\t\f" for char in text):
            break
        return text
    raise BookFormatError("无法识别文本编码，请另存为 UTF-8、UTF-16 或 GB18030 后重试。")


def _chunks(text: str) -> list[str]:
    if len(text) > TEXT_LIMIT:
        raise BookFormatError("书籍正文过长，请拆分后再导入。")
    output = []
    offset = 0
    while offset < len(text):
        end = min(len(text), offset + SECTION_SIZE)
        if end < len(text):
            line_end = text.rfind("\n", offset + SECTION_SIZE // 2, end)
            if line_end != -1:
                end = line_end + 1
        if section := text[offset:end].strip():
            output.append(section)
        offset = end
    return output


class _ChapterText(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.skipping = 0
        self.heading = ""
        self.heading_tag = None
        self.heading_parts = []

    def handle_starttag(self, tag, attrs):
        if tag in SKIP:
            self.skipping += 1
        elif not self.skipping and tag in BLOCKS:
            self.parts.append("\n")
            if tag in HEADINGS and not self.heading and self.heading_tag is None:
                self.heading_tag = tag

    def handle_endtag(self, tag):
        if tag in SKIP:
            self.skipping = max(0, self.skipping - 1)
        elif not self.skipping and tag in BLOCKS - {"br"}:
            self.parts.append("\n")
            if tag == self.heading_tag:
                self.heading = "".join(self.heading_parts).strip()
                self.heading_tag = None
                self.heading_parts.clear()

    def handle_data(self, data):
        if not self.skipping:
            normalized = re.sub(r"\s+", " ", data)
            self.parts.append(normalized)
            if self.heading_tag is not None:
                self.heading_parts.append(normalized)

    def text(self) -> str:
        return re.sub(r"\n{3,}", "\n\n", "\n".join(part.strip() for part in "".join(self.parts).splitlines())).strip()


def _read(archive: ZipFile, name: str) -> bytes:
    info = archive.getinfo(name)
    if info.file_size > EPUB_ENTRY_LIMIT:
        raise BookFormatError("EPUB 中有过大的章节，无法安全解析。")
    return archive.read(info)


def _archive_path(base: str, reference: str) -> str:
    url = urlsplit(reference)
    location = posixpath.normpath(posixpath.join(base, unquote(url.path)))
    if not url.path or url.scheme or url.netloc or location in {".", ".."} or location.startswith(("/", "../")):
        raise BookFormatError("EPUB 包含无效的本地章节路径。")
    return location


def _epub_sections(archive: ZipFile, package: ElementTree.Element, package_path: str) -> list[tuple[str, str]]:
    manifest = {
        item.get("id"): item.get("href", "") for item in package.findall("./{*}manifest/{*}item")
        if item.get("media-type") in {"application/xhtml+xml", "text/html"}
    }
    spine = package.findall("./{*}spine/{*}itemref")
    if len(spine) > MAX_CHAPTERS:
        raise BookFormatError("EPUB 章节过多，请拆分后再导入。")
    sections = []
    length = 0
    inflated_size = 0
    for entry in spine:
        href = manifest.get(entry.get("idref"))
        if not href or entry.get("linear") == "no":
            continue
        path = _archive_path(posixpath.dirname(package_path), href)
        inflated_size += archive.getinfo(path).file_size
        if inflated_size > EPUB_LIMIT:
            raise BookFormatError("EPUB 章节内容过大。")
        parser = _ChapterText()
        parser.feed(_decode(_read(archive, path)))
        parser.close()
        text = parser.text()
        length += len(text)
        if length > TEXT_LIMIT:
            raise BookFormatError("EPUB 正文过长，请拆分后再导入。")
        if text:
            title = parser.heading if 0 < len(parser.heading) <= 45 else f"第 {len(sections) + 1} 节"
            first_line, _, rest = text.partition("\n")
            if title == first_line and rest.strip():
                text = rest.lstrip()
            parts = _chunks(text)
            sections.extend((title if i == 0 else f"{title}（续 {i}）", part) for i, part in enumerate(parts))
            if len(sections) > MAX_CHAPTERS:
                raise BookFormatError("EPUB 章节过多，请拆分后再导入。")
    return sections


def _parse_epub(data: bytes) -> ParsedBook:
    try:
        with ZipFile(BytesIO(data)) as archive:
            infos = archive.infolist()
            if len(infos) > 3000 or sum(info.file_size for info in infos) > EPUB_LIMIT:
                raise BookFormatError("EPUB 解压后体积过大。")
            if any(info.flag_bits & 1 for info in infos):
                raise BookFormatError("此 EPUB 带有加密内容，仅支持无加密 EPUB。")
            if _read(archive, "mimetype").strip() != b"application/epub+zip":
                raise BookFormatError("文件不是有效的 EPUB。")
            container = ElementTree.fromstring(_read(archive, "META-INF/container.xml"))
            root = container.find(".//{*}rootfile")
            if root is None:
                raise BookFormatError("EPUB 缺少书籍目录。")
            path = _archive_path("", root.get("full-path", ""))
            package = ElementTree.fromstring(_read(archive, path))
            title = package.findtext("./{*}metadata/{*}title", default="").strip()[:300]
            creator = package.findtext("./{*}metadata/{*}creator", default="").strip()[:300]
            sections = _epub_sections(archive, package, path)
    except (BadZipFile, KeyError, RuntimeError, OSError, ElementTree.ParseError, ValueError, DeflateError) as exc:
        if isinstance(exc, BookFormatError):
            raise
        raise BookFormatError("无法解析这个 EPUB，文件可能损坏或受保护。") from exc
    if not sections:
        raise BookFormatError("这个 EPUB 没有可阅读的文字章节。")
    return ParsedBook(title, creator, sections)


def parse_book(fmt: str, data: bytes) -> ParsedBook:
    if fmt == "pdf":
        if not data.startswith(b"%PDF-") or b"%%EOF" not in data[-2048:]:
            raise BookFormatError("文件不是有效的 PDF。")
        return ParsedBook()
    if fmt == "epub":
        return _parse_epub(data)
    sections = _chunks(_decode(data))
    if not sections:
        raise BookFormatError("文件里没有可阅读的文字。")
    return ParsedBook(sections=[(f"第 {index} 段", section) for index, section in enumerate(sections, 1)])
