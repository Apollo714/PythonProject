"""Resolve real book covers from Douban and cache them in the local app."""

from __future__ import annotations

import argparse
import asyncio
import csv
from difflib import SequenceMatcher
import json
from pathlib import Path
import re
from urllib.parse import quote

import httpx

from app.recommendations import CATALOG, EDITIONS


SUGGEST_URL = "https://book.douban.com/j/subject_suggest"
SEARCH_URL = "https://search.douban.com/book/subject_search"
DANGDANG_SEARCH_URL = "https://search.dangdang.com/"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)
GENERIC_AUTHORS = {"佚名", "联合国", "世界环境与发展委员会"}
COVER_OVERRIDES = {
    "fantasy-008": {
        "url": "https://product.dangdang.com/11959123784.html",
        "pic": "https://img3m4.ddimg.cn/14/27/11959123784-1_b_1747119260.jpg",
        "title": "冰与火之歌：权力的游戏",
    },
    "fantasy-009": {
        "url": "https://product.dangdang.com/12302414530.html",
        "pic": "https://img3m0.ddimg.cn/43/0/12302414530-1_b_1757739679.jpg",
        "title": "冰与火之歌4：列王的纷争",
    },
    "fantasy-010": {
        "url": "https://product.dangdang.com/12367519953.html",
        "pic": "https://img3m3.ddimg.cn/96/1/12367519953-1_b_1784605687.jpg",
        "title": "冰雨的风暴",
    },
}
MANIFEST_FIELDS = (
    "id", "cover_file", "subject_id", "source_url", "year",
    "title", "author", "category", "source",
)


def normalized(value: str) -> str:
    return "".join(char for char in value.casefold() if char.isalnum())


def clean_author(value: str) -> str:
    return re.sub(r"^[\[【(（][^\]】)）]+[\]】)）]\s*", "", value).strip()


def author_variants(value: str) -> list[str]:
    author = clean_author(value)
    parts = re.split(r"[、,，/;；]|及|等$|编$|主编$", author)
    candidates = [normalized(author), *(normalized(part) for part in parts)]
    return [item for item in dict.fromkeys(candidates) if len(item) >= 2]


def author_matches(book_author: str, candidate_author: str) -> bool:
    candidate = normalized(clean_author(candidate_author))
    if not candidate:
        return False
    return any(
        variant in candidate or candidate in variant
        for variant in author_variants(book_author)
    )


def title_ratio(left: str, right: str) -> float:
    a, b = normalized(left), normalized(right)
    if not a or not b:
        return 0
    if a == b:
        return 1
    return SequenceMatcher(None, a, b).ratio()


def choose_candidate(title: str, author: str, candidates: list[dict]) -> dict | None:
    best: tuple[float, dict] | None = None
    generic = clean_author(author) in GENERIC_AUTHORS
    for candidate in candidates:
        candidate_title = str(candidate.get("title") or "")
        candidate_author = str(candidate.get("author_name") or candidate_title)
        if not candidate.get("pic") or not candidate_title:
            continue
        a, b = normalized(title), normalized(candidate_title)
        contained = bool(a and b and a in b)
        if contained and len(a) == 1:
            ratio = max(title_ratio(title, candidate_title), 0.62)
        elif contained and len(a) >= 2:
            ratio = max(title_ratio(title, candidate_title), 0.82)
        else:
            ratio = title_ratio(title, candidate_title)
        matched_author = author_matches(author, candidate_author)
        if ratio < 0.56 and not matched_author:
            continue
        if not matched_author and not generic and ratio < 0.78:
            continue
        if matched_author and ratio < 0.36:
            continue
        score = ratio * 100 + (60 if matched_author else 0)
        if normalized(title) == normalized(candidate_title):
            score += 12
        elif contained:
            score += 8
            if b.startswith(a):
                score += 5
        if best is None or score > best[0]:
            best = (score, candidate)
    return best[1] if best else None


def load_manifest(path: Path) -> dict[str, dict[str, str]]:
    if not path.exists():
        return {}
    with path.open(encoding="utf-8", newline="") as source:
        return {
            row["id"]: row
            for row in csv.DictReader(source, delimiter="\t")
            if row.get("id") and row.get("cover_file")
        }


def write_manifest(path: Path, rows: dict[str, dict[str, str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as target:
        writer = csv.DictWriter(target, fieldnames=MANIFEST_FIELDS, delimiter="\t")
        writer.writeheader()
        for book_id in sorted(rows):
            writer.writerow({field: rows[book_id].get(field, "") for field in MANIFEST_FIELDS})


class DoubanClient:
    def __init__(self, client: httpx.AsyncClient, interval: float):
        self.client = client
        self.interval = interval
        self._lock = asyncio.Lock()
        self._next_request = 0.0

    async def wait(self) -> None:
        async with self._lock:
            loop = asyncio.get_running_loop()
            delay = self._next_request - loop.time()
            if delay > 0:
                await asyncio.sleep(delay)
            self._next_request = loop.time() + self.interval

    async def suggest(self, query: str) -> list[dict]:
        for attempt in range(3):
            await self.wait()
            response = await self.client.get(
                SUGGEST_URL,
                params={"q": query},
                headers={
                    "Accept": "application/json,text/plain,*/*",
                    "Referer": "https://book.douban.com/",
                },
            )
            if response.status_code == 404:
                return []
            if response.status_code in {403, 418, 429, 503}:
                await asyncio.sleep(1.5 * (attempt + 1))
                continue
            response.raise_for_status()
            try:
                data = response.json()
            except json.JSONDecodeError:
                return []
            return data if isinstance(data, list) else []
        return []

    async def search(self, query: str) -> list[dict]:
        for attempt in range(3):
            await self.wait()
            response = await self.client.get(
                SEARCH_URL,
                params={"search_text": query, "cat": "1001"},
                headers={
                    "Accept": "text/html,application/xhtml+xml",
                    "Referer": "https://book.douban.com/",
                },
            )
            if response.status_code == 404:
                return []
            if response.status_code in {403, 418, 429, 503}:
                await asyncio.sleep(3 * (attempt + 1))
                continue
            response.raise_for_status()
            marker = "window.__DATA__ = "
            start = response.text.find(marker)
            if start < 0:
                continue
            end = response.text.find("</script>", start)
            payload = response.text[start + len(marker):end].strip()
            if payload.endswith(";"):
                payload = payload[:-1]
            try:
                data = json.loads(payload)
            except json.JSONDecodeError:
                continue
            if "访问太频繁" in str(data.get("error_info") or ""):
                await asyncio.sleep(5 * (attempt + 1))
                continue
            return [
                {
                    "id": item.get("id"),
                    "url": item.get("url"),
                    "pic": item.get("cover_url"),
                    "title": item.get("title"),
                    "author_name": item.get("abstract"),
                    "year": re.search(r"\b(?:19|20)\d{2}\b", str(item.get("abstract") or "")).group(0)
                    if re.search(r"\b(?:19|20)\d{2}\b", str(item.get("abstract") or ""))
                    else "",
                }
                for item in data.get("items", [])
                if item.get("tpl_name") == "search_subject"
                and item.get("cover_url")
                and not str(item.get("cover_url")).endswith("book-default-lpic.gif")
            ]
        return []

    async def download(self, url: str) -> tuple[bytes, str]:
        for attempt in range(3):
            await self.wait()
            response = await self.client.get(
                url,
                headers={
                    "Accept": "image/avif,image/webp,image/apng,image/*,*/*;q=0.8",
                    "Referer": "https://book.douban.com/",
                },
            )
            if response.status_code in {403, 418, 429, 503}:
                await asyncio.sleep(1.5 * (attempt + 1))
                continue
            response.raise_for_status()
            content_type = response.headers.get("content-type", "").split(";")[0].lower()
            if not content_type.startswith("image/") or len(response.content) < 1000:
                raise ValueError("返回内容不是有效图片")
            extension = {
                "image/jpeg": ".jpg",
                "image/png": ".png",
                "image/webp": ".webp",
            }.get(content_type, ".jpg")
            return response.content, extension
        raise ValueError("封面下载被来源站点限制")

    async def dangdang(self, query: str) -> list[dict]:
        encoded = quote(query.encode("gb18030", errors="ignore"))
        for attempt in range(3):
            await self.wait()
            response = await self.client.get(
                f"{DANGDANG_SEARCH_URL}?key={encoded}",
                headers={
                    "Accept": "text/html,application/xhtml+xml",
                    "Referer": "https://www.dangdang.com/",
                },
            )
            if response.status_code == 404:
                return []
            if response.status_code in {403, 418, 429, 503}:
                await asyncio.sleep(1.5 * (attempt + 1))
                continue
            response.raise_for_status()
            text = response.content.decode("gb18030", errors="ignore")
            candidates: list[dict] = []
            for card in re.findall(
                r'<li[^>]+id=["\']p(\d+)["\'][^>]*>(.*?)</li>',
                text,
                re.S,
            ):
                product_id, body = card
                image_match = re.search(
                    r'<img[^>]+(?:data-original|src)=[\'"]([^\'"]+)[\'"][^>]*>',
                    body,
                    re.I,
                )
                if not image_match:
                    continue
                image = image_match.group(1)
                if not image.startswith("//") and not image.startswith("http"):
                    continue
                if image.startswith("//"):
                    image = f"https:{image}"
                title_match = re.search(r'<a[^>]+title=["\']([^"\']+)["\']', body, re.S)
                author_match = re.search(
                    r'name=["\']itemlist-author["\'][^>]*title=["\']([^"\']+)["\']',
                    body,
                    re.S,
                )
                if not title_match:
                    continue
                candidates.append({
                    "id": product_id,
                    "url": f"https://product.dangdang.com/{product_id}.html",
                    "pic": image,
                    "title": html_unescape(title_match.group(1)).strip(),
                    "author_name": html_unescape(author_match.group(1)).strip() if author_match else "",
                    "year": "",
                })
            return candidates
        return []


def html_unescape(value: str) -> str:
    import html

    return html.unescape(value)


async def resolve_one(
    source: DoubanClient,
    book,
    cover_dir: Path,
) -> dict[str, str] | None:
    override = COVER_OVERRIDES.get(book.id)
    if override:
        image, extension = await source.download(override["pic"])
        cover_file = f"{book.id}{extension}"
        (cover_dir / cover_file).write_bytes(image)
        return {
            "id": book.id,
            "cover_file": cover_file,
            "subject_id": "",
            "source_url": override["url"],
            "year": "",
            "title": book.title,
            "author": book.author,
            "category": book.interest_tags[0],
            "source": "当当网",
        }
    for query in (f"{book.title} {clean_author(book.author)}", book.title):
        candidates = await source.dangdang(query)
        candidate = choose_candidate(book.title, book.author, candidates)
        if candidate is None:
            continue
        try:
            image, extension = await source.download(str(candidate["pic"]))
        except (httpx.HTTPError, ValueError):
            continue
        cover_file = f"{book.id}{extension}"
        (cover_dir / cover_file).write_bytes(image)
        return {
            "id": book.id,
            "cover_file": cover_file,
            "subject_id": str(candidate.get("id") or ""),
            "source_url": str(candidate.get("url") or ""),
            "year": str(candidate.get("year") or ""),
            "title": book.title,
            "author": book.author,
            "category": book.interest_tags[0],
            "source": "当当网",
        }
    queries = [book.title]
    main_title = re.split(r"[：:]", book.title, maxsplit=1)[0].strip()
    if main_title and main_title != book.title:
        queries.append(main_title)
    for query in queries:
        candidates = await source.suggest(query)
        candidate = choose_candidate(book.title, book.author, candidates)
        if candidate is None:
            continue
        image, extension = await source.download(str(candidate["pic"]))
        cover_file = f"{book.id}{extension}"
        (cover_dir / cover_file).write_bytes(image)
        return {
            "id": book.id,
            "cover_file": cover_file,
            "subject_id": str(candidate.get("id") or ""),
            "source_url": str(candidate.get("url") or ""),
            "year": str(candidate.get("year") or ""),
            "title": book.title,
            "author": book.author,
            "category": book.interest_tags[0],
            "source": "豆瓣读书",
        }
    for query in (f"{book.title} {clean_author(book.author)}", book.title):
        candidates = await source.search(query)
        candidate = choose_candidate(book.title, book.author, candidates)
        if candidate is None:
            continue
        image, extension = await source.download(str(candidate["pic"]))
        cover_file = f"{book.id}{extension}"
        (cover_dir / cover_file).write_bytes(image)
        return {
            "id": book.id,
            "cover_file": cover_file,
            "subject_id": str(candidate.get("id") or ""),
            "source_url": str(candidate.get("url") or ""),
            "year": str(candidate.get("year") or ""),
            "title": book.title,
            "author": book.author,
            "category": book.interest_tags[0],
            "source": "豆瓣读书",
        }
    return None


async def run(args) -> None:
    manifest_path = args.manifest.resolve()
    cover_dir = args.covers_dir.resolve()
    cover_dir.mkdir(parents=True, exist_ok=True)
    manifest = load_manifest(manifest_path)
    books = [
        book for book in CATALOG
        if book.id not in EDITIONS
        and (not args.ids or book.id in args.ids)
        and (
            args.force
            or book.id not in manifest
            or not (cover_dir / manifest[book.id]["cover_file"]).exists()
        )
    ]
    if args.limit:
        books = books[:args.limit]
    print(f"待处理 {len(books)} 本；已缓存 {len(manifest)} 本")
    if not books:
        return

    semaphore = asyncio.Semaphore(args.concurrency)
    failures: list[tuple[str, str]] = []
    async with httpx.AsyncClient(
        timeout=httpx.Timeout(args.timeout, connect=5),
        follow_redirects=True,
        trust_env=args.use_env_proxy,
        headers={"User-Agent": USER_AGENT},
    ) as client:
        source = DoubanClient(client, args.interval)

        async def worker(book):
            async with semaphore:
                try:
                    return await resolve_one(source, book, cover_dir)
                except (httpx.HTTPError, ValueError, TypeError) as error:
                    failures.append((book.id, str(error)))
                    return None

        tasks = [asyncio.create_task(worker(book)) for book in books]
        for index, task in enumerate(asyncio.as_completed(tasks), 1):
            row = await task
            if row:
                manifest[row["id"]] = row
            if index % 25 == 0 or index == len(books):
                write_manifest(manifest_path, manifest)
                print(
                    f"进度 {index}/{len(books)}，成功 {len(manifest)}，"
                    f"失败 {len(failures)}"
                )

    write_manifest(manifest_path, manifest)
    print(f"完成：封面清单 {len(manifest)} 本，失败 {len(failures)} 本")
    if failures:
        failure_path = manifest_path.with_suffix(".failed.txt")
        failure_path.write_text(
            "\n".join(f"{book_id}\t{error}" for book_id, error in failures),
            encoding="utf-8",
        )
        print(f"失败明细：{failure_path}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--ids", nargs="*", default=[])
    parser.add_argument("--concurrency", type=int, default=6)
    parser.add_argument("--interval", type=float, default=0.08)
    parser.add_argument("--timeout", type=float, default=12)
    parser.add_argument("--use-env-proxy", action="store_true")
    parser.add_argument(
        "--manifest",
        type=Path,
        default=Path("app/data/cover_manifest.tsv"),
    )
    parser.add_argument(
        "--covers-dir",
        type=Path,
        default=Path("app/static/covers/online"),
    )
    asyncio.run(run(parser.parse_args()))


if __name__ == "__main__":
    main()
