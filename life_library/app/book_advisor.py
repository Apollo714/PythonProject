"""Deterministic book recommendations for hobbies and reading categories."""

from __future__ import annotations

from dataclasses import dataclass

from app.recommendations import CATALOG, INTEREST_OPTIONS


@dataclass(frozen=True)
class BookIdea:
    title: str
    author: str
    reason: str


BOOK_IDEAS: dict[str, tuple[BookIdea, ...]] = {
    "history": (
        BookIdea("人类简史", "尤瓦尔·赫拉利", "用宏观线索理解人类社会如何演变。"),
        BookIdea("万历十五年", "黄仁宇", "从一个年份切入制度、人物与历史结构。"),
    ),
    "philosophy": (
        BookIdea("苏菲的世界", "乔斯坦·贾德", "用故事进入西方哲学的主要问题。"),
        BookIdea("理想国", "柏拉图", "理解正义、教育与政治秩序的经典入口。"),
    ),
    "sociology": (
        BookIdea("乡土中国", "费孝通", "从熟人社会和差序格局理解中国社会。"),
        BookIdea("社会学的想象力", "C.赖特·米尔斯", "把个人处境放到社会结构中观察。"),
    ),
    "political_science": (
        BookIdea("政治学通识", "包刚升", "系统了解国家、权力与制度的基础概念。"),
        BookIdea("论自由", "约翰·斯图亚特·密尔", "思考个人自由与社会干预的边界。"),
    ),
    "law": (
        BookIdea("法律的概念", "H.L.A.哈特", "从规则与规范角度理解法律是什么。"),
        BookIdea("法治及其本土资源", "朱苏力", "结合中国经验讨论法律与社会。"),
    ),
    "economics": (
        BookIdea("经济学原理", "N.格里高利·曼昆", "建立微观和宏观经济学的入门框架。"),
        BookIdea("贫穷的本质", "阿比吉特·班纳吉、埃斯特·迪弗洛", "用实证研究理解贫困与政策。"),
    ),
    "psychology": (
        BookIdea("思考，快与慢", "丹尼尔·卡尼曼", "理解直觉判断、偏差与审慎思考。"),
        BookIdea("也许你该找个人聊聊", "洛莉·戈特利布", "从咨询故事观察关系与改变。"),
    ),
    "anthropology": (
        BookIdea("忧郁的热带", "克洛德·列维-斯特劳斯", "通过田野经验反思文化与他者。"),
        BookIdea("人类学的邀请", "卢克·拉斯特", "适合作为人类学的入门路线。"),
    ),
    "communication": (
        BookIdea("娱乐至死", "尼尔·波兹曼", "思考媒介形式如何改变公共表达。"),
        BookIdea("非暴力沟通", "马歇尔·卢森堡", "练习观察、感受、需要和请求。"),
    ),
    "linguistics": (
        BookIdea("语言学的邀请", "塞缪尔·早川、艾伦·早川", "从日常语言理解意义与抽象层级。"),
        BookIdea("普通语言学教程", "费尔迪南·德·索绪尔", "了解现代语言学的基本问题。"),
    ),
    "chinese_literature": (
        BookIdea("红楼梦", "曹雪芹", "从家族、情感与社会结构进入中国文学。"),
        BookIdea("活着", "余华", "用克制的叙述感受个人与时代的关系。"),
    ),
    "foreign_literature": (
        BookIdea("百年孤独", "加西亚·马尔克斯", "在家族史与魔幻现实中理解拉丁美洲。"),
        BookIdea("局外人", "阿尔贝·加缪", "从冷峻叙事思考荒诞与选择。"),
    ),
    "poetry": (
        BookIdea("唐诗三百首", "蘅塘退士编", "建立中国古典诗歌的常见阅读路径。"),
        BookIdea("飞鸟集", "拉宾德拉纳特·泰戈尔", "适合从短诗进入意象与感受。"),
    ),
    "prose": (
        BookIdea("我与地坛", "史铁生", "从个人经验写作理解生命与时间。"),
        BookIdea("瓦尔登湖", "亨利·戴维·梭罗", "观察自然、简朴生活与自我选择。"),
    ),
    "fiction": (
        BookIdea("局外人", "阿尔贝·加缪", "篇幅短，适合讨论叙事视角与荒诞。"),
        BookIdea("白夜行", "东野圭吾", "从悬念推进理解人物命运与叙事结构。"),
    ),
    "drama": (
        BookIdea("雷雨", "曹禺", "从家庭冲突进入中国现代戏剧。"),
        BookIdea("莎士比亚悲剧集", "威廉·莎士比亚", "理解悲剧人物、冲突与语言。"),
    ),
    "painting": (
        BookIdea("艺术的故事", "E.H.贡布里希", "建立西方艺术史的连续观察框架。"),
        BookIdea("梵高手稿", "文森特·梵高", "从书信和草图接近画家的思考过程。"),
    ),
    "music": (
        BookIdea("聆听音乐", "克雷格·莱特", "从听觉训练进入古典音乐。"),
        BookIdea("西方音乐史", "保罗·亨利·朗", "把作品放回历史与社会语境。"),
    ),
    "photography": (
        BookIdea("论摄影", "苏珊·桑塔格", "思考摄影如何观看、记录和塑造现实。"),
        BookIdea("摄影小史", "瓦尔特·本雅明", "从复制技术讨论影像与经验。"),
    ),
    "art_history": (
        BookIdea("詹森艺术史", "H.W.詹森", "适合系统了解艺术史的时间线。"),
        BookIdea("艺术的故事", "E.H.贡布里希", "以清晰叙事建立艺术鉴赏框架。"),
    ),
    "mathematics": (
        BookIdea("什么是数学", "R.柯朗、H.罗宾斯", "理解数学思想而不仅是计算技巧。"),
        BookIdea("数学之美", "吴军", "从信息科学问题感受数学方法。"),
    ),
    "physics": (
        BookIdea("七堂极简物理课", "卡洛·罗韦利", "用短篇理解现代物理的核心图景。"),
        BookIdea("费曼物理学讲义", "理查德·费曼", "深入物理直觉与问题解决。"),
    ),
    "chemistry": (
        BookIdea("视觉之旅：神奇的化学元素", "西奥多·格雷", "从元素和图像建立化学兴趣。"),
        BookIdea("化学简史", "J.R.柏廷顿", "理解化学观念如何逐步形成。"),
    ),
    "biology": (
        BookIdea("自私的基因", "理查德·道金斯", "从演化视角理解生命与行为。"),
        BookIdea("生命是什么", "埃尔温·薛定谔", "思考物理与生命边界的问题。"),
    ),
    "astronomy": (
        BookIdea("宇宙", "卡尔·萨根", "从天文尺度理解地球与人类的位置。"),
        BookIdea("时间简史", "史蒂芬·霍金", "进入宇宙、时间与黑洞的通俗讨论。"),
    ),
    "computer_science": (
        BookIdea("计算机程序的构造和解释", "Harold Abelson、Gerald Jay Sussman", "理解程序设计背后的抽象方法。"),
        BookIdea("代码大全", "史蒂夫·麦康奈尔", "建立可维护软件开发的工程视角。"),
    ),
    "engineering": (
        BookIdea("设计心理学", "唐纳德·诺曼", "从人与物的关系理解设计工程。"),
        BookIdea("人月神话", "弗雷德里克·布鲁克斯", "理解复杂工程中的协作与尺度。"),
    ),
    "medicine": (
        BookIdea("众病之王：癌症传", "悉达多·穆克吉", "从医学史理解疾病、研究与人。"),
        BookIdea("当呼吸化为空气", "保罗·卡拉尼什", "从医生与患者双重视角思考生命。"),
    ),
    "environmental_science": (
        BookIdea("寂静的春天", "蕾切尔·卡森", "理解环境问题如何进入公共视野。"),
        BookIdea("崩溃", "贾雷德·戴蒙德", "从文明案例讨论生态与社会选择。"),
    ),
    "self_improvement": (
        BookIdea("掌控习惯", "詹姆斯·克利尔", "从环境和微小行动建立可持续习惯。"),
        BookIdea("深度工作", "卡尔·纽波特", "为高注意力任务重新设计时间。"),
    ),
    "career": (
        BookIdea("远见", "布赖恩·费瑟斯通豪", "用长期视角规划职业阶段。"),
        BookIdea("深度工作", "卡尔·纽波特", "提升稀缺的专注与专业产出。"),
    ),
    "personal_finance": (
        BookIdea("小狗钱钱", "博多·舍费尔", "用故事建立储蓄、目标与投资的基本概念。"),
        BookIdea("穷查理宝典", "查理·芒格", "从多元思维模型理解长期决策。"),
    ),
    "biography": (
        BookIdea("史蒂夫·乔布斯传", "沃尔特·艾萨克森", "观察创造、控制欲与产品判断。"),
        BookIdea("苏东坡传", "林语堂", "从人生起伏理解文学与人格。"),
    ),
    "documentary": (
        BookIdea("江城", "彼得·海斯勒", "从外部观察进入具体地方经验。"),
        BookIdea("看见", "柴静", "通过采访记录思考事实与理解。"),
    ),
    "popular_science": (
        BookIdea("万物简史", "比尔·布莱森", "用叙事线索串起科学知识。"),
        BookIdea("七堂极简物理课", "卡洛·罗韦利", "短篇、低门槛地进入现代物理。"),
    ),
    "family_education": (
        BookIdea("正面管教", "简·尼尔森", "练习尊重与合作并重的教养方式。"),
        BookIdea("孩子：挑战", "鲁道夫·德雷克斯", "从儿童行为理解家庭关系。"),
    ),
    "science_fiction": (
        BookIdea("三体", "刘慈欣", "从文明尺度思考技术与生存。"),
        BookIdea("沙丘", "弗兰克·赫伯特", "在生态与政治结构中展开科幻世界。"),
    ),
    "fantasy": (
        BookIdea("魔戒", "J.R.R.托尔金", "进入完整的神话、语言与世界构建。"),
        BookIdea("哈利·波特与魔法石", "J.K.罗琳", "适合轻松进入奇幻成长叙事。"),
    ),
    "mystery": (
        BookIdea("福尔摩斯探案全集", "阿瑟·柯南·道尔", "从经典推理理解观察和演绎。"),
        BookIdea("白夜行", "东野圭吾", "在悬疑结构中追踪人物命运。"),
    ),
    "horror": (
        BookIdea("闪灵", "斯蒂芬·金", "从空间与家庭关系理解心理恐怖。"),
        BookIdea("克苏鲁神话", "H.P.洛夫克拉夫特", "了解宇宙恐怖与未知感。"),
    ),
    "romance": (
        BookIdea("傲慢与偏见", "简·奥斯汀", "从婚姻与社会阶层观察情感选择。"),
        BookIdea("呼啸山庄", "艾米莉·勃朗特", "理解强烈情感与荒原意象。"),
    ),
    "wuxia": (
        BookIdea("射雕英雄传", "金庸", "适合进入江湖、成长与家国叙事。"),
        BookIdea("多情剑客无情剑", "古龙", "感受另一种冷峻、诗意的武侠风格。"),
    ),
    "adventure": (
        BookIdea("海底两万里", "儒勒·凡尔纳", "在科学想象与冒险叙事中旅行。"),
        BookIdea("鲁滨逊漂流记", "丹尼尔·笛福", "从生存与秩序理解冒险。"),
    ),
    "light_novel": (
        BookIdea("凉宫春日的忧郁", "谷川流", "从日常与科幻混合的轻快叙事入门。"),
        BookIdea("无职转生", "理不尽な孫の手", "观察长篇成长与异世界叙事。"),
    ),
    "classics": (
        BookIdea("论语", "孔子及弟子", "从短章进入中国古典思想与表达。"),
        BookIdea("史记", "司马迁", "通过人物传记理解历史书写。"),
    ),
    "reference": (
        BookIdea("如何阅读一本书", "莫提默·J.艾德勒、查尔斯·范多伦", "学习检索、理解与主题阅读方法。"),
        BookIdea("研究是一门艺术", "韦恩·布斯等", "学习提出问题、查找资料和组织论证。"),
    ),
    "art_album": (
        BookIdea("梵高手稿", "文森特·梵高", "从草图、书信与作品接近创作过程。"),
        BookIdea("詹森艺术史", "H.W.詹森", "配合画册建立艺术史坐标。"),
    ),
    "journals": (
        BookIdea("研究是一门艺术", "韦恩·布斯等", "适合建立论文检索、阅读和写作流程。"),
        BookIdea("如何阅读一本书", "莫提默·J.艾德勒、查尔斯·范多伦", "练习主题阅读和跨文献比较。"),
    ),
}

HOBBY_ALIASES = {
    "旅行": ("adventure", "documentary"),
    "旅游": ("adventure", "documentary"),
    "写作": ("prose", "chinese_literature"),
    "编程": ("computer_science",),
    "代码": ("computer_science",),
    "投资": ("personal_finance",),
    "理财": ("personal_finance",),
    "健身": ("self_improvement", "medicine"),
    "运动": ("self_improvement", "medicine"),
    "电影": ("drama", "photography"),
    "设计": ("painting", "engineering"),
    "社科": ("history", "sociology", "political_science", "anthropology"),
    "文学": ("chinese_literature", "foreign_literature", "poetry", "prose", "fiction"),
    "艺术": ("painting", "music", "photography", "art_history"),
    "科学": ("mathematics", "physics", "chemistry", "biology", "astronomy"),
}

RECOMMENDATION_WORDS = (
    "推荐", "书单", "读什么", "看什么", "哪本书", "有什么书",
    "入门书", "想读", "该读", "适合读",
)
HOBBY_WORDS = ("爱好", "喜欢", "感兴趣", "最近想", "想学", "入门")
LIBRARY_WORDS = (
    "我的笔记", "阅读卡片", "卡片", "原文", "摘录", "证据", "我的观点",
    "书里", "章节", "读到", "文献",
)


def detect_categories(question: str) -> list[str]:
    found: list[str] = []
    for key, option in INTEREST_OPTIONS.items():
        if option["title"] in question and key not in found:
            found.append(key)
    for alias, keys in HOBBY_ALIASES.items():
        if alias in question:
            for key in keys:
                if key not in found:
                    found.append(key)
    return found


def is_library_question(question: str) -> bool:
    return any(word in question for word in LIBRARY_WORDS)


def is_recommendation_question(question: str, categories: list[str]) -> bool:
    if is_library_question(question):
        return False
    return (
        any(word in question for word in RECOMMENDATION_WORDS)
        or (bool(categories) and any(word in question for word in HOBBY_WORDS))
    )


def _candidate(
    citation_id: str,
    title: str,
    author: str,
    category: str,
    content: str,
    url: str | None = None,
) -> dict:
    candidate = {
        "chunk_id": 0,
        "kind": "book_idea",
        "object_id": citation_id,
        "section_position": 0,
        "source_id": 0,
        "source_title": title,
        "title": title,
        "location": f"{author} · {INTEREST_OPTIONS[category]['title']}",
        "citation": f"[书目:{citation_id}]",
        "content": content,
        "excerpt": content,
        "score": 1.0,
    }
    if url:
        candidate["url"] = url
    return candidate


def recommend_books(
    question: str,
    profile_interests: list[str],
    limit: int = 5,
) -> list[dict]:
    categories = detect_categories(question)
    if not categories:
        categories = [key for key in profile_interests if key in INTEREST_OPTIONS]
    if not categories:
        categories = ["history", "psychology", "self_improvement"]

    candidates: list[dict] = []
    seen_titles: set[str] = set()
    for book in CATALOG:
        matched = next((key for key in categories if key in book.interest_tags), None)
        if matched and book.title not in seen_titles:
            seen_titles.add(book.title)
            candidates.append(_candidate(
                book.id,
                book.title,
                book.author,
                matched,
                f"{book.description} 推荐理由：与「{INTEREST_OPTIONS[matched]['title']}」相关。",
                "/recommendations",
            ))

    for category in categories:
        for index, idea in enumerate(BOOK_IDEAS.get(category, ()), 1):
            if idea.title in seen_titles:
                continue
            seen_titles.add(idea.title)
            candidates.append(_candidate(
                f"idea-{category}-{index}",
                idea.title,
                idea.author,
                category,
                idea.reason,
            ))
            if len(candidates) >= limit:
                return candidates[:limit]
    return candidates[:limit]
