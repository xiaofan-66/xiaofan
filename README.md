# Personal RAG · 个人资料助手

**作者：xiaofan-66｜个人学习项目**

这是我做的一个本地个人资料助手。上传 PDF、Markdown 或 TXT 后，程序会在本地读取文字、切成小段并建立索引。提问时，它会先从资料里找原文，再给出回答，并显示文件名、页码、章节和引用。

项目使用原生 HTML/CSS/JavaScript + FastAPI，不需要 Streamlit、Node.js、Docker、Redis 或独立向量数据库。

我是怎么一步一步把项目做出来的，以及文档上传和问答的完整流程，都写在 [`docs/project-introduction.md`](docs/project-introduction.md) 里。

## 功能

- 拖放上传 PDF、Markdown、TXT，可一次上传多个文件。
- 文件哈希去重、删除和重新索引。
- 创建多个资料库，隔离不同主题的资料。
- 选择整个资料库或指定文件作为问答范围。
- SQLite + NumPy 本地向量检索。
- 回答展示文件名、PDF 页码、Markdown 章节、相关度和原文片段。
- 没有可靠召回时明确拒答。
- 对话和引用记录本地持久化。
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
2. 上传 [`data/sample/personal-rag-demo.md`](data/sample/personal-rag-demo.md)。
3. 提问：“Personal RAG 的问答原则是什么？”
4. 展开回答下方的引用，查看章节和原文。

默认使用本地 Hash Embedding，不需要模型或 API Key。它适合零配置演示和关键词相关的个人资料检索；需要更强语义能力时，可在设置页面切换为 OpenAI-compatible Embedding，然后重新索引现有资料。

## 大模型设置

应用未配置大模型时也能启动，会直接展示最相关的资料摘录。需要生成式回答时，在页面左下角打开“模型与检索设置”，填写：

- API Base URL
- 模型名称
- API Key（本地接口可以留空）

配置保存在 `data/runtime/settings.json`，已被 `.gitignore` 排除。API Key 不会通过查询接口返回原文。

也可以复制 `.env.example` 为 `.env` 后配置环境变量。环境变量优先级高于页面设置。

## 数据与隐私

- 上传文件保存在 `data/uploads/`。
- SQLite 数据库和本地设置保存在 `data/runtime/`。
- 这些目录不会被 Git 提交。
- 服务默认只监听 `127.0.0.1`，不会主动暴露到局域网。
- 使用远程 LLM 或远程 Embedding 时，检索到的资料片段会发送给对应服务商。
- 不要把私人资料、付费教材、API Key、数据库或模型文件提交到公开仓库。

## 架构

```text
Browser (HTML/CSS/JavaScript)
             |
          FastAPI
       /      |      \
  Documents   RAG    Settings
       |       |        |
 Local files  |   local settings.json
       |       |
       +---- SQLite ----+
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
├── ingestion/           # PDF/Markdown/TXT 解析与切块
├── services/            # 文档生命周期和 RAG 编排
├── web/                 # 原生 HTML/CSS/JavaScript
├── config.py            # 环境变量与本地配置
├── database.py          # SQLite 存储
├── embeddings.py        # 本地 Hash / OpenAI-compatible Embedding
├── generation.py        # 严格基于资料的回答生成
└── vector_store.py      # NumPy 余弦检索
```

## 主要 API

| 方法 | 路径 | 说明 |
|---|---|---|
| `GET` | `/health/ready` | 服务、数据库和检索状态 |
| `GET` | `/api/settings/status` | 查询脱敏后的本地模型与检索设置 |
| `POST` | `/api/settings` | 保存本地模型与检索设置 |
| `GET/POST` | `/api/knowledge-bases` | 资料库列表和创建 |
| `POST` | `/api/documents/upload` | 上传并同步索引资料 |
| `GET` | `/api/documents` | 查询资料列表 |
| `DELETE` | `/api/documents/{id}` | 删除原文件和索引 |
| `POST` | `/api/documents/{id}/reindex` | 重新建立索引 |
| `POST` | `/api/chat` | 基于资料问答 |
| `GET` | `/api/conversations` | 查询本地对话 |

启动后可访问 `http://127.0.0.1:8000/docs` 查看完整 OpenAPI 文档。

## 测试

```bash
python -m pip install -e ".[dev]"
ruff check src tests launcher.py
python -m pytest
```

测试覆盖：

- 文本切块、Markdown 章节和 PDF 页码传递。
- 本地 Embedding 的确定性与召回。
- 上传、去重、路径安全、索引和删除。
- 无模型问答与引用。
- HTML、健康检查和完整 API 流程。
- 本地设置和 API Key 脱敏。

## 当前限制

- 扫描版 PDF 尚未集成 OCR，需要先将图片文字转换成可提取文本。
- 上传与索引当前同步执行，超大文件会等待较久。
- 默认 Hash Embedding 主要适合 Demo；高质量语义检索建议配置专业 Embedding 模型。
- 当前是本地单用户应用，没有登录和多人权限体系。
- 不建议直接作为公网生产服务部署。

## License

[MIT](LICENSE)
