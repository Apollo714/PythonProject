"""One identified simplified Chinese edition for each recommended title."""

from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class Edition:
    isbn: str
    publisher: str
    publication: str
    translator: str
    catalog_id: int

    def public(self) -> dict:
        edition = asdict(self)
        edition.pop("catalog_id")
        edition["cover_url"] = f"/assets/covers/{self.isbn}.jpg"
        edition["catalog_url"] = f"https://book.douban.com/subject/{self.catalog_id}/"
        return edition


EDITIONS = {
    "thinking-fast-and-slow": Edition("9787508633558", "中信出版社", "2012 年 7 月", "胡晓姣、李爱民、何梦莹", 10785583),
    "atomic-habits": Edition("9787559632265", "北京联合出版公司", "2019 年 7 月", "迩东晨", 34326931),
    "nonviolent-communication": Edition("9787508051000", "华夏出版社", "2009 年 1 月", "阮胤华", 3533221),
    "how-to-read-a-book": Edition("9787100040945", "商务印书馆", "2004 年", "郝明义、朱衣", 1013208),
    "deep-work": Edition("9787210093213", "江西人民出版社", "2017 年 7 月", "宋伟", 27056409),
    "the-art-of-thinking-clearly": Edition("9787508637679", "中信出版社", "2013 年 1 月", "朱刘华", 20492550),
    "maybe-you-should-talk-to-someone": Edition("9787553522838", "上海文化出版社", "2021 年 7 月", "张含笑", 35481512),
    "finite-and-infinite-games": Edition("9787121364259", "电子工业出版社", "2019 年 5 月", "马小悟、余倩", 33438841),
}
