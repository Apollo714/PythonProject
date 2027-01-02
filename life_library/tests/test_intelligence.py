"""Checks for local indexing, hybrid retrieval and the citation-first agent."""

import pytest
from fastapi.testclient import TestClient

from app.agent import validate_answer
from app.book_advisor import BOOK_IDEAS
from app.main import app
from app.recommendations import INTEREST_OPTIONS


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("LIFE_LIBRARY_DB", str(tmp_path / "library.db"))
    monkeypatch.setenv("LIFE_LIBRARY_LLM", "off")
    with TestClient(app) as test_client:
        yield test_client


def create_card(client, title, excerpt, reflection, location="第一章"):
    source = client.post("/api/sources", json={"title": title, "creator": "作者"}).json()
    response = client.post("/api/cards", json={
        "source_id": source["id"],
        "excerpt": excerpt,
        "location": location,
        "reflection": reflection,
    })
    assert response.status_code == 201
    return source, response.json()


def test_hybrid_search_indexes_cards_and_returns_clickable_citations(client):
    source, card = create_card(
        client,
        "稳定与冒险",
        "稳定是一种资源，但不能成为唯一标准。",
        "我因为追求稳定放弃过一次转岗。",
    )
    create_card(
        client,
        "另一本书",
        "持续练习让注意力更集中。",
        "我想把手机放远一点。",
    )

    status = client.get("/api/ai/status").json()
    assert status["chunks"] == 2
    assert status["cards"] == 2
    assert status["provider"] == "local"

    response = client.get("/api/search/hybrid", params={"q": "稳定 转岗"})
    assert response.status_code == 200
    result = response.json()
    assert result["count"] >= 1
    top = result["results"][0]
    assert top["citation"] == f"[卡片:{card['id']}]"
    assert top["source_id"] == source["id"]
    assert "稳定" in top["content"]

    rebuilt = client.post("/api/ai/index").json()
    assert rebuilt["chunks"] == 2


def test_agent_answers_with_valid_citations_and_stores_the_run(client):
    _, first = create_card(
        client,
        "稳定",
        "稳定带来安全感，但也可能让人回避必要风险。",
        "我需要区分保守和退缩。",
    )
    _, second = create_card(
        client,
        "冒险",
        "承担可控风险是学习的一部分。",
        "我过去把任何风险都看成失败。",
    )

    response = client.post("/api/agent/ask", json={
        "question": "稳定和冒险的笔记里有哪些冲突？",
    })
    assert response.status_code == 200
    run = response.json()
    assert run["provider"] == "local"
    assert run["intent"] == "library"
    assert run["citations"]
    assert f"[卡片:{first['id']}]" in run["citations"]
    assert f"[卡片:{second['id']}]" in run["citations"]
    assert run["steps"][0]["tool"] == "hybrid_search"
    assert any(step["tool"] == "find_counterevidence" for step in run["steps"])

    stored = client.get(f"/api/agent/runs/{run['id']}").json()
    assert stored["conversation_id"] == run["conversation_id"]
    assert stored["citations"] == run["citations"]
    assert stored["evidence"]


def test_agent_uses_catalog_knowledge_base_for_local_answers(client):
    response = client.post("/api/agent/ask", json={"question": "自由意志是什么？"})
    assert response.status_code == 200
    run = response.json()
    assert run["intent"] == "library"
    assert run["citations"]
    assert all(item["kind"] == "catalog" for item in run["evidence"])
    assert "[书目:" in run["answer"]
    assert run["provider"] == "local"


def test_agent_falls_back_when_neither_personal_nor_catalog_evidence_matches(client):
    response = client.post("/api/agent/ask", json={"question": "qqzxv 987654"})
    assert response.status_code == 200
    run = response.json()
    assert run["citations"] == []
    assert run["evidence"] == []
    assert run["intent"] == "general"
    assert "本地模式" in run["answer"]


def test_agent_recommends_books_from_a_hobby(client):
    response = client.post("/api/agent/ask", json={
        "question": "我的爱好是摄影，推荐几本入门书。",
    })
    assert response.status_code == 200
    run = response.json()
    assert run["intent"] == "recommendation"
    assert run["provider"] == "local"
    assert run["steps"][0]["tool"] == "recommend_books"
    assert run["citations"]
    assert any(citation.startswith("[书目:") for citation in run["citations"])
    assert any(item["title"] == "论摄影" for item in run["evidence"])
    assert "论摄影" in run["answer"]


def test_every_interest_category_has_a_book_idea():
    assert set(BOOK_IDEAS) == set(INTEREST_OPTIONS)
    assert all(BOOK_IDEAS[key] for key in INTEREST_OPTIONS)


def test_imported_book_sections_are_indexed_with_section_citations(client):
    imported = client.post(
        "/api/books/import",
        params={"filename": "山间来信.txt"},
        content="第一封信\n今天看见了山，也想起了远行。".encode(),
        headers={"Content-Type": "application/octet-stream"},
    )
    assert imported.status_code == 200
    book = imported.json()["book"]

    result = client.get("/api/search/hybrid", params={"q": "山 远行"}).json()
    assert result["count"] >= 1
    section = next(item for item in result["results"] if item["kind"] == "section")
    assert section["object_id"] == book["id"]
    assert section["citation"] == f"[章节:{book['id']}:1]"

    assert client.delete(f"/api/books/{book['id']}").status_code == 204
    remaining = client.get("/api/search/hybrid", params={"q": "山 远行"}).json()["results"]
    assert not any(
        item["kind"] == "section" and item["object_id"] == book["id"]
        for item in remaining
    )
    assert client.get("/api/ai/status").json()["books"] == 0


def test_agent_index_and_history_are_isolated_per_account(client):
    create_card(client, "访客的书", "访客保存了自由的笔记。", "这是访客自己的理解。")

    credentials = {"username": "agent_reader", "password": "test-pass-123"}
    assert client.post("/api/auth/register", json=credentials).status_code == 201
    empty = client.post("/api/agent/ask", json={"question": "自由"}).json()
    assert all(item["kind"] == "catalog" for item in empty["evidence"])
    assert all(item["source_title"] != "访客的书" for item in empty["evidence"])

    _, own_card = create_card(
        client, "账户的书", "账户里的自由来自承担风险。", "这是账户自己的笔记。"
    )
    own = client.post("/api/agent/ask", json={"question": "自由和风险"}).json()
    assert f"[卡片:{own_card['id']}]" in own["citations"]
    assert all(item["source_title"] != "访客的书" for item in own["evidence"])
    assert any(item["source_title"] == "账户的书" for item in own["evidence"])

    assert client.post("/api/auth/logout").status_code == 204
    guest = client.post("/api/agent/ask", json={"question": "自由"}).json()
    assert guest["evidence"]
    assert all(item["source_title"] != "账户的书" for item in guest["evidence"])
    assert any(item["source_title"] == "访客的书" for item in guest["evidence"])


def test_citation_validation_removes_ids_not_in_retrieved_evidence():
    evidence = [
        {"citation": "[卡片:7]"},
        {"citation": "[章节:2:3]"},
        {"citation": "[书目:idea-photography-1]"},
    ]
    answer = (
        "保留 [卡片:7]，删除 [卡片:99] 和 [章节:2:9]，"
        "保留 [章节:2:3] 与 [书目:idea-photography-1]，删除 [书目:idea-unknown-1]。"
    )
    cleaned = validate_answer(answer, evidence)
    assert "[卡片:7]" in cleaned
    assert "[章节:2:3]" in cleaned
    assert "[书目:idea-photography-1]" in cleaned
    assert "[卡片:99]" not in cleaned
    assert "[章节:2:9]" not in cleaned
    assert "[书目:idea-unknown-1]" not in cleaned


def test_delete_clears_index_and_agent_history(client):
    create_card(client, "临时书", "临时原文", "临时理解")
    run = client.post("/api/agent/ask", json={"question": "临时"}).json()
    assert run["citations"]

    assert client.delete("/api/data").status_code == 200
    status = client.get("/api/ai/status").json()
    assert status["chunks"] == 0
    assert status["knowledge_entries"] == 1000
    assert status["conversations"] == 0
    assert client.get(f"/api/agent/runs/{run['id']}").status_code == 404
    assert client.get("/api/export").json()["agent_runs"] == []
