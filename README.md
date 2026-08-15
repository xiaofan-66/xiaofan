# rag学习助手

**作者：xiaofan-66｜个人学习项目**

这是我做的一个本地学习资料助手，项目名称叫“rag学习助手”。它可以一次上传多种格式的资料，并按 PDF、Word、PPT、Excel、文本、表格和图片分别处理。程序会读取或识别文字、切成小段并建立索引；提问时先从资料里找原文，再给出回答和引用。

项目使用原生 HTML/CSS/JavaScript + FastAPI，不需要 Streamlit、Node.js、Docker、Redis 或独立向量数据库。

我是怎么一步一步把项目做出来的，以及文档上传和问答的完整流程，都写在 [`docs/project-introduction.md`](docs/project-introduction.md) 里。

## 功能

- 一次混合上传多份 PDF、DOCX、PPTX、XLSX/XLSM、Markdown、TXT、CSV/TSV 或图片。
- PDF 按页、Word 按标题和表格、PPT 按幻灯片、Excel 按工作表分别提取内容。
- 可手动配置 OpenAI-compatible OCR 接口，处理扫描 PDF、图片和图片型 PPT 页面。
- 文件哈希去重、删除和重新索引。
- 创建多个资料库，隔离不同主题的资料。
- 选择整个资料库或指定文件作为问答范围。
- SQLite + NumPy 本地向量检索。
- 回答展示文件名、PDF 页码、Markdown 章节、相关度和原文片段。
- 没有可靠召回时明确拒答。
- 左侧显示历史会话，点击即可恢复；刷新页面会自动打开上次使用的知识库和会话。
- 每个会话只保留最近 5 轮问答，超过后自动删除最早一轮。
- 无 API Key 时使用“检索摘录模式”，应用仍然可以完整运行。
- 配置 OpenAI-compatible 接口后，自动切换为生成式回答。
- Windows 双击启动，macOS/Linux 提供同等启动脚本。

## Windows 一键启动

环境要求：已经安装 Python 3.10 或更高版本。

1. 下载或克隆本仓库。
2. 双击根目录的 `start.bat`。
3. 首次运行会自动创建 `.venv` 并安装依赖。
4. 服务就绪后浏览器会自动打开 `http://127.0.0.1:8000`。
5. 按 `Ctrl+C` 停止服务。

第一次安装依赖需要联网，耗时取决于网络；后续启动会复用本地虚拟环境。

## macOS / Linux

```bash
bash start.sh
```

## 手动启动

```bash
python -m venv .venv

# Windows
.venv\Scripts\python -m pip install -e .
.venv\Scripts\python launcher.py

# macOS / Linux
.venv/bin/python -m pip install -e .
.venv/bin/python launcher.py
```

如果不希望自动打开浏览器：

```bash
python launcher.py --no-browser
```

## 快速体验

1. 启动应用。
2. 上传 [`data/sample/rag-learning-assistant-demo.md`](data/sample/rag-learning-assistant-demo.md)。
3. 提问：“rag学习助手的问答原则是什么？”
4. 展开回答下方的引用，查看章节和原文。

默认使用本地 Hash Embedding，不需要模型或 API Key。它适合零配置演示和关键词相关的个人资料检索；需要更强语义能力时，可在设置页面切换为 OpenAI-compatible Embedding，然后重新索引现有资料。

## 各类文档怎么处理

| 文件类型 | 处理方式 | 保留的位置信息 |
|---|---|---|
| PDF | 优先逐页提取文字；文字太少时按页调用 OCR | PDF 页码 |
| DOCX | 按标题、正文和表格读取 | Word 标题 |
| PPTX | 按幻灯片读取文本和表格；图片型页面可调用 OCR | 幻灯片页码和标题 |
| XLSX/XLSM | 按工作表逐行读取单元格 | 工作表名称 |
| Markdown | 读取正文并识别 Markdown 标题 | 章节标题 |
| TXT | 按 UTF-8、GB18030 等编码读取 | 文本内容 |
| CSV/TSV | 按行和单元格读取 | 表格数据 |
| PNG/JPG/JPEG/WEBP | 调用已配置的 OCR 接口 | 图片 OCR |

同一次上传可以混合选择不同格式。后端会根据扩展名自动选择对应的解析器，每份文件分别返回成功或失败结果。

## 大模型与 OCR 设置

应用未配置大模型时也能启动，会直接展示最相关的资料摘录。需要生成式回答时，在页面左下角打开“模型、OCR 与检索设置”，填写回答模型的：

- API Base URL
- 模型名称
- API Key（本地接口可以留空）

扫描 PDF 和图片需要在同一个窗口填写 OCR 的：

- OCR API Base URL
- 支持看图的模型名称
- OCR API Key（由用户手动填写，本地接口可以留空）

OCR 使用 OpenAI-compatible 视觉消息格式。普通文字 PDF 不会调用 OCR；只有页面文字太少、图片文件或图片型 PPT 页面才会发送图片。未配置 OCR 时上传扫描资料会显示处理失败，配置完成后可点击资料旁边的“重新索引”。

配置保存在 `data/runtime/settings.json`，已被 `.gitignore` 排除。两个 API Key 都只保存在本机，设置查询接口只返回掩码，不会返回密钥原文。

也可以复制 `.env.example` 为 `.env` 后配置环境变量。环境变量优先级高于页面设置。

## 会话列表与记忆

- 发送第一条问题后，左侧会话列表会自动出现一条记录。
- 会话按知识库隔离，并按最后更新时间倒序排列。
- 点击会话可以从 SQLite 重新加载问题、回答和引用。
- 浏览器只在 `localStorage` 中记录上次打开的知识库和会话 ID；真正的消息保存在 `data/runtime/personal_rag.db`。
- 每个会话最多保留最近 5 轮，一轮是一条用户问题加一条助手回答。写入第 6 轮时会自动删除最早一轮。
- “新对话”不会立刻创建空记录，发送第一条问题后才会写入数据库。
- 删除会话会同时删除其中的消息和引用，不会删除知识库资料。

未配置回答模型时，历史消息仍会保存和恢复，但资料摘录只根据当前问题检索。配置回答模型后，最近 5 轮会作为上下文一起发送。

## 数据与隐私

- 上传文件保存在 `data/uploads/`。
- SQLite 数据库和本地设置保存在 `data/runtime/`。
- 这些目录不会被 Git 提交。
- 服务默认只监听 `127.0.0.1`，不会主动暴露到局域网。
- 使用远程 OCR 时，扫描页或图片会发送给 OCR 服务商。
- 使用远程 LLM 或远程 Embedding 时，检索到的资料片段会发送给对应服务商。
- 不要把私人资料、付费教材、API Key、数据库或模型文件提交到公开仓库。

## 架构

```text
Browser (HTML/CSS/JavaScript)
             |
          FastAPI
       /       |        \
 Documents    RAG     Settings
    /   \       |         |
Parser  OCR     |   local settings.json
    \   /       |
     +- SQLite -+
               |
        NumPy cosine search
               |
       OpenAI-compatible LLM
          (optional)
```

详细说明见 [`docs/architecture.md`](docs/architecture.md)。

## 项目结构

```text
src/personal_rag/
├── api/                 # FastAPI 路由和请求模型
├── ingestion/           # 各类文档解析、OCR 分流与切块
├── services/            # 文档生命周期和 RAG 编排
├── web/                 # 原生 HTML/CSS/JavaScript
├── config.py            # 环境变量与本地配置
├── database.py          # SQLite 存储
├── embeddings.py        # 本地 Hash / OpenAI-compatible Embedding
├── generation.py        # 严格基于资料的回答生成
├── ocr.py               # OpenAI-compatible 图片文字识别
└── vector_store.py      # NumPy 余弦检索
```

## 主要 API

| 方法 | 路径 | 说明 |
|---|---|---|
| `GET` | `/health/ready` | 服务、数据库和检索状态 |
| `GET` | `/api/settings/status` | 查询脱敏后的模型、OCR 与检索设置 |
| `POST` | `/api/settings` | 保存本地模型、OCR 与检索设置 |
| `GET/POST` | `/api/knowledge-bases` | 资料库列表和创建 |
| `POST` | `/api/documents/upload` | 上传并同步索引资料 |
| `GET` | `/api/documents` | 查询资料列表 |
| `DELETE` | `/api/documents/{id}` | 删除原文件和索引 |
| `POST` | `/api/documents/{id}/reindex` | 重新建立索引 |
| `POST` | `/api/chat` | 基于资料问答 |
| `GET` | `/api/conversations` | 按知识库查询本地会话 |
| `GET` | `/api/conversations/{id}/messages` | 恢复会话中的消息和引用 |
| `DELETE` | `/api/conversations/{id}` | 删除会话及其消息 |

启动后可访问 `http://127.0.0.1:8000/docs` 查看完整 OpenAPI 文档。

## 测试

```bash
python -m pip install -e ".[dev]"
ruff check src tests launcher.py
python -m pytest
```

测试覆盖：

- Word、PPT、Excel、CSV、图片和 PDF 的分类解析。
- 扫描 PDF 按页 OCR、普通 PDF 不误调用 OCR。
- 混合多文件上传，以及 Markdown 章节和 PDF 页码传递。
- 本地 Embedding 的确定性与召回。
- 上传、去重、路径安全、索引和删除。
- 无模型问答与引用。
- 会话按知识库隔离、历史恢复、删除和最近 5 轮自动裁剪。
- HTML、健康检查和完整 API 流程。
- 本地设置、回答模型密钥和 OCR 密钥脱敏。

## 当前限制

- OCR 依赖用户提供兼容视觉消息格式的接口；识别速度和准确率由所选服务决定。
- 暂不直接读取旧版 `.doc`、`.ppt`、`.xls`，请先另存为 DOCX、PPTX、XLSX。
- 上传与索引当前同步执行，超大文件会等待较久。
- 默认 Hash Embedding 主要适合 Demo；高质量语义检索建议配置专业 Embedding 模型。
- 当前是本地单用户应用，没有登录和多人权限体系。
- 不建议直接作为公网生产服务部署。

## License

[MIT](LICENSE)
