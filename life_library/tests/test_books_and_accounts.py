from io import BytesIO
from zipfile import ZIP_DEFLATED, ZipFile

import pytest
from fastapi.testclient import TestClient

from app.main import app


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("LIFE_LIBRARY_DB", str(tmp_path / "library.db"))
    with TestClient(app) as test_client:
        yield test_client


def import_file(client, filename, data, **metadata):
    return client.post("/api/books/import", params={"filename": filename, **metadata},
                       content=data, headers={"Content-Type": "application/octet-stream"})


def epub_bytes(first_href="chapter-one.xhtml"):
    result = BytesIO()
    with ZipFile(result, "w", compression=ZIP_DEFLATED) as book:
        book.writestr("mimetype", "application/epub+zip")
        book.writestr("META-INF/container.xml", """
          <container xmlns="urn:oasis:names:tc:opendocument:xmlns:container">
          <rootfiles><rootfile full-path="OEBPS/content.opf"/></rootfiles></container>
        """)
        book.writestr("OEBPS/content.opf", f"""
          <package xmlns="http://www.idpf.org/2007/opf">
          <metadata xmlns:dc="http://purl.org/dc/elements/1.1/">
          <dc:title>山间来信</dc:title><dc:creator>测试作者</dc:creator></metadata>
          <manifest><item id="first" href="{first_href}" media-type="application/xhtml+xml"/>
          <item id="second" href="chapter-two.xhtml" media-type="application/xhtml+xml"/></manifest>
          <spine><itemref idref="first"/><itemref idref="second"/></spine></package>
        """)
        book.writestr("OEBPS/chapter-one.xhtml", "<html><body><h1>第一封信</h1>"
                      "<script>不应出现的脚本</script><p>今天看见了山。</p></body></html>")
        book.writestr("OEBPS/chapter-two.xhtml", "<h1>第二封信</h1><p>明天还会出发。</p>")
    return result.getvalue()


def test_sign_in_partitions_existing_guest_and_account_libraries(client):
    imported = import_file(client, "访客.txt", "访客的书".encode())
    assert imported.status_code == 200
    guest_book = imported.json()["book"]["id"]

    credentials = {"username": "reader_one", "password": "test-pass-123"}
    registered = client.post("/api/auth/register", json=credentials)
    assert registered.status_code == 201
    session_cookie = registered.cookies["life_library_session"]
    assert "HttpOnly" in registered.headers["set-cookie"] and "SameSite=strict" in registered.headers["set-cookie"]
    assert client.get("/api/auth/session").json() == {"username": "reader_one"}
    assert client.get("/api/books").json() == []
    assert client.get("/api/books/" + str(guest_book) + "/file").status_code == 404
    assert client.get("/api/sources").json() == []

    assert import_file(client, "账户一.txt", "账户专属文字".encode()).status_code == 200
    assert client.put("/api/recommendations/profile", json={"interests": ["self_improvement"]}).status_code == 200
    assert client.post("/api/auth/logout").status_code == 204
    assert client.get("/api/books").json()[0]["title"] == "访客"
    assert not client.get("/api/recommendations/profile").json()["configured"]
    assert client.get("/api/auth/session", headers={"Cookie": f"life_library_session={session_cookie}"}).json() == {
        "username": None,
    }
    assert client.post("/api/auth/login", json={**credentials, "password": "wrong-password"}).status_code == 401
    assert client.post("/api/auth/register", json={**credentials, "username": "READER_ONE"}).status_code == 409
    assert client.post("/api/auth/register", json={**credentials, "username": "reader_two"}).status_code == 201
    assert client.get("/api/books").json() == []
    assert not client.get("/api/recommendations/profile").json()["configured"]
    assert client.post("/api/auth/logout").status_code == 204
    assert client.post("/api/auth/login", json=credentials).status_code == 200
    assert client.get("/api/books").json()[0]["title"] == "账户一"
    assert client.get("/api/recommendations/profile").json()["interests"] == ["self_improvement"]


def test_interest_profile_prioritizes_goals_and_remembers_skip(client):
    endpoint = "/api/recommendations/profile"
    initial = client.get(endpoint).json()
    assert not initial["configured"]
    assert [group["title"] for group in initial["groups"]] == [
        "人文社科类", "文学艺术类", "自然科学与技术",
        "通俗读物 & 成长", "休闲虚构类", "其他",
    ]
    assert {
        group["title"]: [option["title"] for option in group["options"]]
        for group in initial["groups"]
    } == {
        "人文社科类": [
            "历史", "哲学", "社会学", "政治学", "法学",
            "经济学", "心理学", "人类学", "传播学", "语言学",
        ],
        "文学艺术类": [
            "中国文学", "外国文学", "诗歌", "散文", "小说",
            "戏剧", "绘画", "音乐", "摄影", "艺术史",
        ],
        "自然科学与技术": [
            "数学", "物理", "化学", "生物", "天文学",
            "计算机", "工程技术", "医学", "环境科学",
        ],
        "通俗读物 & 成长": [
            "自我提升", "职场", "理财", "传记", "纪实", "科普", "家庭教育",
        ],
        "休闲虚构类": [
            "科幻", "奇幻", "悬疑推理", "恐怖", "言情", "武侠", "冒险", "轻小说",
        ],
        "其他": ["古籍", "工具书", "画册", "期刊论文集"],
    }
    assert sum(len(group["options"]) for group in initial["groups"]) == 48
    assert len(initial["options"]) == 48
    assert all(option["theme"] and option["group_title"] for option in initial["options"])
    assert client.put(endpoint, json={"interests": ["unknown"]}).status_code == 422
    assert client.put(endpoint, json={"interests": ["history", "history"]}).status_code == 422
    saved = client.put(endpoint, json={"interests": ["philosophy", "psychology", "history"]})
    assert saved.status_code == 200
    assert saved.json()["interests"] == ["philosophy", "psychology", "history"]
    books = client.get("/api/recommendations").json()
    assert {book["id"] for book in books[:2]} == {
        "thinking-fast-and-slow", "the-art-of-thinking-clearly",
    }
    assert any("哲学" in book["reason"] for book in books[:4])
    assert client.put(endpoint, json={"interests": []}).status_code == 200
    assert client.get(endpoint).json()["configured"]
    assert client.get(endpoint).json()["interests"] == []
    assert client.delete("/api/data").status_code == 200
    assert not client.get(endpoint).json()["configured"]


def test_legacy_interest_aliases_are_migrated_when_saved(client):
    endpoint = "/api/recommendations/profile"
    migrated = client.put(endpoint, json={"interests": ["habits", "relationships"]})
    assert migrated.status_code == 200
    assert migrated.json()["interests"] == [
        "self_improvement", "career", "psychology", "communication",
    ]
    assert client.get(endpoint).json()["interests"] == migrated.json()["interests"]


@pytest.mark.parametrize(("filename", "data", "fmt", "expected"), [
    ("阅读.txt", "简体中文阅读内容".encode("gb18030"), "txt", "简体中文阅读内容"),
    ("目录.markdown", b"# Chapter 1\n\nSample text.", "md", "Sample text"),
    ("信件.epub", epub_bytes(), "epub", "今天看见了山。"),
    ("图书.pdf", b"%PDF-1.4\n1 0 obj\n<< /Type /Catalog >>\nendobj\n%%EOF\n", "pdf", None),
])
def test_supported_import_exposes_correct_reader_content(client, filename, data, fmt, expected):
    response = import_file(client, filename, data)
    assert response.status_code == 200, response.text
    book = response.json()["book"]
    assert response.json()["created"] and book["format"] == fmt
    url = f"/api/books/{book['id']}"
    detail = client.get(url).json()
    file = client.get(url + "/file")
    assert file.content == data
    if fmt == "pdf":
        assert not detail["sections"]
        assert file.headers["content-type"] == "application/pdf"
        assert file.headers["content-disposition"].startswith("inline;")
        assert client.get(url + "/file?download=true").headers["content-disposition"].startswith("attachment;")
    else:
        assert file.headers["content-disposition"].startswith("attachment;")
        first = client.get(url + "/sections/1").json()
        assert expected in first["text"]
        if fmt == "epub":
            assert detail["title"] == "山间来信" and detail["creator"] == "测试作者"
            assert [section["title"] for section in detail["sections"]] == ["第一封信", "第二封信"]
            assert "不应出现的脚本" not in first["text"]
            assert "明天还会出发。" in client.get(url + "/sections/2").json()["text"]


def test_invalid_files_leave_no_partial_source_and_reimports_preserve_notes(client):
    assert import_file(client, "broken.pdf", b"<html>not a PDF</html>").status_code == 400
    assert import_file(client, "broken.epub", epub_bytes("../missing.xhtml")).status_code == 400
    assert import_file(client, "unknown.zip", b"PK").status_code == 415
    assert import_file(client, "oversize.txt", b"a" * (25 * 1024 * 1024 + 1)).status_code == 413
    assert client.get("/api/sources").json() == []
    assert client.get("/api/books").json() == []
    content = b"keep the note after removing this file"
    first = import_file(client, "notes.txt", content, title="书名", creator="作者").json()["book"]
    duplicate = import_file(client, "same.txt", content).json()
    assert not duplicate["created"] and duplicate["book"]["id"] == first["id"]
    assert client.post("/api/cards", json={
        "source_id": first["source_id"], "excerpt": "摘录", "location": "第 1 段", "reflection": "我的问题",
    }).status_code == 201
    assert client.delete(f"/api/books/{first['id']}").status_code == 204
    assert client.get("/api/books").json() == []
    assert client.get("/api/cards").json()[0]["source_id"] == first["source_id"]
