"""Curated reading list and feedback based ordering."""

from collections import Counter
import csv
from dataclasses import asdict, dataclass
import json
from pathlib import Path
from sqlite3 import Connection
from typing import Literal
from urllib.parse import urlencode

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field, StrictBool

from app.book_editions import EDITIONS
from app.db import connect


@dataclass(frozen=True)
class Book:
    id: str
    title: str
    author: str
    theme: str
    interest_tags: tuple[str, ...]
    description: str
    prompt: str


LEGACY_CATALOG = (
    Book("thinking-fast-and-slow", "思考，快与慢", "丹尼尔·卡尼曼", "思考与决策",
         ("psychology", "philosophy", "self_improvement"),
         "用直觉和审慎思考两种方式，理解我们为什么会在判断中犯错。",
         "回顾一个最近的决定：当时最先跳出来的判断是什么？"),
    Book("atomic-habits", "掌控习惯", "詹姆斯·克利尔", "习惯与专注",
         ("self_improvement", "career", "psychology"),
         "从足够小的步骤开始，重新设计让一种习惯更容易发生的环境。",
         "选一个你想坚持的习惯，把第一步缩小到两分钟内。"),
    Book("nonviolent-communication", "非暴力沟通", "马歇尔·卢森堡", "沟通与关系",
         ("psychology", "communication", "sociology", "family_education"),
         "练习区分观察和评价，找出情绪背后的需要，再说清自己的请求。",
         "挑一次有分歧的对话，试着把一句评价改写成具体观察。"),
    Book("how-to-read-a-book", "如何阅读一本书", "莫提默·J. 艾德勒、查尔斯·范多伦", "阅读与视野",
         ("reference", "self_improvement", "philosophy"),
         "从翻阅一本书的结构，到把不同书放在同一个问题下对照阅读。",
         "带着一个具体问题翻目录，找出最值得先读的章节。"),
    Book("deep-work", "深度工作", "卡尔·纽波特", "习惯与专注",
         ("self_improvement", "career", "computer_science"),
         "从时间和环境入手，为需要持续注意力的任务留出空间。",
         "选一项容易被打断的工作，为它安排一段不看消息的时间。"),
    Book("the-art-of-thinking-clearly", "清醒思考的艺术", "罗尔夫·多贝里", "思考与决策",
         ("psychology", "philosophy", "self_improvement"),
         "通过日常例子认识常见思维偏差，重新审视那些看似理所当然的判断。",
         "记录一条自己很想相信的结论，再写一个可能推翻它的例子。"),
    Book("maybe-you-should-talk-to-someone", "也许你该找个人聊聊", "洛莉·戈特利布", "沟通与关系",
         ("psychology", "documentary", "biography", "communication"),
         "从心理咨询师和来访者的故事中思考改变、关系和面对失去的方式。",
         "哪一个故事让你重新理解了自己或身边人？"),
    Book("finite-and-infinite-games", "有限与无限的游戏", "詹姆斯·卡斯", "阅读与视野",
         ("philosophy", "sociology", "political_science", "anthropology"),
         "区分为了赢而参与的游戏，和为了让游戏继续而参与的游戏。",
         "想一件你长期投入的事：什么样的规则能让它继续下去？"),
)
LIKE_WEIGHT = 3
SAVE_WEIGHT = 2
INTEREST_WEIGHT = 5
INTEREST_GROUPS = (
    {
        "id": "humanities",
        "title": "人文社科类",
        "options": (
            {"id": "history", "title": "历史", "themes": ("阅读与视野",)},
            {"id": "philosophy", "title": "哲学", "themes": ("思考与决策", "阅读与视野")},
            {"id": "sociology", "title": "社会学", "themes": ("沟通与关系", "思考与决策")},
            {"id": "political_science", "title": "政治学", "themes": ("思考与决策", "阅读与视野")},
            {"id": "law", "title": "法学", "themes": ("思考与决策",)},
            {"id": "economics", "title": "经济学", "themes": ("思考与决策",)},
            {"id": "psychology", "title": "心理学", "themes": ("沟通与关系", "思考与决策")},
            {"id": "anthropology", "title": "人类学", "themes": ("阅读与视野", "沟通与关系")},
            {"id": "communication", "title": "传播学", "themes": ("沟通与关系",)},
            {"id": "linguistics", "title": "语言学", "themes": ("阅读与视野", "沟通与关系")},
        ),
    },
    {
        "id": "arts",
        "title": "文学艺术类",
        "options": (
            {"id": "chinese_literature", "title": "中国文学", "themes": ("阅读与视野", "沟通与关系")},
            {"id": "foreign_literature", "title": "外国文学", "themes": ("阅读与视野", "沟通与关系")},
            {"id": "poetry", "title": "诗歌", "themes": ("阅读与视野",)},
            {"id": "prose", "title": "散文", "themes": ("阅读与视野", "沟通与关系")},
            {"id": "fiction", "title": "小说", "themes": ("阅读与视野", "沟通与关系")},
            {"id": "drama", "title": "戏剧", "themes": ("阅读与视野", "沟通与关系")},
            {"id": "painting", "title": "绘画", "themes": ("阅读与视野",)},
            {"id": "music", "title": "音乐", "themes": ("阅读与视野",)},
            {"id": "photography", "title": "摄影", "themes": ("阅读与视野",)},
            {"id": "art_history", "title": "艺术史", "themes": ("阅读与视野",)},
        ),
    },
    {
        "id": "science",
        "title": "自然科学与技术",
        "options": (
            {"id": "mathematics", "title": "数学", "themes": ("阅读与视野",)},
            {"id": "physics", "title": "物理", "themes": ("阅读与视野",)},
            {"id": "chemistry", "title": "化学", "themes": ("阅读与视野",)},
            {"id": "biology", "title": "生物", "themes": ("阅读与视野",)},
            {"id": "astronomy", "title": "天文学", "themes": ("阅读与视野",)},
            {"id": "computer_science", "title": "计算机", "themes": ("阅读与视野", "习惯与专注")},
            {"id": "engineering", "title": "工程技术", "themes": ("阅读与视野", "习惯与专注")},
            {"id": "medicine", "title": "医学", "themes": ("阅读与视野",)},
            {"id": "environmental_science", "title": "环境科学", "themes": ("阅读与视野",)},
        ),
    },
    {
        "id": "growth",
        "title": "通俗读物 & 成长",
        "options": (
            {"id": "self_improvement", "title": "自我提升", "themes": ("习惯与专注", "思考与决策")},
            {"id": "career", "title": "职场", "themes": ("习惯与专注",)},
            {"id": "personal_finance", "title": "理财", "themes": ("思考与决策",)},
            {"id": "biography", "title": "传记", "themes": ("阅读与视野",)},
            {"id": "documentary", "title": "纪实", "themes": ("阅读与视野", "沟通与关系")},
            {"id": "popular_science", "title": "科普", "themes": ("阅读与视野",)},
            {"id": "family_education", "title": "家庭教育", "themes": ("沟通与关系", "习惯与专注")},
        ),
    },
    {
        "id": "leisure",
        "title": "休闲虚构类",
        "options": (
            {"id": "science_fiction", "title": "科幻", "themes": ("阅读与视野",)},
            {"id": "fantasy", "title": "奇幻", "themes": ("阅读与视野",)},
            {"id": "mystery", "title": "悬疑推理", "themes": ("阅读与视野", "思考与决策")},
            {"id": "horror", "title": "恐怖", "themes": ("阅读与视野",)},
            {"id": "romance", "title": "言情", "themes": ("阅读与视野", "沟通与关系")},
            {"id": "wuxia", "title": "武侠", "themes": ("阅读与视野",)},
            {"id": "adventure", "title": "冒险", "themes": ("阅读与视野",)},
            {"id": "light_novel", "title": "轻小说", "themes": ("阅读与视野",)},
        ),
    },
    {
        "id": "other",
        "title": "其他",
        "options": (
            {"id": "classics", "title": "古籍", "themes": ("阅读与视野",)},
            {"id": "reference", "title": "工具书", "themes": ("思考与决策",)},
            {"id": "art_album", "title": "画册", "themes": ("阅读与视野",)},
            {"id": "journals", "title": "期刊论文集", "themes": ("阅读与视野", "思考与决策")},
        ),
    },
)
INTEREST_OPTIONS = {
    option["id"]: {
        **option,
        "theme": option["themes"][0],
        "group": group["id"],
        "group_title": group["title"],
    }
    for group in INTEREST_GROUPS
    for option in group["options"]
}

CATALOG_DIR = Path(__file__).parent / "data"

CATEGORY_KEYWORDS: dict[str, tuple[str, ...]] = {
    "history": (
        "历史", "朝代", "帝国", "战争", "革命", "古代", "文明史", "考古",
        "近代史", "王朝", "史料", "世界史", "history", "dynasty", "revolution",
    ),
    "philosophy": (
        "哲学", "存在", "本体", "认识论", "伦理", "道德", "现象学", "形而上学",
        "正义", "自由意志", "思想史", "philosophy", "ethics", "metaphysics",
    ),
    "sociology": (
        "社会学", "社会结构", "阶层", "阶级", "社会变迁", "群体", "日常互动",
        "性别", "社会理论", "城市化", "sociology", "inequality",
    ),
    "political_science": (
        "政治", "国家", "民主", "专制", "宪政", "政党", "选举", "权力", "治理",
        "国际关系", "意识形态", "政治哲学", "politics", "democracy", "state",
    ),
    "law": (
        "法律", "法学", "刑法", "民法", "宪法", "司法", "法院", "合同", "权利",
        "义务", "判例", "法治", "law", "constitution", "justice",
    ),
    "economics": (
        "经济", "市场", "价格", "货币", "金融", "投资", "贸易", "资本", "财政",
        "税收", "产业", "宏观", "微观", "economics", "inflation", "trade",
    ),
    "psychology": (
        "心理", "情绪", "认知", "人格", "焦虑", "抑郁", "动机", "潜意识",
        "精神分析", "记忆", "行为", "实验心理", "psychology", "therapy",
    ),
    "anthropology": (
        "人类学", "民族", "田野", "部落", "仪式", "亲属", "文化模式", "神话",
        "族群", "迁徙", "anthropology", "ethnography", "ritual",
    ),
    "communication": (
        "传播", "媒介", "媒体", "舆论", "新闻", "公关", "广告", "话语",
        "网络社会", "信息环境", "communication", "media", "journalism",
    ),
    "linguistics": (
        "语言", "语言学", "语法", "句法", "语义", "音韵", "文字", "词汇",
        "方言", "翻译", "汉语", "linguistics", "grammar", "syntax",
    ),
    "chinese_literature": (
        "中国文学", "鲁迅", "红楼梦", "三国", "水浒", "西游", "巴金", "老舍",
        "莫言", "余华", "张爱玲", "现当代文学", "中国小说",
    ),
    "foreign_literature": (
        "外国文学", "世界文学", "经典名著", "托尔斯泰", "陀思妥耶夫斯基",
        "莎士比亚", "马尔克斯", "卡夫卡", "雨果", "海明威", "世界小说",
    ),
    "poetry": (
        "诗歌", "诗词", "诗人", "韵律", "意象", "抒情", "唐诗", "宋词", "楚辞",
        "十四行", "poetry", "poem", "verse",
    ),
    "prose": (
        "散文", "随笔", "杂文", "游记", "日记", "书信", "家书", "杂感",
        "essay", "memoir",
    ),
    "fiction": (
        "小说", "长篇小说", "短篇小说", "虚构", "情节", "叙事", "文学奖",
        "fiction", "novel", "novella",
    ),
    "drama": (
        "戏剧", "话剧", "舞台", "剧本", "悲剧", "喜剧", "戏曲", "歌剧",
        "drama", "theatre", "play",
    ),
    "painting": (
        "绘画", "画家", "油画", "水彩", "素描", "构图", "色彩", "画论",
        "视觉艺术", "笔墨", "painting", "painter",
    ),
    "music": (
        "音乐", "作曲", "演奏", "钢琴", "交响", "声乐", "乐理", "旋律",
        "乐队", "歌手", "music", "composer", "symphony",
    ),
    "photography": (
        "摄影", "相机", "镜头", "光圈", "快门", "影像", "照片", "摄影师",
        "纪实摄影", "photography", "camera",
    ),
    "art_history": (
        "艺术史", "美术史", "艺术风格", "现代艺术", "古典艺术", "文艺复兴",
        "艺术批评", "艺术理论", "美术馆", "art history",
    ),
    "mathematics": (
        "数学", "代数", "几何", "微积分", "概率", "统计", "数论", "方程",
        "证明", "函数", "拓扑", "mathematics", "algebra", "geometry",
    ),
    "physics": (
        "物理", "量子", "力学", "电磁", "热力学", "相对论", "粒子", "场论",
        "光学", "physics", "quantum", "relativity",
    ),
    "chemistry": (
        "化学", "分子", "原子", "元素", "有机", "无机", "分析化学", "催化",
        "化学反应", "chemistry", "molecule", "catalyst",
    ),
    "biology": (
        "生物", "细胞", "基因", "遗传", "进化", "生态", "动物", "植物",
        "微生物", "生理", "biology", "genetics", "evolution",
    ),
    "astronomy": (
        "天文", "宇宙", "星系", "恒星", "行星", "黑洞", "望远镜", "太阳系",
        "引力波", "天体", "astronomy", "galaxy", "planet",
    ),
    "computer_science": (
        "编程", "程序", "代码", "算法", "计算机", "软件", "数据库", "网络",
        "操作系统", "人工智能", "机器学习", "深度学习", "programming", "algorithm",
    ),
    "engineering": (
        "工程", "机械", "电路", "电子", "建筑", "土木", "控制论", "热力",
        "流体", "结构力学", "制造", "engineering", "circuit", "manufacturing",
    ),
    "medicine": (
        "医学", "医生", "疾病", "诊断", "治疗", "药物", "临床", "解剖",
        "病理", "癌症", "健康", "medicine", "clinical", "patient",
    ),
    "environmental_science": (
        "环境", "气候", "生态危机", "污染", "可持续发展", "碳中和", "环保",
        "生物多样性", "自然灾害", "温室气体", "climate", "pollution",
    ),
    "self_improvement": (
        "成长", "习惯", "自律", "效率", "时间管理", "专注", "拖延", "整理",
        "正念", "目标", "复盘", "自我提升", "productivity", "habit",
    ),
    "career": (
        "职场", "职业", "领导力", "创业", "团队", "面试", "晋升", "绩效",
        "组织管理", "career", "leadership", "management",
    ),
    "personal_finance": (
        "理财", "股票", "基金", "财富", "资产", "储蓄", "养老金", "保险",
        "财务自由", "复利", "personal finance", "portfolio", "budget",
    ),
    "biography": (
        "传记", "自传", "生平", "回忆录", "人物传记", "科学家", "政治家",
        "企业家", "艺术家", "biography", "memoir", "autobiography",
    ),
    "documentary": (
        "纪实", "调查", "采访", "报道", "非虚构", "口述史", "新闻调查",
        "田野调查", "documentary", "reportage",
    ),
    "popular_science": (
        "科普", "科学史", "科学方法", "科学革命", "技术史", "科学哲学",
        "复杂系统", "科学思维", "popular science", "science history",
    ),
    "family_education": (
        "育儿", "亲子", "儿童", "父母", "孩子", "家庭", "教养", "童年",
        "蒙台梭利", "依恋", "家庭教育", "parenting", "child",
    ),
    "science_fiction": (
        "科幻", "未来", "太空", "星际", "机器人", "时空", "外星", "赛博",
        "反乌托邦", "science fiction", "sci-fi", "space",
    ),
    "fantasy": (
        "奇幻", "魔法", "精灵", "巫师", "异世界", "史诗", "王国", "巨龙",
        "fantasy", "magic", "dragon",
    ),
    "mystery": (
        "推理", "侦探", "谋杀", "凶手", "案件", "悬疑", "密室", "犯罪",
        "线索", "破案", "mystery", "detective", "crime",
    ),
    "horror": (
        "恐怖", "怪物", "惊悚", "灵异", "阴森", "噩梦", "克苏鲁", "吸血鬼",
        "幽灵", "horror", "ghost", "vampire",
    ),
    "romance": (
        "爱情", "恋爱", "婚姻", "恋人", "重逢", "暗恋", "言情", "情书",
        "romance", "love story",
    ),
    "wuxia": (
        "武侠", "江湖", "侠客", "剑客", "掌门", "武林", "秘籍", "镖局",
        "少林", "峨眉", "古龙", "金庸",
    ),
    "adventure": (
        "冒险", "探险", "海岛", "航海", "荒岛", "寻宝", "旅程", "远航",
        "登山", "极地", "沙漠", "adventure", "expedition",
    ),
    "light_novel": (
        "轻小说", "学园", "少女", "少年", "魔法少女", "动漫", "二次元",
        "转生", "日系", "light novel",
    ),
    "classics": (
        "古籍", "经典", "论语", "道德经", "先秦", "经史子集", "古籍整理",
        "注疏", "国学", "儒学", "道家",
    ),
    "reference": (
        "词典", "字典", "百科全书", "年鉴", "手册", "地图集", "目录",
        "文献", "检索", "工具书", "资料", "encyclopedia", "dictionary",
    ),
    "art_album": (
        "画册", "作品集", "图集", "藏品", "博物馆", "艺术全集", "手稿",
        "壁画", "艺术展", "art book",
    ),
    "journals": (
        "论文集", "期刊", "学报", "会议论文", "研究报告", "学术集刊",
        "论文", "文献综述", "研究方法", "学术规范", "journal", "essay collection",
    ),
}


def _title_key(title: str) -> str:
    return "".join(title.split()).casefold()


def _extended_catalog() -> tuple[Book, ...]:
    books: list[Book] = []
    seen_titles = {_title_key(book.title) for book in LEGACY_CATALOG}
    category_counts: Counter[str] = Counter()
    for path in sorted(CATALOG_DIR.glob("catalog_*.tsv")):
        with path.open(encoding="utf-8", newline="") as source:
            for row in csv.DictReader(source, delimiter="\t"):
                category = (row.get("category") or "").strip()
                title = (row.get("title") or "").strip()
                author = (row.get("author") or "").strip()
                if category not in INTEREST_OPTIONS:
                    raise ValueError(f"{path.name} 包含未知类别：{category}")
                if not title or not author:
                    raise ValueError(f"{path.name} 包含空书名或作者")
                title_key = _title_key(title)
                if title_key in seen_titles:
                    continue
                seen_titles.add(title_key)
                category_counts[category] += 1
                option = INTEREST_OPTIONS[category]
                books.append(Book(
                    id=f"{category}-{category_counts[category]:03d}",
                    title=title,
                    author=author,
                    theme=option["theme"],
                    interest_tags=(category,),
                    description=(
                        f"《{title}》属于「{option['title']}」方向，"
                        "可与同主题作品对照阅读并建立自己的问题清单。"
                    ),
                    prompt=f"围绕「{option['title']}」，这本书能补充你的哪一条已有认识？",
                ))
    return tuple(books)


CATALOG = LEGACY_CATALOG + _extended_catalog()
BOOK_IDS = {book.id for book in CATALOG}
BOOK_BY_ID = {book.id: book for book in CATALOG}
COVER_MANIFEST_PATH = CATALOG_DIR / "cover_manifest.tsv"


def _load_cover_manifest() -> dict[str, dict[str, str]]:
    if not COVER_MANIFEST_PATH.exists():
        return {}
    with COVER_MANIFEST_PATH.open(encoding="utf-8", newline="") as source:
        return {
            row["id"]: row
            for row in csv.DictReader(source, delimiter="\t")
            if row.get("id") and row.get("cover_file")
        }


COVER_MANIFEST = _load_cover_manifest()

LEGACY_INTERESTS = {
    "decisions": ("philosophy", "psychology"),
    "habits": ("self_improvement", "career"),
    "relationships": ("psychology", "communication"),
    "perspectives": ("history", "chinese_literature"),
}

router = APIRouter(prefix="/api/recommendations", tags=["recommendations"])


class PreferencePatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reaction: Literal["neutral", "liked", "dismissed"] | None = None
    saved: StrictBool | None = None


class InterestSelection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    interests: list[str] = Field(max_length=len(INTEREST_OPTIONS))


def read_interests(db: Connection) -> list[str] | None:
    row = db.execute("SELECT interests FROM recommendation_profile WHERE id = 1").fetchone()
    return json.loads(row["interests"]) if row else None


def normalize_interests(interests: list[str]) -> list[str]:
    normalized: list[str] = []
    for interest in interests:
        candidates = LEGACY_INTERESTS.get(interest, (interest,))
        for candidate in candidates:
            if candidate in INTEREST_OPTIONS and candidate not in normalized:
                normalized.append(candidate)
    return normalized


def _compact(value: str) -> str:
    return "".join(char for char in value.casefold() if char.isalnum())


def _category_hits(text: str) -> Counter[str]:
    folded = text.casefold()
    hits: Counter[str] = Counter()
    for category, option in INTEREST_OPTIONS.items():
        signals = (option["title"], *CATEGORY_KEYWORDS.get(category, ()))
        matched = {
            signal.casefold()
            for signal in signals
            if signal and signal.casefold() in folded
        }
        if matched:
            hits[category] += min(len(matched), 4)
    return hits


def _personalization_signals(
    db: Connection,
    preferences: dict[str, tuple[str, bool]] | None = None,
    selected: list[str] | None = None,
) -> dict:
    preferences = preferences if preferences is not None else {
        row["book_id"]: (row["reaction"], bool(row["saved"]))
        for row in db.execute("SELECT book_id, reaction, saved FROM recommendation_preferences")
    }
    selected = selected if selected is not None else normalize_interests(read_interests(db) or [])
    category_weights: Counter[str] = Counter()
    creator_counts: Counter[str] = Counter()
    profile_parts: list[str] = []
    card_count = 0
    imported_count = 0
    question_count = 0

    cards = db.execute("""
        SELECT sources.title, sources.creator, cards.excerpt, cards.reflection
        FROM cards JOIN sources ON sources.id = cards.source_id
        ORDER BY cards.id DESC LIMIT 80
    """).fetchall()
    for row in cards:
        card_count += 1
        creator = str(row["creator"] or "").strip()
        text = " ".join((
            str(row["title"] or ""),
            creator,
            str(row["excerpt"] or "")[:1800],
            str(row["reflection"] or "")[:1800],
        ))
        profile_parts.append(text)
        if creator:
            creator_counts[creator] += 1
        for category, hits in _category_hits(text).items():
            category_weights[category] += hits * 2

    imported = db.execute("""
        SELECT sources.title, sources.creator, imported_books.filename
        FROM imported_books JOIN sources ON sources.id = imported_books.source_id
        ORDER BY imported_books.id DESC LIMIT 60
    """).fetchall()
    for row in imported:
        imported_count += 1
        creator = str(row["creator"] or "").strip()
        text = f"{row['title'] or ''} {creator} {row['filename'] or ''}"
        profile_parts.append(text)
        if creator:
            creator_counts[creator] += 1
        for category, hits in _category_hits(text).items():
            category_weights[category] += hits * 2

    questions = db.execute("""
        SELECT question FROM agent_runs ORDER BY id DESC LIMIT 24
    """).fetchall()
    for row in questions:
        question_count += 1
        text = str(row["question"] or "")
        profile_parts.append(text)
        for category, hits in _category_hits(text).items():
            category_weights[category] += hits

    category_order = {key: index for index, key in enumerate(INTEREST_OPTIONS)}
    inferred = sorted(
        ((category, weight) for category, weight in category_weights.items() if weight > 0),
        key=lambda item: (-item[1], category_order[item[0]]),
    )
    feedback_count = sum(
        1 for reaction, saved in preferences.values()
        if reaction != "neutral" or saved
    )
    reading_count = card_count + imported_count
    if reading_count and question_count:
        signal_source = "阅读记录与近期提问"
    elif reading_count:
        signal_source = "阅读记录"
    elif question_count:
        signal_source = "近期提问"
    else:
        signal_source = ""
    return {
        "selected": selected,
        "inferred": inferred,
        "inferred_map": dict(inferred),
        "creator_counts": creator_counts,
        "profile_text": "\n".join(profile_parts)[:80000],
        "card_count": card_count,
        "imported_count": imported_count,
        "question_count": question_count,
        "feedback_count": feedback_count,
        "signal_source": signal_source,
    }


def _personalization_public(signals: dict) -> dict:
    inferred = [
        {
            "id": category,
            "label": INTEREST_OPTIONS[category]["title"],
            "weight": weight,
        }
        for category, weight in signals["inferred"][:6]
    ]
    summary_parts: list[str] = []
    if signals["selected"]:
        summary_parts.append(f"{len(signals['selected'])} 个阅读类别")
    reading_count = signals["card_count"] + signals["imported_count"]
    if reading_count:
        summary_parts.append(f"{reading_count} 条阅读记录")
    if signals["feedback_count"]:
        summary_parts.append(f"{signals['feedback_count']} 条喜欢/收藏/隐藏反馈")
    if signals["question_count"]:
        summary_parts.append(f"{signals['question_count']} 条最近提问")
    if summary_parts:
        summary = "已结合你的 " + "、".join(summary_parts) + "，调整排序。"
    else:
        summary = "选择阅读类别，或记录卡片、收藏书籍后，书单会逐渐更贴合你。"
    return {
        "summary": summary,
        "inferred_interests": inferred,
        "card_count": signals["card_count"],
        "imported_book_count": signals["imported_count"],
        "recent_question_count": signals["question_count"],
        "feedback_count": signals["feedback_count"],
    }


def _profile(interests: list[str] | None, signals: dict | None = None) -> dict:
    selected = normalize_interests(interests or [])
    return {
        "configured": interests is not None,
        "interests": selected,
        "options": [{"id": key, **fields} for key, fields in INTEREST_OPTIONS.items()],
        "groups": INTEREST_GROUPS,
        "personalization": _personalization_public(signals) if signals else None,
    }


@router.get("/profile")
def interest_profile():
    with connect() as db:
        return _profile(read_interests(db), _personalization_signals(db))


@router.put("/profile")
def save_interests(item: InterestSelection):
    if len(item.interests) != len(set(item.interests)):
        raise HTTPException(422, "请勿重复选择同一兴趣")
    invalid = [
        interest for interest in item.interests
        if interest not in INTEREST_OPTIONS and interest not in LEGACY_INTERESTS
    ]
    if invalid:
        raise HTTPException(422, f"未知兴趣：{invalid[0]}")
    normalized = normalize_interests(item.interests)
    with connect() as db:
        db.execute("""
            INSERT INTO recommendation_profile VALUES (1, ?)
            ON CONFLICT(id) DO UPDATE SET interests = excluded.interests
        """, (json.dumps(normalized, ensure_ascii=False),))
        return _profile(normalized, _personalization_signals(db, selected=normalized))


def _public_edition(book: Book) -> dict:
    edition = EDITIONS.get(book.id)
    if edition is not None:
        return edition.public()
    cover = COVER_MANIFEST.get(book.id)
    if cover:
        year = (cover.get("year") or "").strip()
        return {
            "isbn": "",
            "publisher": "豆瓣读书收录版本",
            "publication": f"{year} 年" if year else "年份待核对",
            "translator": "",
            "cover_url": f"/assets/covers/online/{cover['cover_file']}",
            "catalog_url": cover.get("source_url") or "",
            "source_name": cover.get("source") or "豆瓣读书",
        }
    query = urlencode({"q": f"{book.title} {book.author}"})
    return {
        "isbn": "",
        "publisher": "暂无本地版本记录",
        "publication": "请通过在线书目核对",
        "translator": "",
        "cover_url": "",
        "catalog_url": f"https://openlibrary.org/search?{query}",
        "source_name": "Open Library 检索",
    }


def ordered_books(db: Connection) -> list[dict]:
    preferences = {
        row["book_id"]: (row["reaction"], bool(row["saved"]))
        for row in db.execute("SELECT book_id, reaction, saved FROM recommendation_preferences")
    }
    selected = normalize_interests(read_interests(db) or [])
    signals = _personalization_signals(db, preferences, selected)
    category_scores: Counter[str] = Counter()
    theme_scores: Counter[str] = Counter()
    author_scores: Counter[str] = Counter()
    reason_categories: Counter[str] = Counter()
    reason_themes: Counter[str] = Counter()
    direct_scores: Counter[str] = Counter()

    for index, category in enumerate(selected):
        category_scores[category] += max(24, 46 - index * 2)
    for category, weight in signals["inferred"]:
        category_scores[category] += min(32, weight * 5)

    for book_id, (reaction, saved) in preferences.items():
        book = BOOK_BY_ID.get(book_id)
        if book is None:
            continue
        primary = book.interest_tags[0]
        author_key = _compact(book.author)
        if reaction == "liked":
            direct_scores[book.id] += 36
            category_scores[primary] += 12
            theme_scores[book.theme] += 4
            author_scores[author_key] += 10
            reason_categories[primary] += 12
            reason_themes[book.theme] += 4
        elif reaction == "dismissed":
            direct_scores[book.id] -= 500
            category_scores[primary] -= 24
            theme_scores[book.theme] -= 8
            author_scores[author_key] -= 14
        if saved:
            direct_scores[book.id] += 16
            category_scores[primary] += 7
            theme_scores[book.theme] += 2
            author_scores[author_key] += 6
            reason_categories[primary] += 7
            reason_themes[book.theme] += 2

    creators = [
        (_compact(creator), count)
        for creator, count in signals["creator_counts"].items()
        if len(_compact(creator)) >= 2
    ]
    profile_compact = _compact(signals["profile_text"])
    inferred_labels = "、".join(
        INTEREST_OPTIONS[category]["title"]
        for category, _ in signals["inferred"][:3]
    )

    books = []
    for book in CATALOG:
        matched = [key for key in selected if key in book.interest_tags]
        primary_category = book.interest_tags[0]
        inferred_weight = signals["inferred_map"].get(primary_category, 0)
        author_key = _compact(book.author)
        creator_boost = 0
        for creator, count in creators:
            if creator in author_key or (len(author_key) >= 2 and author_key in creator):
                creator_boost += min(count, 3) * 8
        creator_boost = min(creator_boost, 24)
        title_key = _compact(book.title)
        title_boost = 30 if len(title_key) >= 2 and title_key in profile_compact else 0
        if not title_boost and len(author_key) >= 2 and author_key in profile_compact:
            title_boost = 12
        score = (
            sum(category_scores[tag] for tag in book.interest_tags)
            + theme_scores[book.theme]
            + author_scores[author_key]
            + direct_scores[book.id]
            + creator_boost
            + title_boost
        )
        books.append((
            score,
            inferred_weight,
            creator_boost,
            title_boost,
            book,
        ))

    ordered = sorted(books, key=lambda item: -item[0])
    result: list[dict] = []
    for score, inferred_weight, creator_boost, title_boost, book in ordered:
        reaction, saved = preferences.get(book.id, ("neutral", False))
        matched = [key for key in selected if key in book.interest_tags]
        primary_category = book.interest_tags[0]
        category = INTEREST_OPTIONS[primary_category]
        if reaction == "dismissed":
            reason = "你已将这本书标记为不感兴趣"
        elif matched:
            labels = "、".join(INTEREST_OPTIONS[key]["title"] for key in matched[:2])
            reason = f"与你选择的「{labels}」兴趣相关"
        elif title_boost:
            reason = "与你的阅读卡片、书架或近期提问中提到的书相关"
        elif creator_boost:
            reason = f"符合你的作者阅读偏好，可能想继续读{book.author}"
        elif reason_categories[primary_category] > 0:
            reason = f"符合你的「{category['title']}」阅读偏好"
        elif reason_themes[book.theme] > 0:
            reason = f"符合你的「{book.theme}」阅读偏好"
        elif inferred_weight > 0:
            reason = f"根据你的{signals['signal_source']}，可能关注「{inferred_labels}」"
        else:
            reason = f"「{book.theme}」主题精选"
        result.append({
            **asdict(book),
            "edition": _public_edition(book),
            "category": primary_category,
            "category_label": category["title"],
            "category_group": category["group_title"],
            "reaction": reaction,
            "saved": saved,
            "reason": reason,
            "personalization_score": score,
        })
    return result


@router.get("")
def list_recommendations() -> list[dict]:
    with connect() as db:
        return ordered_books(db)


@router.patch("/{book_id}")
def update_preference(book_id: str, item: PreferencePatch) -> list[dict]:
    if book_id not in BOOK_IDS:
        raise HTTPException(404, "未找到这本书")
    if item.reaction is None and item.saved is None:
        raise HTTPException(422, "请选择要修改的偏好")
    with connect() as db:
        # A partial update preserves the other choice, including on retries.
        db.execute(
            """
            INSERT INTO recommendation_preferences (book_id, reaction, saved)
            VALUES (?, COALESCE(?, 'neutral'), COALESCE(?, 0))
            ON CONFLICT (book_id) DO UPDATE SET
                reaction = COALESCE(?, reaction),
                saved = COALESCE(?, saved)
            """,
            (book_id, item.reaction, item.saved, item.reaction, item.saved),
        )
        db.execute(
            "DELETE FROM recommendation_preferences WHERE book_id = ? AND reaction = 'neutral' AND saved = 0",
            (book_id,),
        )
        return ordered_books(db)
