"""Fetch a balanced 1000-book candidate catalog from public book APIs."""

from __future__ import annotations

import argparse
import csv
from pathlib import Path
import time

import httpx


CATEGORY_QUERIES: dict[str, tuple[str, ...]] = {
    "history": ("subject:History", "世界历史"),
    "philosophy": ("subject:Philosophy", "西方哲学"),
    "sociology": ("subject:Sociology", "社会学"),
    "political_science": ("subject:Political science", "政治学"),
    "law": ("subject:Law", "法学"),
    "economics": ("subject:Economics", "经济学"),
    "psychology": ("subject:Psychology", "心理学"),
    "anthropology": ("subject:Anthropology", "人类学"),
    "communication": ("subject:Communication", "传播学"),
    "linguistics": ("subject:Linguistics", "语言学"),
    "chinese_literature": ("中国文学", "subject:Chinese literature"),
    "foreign_literature": ("外国文学", "world literature classics"),
    "poetry": ("subject:Poetry", "诗歌"),
    "prose": ("subject:Essays", "散文"),
    "fiction": ("subject:Literary fiction", "世界小说"),
    "drama": ("subject:Drama", "戏剧"),
    "painting": ("subject:Painting", "绘画"),
    "music": ("subject:Music", "音乐"),
    "photography": ("subject:Photography", "摄影"),
    "art_history": ("subject:Art history", "艺术史"),
    "mathematics": ("subject:Mathematics", "数学"),
    "physics": ("subject:Physics", "物理学"),
    "chemistry": ("subject:Chemistry", "化学"),
    "biology": ("subject:Biology", "生物学"),
    "astronomy": ("subject:Astronomy", "天文学"),
    "computer_science": ("subject:Computer science", "计算机科学"),
    "engineering": ("subject:Engineering", "工程学"),
    "medicine": ("subject:Medicine", "医学"),
    "environmental_science": ("subject:Environmental science", "环境科学"),
    "self_improvement": ("self improvement", "自我提升"),
    "career": ("career development", "职业规划"),
    "personal_finance": ("personal finance", "个人理财"),
    "biography": ("subject:Biography", "人物传记"),
    "documentary": ("nonfiction reportage", "纪实文学"),
    "popular_science": ("popular science", "科普"),
    "family_education": ("parenting", "家庭教育"),
    "science_fiction": ("subject:Science fiction", "科幻小说"),
    "fantasy": ("subject:Fantasy fiction", "奇幻小说"),
    "mystery": ("subject:Detective fiction", "推理小说"),
    "horror": ("subject:Horror fiction", "恐怖小说"),
    "romance": ("subject:Romance fiction", "爱情小说"),
    "wuxia": ("武侠小说", "金庸 古龙 梁羽生"),
    "adventure": ("subject:Adventure fiction", "冒险小说"),
    "light_novel": ("轻小说", "日系轻小说"),
    "classics": ("中国古籍", "世界经典"),
    "reference": ("subject:Encyclopedias", "工具书"),
    "art_album": ("art collection", "画册"),
    "journals": ("academic essay collection", "学术论文集"),
}


def normalized_title(title: str) -> str:
    return "".join(title.split()).casefold()


def google_books(
    client: httpx.Client,
    query: str,
    category: str,
    wanted: int,
) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    start_index = 0
    while len(rows) < wanted and start_index < 80:
        response = client.get(
            "https://www.googleapis.com/books/v1/volumes",
            params={
                "q": query,
                "startIndex": start_index,
                "maxResults": 40,
                "printType": "books",
            },
        )
        response.raise_for_status()
        items = response.json().get("items") or []
        if not items:
            break
        for item in items:
            volume = item.get("volumeInfo") or {}
            title = str(volume.get("title") or "").strip()
            authors = [str(author).strip() for author in volume.get("authors") or [] if str(author).strip()]
            if not title or not authors:
                continue
            rows.append({
                "category": category,
                "title": title,
                "author": "、".join(authors),
                "source_url": str(volume.get("infoLink") or item.get("selfLink") or ""),
            })
            if len(rows) >= wanted:
                break
        start_index += 40
        if len(items) < 40:
            break
        time.sleep(0.1)
    return rows


def open_library(
    client: httpx.Client,
    query: str,
    category: str,
    wanted: int,
) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    for page in range(1, 4):
        response = client.get(
            "https://openlibrary.org/search.json",
            params={
                "q": query,
                "page": page,
                "limit": 50,
                "fields": "title,author_name,key",
            },
        )
        response.raise_for_status()
        documents = response.json().get("docs") or []
        if not documents:
            break
        for document in documents:
            title = str(document.get("title") or "").strip()
            authors = [str(author).strip() for author in document.get("author_name") or [] if str(author).strip()]
            if not title or not authors:
                continue
            key = str(document.get("key") or "")
            rows.append({
                "category": category,
                "title": title,
                "author": "、".join(authors),
                "source_url": f"https://openlibrary.org{key}" if key else "",
            })
            if len(rows) >= wanted:
                return rows
        if len(documents) < 50:
            break
        time.sleep(0.15)
    return rows


def fetch_all(client: httpx.Client, limit: int) -> list[dict[str, str]]:
    targets: dict[str, int] = {}
    base, extra = divmod(limit, len(CATEGORY_QUERIES))
    for index, category in enumerate(CATEGORY_QUERIES):
        targets[category] = base + (1 if index < extra else 0)

    books: list[dict[str, str]] = []
    seen_titles: set[str] = set()
    for category, queries in CATEGORY_QUERIES.items():
        category_books: list[dict[str, str]] = []
        for query in queries:
            if len(category_books) >= targets[category]:
                break
            fetchers = (google_books, open_library)
            for fetcher in fetchers:
                if len(category_books) >= targets[category]:
                    break
                try:
                    found = fetcher(
                        client,
                        query,
                        category,
                        targets[category] - len(category_books),
                    )
                except (httpx.HTTPError, ValueError, KeyError, TypeError) as error:
                    print(f"[{category}] {fetcher.__name__} failed: {error}")
                    continue
                for book in found:
                    title_key = normalized_title(book["title"])
                    if title_key in seen_titles:
                        continue
                    seen_titles.add(title_key)
                    category_books.append(book)
                    if len(category_books) >= targets[category]:
                        break
        books.extend(category_books)
        print(f"[{category}] {len(category_books)}/{targets[category]}")
        if len(books) >= limit:
            break
    return books[:limit]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, default=1000)
    parser.add_argument("--output", type=Path, default=Path("book_candidates.tsv"))
    parser.add_argument("--timeout", type=float, default=20)
    parser.add_argument("--no-proxy", action="store_true", help="Ignore HTTP_PROXY/HTTPS_PROXY")
    args = parser.parse_args()

    with httpx.Client(
        timeout=httpx.Timeout(args.timeout, connect=5),
        follow_redirects=True,
        trust_env=not args.no_proxy,
        headers={"User-Agent": "life-library-catalog-fetcher/1.0"},
    ) as client:
        books = fetch_all(client, args.limit)

    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", encoding="utf-8", newline="") as target:
        writer = csv.DictWriter(
            target,
            fieldnames=("category", "title", "author", "source_url"),
            delimiter="\t",
        )
        writer.writeheader()
        writer.writerows(books)
    print(f"Wrote {len(books)} books to {args.output}")


if __name__ == "__main__":
    main()
