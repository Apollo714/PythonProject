"""SQLite storage for the single-user MVP."""

import os
import sqlite3
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
from typing import Iterator


_library_path: ContextVar[Path | None] = ContextVar("library_path", default=None)


def default_database_path() -> Path:
    return Path(os.environ.get("LIFE_LIBRARY_DB", "./data/library.db"))


def database_path() -> Path:
    return _library_path.get() or default_database_path()


@contextmanager
def use_library(path: Path):
    token = _library_path.set(path)
    try:
        yield
    finally:
        _library_path.reset(token)


@contextmanager
def connect() -> Iterator[sqlite3.Connection]:
    path = database_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    try:
        with connection:
            yield connection
    finally:
        connection.close()


def init_db() -> None:
    with connect() as db:
        db.executescript(
            """
            CREATE TABLE IF NOT EXISTS sources (
                id INTEGER PRIMARY KEY,
                title TEXT NOT NULL,
                creator TEXT NOT NULL,
                kind TEXT NOT NULL CHECK(kind IN ('book', 'article', 'other')),
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS cards (
                id INTEGER PRIMARY KEY,
                source_id INTEGER NOT NULL REFERENCES sources(id) ON DELETE CASCADE,
                excerpt TEXT NOT NULL,
                location TEXT NOT NULL,
                reflection TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS claims (
                id INTEGER PRIMARY KEY,
                statement TEXT NOT NULL,
                status TEXT NOT NULL CHECK(status IN ('tentative', 'revised', 'uncertain')),
                confirmed_at TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS claim_revisions (
                id INTEGER PRIMARY KEY,
                claim_id INTEGER NOT NULL REFERENCES claims(id) ON DELETE CASCADE,
                statement TEXT NOT NULL,
                status TEXT NOT NULL,
                changed_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS evidence (
                claim_id INTEGER NOT NULL REFERENCES claims(id) ON DELETE CASCADE,
                card_id INTEGER NOT NULL REFERENCES cards(id) ON DELETE CASCADE,
                stance TEXT NOT NULL CHECK(stance IN ('support', 'oppose')),
                PRIMARY KEY (claim_id, card_id)
            );
            CREATE TABLE IF NOT EXISTS recommendation_preferences (
                book_id TEXT PRIMARY KEY NOT NULL,
                reaction TEXT NOT NULL DEFAULT 'neutral' CHECK(reaction IN ('neutral', 'liked', 'dismissed')),
                saved INTEGER NOT NULL DEFAULT 0 CHECK(saved IN (0, 1))
            );
            CREATE TABLE IF NOT EXISTS recommendation_profile (
                id INTEGER PRIMARY KEY CHECK(id = 1),
                interests TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS imported_books (
                id INTEGER PRIMARY KEY,
                source_id INTEGER NOT NULL REFERENCES sources(id) ON DELETE CASCADE,
                filename TEXT NOT NULL,
                format TEXT NOT NULL CHECK(format IN ('pdf', 'epub', 'txt', 'md')),
                sha256 TEXT NOT NULL UNIQUE,
                content BLOB NOT NULL,
                imported_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS book_sections (
                book_id INTEGER NOT NULL REFERENCES imported_books(id) ON DELETE CASCADE,
                position INTEGER NOT NULL,
                title TEXT NOT NULL,
                text TEXT NOT NULL,
                PRIMARY KEY (book_id, position)
            );
            CREATE TABLE IF NOT EXISTS ai_chunks (
                id INTEGER PRIMARY KEY,
                object_type TEXT NOT NULL CHECK(object_type IN ('card', 'section')),
                object_id INTEGER NOT NULL,
                section_position INTEGER NOT NULL DEFAULT 0,
                chunk_index INTEGER NOT NULL DEFAULT 0,
                source_id INTEGER NOT NULL,
                source_title TEXT NOT NULL,
                title TEXT NOT NULL,
                location TEXT NOT NULL,
                content TEXT NOT NULL,
                terms TEXT NOT NULL,
                vector BLOB NOT NULL,
                content_hash TEXT NOT NULL,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(object_type, object_id, section_position, chunk_index)
            );
            CREATE VIRTUAL TABLE IF NOT EXISTS ai_chunks_fts USING fts5(
                terms,
                chunk_id UNINDEXED,
                tokenize = 'unicode61'
            );
            CREATE TABLE IF NOT EXISTS kb_chunks (
                id INTEGER PRIMARY KEY,
                item_type TEXT NOT NULL,
                item_id TEXT NOT NULL,
                chunk_index INTEGER NOT NULL DEFAULT 0,
                title TEXT NOT NULL,
                location TEXT NOT NULL,
                content TEXT NOT NULL,
                terms TEXT NOT NULL,
                vector BLOB NOT NULL,
                content_hash TEXT NOT NULL,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(item_type, item_id, chunk_index)
            );
            CREATE VIRTUAL TABLE IF NOT EXISTS kb_chunks_fts USING fts5(
                terms,
                chunk_id UNINDEXED,
                tokenize = 'unicode61'
            );
            CREATE TABLE IF NOT EXISTS agent_runs (
                id INTEGER PRIMARY KEY,
                conversation_id TEXT NOT NULL,
                question TEXT NOT NULL,
                answer TEXT NOT NULL,
                citations TEXT NOT NULL,
                evidence TEXT NOT NULL,
                provider TEXT NOT NULL,
                steps TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE INDEX IF NOT EXISTS idx_cards_source ON cards(source_id);
            CREATE INDEX IF NOT EXISTS idx_evidence_card ON evidence(card_id);
            CREATE INDEX IF NOT EXISTS idx_ai_chunks_source ON ai_chunks(source_id);
            CREATE INDEX IF NOT EXISTS idx_ai_chunks_object ON ai_chunks(object_type, object_id);
            CREATE INDEX IF NOT EXISTS idx_kb_chunks_item ON kb_chunks(item_type, item_id);
            CREATE INDEX IF NOT EXISTS idx_agent_runs_conversation
                ON agent_runs(conversation_id, id);
            """
        )
        # Upgrade databases created by the initial scaffold.
        columns = {row[1] for row in db.execute("PRAGMA table_info(claims)")}
        if "confirmed_at" not in columns:
            db.execute("ALTER TABLE claims ADD COLUMN confirmed_at TEXT")
