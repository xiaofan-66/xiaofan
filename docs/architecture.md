# Personal RAG 架构说明

## 设计目标

Personal RAG 面向个人电脑上的小型资料库，优先考虑可理解、可启动、可验证和数据本地化，而不是分布式扩展能力。

## 写入流程

1. API 检查文件名、扩展名、大小和资料库。
2. 以 SHA-256 判断同一资料库中的重复文件。
3. 原文件以随机 ID 保存到 `data/uploads/{knowledge_base_id}`。
4. PDF 按页面提取文本；Markdown 保留标题；TXT 按普通文本处理。
5. 文本按页面和章节切块，默认每块 900 字符、重叠 120 字符。
6. Embedding 分批生成并归一化。
7. Chunk、向量、页码和 Metadata 在同一 SQLite 事务中替换。
8. 文档状态更新为 `ready`；失败时保存可读错误原因。

## 查询流程

1. 校验问题长度、资料库和对话归属。
2. 对问题生成与索引一致的 Embedding。
3. 从 SQLite 读取当前资料库、当前 Embedding 版本的有效 Chunk。
4. NumPy 计算余弦相似度并应用阈值和 Top K。
5. 无召回时返回固定拒答，不调用大模型。
6. 有召回且没有配置大模型时，返回检索摘录。
7. 有召回且已配置大模型时，只把召回片段和有限对话历史传给模型。
8. 答案和引用写入本地对话记录。

## 存储边界

SQLite 包含以下表：

- `knowledge_bases`
- `documents`
- `chunks`
- `conversations`
- `messages`

删除文档时，SQLite 外键级联删除 Chunk，服务层随后删除上传目录中的原文件。实际文件路径必须位于配置的上传目录中，避免路径越界删除。

## 安全边界

- 监听地址默认为 `127.0.0.1`。
- 上传文件使用随机存储名，用户文件名仅作为展示信息。
- 仅允许 PDF、Markdown 和 TXT。
- 文件下载接口再次验证真实路径位于上传目录。
- HTML 前端使用 DOM `textContent` 渲染问题、回答和资料原文，不把模型输出直接作为 HTML 注入。
- 本地设置接口只返回 API Key 是否存在和掩码。

## Embedding 版本

每个 Chunk 保存 `provider:model:dimension` 形式的 Embedding 版本。查询只读取与当前设置一致的 Chunk。用户修改 Embedding 后，旧资料会在页面显示“需要重新索引”，避免混用不同维度或不同模型的向量。
