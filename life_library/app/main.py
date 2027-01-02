"""HTTP API for manual reading capture and traceable claims."""

from contextlib import asynccontextmanager
import json
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from app.accounts import COOKIE, account_for, init_accounts, router as accounts_router, user_library
from app.books import router as books_router
from app.db import connect, init_db, use_library
from app.intelligence import router as intelligence_router
from app.recommendations import router as recommendations_router
from app.retrieval import index_card, rebuild_index


class SourceIn(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    creator: str = Field(min_length=1, max_length=300)
    kind: Literal["book", "article", "other"] = "book"


class CardIn(BaseModel):
    source_id: int = Field(gt=0)
    excerpt: str = Field(min_length=1, max_length=10000)
    location: str = Field(min_length=1, max_length=500)
    reflection: str = Field(min_length=1, max_length=10000)


class EvidenceIn(BaseModel):
    card_id: int = Field(gt=0)
    stance: Literal["support", "oppose"]


class ClaimIn(BaseModel):
    statement: str = Field(min_length=1, max_length=5000)
    status: Literal["tentative", "revised", "uncertain"] = "tentative"
    evidence: list[EvidenceIn] = Field(min_length=1)


class ClaimRevisionIn(BaseModel):
    statement: str = Field(min_length=1, max_length=5000)
    status: Literal["tentative", "revised", "uncertain"]


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    init_accounts()
    yield


app = FastAPI(title="人生图书馆 API", version="0.1.0", lifespan=lifespan)
app.include_router(recommendations_router)
app.include_router(accounts_router)
app.include_router(books_router)
app.include_router(intelligence_router)
STATIC_DIR = Path(__file__).parent / "static"
app.mount("/assets/covers", StaticFiles(directory=STATIC_DIR / "covers"), name="book-covers")
app.mount("/assets/backgrounds", StaticFiles(directory=STATIC_DIR / "backgrounds"), name="page-backgrounds")


@app.middleware("http")
async def local_only(request: Request, call_next):
    local_hosts = {"127.0.0.1", "::1", "localhost"}
    if request.client and request.client.host == "testclient":
        local_hosts.add("testserver")
    if (request.client and request.client.host not in local_hosts | {"testclient"}) or request.url.hostname not in local_hosts:
        return JSONResponse({"detail": "服务仅接受本机访问"}, status_code=403)
    if not request.url.path.startswith("/api/"):
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        return response
    if request.method not in {"GET", "HEAD", "OPTIONS"}:
        origin = request.headers.get("origin")
        if origin and origin != f"{request.url.scheme}://{request.url.netloc}":
            return JSONResponse({"detail": "不允许跨站修改本地数据"}, status_code=403)
    token = request.cookies.get(COOKIE)
    account = await run_in_threadpool(account_for, token) if token else None
    request.state.account = account
    if account:
        with use_library(user_library(account)):
            response = await call_next(request)
    else:
        response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    return response


@app.get("/", include_in_schema=False)
def home():
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/workspace", include_in_schema=False)
def workspace():
    return FileResponse(STATIC_DIR / "workspace.html")


@app.get("/recommendations", include_in_schema=False)
def recommendations():
    return FileResponse(STATIC_DIR / "recommendations.html")


@app.get("/bookshelf", include_in_schema=False)
def bookshelf():
    return FileResponse(STATIC_DIR / "bookshelf.html")


@app.get("/reader/{book_id}", include_in_schema=False)
def reader(book_id: int):
    return FileResponse(STATIC_DIR / "reader.html")


@app.get("/assets/{filename}", include_in_schema=False)
def asset(filename: Literal[
    "home.js",
    "app.js", "style.css", "recommendations.js", "recommendations.css",
    "account.js", "account.css", "api-settings.js", "api-settings.css",
    "library.js", "library.css", "assistant.css",
    "floating-chat.js", "floating-chat.css",
]):
    return FileResponse(STATIC_DIR / filename)


def rows(query: str, parameters: tuple = ()) -> list[dict]:
    with connect() as db:
        return [dict(row) for row in db.execute(query, parameters)]


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/api/sources", status_code=201)
def create_source(item: SourceIn) -> dict:
    with connect() as db:
        cursor = db.execute(
            "INSERT INTO sources (title, creator, kind) VALUES (?, ?, ?)",
            (item.title, item.creator, item.kind),
        )
        return dict(db.execute("SELECT * FROM sources WHERE id = ?", (cursor.lastrowid,)).fetchone())


@app.get("/api/sources")
def list_sources() -> list[dict]:
    return rows("SELECT * FROM sources ORDER BY id DESC")


@app.post("/api/cards", status_code=201)
def create_card(item: CardIn) -> dict:
    with connect() as db:
        if db.execute("SELECT 1 FROM sources WHERE id = ?", (item.source_id,)).fetchone() is None:
            raise HTTPException(404, "Source not found")
        cursor = db.execute(
            "INSERT INTO cards (source_id, excerpt, location, reflection) VALUES (?, ?, ?, ?)",
            (item.source_id, item.excerpt, item.location, item.reflection),
        )
        card = dict(db.execute("SELECT * FROM cards WHERE id = ?", (cursor.lastrowid,)).fetchone())
    index_card(card["id"])
    return card


@app.get("/api/cards")
def list_cards(q: str | None = Query(default=None, max_length=200)) -> list[dict]:
    query = """SELECT cards.*, sources.title AS source_title
               FROM cards JOIN sources ON sources.id = cards.source_id"""
    if q:
        # Escape LIKE wildcards so user text is treated as a literal search term.
        term = "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        query += " WHERE (cards.excerpt LIKE ? ESCAPE '\\' OR cards.reflection LIKE ? ESCAPE '\\' OR sources.title LIKE ? ESCAPE '\\')"
        return rows(query + " ORDER BY cards.id DESC", (term, term, term))
    return rows(query + " ORDER BY cards.id DESC")


@app.get("/api/compare")
def compare(q: str = Query(min_length=1, max_length=200)) -> dict:
    """Return source-grouped matches; interpretation remains with the reader."""
    cards = list_cards(q)
    groups: dict[int, dict] = {}
    for card in cards:
        group = groups.setdefault(card["source_id"], {
            "source_id": card["source_id"], "source_title": card["source_title"], "cards": []
        })
        group["cards"].append(card)
    return {"query": q, "sources": list(groups.values()), "card_count": len(cards)}


@app.post("/api/claims", status_code=201)
def create_claim(item: ClaimIn) -> dict:
    card_ids = [e.card_id for e in item.evidence]
    if len(card_ids) != len(set(card_ids)):
        raise HTTPException(422, "Each card may appear only once in evidence")
    with connect() as db:
        found = db.execute(
            f"SELECT id FROM cards WHERE id IN ({','.join('?' for _ in card_ids)})",
            tuple(card_ids),
        ).fetchall()
        if len(found) != len(card_ids):
            raise HTTPException(404, "Evidence card not found")
        cursor = db.execute(
            "INSERT INTO claims (statement, status) VALUES (?, ?)",
            (item.statement, item.status),
        )
        claim_id = cursor.lastrowid
        db.executemany(
            "INSERT INTO evidence (claim_id, card_id, stance) VALUES (?, ?, ?)",
            [(claim_id, e.card_id, e.stance) for e in item.evidence],
        )
        claim = dict(db.execute("SELECT * FROM claims WHERE id = ?", (claim_id,)).fetchone())
        claim["evidence"] = [e.model_dump() for e in item.evidence]
        return claim


@app.get("/api/claims")
def list_claims() -> list[dict]:
    claims = rows("SELECT * FROM claims ORDER BY id DESC")
    with connect() as db:
        for claim in claims:
            claim["evidence"] = [
                dict(row) for row in db.execute(
                    """SELECT evidence.card_id, evidence.stance, cards.excerpt,
                              cards.location, sources.title AS source_title
                       FROM evidence JOIN cards ON cards.id = evidence.card_id
                       JOIN sources ON sources.id = cards.source_id
                       WHERE evidence.claim_id = ? ORDER BY evidence.card_id""",
                    (claim["id"],),
                )
            ]
    return claims


@app.patch("/api/claims/{claim_id}")
def revise_claim(claim_id: int, item: ClaimRevisionIn) -> dict:
    with connect() as db:
        prior = db.execute("SELECT * FROM claims WHERE id = ?", (claim_id,)).fetchone()
        if prior is None:
            raise HTTPException(404, "Claim not found")
        db.execute(
            "INSERT INTO claim_revisions (claim_id, statement, status) VALUES (?, ?, ?)",
            (claim_id, prior["statement"], prior["status"]),
        )
        db.execute(
            "UPDATE claims SET statement = ?, status = ?, confirmed_at = NULL WHERE id = ?",
            (item.statement, item.status, claim_id),
        )
        return dict(db.execute("SELECT * FROM claims WHERE id = ?", (claim_id,)).fetchone())


@app.post("/api/claims/{claim_id}/confirm")
def confirm_claim(claim_id: int) -> dict:
    with connect() as db:
        updated = db.execute(
            "UPDATE claims SET confirmed_at = CURRENT_TIMESTAMP WHERE id = ?", (claim_id,)
        )
        if updated.rowcount == 0:
            raise HTTPException(404, "Claim not found")
        return dict(db.execute("SELECT * FROM claims WHERE id = ?", (claim_id,)).fetchone())


@app.get("/api/claims/{claim_id}/history")
def claim_history(claim_id: int) -> list[dict]:
    with connect() as db:
        if db.execute("SELECT 1 FROM claims WHERE id = ?", (claim_id,)).fetchone() is None:
            raise HTTPException(404, "Claim not found")
    return rows("SELECT * FROM claim_revisions WHERE claim_id = ? ORDER BY id DESC", (claim_id,))


@app.get("/api/export")
def export_data() -> dict:
    return {
        "sources": rows("SELECT * FROM sources ORDER BY id"),
        "cards": rows("SELECT * FROM cards ORDER BY id"),
        "claims": rows("SELECT * FROM claims ORDER BY id"),
        "evidence": rows("SELECT * FROM evidence ORDER BY claim_id, card_id"),
        "claim_revisions": rows("SELECT * FROM claim_revisions ORDER BY id"),
        "recommendation_preferences": rows("SELECT * FROM recommendation_preferences ORDER BY book_id"),
        "recommendation_profile": [
            {"interests": json.loads(row["interests"])} for row in rows("SELECT interests FROM recommendation_profile")
        ],
        "imported_books": rows("""
            SELECT id, source_id, filename, format, sha256, imported_at FROM imported_books ORDER BY id
        """),
        "agent_runs": [
            {
                **row,
                "citations": json.loads(row["citations"]),
                "evidence": json.loads(row["evidence"]),
                "steps": json.loads(row["steps"]),
            }
            for row in rows("SELECT * FROM agent_runs ORDER BY id")
        ],
    }


@app.delete("/api/data")
def delete_data() -> dict[str, str]:
    with connect() as db:
        db.execute("DELETE FROM sources")  # Cascades to cards and evidence.
        db.execute("DELETE FROM claims")
        db.execute("DELETE FROM recommendation_preferences")
        db.execute("DELETE FROM recommendation_profile")
        db.execute("DELETE FROM agent_runs")
    rebuild_index()
    return {"status": "deleted"}
