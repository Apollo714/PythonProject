"""Local hybrid search over reading cards and imported book sections."""

from __future__ import annotations

from array import array
import hashlib
import math
import re
import unicodedata
from typing import Any, Iterable

from app.db import connect
from app.recommendations import (
    CATALOG,
    CATEGORY_KEYWORDS,
    INTEREST_OPTIONS,
)

VECTOR_DIMENSION = 192
MAX_CHUNK_CHARS = 1400
CHUNK_OVERLAP = 180
RRF_K = 60
_KNOWLEDGE_EMBEDDING_CACHE: dict[str, tuple[str, bytes]] = {}
_QUERY_STOP_TOKENS = {
    "是什么", "什么", "为什么", "怎么", "如何", "哪些", "哪个", "是否",
    "可以", "请问", "一下", "关于", "我的", "有关", "这个", "那个",
}


def _normalize(text: str) -> str:
    return unicodedata.normalize("NFKC", text).lower()


def tokenize(text: str) -> list[str]:
    """Create characters, bigrams and trigrams that work for Chinese FTS."""
    tokens: list[str] = []
    for run in re.findall(r"[\u3400-\u9fff]+|[a-z0-9]+", _normalize(text)):
        if run[0].isascii():
            if len(run) > 1:
                tokens.append(run)
            continue
        tokens.extend(run)
        tokens.extend(run[index:index + 2] for index in range(len(run) - 1))
        tokens.extend(run[index:index + 3] for index in range(len(run) - 2))
    return tokens


def _vectorize_tokens(tokens: Iterable[str], dimension: int = VECTOR_DIMENSION) -> array:
    vector = [0.0] * dimension
    counts: dict[str, int] = {}
    for token in tokens:
        counts[token] = counts.get(token, 0) + 1
    for token, count in counts.items():
        digest = hashlib.blake2b(token.encode("utf-8"), digest_size=8).digest()
        bucket = int.from_bytes(digest[:4], "little") % dimension
        sign = 1.0 if digest[4] & 1 else -1.0
        vector[bucket] += sign * (1.0 + math.log(count))
    norm = math.sqrt(sum(value * value for value in vector))
    if norm:
        vector = [value / norm for value in vector]
    return array("f", vector)


def _vectorize(text: str, dimension: int = VECTOR_DIMENSION) -> array:
    return _vectorize_tokens(tokenize(text), dimension)


def _query_tokens(text: str) -> list[str]:
    normalized = _normalize(text)
    for phrase in sorted(_QUERY_STOP_TOKENS, key=len, reverse=True):
        normalized = normalized.replace(phrase, " ")
    filtered = tokenize(normalized)
    return filtered or tokenize(text)


def _query_vectorize(text: str, dimension: int = VECTOR_DIMENSION) -> array:
    return _vectorize_tokens(_query_tokens(text), dimension)


def _vector_blob(vector: array) -> bytes:
    return vector.tobytes()


def _read_vector(blob: bytes) -> array:
    vector = array("f")
    vector.frombytes(blob)
    return vector


def _cosine(left: array, right: array) -> float:
    if len(left) != len(right):
        return 0.0
    return sum(a * b for a, b in zip(left, right))


def _fts_query(query: str) -> str:
    terms = list(dict.fromkeys(_query_tokens(query)))[:48]
    return " OR ".join('"' + term.replace('"', '""') + '"' for term in terms)


def _chunk_text(text: str) -> Iterable[str]:
    text = text.strip()
    if not text:
        return []
    if len(text) <= MAX_CHUNK_CHARS:
        return [text]
    chunks: list[str] = []
    start = 0
    while start < len(text):
        end = min(len(text), start + MAX_CHUNK_CHARS)
        if end < len(text):
            boundary = max(
                text.rfind("\n", start + MAX_CHUNK_CHARS // 2, end),
                text.rfind("。", start + MAX_CHUNK_CHARS // 2, end),
                text.rfind(".", start + MAX_CHUNK_CHARS // 2, end),
            )
            if boundary > start:
                end = boundary + 1
        chunks.append(text[start:end].strip())
        if end >= len(text):
            break
        start = max(start + 1, end - CHUNK_OVERLAP)
    return chunks


def _card_documents(db, card_id: int | None = None) -> Iterable[dict[str, Any]]:
    sql = """
        SELECT cards.id, cards.source_id, cards.excerpt, cards.location,
               cards.reflection, sources.title AS source_title
        FROM cards JOIN sources ON sources.id = cards.source_id
    """
    parameters: tuple[int, ...] = ()
    if card_id is not None:
        sql += " WHERE cards.id = ?"
        parameters = (card_id,)
    for card in db.execute(sql + " ORDER BY cards.id", parameters).fetchall():
        content = (
            f"来源：{card['source_title']}\n"
            f"位置：{card['location']}\n"
            f"原文：{card['excerpt']}\n"
            f"我的理解：{card['reflection']}"
        )
        yield {
            "object_type": "card",
            "object_id": card["id"],
            "section_position": 0,
            "source_id": card["source_id"],
            "source_title": card["source_title"],
            "title": card["source_title"],
            "location": card["location"],
            "content": content,
        }


def _section_documents(db, book_id: int | None = None) -> Iterable[dict[str, Any]]:
    sql = """
        SELECT book_sections.book_id, book_sections.position, book_sections.title,
               book_sections.text, imported_books.source_id,
               sources.title AS source_title
        FROM book_sections
        JOIN imported_books ON imported_books.id = book_sections.book_id
        JOIN sources ON sources.id = imported_books.source_id
    """
    parameters: tuple[int, ...] = ()
    if book_id is not None:
        sql += " WHERE book_sections.book_id = ?"
        parameters = (book_id,)
    for section in db.execute(sql + " ORDER BY book_sections.book_id, book_sections.position", parameters).fetchall():
        location = f"第 {section['position']} 节 · {section['title']}"
        yield {
            "object_type": "section",
            "object_id": section["book_id"],
            "section_position": section["position"],
            "source_id": section["source_id"],
            "source_title": section["source_title"],
            "title": section["title"],
            "location": location,
            "content": f"《{section['source_title']}》{location}\n{section['text']}",
        }


def _knowledge_documents() -> Iterable[dict[str, Any]]:
    """Built-in local knowledge: one searchable record for every catalog title."""
    for book in CATALOG:
        category_key = book.interest_tags[0]
        category = INTEREST_OPTIONS[category_key]
        keywords = list(dict.fromkeys((
            category["title"],
            *CATEGORY_KEYWORDS.get(category_key, ()),
        )))
        yield {
            "item_type": "catalog",
            "item_id": book.id,
            "title": book.title,
            "location": f"{book.author} · {category['title']}",
            "content": (
                f"《{book.title}》\n"
                f"作者：{book.author}\n"
                f"类别：{category['title']} / {category['group_title']}\n"
                f"主题：{book.theme}\n"
                f"内容简介：{book.description}\n"
                f"关联主题：{'、'.join(keywords)}\n"
                f"读前思考：{book.prompt}"
            ),
        }


def _document_rows(db) -> Iterable[dict[str, Any]]:
    yield from _card_documents(db)
    yield from _section_documents(db)


def _remove_documents(db, object_type: str, object_id: int) -> None:
    db.execute("""
        DELETE FROM ai_chunks_fts
        WHERE chunk_id IN (
            SELECT id FROM ai_chunks WHERE object_type = ? AND object_id = ?
        )
    """, (object_type, object_id))
    db.execute(
        "DELETE FROM ai_chunks WHERE object_type = ? AND object_id = ?",
        (object_type, object_id),
    )


def _insert_documents(db, documents: Iterable[dict[str, Any]]) -> int:
    indexed = 0
    for document in documents:
        for chunk_index, content in enumerate(_chunk_text(document["content"]), 1):
            terms = " ".join(tokenize(content))
            vector = _vector_blob(_vectorize(content))
            digest = hashlib.sha256(content.encode("utf-8")).hexdigest()
            cursor = db.execute("""
                INSERT INTO ai_chunks (
                    object_type, object_id, section_position, chunk_index,
                    source_id, source_title, title, location, content,
                    terms, vector, content_hash
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                document["object_type"], document["object_id"],
                document["section_position"], chunk_index, document["source_id"],
                document["source_title"], document["title"], document["location"],
                content, terms, vector, digest,
            ))
            db.execute(
                "INSERT INTO ai_chunks_fts(rowid, terms, chunk_id) VALUES (?, ?, ?)",
                (cursor.lastrowid, terms, cursor.lastrowid),
            )
            indexed += 1
    return indexed


def _insert_knowledge_documents(db, documents: Iterable[dict[str, Any]]) -> int:
    indexed = 0
    for document in documents:
        content = document["content"]
        digest = hashlib.sha256(content.encode("utf-8")).hexdigest()
        cached = _KNOWLEDGE_EMBEDDING_CACHE.get(digest)
        if cached is None:
            terms = " ".join(tokenize(content))
            vector = _vector_blob(_vectorize(content))
            _KNOWLEDGE_EMBEDDING_CACHE[digest] = (terms, vector)
        else:
            terms, vector = cached
        cursor = db.execute("""
            INSERT INTO kb_chunks (
                item_type, item_id, chunk_index, title, location,
                content, terms, vector, content_hash
            ) VALUES (?, ?, 0, ?, ?, ?, ?, ?, ?)
        """, (
            document["item_type"],
            document["item_id"],
            document["title"],
            document["location"],
            content,
            terms,
            vector,
            digest,
        ))
        db.execute(
            "INSERT INTO kb_chunks_fts(rowid, terms, chunk_id) VALUES (?, ?, ?)",
            (cursor.lastrowid, terms, cursor.lastrowid),
        )
        indexed += 1
    return indexed


def _ensure_knowledge_documents(db) -> int:
    current = db.execute("SELECT COUNT(*) FROM kb_chunks").fetchone()[0]
    if current == len(CATALOG):
        return current
    db.execute("DELETE FROM kb_chunks_fts")
    db.execute("DELETE FROM kb_chunks")
    return _insert_knowledge_documents(db, _knowledge_documents())


def ensure_knowledge_index(db=None) -> int:
    """Ensure the built-in catalog knowledge base exists and matches the catalog."""
    if db is not None:
        return _ensure_knowledge_documents(db)
    with connect() as connection:
        return _ensure_knowledge_documents(connection)


def index_card(card_id: int) -> dict[str, Any]:
    with connect() as db:
        documents = list(_card_documents(db, card_id))
        _remove_documents(db, "card", card_id)
        indexed = _insert_documents(db, documents)
    return index_status(indexed=indexed)


def index_book(book_id: int) -> dict[str, Any]:
    with connect() as db:
        documents = list(_section_documents(db, book_id))
        _remove_documents(db, "section", book_id)
        indexed = _insert_documents(db, documents)
    return index_status(indexed=indexed)


def remove_indexed_book(book_id: int) -> None:
    with connect() as db:
        _remove_documents(db, "section", book_id)


def rebuild_index() -> dict[str, Any]:
    """Rebuild the local FTS and hashed n-gram vector index in one transaction."""
    with connect() as db:
        documents = list(_document_rows(db))
        db.execute("DELETE FROM ai_chunks_fts")
        db.execute("DELETE FROM ai_chunks")
        indexed = _insert_documents(db, documents)
        db.execute("DELETE FROM kb_chunks_fts")
        db.execute("DELETE FROM kb_chunks")
        _insert_knowledge_documents(db, _knowledge_documents())
    return index_status(indexed=indexed)


def ensure_index() -> None:
    with connect() as db:
        chunks = db.execute("SELECT COUNT(*) FROM ai_chunks").fetchone()[0]
        knowledge_chunks = db.execute("SELECT COUNT(*) FROM kb_chunks").fetchone()[0]
        cards = db.execute("SELECT COUNT(*) FROM cards").fetchone()[0]
        sections = db.execute("SELECT COUNT(*) FROM book_sections").fetchone()[0]
        indexed_cards = db.execute(
            "SELECT COUNT(DISTINCT object_id) FROM ai_chunks WHERE object_type = 'card'"
        ).fetchone()[0]
    if knowledge_chunks != len(CATALOG) or (
        (cards or sections) and (not chunks or indexed_cards < cards)
    ):
        rebuild_index()


def index_status(indexed: int | None = None) -> dict[str, Any]:
    with connect() as db:
        counts = db.execute("""
            SELECT
                (SELECT COUNT(*) FROM ai_chunks) AS chunks,
                (SELECT COUNT(DISTINCT object_id) FROM ai_chunks WHERE object_type = 'card') AS cards,
                (SELECT COUNT(DISTINCT object_id) FROM ai_chunks WHERE object_type = 'section') AS books,
                (SELECT COUNT(*) FROM kb_chunks) AS knowledge_chunks,
                (SELECT COUNT(DISTINCT item_id) FROM kb_chunks) AS knowledge_entries,
                (SELECT COUNT(*) FROM agent_runs) AS conversations,
                (SELECT MAX(updated_at) FROM ai_chunks) AS indexed_at
        """).fetchone()
    result = dict(counts)
    result["knowledge_indexed"] = result["knowledge_entries"] == len(CATALOG)
    result["knowledge_entries"] = len(CATALOG)
    if indexed is not None:
        result["chunks"] = indexed
    return result


def _result(row, score: float) -> dict[str, Any]:
    if row["object_type"] == "card":
        citation = f"[卡片:{row['object_id']}]"
        kind = "card"
    else:
        citation = f"[章节:{row['object_id']}:{row['section_position']}]"
        kind = "section"
    content = row["content"]
    excerpt = content if len(content) <= 360 else content[:360].rstrip() + "…"
    return {
        "chunk_id": row["id"],
        "kind": kind,
        "object_id": row["object_id"],
        "section_position": row["section_position"],
        "source_id": row["source_id"],
        "source_title": row["source_title"],
        "title": row["title"],
        "location": row["location"],
        "citation": citation,
        "content": content,
        "excerpt": excerpt,
        "score": round(float(score), 6),
    }


def _rows_for_ids(db, ids: list[int]) -> dict[int, Any]:
    if not ids:
        return {}
    placeholders = ",".join("?" for _ in ids)
    return {
        row["id"]: row
        for row in db.execute(f"SELECT * FROM ai_chunks WHERE id IN ({placeholders})", ids)
    }


def _hybrid_user_search(query: str, limit: int = 8, source_id: int | None = None) -> list[dict[str, Any]]:
    """Search with FTS5 and a local hashed vector, then combine rankings with RRF."""
    query = query.strip()
    if not query:
        return []
    ensure_index()
    limit = max(1, min(limit, 30))
    query_vector = _query_vectorize(query)
    fts = _fts_query(query)
    lexical_ids: list[int] = []
    vector_ranks: list[tuple[float, int]] = []

    with connect() as db:
        if fts:
            sql = """
                SELECT f.chunk_id, bm25(ai_chunks_fts) AS rank
                FROM ai_chunks_fts AS f
                JOIN ai_chunks AS c ON c.id = f.chunk_id
                WHERE f.terms MATCH ?
            """
            parameters: list[Any] = [fts]
            if source_id is not None:
                sql += " AND c.source_id = ?"
                parameters.append(source_id)
            sql += " ORDER BY rank LIMIT ?"
            parameters.append(max(limit * 4, 20))
            lexical_ids = [row["chunk_id"] for row in db.execute(sql, parameters)]

        if not lexical_ids:
            term = f"%{query}%"
            sql = "SELECT id FROM ai_chunks WHERE content LIKE ?"
            parameters = [term]
            if source_id is not None:
                sql += " AND source_id = ?"
                parameters.append(source_id)
            sql += " ORDER BY id DESC LIMIT ?"
            parameters.append(max(limit * 4, 20))
            lexical_ids = [row["id"] for row in db.execute(sql, parameters)]

        sql = "SELECT id, vector FROM ai_chunks"
        parameters = []
        if source_id is not None:
            sql += " WHERE source_id = ?"
            parameters.append(source_id)
        for row in db.execute(sql, parameters):
            score = _cosine(query_vector, _read_vector(row["vector"]))
            if score > 0.08:
                vector_ranks.append((score, row["id"]))
        vector_ranks.sort(reverse=True)

        scores: dict[int, float] = {}
        for rank, chunk_id in enumerate(lexical_ids):
            scores[chunk_id] = scores.get(chunk_id, 0.0) + 1.0 / (RRF_K + rank + 1)
        for rank, (_, chunk_id) in enumerate(vector_ranks[:max(limit * 4, 20)]):
            scores[chunk_id] = scores.get(chunk_id, 0.0) + 1.0 / (RRF_K + rank + 1)

        selected = sorted(scores.items(), key=lambda item: (-item[1], item[0]))[:limit]
        rows = _rows_for_ids(db, [chunk_id for chunk_id, _ in selected])
        return [_result(rows[chunk_id], score) for chunk_id, score in selected if chunk_id in rows]


def _knowledge_result(row, score: float) -> dict[str, Any]:
    content = row["content"]
    excerpt = content if len(content) <= 360 else content[:360].rstrip() + "…"
    return {
        "chunk_id": row["id"],
        "kind": "catalog",
        "object_id": row["item_id"],
        "section_position": 0,
        "source_id": 0,
        "source_title": row["title"],
        "title": row["title"],
        "location": row["location"],
        "citation": f"[书目:{row['item_id']}]",
        "content": content,
        "excerpt": excerpt,
        "score": round(float(score), 6),
        "url": "/recommendations",
    }


def _rows_for_knowledge_ids(db, ids: list[int]) -> dict[int, Any]:
    if not ids:
        return {}
    placeholders = ",".join("?" for _ in ids)
    return {
        row["id"]: row
        for row in db.execute(f"SELECT * FROM kb_chunks WHERE id IN ({placeholders})", ids)
    }


def _knowledge_search(query: str, limit: int) -> list[dict[str, Any]]:
    ensure_knowledge_index()
    query_vector = _query_vectorize(query)
    fts = _fts_query(query)
    lexical_ids: list[int] = []
    vector_ranks: list[tuple[float, int]] = []
    with connect() as db:
        if fts:
            lexical_ids = [
                row["chunk_id"]
                for row in db.execute("""
                    SELECT f.chunk_id, bm25(kb_chunks_fts) AS rank
                    FROM kb_chunks_fts AS f
                    JOIN kb_chunks AS c ON c.id = f.chunk_id
                    WHERE f.terms MATCH ?
                    ORDER BY rank LIMIT ?
                """, (fts, max(limit * 4, 20)))
            ]
        if not lexical_ids:
            lexical_ids = [
                row["id"]
                for row in db.execute(
                    "SELECT id FROM kb_chunks WHERE content LIKE ? ORDER BY id LIMIT ?",
                    (f"%{query}%", max(limit * 4, 20)),
                )
            ]
        vector_threshold = 0.18 if lexical_ids else 0.55
        for row in db.execute("SELECT id, vector FROM kb_chunks"):
            score = _cosine(query_vector, _read_vector(row["vector"]))
            if score > vector_threshold:
                vector_ranks.append((score, row["id"]))
        vector_ranks.sort(reverse=True)

        scores: dict[int, float] = {}
        for rank, chunk_id in enumerate(lexical_ids):
            scores[chunk_id] = scores.get(chunk_id, 0.0) + 1.0 / (RRF_K + rank + 1)
        for rank, (_, chunk_id) in enumerate(vector_ranks[:max(limit * 4, 20)]):
            scores[chunk_id] = scores.get(chunk_id, 0.0) + 1.0 / (RRF_K + rank + 1)

        selected = sorted(scores.items(), key=lambda item: (-item[1], item[0]))[:limit]
        rows = _rows_for_knowledge_ids(db, [chunk_id for chunk_id, _ in selected])
        return [
            _knowledge_result(rows[chunk_id], score)
            for chunk_id, score in selected
            if chunk_id in rows
        ]


def hybrid_search(query: str, limit: int = 8, source_id: int | None = None) -> list[dict[str, Any]]:
    """Search personal reading chunks and the built-in catalog knowledge base."""
    query = query.strip()
    if not query:
        return []
    ensure_index()
    limit = max(1, min(limit, 30))
    personal = _hybrid_user_search(query, limit=limit, source_id=source_id)
    if source_id is not None:
        return personal
    knowledge = _knowledge_search(query, limit)
    return sorted(
        personal + knowledge,
        key=lambda item: (-item["score"], 0 if item["kind"] != "catalog" else 1, item["citation"]),
    )[:limit]
