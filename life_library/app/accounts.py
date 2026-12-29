"""Local accounts and revocable cookie sessions; each account has its own library."""

import hashlib
import hmac
import secrets
import sqlite3
import time
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, SecretStr

from app.db import default_database_path, init_db, use_library

COOKIE = "life_library_session"
SESSION_SECONDS = 7 * 24 * 60 * 60
HASH_ITERATIONS = 600_000
router = APIRouter(prefix="/api/auth", tags=["accounts"])


@dataclass(frozen=True)
class Account:
    id: str
    username: str


class Credentials(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str = Field(pattern=r"^[A-Za-z0-9_]{3,24}$")
    password: SecretStr = Field(min_length=8, max_length=128)


def user_library(account: Account) -> Path:
    base = default_database_path()
    return base.with_name(base.name + ".users") / f"{account.id}.db"


def _registry_path() -> Path:
    base = default_database_path()
    return base.with_name(base.name + ".accounts.db")


@contextmanager
def registry():
    path = _registry_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    try:
        with db:
            yield db
    finally:
        db.close()


def init_accounts() -> None:
    with registry() as db:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS accounts (
                id TEXT PRIMARY KEY NOT NULL,
                username TEXT NOT NULL UNIQUE COLLATE NOCASE,
                salt BLOB NOT NULL,
                password_hash BLOB NOT NULL
            );
            CREATE TABLE IF NOT EXISTS sessions (
                token_hash TEXT PRIMARY KEY NOT NULL,
                account_id TEXT NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
                expires_at INTEGER NOT NULL
            );
        """)


def _password_hash(password: SecretStr, salt: bytes) -> bytes:
    return hashlib.pbkdf2_hmac("sha256", password.get_secret_value().encode("utf-8"), salt, HASH_ITERATIONS)


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def account_for(token: str | None) -> Account | None:
    if not token or len(token) > 128:
        return None
    with registry() as db:
        row = db.execute("""
            SELECT a.id, a.username FROM sessions s JOIN accounts a ON a.id = s.account_id
            WHERE s.token_hash = ? AND s.expires_at > ?
        """, (_token_hash(token), int(time.time()))).fetchone()
    return Account(row["id"], row["username"]) if row else None


def _start_session(db: sqlite3.Connection, account: Account, request: Request, response: Response) -> dict:
    now = int(time.time())
    db.execute("DELETE FROM sessions WHERE expires_at <= ?", (now,))
    if previous := request.cookies.get(COOKIE):
        db.execute("DELETE FROM sessions WHERE token_hash = ?", (_token_hash(previous),))
    token = secrets.token_urlsafe(32)
    db.execute("INSERT INTO sessions VALUES (?, ?, ?)", (_token_hash(token), account.id, now + SESSION_SECONDS))
    response.set_cookie(
        COOKIE, token, max_age=SESSION_SECONDS, httponly=True, samesite="strict", secure=request.url.scheme == "https"
    )
    return {"username": account.username}


@router.get("/session")
def session(request: Request):
    account = request.state.account
    return {"username": account.username if account else None}


@router.post("/register", status_code=201)
def register(item: Credentials, request: Request, response: Response):
    account = Account(uuid4().hex, item.username)
    salt = secrets.token_bytes(16)
    password_hash = _password_hash(item.password, salt)
    try:
        with registry() as db:
            db.execute("INSERT INTO accounts VALUES (?, ?, ?, ?)", (account.id, account.username, salt, password_hash))
            with use_library(user_library(account)):
                init_db()
            return _start_session(db, account, request, response)
    except sqlite3.IntegrityError as exc:
        if "accounts.username" in str(exc):
            raise HTTPException(409, "这个用户名已被使用") from exc
        raise


@router.post("/login")
def login(item: Credentials, request: Request, response: Response):
    with registry() as db:
        row = db.execute("SELECT * FROM accounts WHERE username = ?", (item.username,)).fetchone()
        actual = _password_hash(item.password, row["salt"] if row else bytes(16))
        if not row or not hmac.compare_digest(actual, row["password_hash"]):
            raise HTTPException(401, "用户名或密码不正确")
        return _start_session(db, Account(row["id"], row["username"]), request, response)


@router.post("/logout", status_code=204)
def logout(request: Request, response: Response):
    if token := request.cookies.get(COOKIE):
        with registry() as db:
            db.execute("DELETE FROM sessions WHERE token_hash = ?", (_token_hash(token),))
    response.delete_cookie(COOKIE, httponly=True, samesite="strict", secure=request.url.scheme == "https")
