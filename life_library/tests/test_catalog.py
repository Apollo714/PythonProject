"""Checks for the expanded multi-category recommendation catalog."""

from collections import Counter
from pathlib import Path

from fastapi.testclient import TestClient

from app.main import app
from app.recommendations import CATALOG, INTEREST_OPTIONS


def test_catalog_contains_one_thousand_unique_books_across_all_categories():
    assert len(CATALOG) == 1000
    assert len({book.id for book in CATALOG}) == 1000
    assert len({"".join(book.title.split()).casefold() for book in CATALOG}) == 1000
    counts = Counter(book.interest_tags[0] for book in CATALOG)
    assert set(counts) == set(INTEREST_OPTIONS)
    assert all(count >= 15 for count in counts.values())


def test_recommendations_api_exposes_categories_and_local_covers(tmp_path, monkeypatch):
    monkeypatch.setenv("LIFE_LIBRARY_DB", str(tmp_path / "library.db"))
    with TestClient(app) as client:
        books = client.get("/api/recommendations").json()
        cover_urls = [book["edition"]["cover_url"] for book in books]
        served_cover = client.get(cover_urls[0])

    assert len(books) == 1000
    assert all(book["category"] in INTEREST_OPTIONS for book in books)
    assert all(book["category_label"] for book in books)
    assert len(set(cover_urls)) == 1000
    assert all(url.startswith("/assets/covers/") for url in cover_urls)
    static_dir = Path(__file__).parents[1] / "app" / "static"
    assert all((static_dir / url.removeprefix("/assets/")).is_file() for url in cover_urls)
    assert served_cover.status_code == 200
    assert served_cover.headers["content-type"].startswith("image/")

    legacy = next(book for book in books if book["id"] == "thinking-fast-and-slow")
    assert legacy["edition"]["isbn"] == "9787508633558"
    assert legacy["edition"]["cover_url"].startswith("/assets/covers/")

    extended = next(book for book in books if book["id"] == "history-001")
    assert extended["category"] == "history"
    assert extended["category_label"] == "历史"
    assert extended["edition"]["cover_url"].startswith("/assets/covers/online/")
    assert extended["edition"]["catalog_url"].startswith("https://book.douban.com/subject/")
    assert extended["edition"]["source_name"] == "豆瓣读书"
