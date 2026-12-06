# JobTracker

简体中文 · [English](README.md)

JobTracker 是一款 Windows 求职桌面应用，用来搜索和保存职位、跟踪投递，并检索已保存的职位。界面为德语，求职数据存储在本机 SQLite 数据库中。

## 当前进度

- **职位列表**将搜索和筛选放在列表上方。通过 **Neue Stelle** 新建职位，**Stellen fragen** 打开问答，**Mehr** 提供 Excel 导出和勾选职位后的批量操作。打开已保存的职位时，优先显示职位描述。
- **LinkedIn 搜索**将筛选项移到顶部，结果表格铺满主体区域。程序使用已登录的 ego lite 专用配置 `JobTracker`，通过 LinkedIn 页面上的地点建议和发布日期控件设置筛选，再翻页收集结果，按 LinkedIn 职位 ID 去重。
- **Importieren（导入）**将搜索结果保存到本地职位库。选择 **Ausgewählte Stelle** 导入选中的职位，或选择 **Alle Treffer** 导入全部结果。即使链接的标题路径或跟踪参数不同，只要 LinkedIn 职位 ID 相同，重复导入时就会跳过。
- **导入后处理**会逐条抓取职位正文。如果设置了默认简历，抓取成功后还会做匹配分析。大批量处理可能需要几分钟，进度窗口显示成功和失败数。取消会等当前职位处理完，已保存的数据会保留。
- **已保存职位检索与问答（RAG）**使用本地职位库。标题、公司和地点保存后即可检索，最新有效正文及提取出的要求在可用后加入检索。关键词搜索可离线使用，语义搜索通过本机 Ollama 按需生成向量。**Stellen fragen** 支持自然语言提问，答案附职位原文引文，可打开对应记录。
- **求职跟踪**支持职位记录、投递状态、备注、求职信、简历匹配和 Excel 导出。支持上传 PDF 或 TXT 简历。

## 安装与运行

需要 Windows 10 或 11 和 Python 3.11+。在 PowerShell 中执行以下命令。

```powershell
git clone https://github.com/pmm20221102/Job-Tracker.git
cd Job-Tracker
python -m venv venv
.\venv\Scripts\python.exe -m pip install -r requirements.txt
.\venv\Scripts\python.exe -m playwright install chromium
.\venv\Scripts\python.exe main.py
```

仓库也提供 `install.ps1`。Chromium 用于从 LinkedIn 以外的招聘网站抓取职位描述。

## 连接 LinkedIn

1. 安装并打开 [ego lite](https://github.com/citrolabs/ego-lite)，创建一个名为 `JobTracker` 的浏览器配置。
2. 在 JobTracker 中打开 **LinkedIn-Suche**，点 **Anmelden / Konto wechseln**，在 ego lite 内完成登录或验证。
3. 回到 JobTracker，输入关键词和地点，设置 **Zeitraum**（时间范围）和 **Max. Treffer**（25、50 或 100 条），点击 **Suchen** 搜索。用 **Importieren** 保存选中的职位或全部结果。

程序复用专用配置中保存的登录会话。地点的搜索半径由 LinkedIn 决定。

## 启用本地语义搜索和问答

安装并运行 [Ollama](https://ollama.com/)，下载用于语义搜索的嵌入模型和用于问答的生成模型。

```powershell
ollama pull bge-m3
ollama pull mistral
```

在 **Stellenangebote** 的搜索框中可以输入 `Python ROS2` 或 `德语 B2`。点击 **Stellen fragen** 可以直接提问，例如「Karlsruhe 附近有哪些要求 Python 的机器人岗位？」向量缓存按本地职位 ID 保存，检索文本变化后会更新对应向量。

## 本地数据

默认数据库位于 `%USERPROFILE%\job-tracker\data\jobtracker.db`，保存职位、求职信、职位描述、简历、匹配结果和语义向量缓存。数据库、浏览器配置和构建产物保存在本机。

## 打包与测试

```powershell
.\venv\Scripts\python.exe -m pytest -q
.\venv\Scripts\python.exe -m pip install pyinstaller
.\venv\Scripts\python.exe -m PyInstaller build.spec
```

Windows 打包产物为 `dist\JobTracker.exe`。仓库也提供 `build.ps1`。

## 项目结构

| 路径 | 用途 |
| --- | --- |
| `main.py`、`ui/` | CustomTkinter 桌面应用 |
| `linkedin_searcher.py`、`ego_browser.py` | LinkedIn 搜索及浏览器会话 |
| `database.py`、`models.py` | SQLite 存储与数据模型 |
| `job_search.py`、`job_qa.py` | 已保存职位检索、向量缓存与问答 |
| `scraper.py`、`automation.py` | 职位描述抓取与后续处理 |
| `resume_matcher.py`、`exporter.py` | 简历匹配与 Excel 导出 |
| `tests/` | 自动化测试 |
