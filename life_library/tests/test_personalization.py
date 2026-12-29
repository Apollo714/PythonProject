"""Checks that personal reading signals affect recommendation ranking."""

from fastapi.testclient import TestClient

from app.main import app


def create_card(client, *, title, creator, excerpt, reflection):
    source = client.post("/api/sources", json={
        "title": title,
        "creator": creator,
        "kind": "book",
    })
    assert source.status_code == 201
    card = client.post("/api/cards", json={
        "source_id": source.json()["id"],
        "excerpt": excerpt,
        "location": "第一章",
        "reflection": reflection,
    })
    assert card.status_code == 201
    return card.json()


def test_reading_records_and_questions_build_an_explained_profile(tmp_path, monkeypatch):
    monkeypatch.setenv("LIFE_LIBRARY_DB", str(tmp_path / "library.db"))
    monkeypatch.setenv("LIFE_LIBRARY_LLM", "off")
    with TestClient(app) as client:
        create_card(
            client,
            title="万历十五年",
            creator="黄仁宇",
            excerpt="从明代历史、王朝制度与政治变迁观察人物命运。",
            reflection="我想继续理解制度如何在长期历史中形成。",
        )
        answer = client.post("/api/agent/ask", json={
            "question": "明代政治制度和历史变迁有什么关系？",
        })
        assert answer.status_code == 200

        profile = client.get("/api/recommendations/profile").json()["personalization"]
        assert profile["card_count"] == 1
        assert profile["recent_question_count"] >= 1
        assert any(item["id"] == "history" for item in profile["inferred_interests"])
        assert "阅读记录" in profile["summary"] and "最近提问" in profile["summary"]

        books = client.get("/api/recommendations").json()
        assert books[0]["title"] == "万历十五年"
        assert books[0]["category"] == "history"
        assert books[0]["personalization_score"] > books[1]["personalization_score"]
        assert "阅读卡片" in books[0]["reason"] or "提问" in books[0]["reason"]


def test_personalization_is_isolated_between_local_accounts(tmp_path, monkeypatch):
    monkeypatch.setenv("LIFE_LIBRARY_DB", str(tmp_path / "library.db"))
    with TestClient(app) as client:
        create_card(
            client,
            title="历史笔记",
            creator="访客",
            excerpt="王朝历史和古代制度变迁。",
            reflection="我想多读历史。",
        )
        guest_profile = client.get("/api/recommendations/profile").json()["personalization"]
        assert guest_profile["card_count"] == 1
        assert any(item["id"] == "history" for item in guest_profile["inferred_interests"])

        credentials = {"username": "personal_reader", "password": "test-pass-123"}
        assert client.post("/api/auth/register", json=credentials).status_code == 201
        empty_profile = client.get("/api/recommendations/profile").json()["personalization"]
        assert empty_profile["card_count"] == 0
        assert empty_profile["inferred_interests"] == []

        create_card(
            client,
            title="摄影笔记",
            creator="账户读者",
            excerpt="镜头、光圈、快门和纪实摄影构图。",
            reflection="我想系统学习摄影。",
        )
        account_profile = client.get("/api/recommendations/profile").json()["personalization"]
        assert account_profile["card_count"] == 1
        assert any(item["id"] == "photography" for item in account_profile["inferred_interests"])
        account_books = client.get("/api/recommendations").json()
        assert account_books[0]["category"] == "photography"
