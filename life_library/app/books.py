"""Import and read books in the active library."""

import hashlib
from pathlib import PurePosixPath
from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Query, Request, Response
from starlette.concurrency import run_in_threadpool

from app.db import connect
from app.ebook_formats import FORMATS, BookFormatError, parse_book
from app.retrieval import index_book, remove_indexed_book

MAX_UPLOAD = 25 * 1024 * 1024
MIMES = {"pdf": "application/pdf", "epub": "application/epub+zip",
         "txt": "text/plain", "md": "text/markdown"}
BOOK_INFO = """
    SELECT b.id, b.source_id, b.filename, b.format, b.imported_at, s.title, s.creator,
        (SELECT COUNT(*) FROM book_sections p WHERE p.book_id = b.id) AS section_count
    FROM imported_books b JOIN sources s ON s.id = b.source_id
"""
router = APIRouter(prefix="/api/books", tags=["imported books"])


def _book(db, book_id: int) -> dict:
    row = db.execute(BOOK_INFO + " WHERE b.id = ?", (book_id,)).fetchone()
    if row is None:
        raise HTTPException(404, "未找到这本书")
    return dict(row)


def _save_upload(filename: str, fmt: str, content: bytes, title: str, creator: str) -> dict:
    digest = hashlib.sha256(content).hexdigest()
    try:
        parsed = parse_book(fmt, content)
    except BookFormatError as exc:
        raise HTTPException(400, str(exc)) from exc
    title = title.strip() or parsed.title or PurePosixPath(filename).stem
    creator = creator.strip() or parsed.creator or "作者未填写"
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        if row := db.execute("SELECT id FROM imported_books WHERE sha256 = ?", (digest,)).fetchone():
            result = {"created": False, "book": _book(db, row["id"])}
        else:
            source = db.execute("""
                SELECT id FROM sources WHERE kind = 'book' AND title = ? AND creator = ? ORDER BY id LIMIT 1
            """, (title, creator)).fetchone()
            source_id = source["id"] if source else db.execute("""
                INSERT INTO sources (title, creator, kind) VALUES (?, ?, 'book')
            """, (title, creator)).lastrowid
            book_id = db.execute("""
                INSERT INTO imported_books (source_id, filename, format, sha256, content) VALUES (?, ?, ?, ?, ?)
            """, (source_id, filename, fmt, digest, content)).lastrowid
            db.executemany("INSERT INTO book_sections VALUES (?, ?, ?, ?)", [
                (book_id, index, heading, text) for index, (heading, text) in enumerate(parsed.sections or [], 1)
            ])
            result = {"created": True, "book": _book(db, book_id)}
    if result["created"]:
        index_book(result["book"]["id"])
    return result


async def _upload_bytes(request: Request) -> bytes:
    if request.headers.get("content-type", "").split(";", 1)[0].strip() != "application/octet-stream":
        raise HTTPException(415, "请选择本地书籍文件后再上传")
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > MAX_UPLOAD:
            raise HTTPException(413, "单本书不能超过 25 MB")
        body.extend(chunk)
    if not body:
        raise HTTPException(400, "文件为空")
    return bytes(body)


@router.post("/import")
async def import_book(
    request: Request,
    filename: str = Query(min_length=1, max_length=255),
    title: str = Query(default="", max_length=300),
    creator: str = Query(default="", max_length=300),
):
    filename = filename.replace("\\", "/").rsplit("/", 1)[-1].strip()
    if not filename or any(ord(char) < 32 for char in filename):
        raise HTTPException(400, "文件名无效")
    fmt = FORMATS.get(PurePosixPath(filename).suffix.lower())
    if not fmt:
        raise HTTPException(415, "支持导入 PDF、EPUB、TXT 和 Markdown")
    return await run_in_threadpool(_save_upload, filename, fmt, await _upload_bytes(request), title, creator)


@router.get("")
def list_books():
    with connect() as db:
        return [dict(row) for row in db.execute(BOOK_INFO + " ORDER BY b.id DESC")]


@router.get("/{book_id}")
def book_detail(book_id: int):
    with connect() as db:
        book = _book(db, book_id)
        book["sections"] = [dict(row) for row in db.execute(
            "SELECT position, title FROM book_sections WHERE book_id = ? ORDER BY position", (book_id,)
        )]
        return book


@router.get("/{book_id}/sections/{position}")
def section(book_id: int, position: int):
    with connect() as db:
        row = db.execute("""
            SELECT position, title, text FROM book_sections WHERE book_id = ? AND position = ?
        """, (book_id, position)).fetchone()
        if row is None:
            raise HTTPException(404, "未找到这一章节")
        return dict(row)


@router.get("/{book_id}/file")
def book_file(book_id: int, download: bool = False):
    with connect() as db:
        row = db.execute("SELECT filename, format, content FROM imported_books WHERE id = ?", (book_id,)).fetchone()
    if row is None:
        raise HTTPException(404, "未找到这本书")
    kind = "inline" if row["format"] == "pdf" and not download else "attachment"
    return Response(row["content"], media_type=MIMES[row["format"]], headers={
        "Content-Disposition": f"{kind}; filename*=UTF-8''{quote(row['filename'], safe='')}",
        "X-Content-Type-Options": "nosniff",
    })


@router.delete("/{book_id}", status_code=204)
def remove_import(book_id: int):
    with connect() as db:
        if db.execute("DELETE FROM imported_books WHERE id = ?", (book_id,)).rowcount == 0:
            raise HTTPException(404, "未找到这本书")
    remove_indexed_book(book_id)
