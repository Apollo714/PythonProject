"""End-to-end checks for the manual capture and privacy paths."""

import pytest
from fastapi.testclient import TestClient

from app.main import app


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("LIFE_LIBRARY_DB", str(tmp_path / "library.db"))
    with TestClient(app) as test_client:
        yield test_client


def test_capture_claim_export_and_delete(client):
    source = client.post("/api/sources", json={"title": "一本书", "creator": "作者"})
    assert source.status_code == 201
    source_id = source.json()["id"]

    card = client.post("/api/cards", json={
        "source_id": source_id,
        "excerpt": "稳定是一种资源",
        "location": "第 12 页",
        "reflection": "我想起一次转岗选择",
    })
    assert card.status_code == 201
    card_id = card.json()["id"]
    assert len(client.get("/api/cards", params={"q": "转岗"}).json()) == 1
    assert client.get("/api/cards", params={"q": "%"}).json() == []

    claim = client.post("/api/claims", json={
        "statement": "稳定不能是唯一标准",
        "evidence": [{"card_id": card_id, "stance": "support"}],
    })
    assert claim.status_code == 201
    assert client.get("/api/claims").json()[0]["evidence"][0]["source_title"] == "一本书"
    exported = client.get("/api/export").json()
    assert len(exported["cards"]) == 1
    assert len(exported["evidence"]) == 1

    assert client.delete("/api/data").status_code == 200
    assert all(not values for values in client.get("/api/export").json().values())


def test_missing_source_is_rejected(client):
    response = client.post("/api/cards", json={
        "source_id": 999,
        "excerpt": "摘录",
        "location": "第一章",
        "reflection": "我的理解",
    })
    assert response.status_code == 404


def test_home_serves_web_app(client):
    response = client.get("/")
    assert response.status_code == 200
    assert "人生图书馆" in response.text
    assert "/assets/home.js" in response.text
    assert client.get("/assets/home.js").status_code == 200
    background = client.get("/assets/backgrounds/reading-room-wall.webp")
    assert background.status_code == 200
    assert background.headers["content-type"].startswith("image/webp")
    assert response.headers["cache-control"] == "no-store"


def test_workspace_serves_reading_assistant_assets(client):
    workspace = client.get("/workspace")
    assert workspace.status_code == 200
    assert 'id="assistant"' in workspace.text
    assert 'id="assistant-model"' in workspace.text
    assert "/assets/api-settings.js" in workspace.text
    assert "/assets/assistant.css" in workspace.text
    assert client.get("/assets/assistant.css").status_code == 200
    assert client.get("/assets/api-settings.js").status_code == 200


def test_floating_chat_is_available_on_main_pages(client):
    for path in ("/", "/workspace", "/recommendations", "/bookshelf", "/reader/1"):
        response = client.get(path)
        assert response.status_code == 200
        assert "/assets/floating-chat.css" in response.text
        assert "/assets/floating-chat.js" in response.text
    assert "floating-chat-model" in client.get("/assets/floating-chat.js").text
    assert client.get("/assets/floating-chat.css").status_code == 200
    assert client.get("/assets/floating-chat.js").status_code == 200


def test_recommendation_feedback_changes_ranking_and_survives_reads(client):
    endpoint = "/api/recommendations"
    initial = client.get(endpoint).json()
    book = next(item for item in initial if item["id"] == "deep-work")
    assert not book["saved"] and book["reaction"] == "neutral"
    assert initial[0]["theme"] != book["theme"]

    url = f"{endpoint}/{book['id']}"
    assert client.patch(url, json={"reaction": "liked"}).status_code == 200
    saved = client.patch(url, json={"saved": True}).json()
    assert [item["theme"] for item in saved[:2]] == [book["theme"]] * 2
    assert all(item["reason"].startswith("符合你的") for item in saved[:2])

    assert client.patch(url, json={"reaction": "dismissed"}).status_code == 200
    dismissed = next(item for item in client.get(endpoint).json() if item["id"] == book["id"])
    assert dismissed["reaction"] == "dismissed" and dismissed["saved"]
    assert client.patch(url, json={"reaction": "neutral"}).status_code == 200
    restored = next(item for item in client.get(endpoint).json() if item["id"] == book["id"])
    assert restored["reaction"] == "neutral" and restored["saved"]

    assert client.get("/api/export").json()["recommendation_preferences"][0]["book_id"] == book["id"]
    assert client.delete("/api/data").status_code == 200
    assert client.get(endpoint).json() == initial
    assert client.get("/api/export").json()["recommendation_preferences"] == []


def test_recommendation_feedback_rejects_invalid_patches_without_writes(client):
    url = "/api/recommendations/atomic-habits"
    for payload in ({}, {"reaction": "ignored"}, {"saved": "true"}, {"saved": True, "unexpected": 1}):
        assert client.patch(url, json=payload).status_code == 422
    assert client.patch("/api/recommendations/not-in-the-catalog", json={"saved": True}).status_code == 404
    assert client.get("/api/export").json()["recommendation_preferences"] == []


def test_comparison_confirmation_and_revision(client):
    first = client.post("/api/sources", json={"title": "书甲", "creator": "甲"}).json()
    second = client.post("/api/sources", json={"title": "书乙", "creator": "乙"}).json()
    cards = []
    for source, excerpt in [(first, "稳定带来自由"), (second, "自由需要承担风险")]:
        response = client.post("/api/cards", json={
            "source_id": source["id"], "excerpt": excerpt,
            "location": "第一章", "reflection": "我在思考自由",
        })
        assert response.status_code == 201
        cards.append(response.json())

    comparison = client.get("/api/compare", params={"q": "自由"}).json()
    assert comparison["card_count"] == 2
    assert {group["source_title"] for group in comparison["sources"]} == {"书甲", "书乙"}

    claim = client.post("/api/claims", json={
        "statement": "自由需要选择", "evidence": [
            {"card_id": cards[0]["id"], "stance": "support"},
            {"card_id": cards[1]["id"], "stance": "oppose"},
        ],
    }).json()
    claim_id = claim["id"]
    assert claim["confirmed_at"] is None
    confirmed = client.post(f"/api/claims/{claim_id}/confirm").json()
    assert confirmed["confirmed_at"] is not None
    revised = client.patch(f"/api/claims/{claim_id}", json={
        "statement": "自由也需要承担代价", "status": "revised",
    }).json()
    assert revised["confirmed_at"] is None
    assert client.get(f"/api/claims/{claim_id}/history").json()[0]["statement"] == "自由需要选择"


def test_claim_rejects_duplicate_or_missing_evidence(client):
    source = client.post("/api/sources", json={"title": "书", "creator": "作者"}).json()
    card = client.post("/api/cards", json={
        "source_id": source["id"], "excerpt": "原文", "location": "第1页", "reflection": "想法",
    }).json()
    evidence = {"card_id": card["id"], "stance": "support"}
    duplicate = client.post("/api/claims", json={"statement": "判断", "evidence": [evidence, evidence]})
    assert duplicate.status_code == 422
    missing = client.post("/api/claims", json={
        "statement": "判断", "evidence": [{"card_id": 999, "stance": "support"}],
    })
    assert missing.status_code == 404
    assert client.get("/api/claims").json() == []
