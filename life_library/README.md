# 人生图书馆

根据 `F:\Python项目\AI人生图书馆项目规划报告.md` 搭建的本地阅读应用。当前提供可选登录、书籍推荐、电子书导入与阅读、阅读卡片、跨书关键词对照、观点证据与修订历史，以及基于本地混合检索和可选大模型的带引用阅读助手。

## 启动

需要 Python 3.11 或更新版本。在本目录运行：

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

打开 `http://127.0.0.1:8000/` 查看封面。「开始记录」进入 `/workspace#capture`，「探索我的笔记」进入 `/workspace#explore`；在工作台点击左上角「人生图书馆」即可返回封面。`/docs` 提供交互式 API 文档。数据库默认保存在 `./data/library.db`，可通过 `LIFE_LIBRARY_DB` 设置路径。数据目录由服务启动时创建。运行测试：`pytest`。

## 使用顺序

### 登录与兴趣

- 在顶部点击「登录」，可以登录已有本地账户或注册新账户。访客仍可使用原有书库，注册后新建独立书库；退出登录可回到原有访客资料。
- 每个账户首次登录会自动弹出阅读类别向导，按「人文社科 → 文学艺术 → 自然科学与技术 → 成长 → 休闲虚构 → 其他」的顺序逐类选择。每一步可多选、全选本类、返回上一类或跳过本类，也可以全部跳过。6 个大类共包含 48 个类别，所选内容和后续的喜欢、收藏一起调整推荐，并可在「书籍推荐 → 调整阅读类别」重新选择。

### 导入和阅读电子书

1. 从顶部打开「我的书架」，点「选择本地文件」，可一次选多本。支持 **PDF、无加密 EPUB、TXT、Markdown**（`.md` 或 `.markdown`），单本最多 **25 MB**。
2. 点击「导入到书架」，同一书库中的相同文件不会重复导入；单本导入时可填写书名和作者。EPUB 自动读取可用的书名与作者信息。
3. 点「开始阅读」。PDF 由浏览器直接打开原页；EPUB 提取文字并支持按章节切换；TXT 与 Markdown 分段显示文字。可从阅读页下载原文件，或点「写阅读卡片」进入已经选好来源的表单。

### 推荐和阅读卡片

封面和阅读工作台顶部的「书籍推荐」打开 `/recommendations`。按主题浏览精选书单，可喜欢、收藏或标记不感兴趣。喜欢和收藏会提高同主题书籍的排序；隐藏的书可以撤销或在「不感兴趣」中恢复，收藏独立保留。偏好保存在本机 SQLite，随数据导出和清空；排序不调用外部模型。

推荐目录包含 1000 本不重复书目，覆盖界面中的全部 48 个阅读类别。书目数据保存在 `app/data/catalog_*.tsv`，全部 1000 本都使用本地缓存的真实封面；原始 8 本保留完整简体中文版 ISBN 和出版社，其余封面的来源记录在 `app/data/cover_manifest.tsv`，暂不虚构 ISBN 或出版版本。推荐页会按 60 本分批显示，支持按类型筛选以及按书名、作者和类别搜索。

推荐排序会综合当前账户明确选择的阅读类别、喜欢/收藏/不感兴趣反馈，以及阅读卡片、导入书籍和最近阅读助手提问中识别出的类别与作者偏好。不同账户的数据完全隔离；推荐页的引导栏会说明本次个性化使用了哪些信号，每本书也会显示具体推荐理由。

需要重新从公开 API 拉取候选书目时，可运行 `python scripts/fetch_books.py --limit 1000 --output book_candidates.tsv`；脚本会依次查询 Google Books 和 Open Library，代理不可用时可以加 `--no-proxy`。确认结果后再放入 `app/data/catalog_*.tsv`。

需要重新匹配或补抓真实封面时，可运行 `python scripts/fetch_covers.py`。脚本会优先从豆瓣读书和当当网核对书名、作者，下载封面到 `app/static/covers/online/` 并更新 `app/data/cover_manifest.tsv`；已经缓存的封面会跳过。

首页、工作台、推荐页与书架头部的低对比背景图由本地真实封面合成，位于 `app/static/backgrounds/`；需要重新生成时可运行 `python scripts/build_backgrounds.py`（需要 Pillow）。

点击书籍封面或书名可查看推荐的简体中文版，包括出版社、出版时间、译者和可复制的 ISBN。封面缩略图按 ISBN 保存在 `app/static/covers/`，浏览书单无需外网。版本来自公开书目中的常见译本，“推荐版本”不代表实时销量或库存排名。

1. `POST /api/sources` 新建书籍或文章来源。
2. `POST /api/cards` 保存摘录、出处定位和自己的理解或疑问。
3. `GET /api/compare?q=关键词` 按来源对照卡片和出处；`GET /api/cards?q=关键词` 检索平铺列表。
4. `POST /api/claims` 建立暂定观点，将卡片标记为支持或反对证据；`POST /api/claims/{id}/confirm` 人工确认；`PATCH /api/claims/{id}` 修订并保存历史。
5. `GET /api/export` 导出；`DELETE /api/data` 删除全部本地数据。

`GET /health` 用于健康检查。接口中的 `404` 表示关联对象不存在；删除全部数据后无法恢复，请先导出。

## 机器学习与阅读助手

工作台的「阅读助手」会先从当前账户的阅读卡片和电子书章节中检索证据，再组织回答。每个回答都必须引用可回看的记录：

- `[卡片:12]` 对应“我的观点”中的阅读卡片。
- `[章节:3:2]` 对应书架中第 3 本书的第 2 节。
- 点击回答中的引用会定位到原文；章节引用还会给出打开原章节的链接。
- 没有找到足够原文时，助手会直接说明，不调用模型编造答案。

助手也会识别“我的爱好是摄影，推荐几本入门书”这类推荐请求。它会先识别阅读类别和爱好，再从内置书目方向中筛选候选。每本建议都带 `[书目:编号]` 引用并链接回推荐页；这些是阅读方向建议，不代表推荐页已经收录了完整版本信息。没有连接大模型时，推荐和书库检索仍可本地完成；连接模型后可以进行更自然的普通阅读对话。

首页、工作台、书籍推荐、我的书架和阅读页右下角都有悬浮对话按钮。悬浮窗可以在当前标签页内继续上一轮对话，也可以点「新对话」清空界面上下文；普通问题和爱好选书不需要先写阅读卡片。

索引在新增阅读卡片、导入电子书时增量更新，也可以在工作台点「重建索引」。本地检索由 SQLite FTS5 关键词召回和字符 n-gram 向量相似度共同排序，不需要下载模型。

本地知识库还会把 1000 本书的标题、作者、类别、简介、关联主题和读前思考写入独立的 SQLite 索引。即使当前账户还没有阅读卡片或导入书籍，助手也能检索目录知识并返回 `[书目:编号]` 引用；个人卡片和书籍章节会与目录结果共同排序，并优先保留账户自己的证据。中文疑问词如“是什么、如何、哪些”会从查询中过滤，避免无关书名干扰结果。

默认 `LIFE_LIBRARY_DEFAULT_MODEL=auto`：按顺序尝试已配置的模型，全部不可用时回退到本地证据整理。工作台和悬浮助手的「调用模型」下拉框可以在每次提问前切换；选择会保存在当前浏览器中。支持 Ollama、OpenAI 兼容接口、Anthropic Messages API 和 Google Gemini API。

也可以直接从页面顶部点击 `API` 打开“导入模型 API”面板。面板支持选择 OpenAI、OpenAI 兼容、DeepSeek、Anthropic、Gemini 或 Ollama，填写配置 ID、显示名称、模型名称、Base URL 和 API Key，并可立即设为默认模型或删除已有配置。通过面板保存的密钥只写入本地 `data/llm_settings.json`，接口只返回是否已保存密钥，不会把密钥回显给浏览器；该文件已被 Git 忽略。

```powershell
# 本机 Ollama
$env:LIFE_LIBRARY_DEFAULT_MODEL = "ollama"
$env:OLLAMA_MODEL = "qwen2.5:7b"
$env:OLLAMA_BASE_URL = "http://127.0.0.1:11434"

# OpenAI
$env:LIFE_LIBRARY_DEFAULT_MODEL = "openai"
$env:OPENAI_API_KEY = "..."
$env:OPENAI_BASE_URL = "https://api.openai.com/v1"
$env:OPENAI_MODEL = "gpt-4.1-mini"

# Anthropic、Gemini、DeepSeek 也使用同样的变量模式
$env:ANTHROPIC_API_KEY = "..."
$env:ANTHROPIC_MODEL = "claude-sonnet-4-5"
$env:GEMINI_API_KEY = "..."
$env:GEMINI_MODEL = "gemini-2.5-flash"
$env:DEEPSEEK_API_KEY = "..."
$env:DEEPSEEK_MODEL = "deepseek-chat"

# 默认仅使用本地检索，页面仍可手动切换模型
$env:LIFE_LIBRARY_DEFAULT_MODEL = "local"
```

`LIFE_LIBRARY_DEFAULT_MODEL` 可以设为 `auto`、`local` 或任意模型配置 ID；旧变量 `LIFE_LIBRARY_LLM` 仍然兼容，在未设置新变量时，旧值 `off` 会彻底关闭模型调用。API 密钥只从环境变量读取，不会通过接口返回。需要接入硅基流动、OpenRouter、通义千问、Moonshot 或本机 vLLM 等其他服务时，可以用一行 JSON 添加 OpenAI 兼容配置：

```powershell
$env:LIFE_LIBRARY_MODELS = '[{"id":"siliconflow","label":"SiliconFlow","api":"openai","base_url":"https://api.siliconflow.cn/v1","model":"Qwen/Qwen3-32B","api_key_env":"SILICONFLOW_API_KEY"}]'
$env:SILICONFLOW_API_KEY = "..."
```

`api` 可取 `openai`、`anthropic`、`gemini`、`ollama`。`api_key_env` 填写保存密钥的环境变量名；无需认证的本机 OpenAI 兼容服务可以设为 `null`。环境变量需要在启动服务之前设置。可用接口：

- `GET /api/search/hybrid?q=主题`：混合检索卡片和章节。
- `POST /api/agent/ask`：提问并返回回答、引用依据和工具步骤。
- `GET /api/agent/runs/{id}`：查看一次阅读助手记录。
- `GET /api/ai/status`：查看索引片段数、卡片数和模型配置状态。
- `GET /api/ai/models`：列出可切换的模型配置，不包含任何 API 密钥。
- `POST /api/ai/index`：为当前账户重建索引。

## 当前边界

这是本地应用，请只绑定在 `127.0.0.1`，不要直接部署到公网。访客资料保存在原 SQLite 文件，账户登录信息和各自的书库保存在同一数据目录下的独立文件。推荐书单不附带书籍正文；「我的书架」可阅读自己导入的文件。JSON 导出只包含记录、推荐偏好和书籍清单，电子书原文件可在阅读页单独下载。EPUB 使用文字视图，不保留原书版式和插图；Markdown 显示原文。跨书对照仍按关键词分组，观点及证据方向由用户提交。

阅读助手只检索当前账户已经保存的卡片和可提取文字的电子书章节。PDF 原页、扫描图片和加密 EPUB 不参与全文索引。配置云端模型时，仅发送本次检索到的必要片段和最近对话；模型不可用或引用校验失败时自动回退到本地证据列表，不会自动写入或确认用户观点。

## 推荐版本与封面来源

| 书籍 | ISBN | 版本记录 | 封面来源 |
| --- | --- | --- | --- |
| 思考，快与慢 | 9787508633558 | [豆瓣读书](https://book.douban.com/subject/10785583/) | [文轩书苑](https://wenxuanbookstore.com/products/9787508633558) |
| 掌控习惯 | 9787559632265 | [豆瓣读书](https://book.douban.com/subject/34326931/) | [北京书店](https://www.beijingbookstore.com/DispOne.php?itemid=9787559632265) |
| 非暴力沟通 | 9787508051000 | [豆瓣读书](https://book.douban.com/subject/3533221/) | [北京书店](https://www.beijingbookstore.com/DispOne.php?itemid=9787508051000) |
| 如何阅读一本书 | 9787100040945 | [豆瓣读书](https://book.douban.com/subject/1013208/) | [文轩书苑](https://wenxuanbookstore.com/products/9787100040945) |
| 深度工作 | 9787210093213 | [豆瓣读书](https://book.douban.com/subject/27056409/) | [北京书店](https://www.beijingbookstore.com/DispOne.php?itemid=9787210093213) |
| 清醒思考的艺术 | 9787508637679 | [豆瓣读书](https://book.douban.com/subject/20492550/) | [三民书局](https://www.sanmin.com.tw/product/index/003630157) |
| 也许你该找个人聊聊 | 9787553522838 | [豆瓣读书](https://book.douban.com/subject/35481512/) | [文轩书苑](https://wenxuanbookstore.com/products/9787553522838) |
| 有限与无限的游戏 | 9787121364259 | [豆瓣读书](https://book.douban.com/subject/33438841/) | [电子工业出版社](https://detail.youzan.com/show/goods?alias=35z30sqci4dqc) |
