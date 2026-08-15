# Personal RAG 架构说明

## 设计目标

Personal RAG 面向个人电脑上的小型学习资料库。项目优先考虑容易理解、双击能启动、数据默认在本地，而不是分布式和多人并发。

## 混合多文档写入流程

1. 浏览器可以一次混合选择多份文件，API 最多接收 20 份。
2. 每份文件分别检查知识库、扩展名、大小和空内容。
3. 计算 SHA-256，拒绝同一知识库中的重复文件。
4. 原文件用随机文档 ID 保存到 `data/uploads/{knowledge_base_id}`。
5. 根据文件扩展名选择解析器，不同文件互不影响。
6. 解析得到的文字按页面、章节或工作表切块，默认每块 900 字符、重叠 120 字符。
7. Embedding 每批处理 32 个 Chunk，并进行归一化。
8. Chunk、向量、页码、章节和 Metadata 在 SQLite 事务中替换。
9. 成功后文档状态改为 `ready`；失败则改为 `error` 并保存原因。

上传接口当前是同步处理，但会分别收集成功结果和错误结果。例如同时上传 Word 和图片时，即使图片因为没有配置 OCR 而失败，已经成功处理的 Word 仍然会保留。

## 文件类型分流

| 扩展名 | 解析器 | 处理办法 |
|---|---|---|
| `.pdf` | pypdf + PyMuPDF | pypdf 逐页提取文字；低文字页用 PyMuPDF 转成图片后调用 OCR |
| `.docx` | python-docx | 按 Word 标题分段，读取正文和表格 |
| `.pptx` | python-pptx | 按幻灯片读取文本和表格；低文字图片页可调用 OCR |
| `.xlsx`、`.xlsm` | openpyxl | 只读模式逐工作表、逐行读取单元格 |
| `.md`、`.markdown` | 文本解析器 | 读取文字，切块前识别 Markdown 标题 |
| `.txt` | 文本解析器 | 尝试 UTF-8 BOM、UTF-8 和 GB18030 |
| `.csv`、`.tsv` | Python csv | 识别分隔符，保留行和单元格关系 |
| `.png`、`.jpg`、`.jpeg`、`.webp` | OCR | 把图片发送给配置的视觉接口并取得文字 |

旧版 `.doc`、`.ppt`、`.xls` 没有直接解析，使用前需要另存为现代 Office 格式。

## OCR 调用流程

OCR 是独立配置，不会自动复用或暴露回答模型的密钥。用户在本地设置窗口中手动填写：

- `OCR API Base URL`
- `OCR 模型名称`
- `OCR API Key`

接口采用 OpenAI-compatible 视觉消息格式，图片以 Data URL 发送。API Key 以明文保存在本机的 `data/runtime/settings.json` 中，但该文件被 Git 忽略，设置状态接口只返回是否已配置和掩码。

OCR 只在需要时调用：

1. PDF 页面先尝试直接提取文字；去除空白后少于 20 个字符才调用 OCR。
2. PPT 页面先读取原生文本；文字太少且页面包含图片时才识别图片。
3. PNG、JPG、JPEG、WEBP 本身没有文本层，必须配置 OCR。
4. Word、Excel、Markdown、TXT、CSV 不会调用 OCR。

如果没有配置 OCR，文字型资料仍可正常使用。扫描 PDF 或图片会进入 `error` 状态，用户配置接口后点击“重新索引”即可再次处理。

## 查询流程

1. 校验问题长度、知识库和对话归属。
2. 用和索引一致的 Embedding 生成问题向量。
3. 从 SQLite 读取当前知识库、当前 Embedding 版本且状态为 `ready` 的 Chunk。
4. 如果用户勾选了指定资料，再按文档 ID 缩小范围。
5. NumPy 计算余弦相似度并应用阈值和 Top K。
6. 无可靠召回时返回固定拒答，不调用回答模型。
7. 未配置回答模型时返回最相关资料摘录。
8. 已配置回答模型时，只发送召回片段和最近 5 轮对话历史。
9. 答案和引用写入本地对话记录。

OCR 负责把图片变成可索引的文字，Embedding 负责搜索，回答模型负责整理答案，三者互相独立。

## 会话持久化与恢复

1. 第一次提问时创建 `conversation_id`，会话归属于当前知识库。
2. 用户问题、助手回答和引用保存在 SQLite 的 `messages` 表。
3. 左侧列表通过 `/api/conversations?knowledge_base_id=...` 只读取当前知识库的会话。
4. 点击列表项后，通过 `/api/conversations/{id}/messages` 按时间顺序恢复消息。
5. 浏览器 `localStorage` 只保存最后选择的知识库 ID 和会话 ID，不保存问题或回答正文。
6. 页面刷新后先恢复知识库，再读取上次会话；如果记录已被删除，就回到新对话。
7. 每个会话最多保留 5 轮。助手回答写入后，数据库保留最新 10 条用户/助手消息并删除更早内容。
8. 读取有限条消息时先从数据库取最新记录，再按正序返回，避免长对话误用最早消息。
9. 删除会话依靠外键级联删除消息和引用。

## 存储边界

SQLite 包含以下表：

- `knowledge_bases`
- `documents`
- `chunks`
- `conversations`
- `messages`

Chunk 的 Metadata 会记录来源类型和提取方式，例如 `pdf + ocr`、`docx + office_text` 或 `spreadsheet + cells`。

会话正文只保存在 SQLite；浏览器端不持久化消息内容。数据库启动时也会清理超过 5 轮的旧会话消息，保证已有数据符合上限。

删除文档时，SQLite 外键级联删除 Chunk，服务层随后删除上传目录中的原文件。实际文件路径必须位于配置的上传目录中，避免路径越界删除。

## 安全边界

- 服务默认监听 `127.0.0.1`。
- 上传文件使用随机存储名，用户文件名只作为展示信息。
- 文件下载和删除前再次验证真实路径位于上传目录。
- HTML 前端使用 DOM `textContent` 显示问题、回答和原文，不直接注入模型输出。
- 回答模型和 OCR 的 API Key 都不会通过状态接口返回原文。
- 使用远程 OCR 时图片会离开本机；使用远程 Embedding 或回答模型时文字片段会离开本机。

## Embedding 版本

每个 Chunk 保存 `provider:model:dimension` 形式的 Embedding 版本。查询只读取与当前设置一致的 Chunk。用户修改 Embedding 后，旧资料会显示“需要重新索引”，避免混用不同维度或模型的向量。
