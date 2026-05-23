# RAG 系统原始设计（v0）

## 1. 目标与范围

### 1.1 目标
构建一个可落地、可迭代的 RAG（Retrieval-Augmented Generation）系统，核心能力：
- 将企业/项目知识库转为可检索索引
- 在用户提问时召回高相关上下文
- 基于上下文生成可追溯答案
- 支持后续评估、优化和线上化

### 1.2 v0 范围（先做什么）
- 单租户、单知识域
- 文本类文档（Markdown / TXT / PDF 抽取文本）
- 离线索引 + 在线检索问答
- Top-k 检索 + 可选 rerank
- 基础可观测（日志 + 简单指标）

### 1.3 非目标（暂不做）
- 多租户权限体系
- 复杂工作流编排（Agent 工具调用链）
- 多模态（图像/音频/视频）
- 自动化持续训练

---

## 2. 系统总体架构

```text
                +-----------------------+
                |   Data Sources        |
                |  files/wiki/docs/api  |
                +----------+------------+
                           |
                           v
+------------------+   +-------------------+   +----------------------+
| Ingestion Layer  |-->| Chunking Pipeline |-->| Embedding Generation |
| parser/cleaner   |   | split/metadata    |   | model + batch        |
+------------------+   +-------------------+   +----------+-----------+
                                                           |
                                                           v
                                                +----------------------+
                                                | Vector Store          |
                                                | + Metadata Store      |
                                                +----------+-----------+
                                                           |
User Query -> +----------------+   +------------------+   v
              | Query Rewrite  |-->| Retrieval Engine |-> Top-k chunks
              +----------------+   | hybrid/filters   |
                                     +--------+--------+
                                              |
                                              v
                                     +------------------+
                                     | Reranker (opt.)  |
                                     +--------+---------+
                                              |
                                              v
                                     +------------------+
                                     | LLM Generation   |
                                     | cite sources     |
                                     +--------+---------+
                                              |
                                              v
                                     +------------------+
                                     | Response + Trace |
                                     +------------------+
```

---

## 3. 核心模块设计

### 3.1 文档处理链路（重点）
文档处理不直接把“文件”变成“chunk”，而是分成多个中间对象，方便调试、增量索引和回溯。

#### 3.1.1 原始文档对象 `RawDocument`
职责：描述“拿到的原始输入”。

来源：
- 本地单文件
- 目录批量扫描
- 后续扩展的 URL / API / OSS

字段说明：

| 字段 | 说明 |
|---|---|
| `source_id` | 原始数据源 ID，用来唯一标识一份输入文件或资源 |
| `source_type` | 数据来源类型，例如 `file` / `dir` / `url` / `api` |
| `source_uri` | 原始资源位置，例如文件路径或远端地址 |
| `file_name` | 文件名，方便展示和排查 |
| `file_ext` | 文件扩展名，用来路由解析器 |
| `checksum` | 文件内容摘要，用于增量判断和去重 |
| `size_bytes` | 文件大小，用于任务统计和异常检测 |
| `last_modified` | 原始文件最后修改时间，用于增量索引 |
| `raw_bytes` / `raw_path` | 原始内容字节或落盘路径，作为解析输入 |

#### 3.1.2 解析文档对象 `ParsedDocument`
职责：把原始文件解析成可处理的文本块，保留来源位置。

字段说明：

| 字段 | 说明 |
|---|---|
| `source_id` | 关联到哪一个 `RawDocument` |
| `doc_type` | 解析后的文档类型，例如 `pdf` / `markdown` / `txt` |
| `title` | 文档标题，可能来自文件名或正文标题 |
| `language` | 文档语言，用于后续清洗和检索策略 |
| `page_items[]` | 解析出的基础文本块列表，是后续清洗的输入 |
| `parse_status` | 解析结果状态，例如成功、失败、部分成功 |
| `parse_error` | 解析失败时的错误信息，便于定位问题 |

其中 `page_items[]` 是解析后的基础单元，建议统一为：

| 字段 | 说明 |
|---|---|
| `page_no` | 当前文本块所在页码，便于回溯原文 |
| `block_type` | 块类型，如 `paragraph` / `title` / `list` / `table` / `code` / `quote` |
| `text` | 当前块的原始文本内容 |
| `bbox` | 文本块在页面上的位置，PDF 场景可选，用于高亮定位 |
| `line_no_start` | 起始行号，便于定位原始文本位置 |
| `line_no_end` | 结束行号，便于定位原始文本位置 |

#### 3.1.3 清洗文档对象 `CleanedDocument`
职责：对解析文本做标准化清洗，但不破坏结构信息。

字段说明：

| 字段 | 说明 |
|---|---|
| `source_id` | 关联到哪一个 `ParsedDocument` |
| `title` | 清洗后保留的文档标题 |
| `cleaned_blocks[]` | 清洗后的文本块列表，是结构化的输入 |
| `cleaning_rules[]` | 本次清洗应用了哪些规则，方便回溯 |
| `cleaning_log` | 清洗过程日志，记录删了什么、改了什么 |

其中 `cleaned_blocks[]` 保留：

| 字段 | 说明 |
|---|---|
| `block_id` | 清洗块 ID，便于内部引用和调试 |
| `block_type` | 继承自解析阶段的块类型 |
| `text` | 清洗后的文本内容 |
| `page_no` | 保留原始页码，方便回溯 |
| `line_no_start` | 保留起始行号，方便回溯 |
| `line_no_end` | 保留结束行号，方便回溯 |
| `section_hint` | 对应的章节提示，例如标题路径或附近标题 |

#### 3.1.4 结构化文档对象 `StructuredDocument`
职责：把清洗后的内容组织成“章节树 / 语义层级”。

字段说明：

| 字段 | 说明 |
|---|---|
| `doc_id` | 结构化后的文档 ID，作为检索和索引的主对象 |
| `source_id` | 关联到原始输入来源 |
| `title` | 文档标题 |
| `sections[]` | 章节列表，用树结构表达文档组织关系 |
| `outline` | 文档大纲，用于快速查看层级结构 |
| `doc_metadata` | 文档级附加信息，例如作者、标签、版本等 |

其中 `sections[]` 建议包含：

| 字段 | 说明 |
|---|---|
| `section_id` | 章节 ID，用来唯一标识一个章节节点 |
| `parent_section_id` | 父章节 ID，用来组织树形层级 |
| `section_path` | 完整章节路径，例如 `产品介绍/安装/环境要求` |
| `heading_level` | 标题层级，如 H1/H2/H3 |
| `heading_text` | 当前章节标题文本 |
| `content_blocks[]` | 当前章节下挂载的内容块列表 |

#### 3.1.5 索引文档对象 `IndexChunk`
职责：面向检索的最小单元。

字段说明：

| 字段 | 说明 |
|---|---|
| `chunk_id` | 检索最小单元 ID，向量库和 metadata 的主键之一 |
| `doc_id` | 关联到哪个结构化文档 |
| `section_id` | 关联到哪个章节节点 |
| `chunk_index` | 同一文档内的 chunk 顺序编号 |
| `text` | 送去 embedding 和检索的文本内容 |
| `token_count` | 当前 chunk 的 token 数，用于控制上下文长度 |
| `checksum` | chunk 内容摘要，用于去重和增量更新 |
| `page_range` | 覆盖的页码范围，便于引用原文 |
| `section_path` | chunk 所属章节路径，便于展示与过滤 |
| `source_spans[]` | 该 chunk 对应的原文片段位置集合 |

#### 3.1.6 文档对象流转关系
```text
RawDocument -> ParsedDocument -> CleanedDocument -> StructuredDocument -> IndexChunk
```

#### 3.1.7 处理原则
- 原始信息尽量不丢，尤其是页码、行号、标题层级
- 清洗阶段只做“去噪”，不做结构打散
- 结构化阶段负责把块组织成章节树
- 切分阶段只生产检索友好的 chunk，不再改写原文

### 3.2 Chunking（切分）
职责：将结构化内容切成可检索最小单元并保留上下文。

v0 策略：
- 固定 token 窗口（如 400~800 tokens）
- overlap（如 50~120 tokens）
- 按语义边界优先（标题/段落）

chunk 元数据：
- `chunk_id`
- `doc_id`
- `chunk_index`
- `text`
- `token_count`
- `section_path`
- `created_at`

### 3.3 Embedding（向量化）
职责：将 chunk 转为向量。

v0 要点：
- 统一 embedding 模型版本
- 批处理入库
- 幂等更新（同 `chunk_id + model_version` 不重复写）

### 3.4 Index/Storage（索引与存储）
建议采用：
- Vector DB：存 `embedding + chunk_id`
- Metadata DB：存 `chunk text + document metadata + source_spans`

最低能力：
- ANN 检索
- metadata filter（如来源、时间、标签）
- upsert / delete

### 3.5 Retrieval（召回）
v0 流程：
1. 查询预处理（去噪、语言规范化）
2. 查询向量化
3. 向量 Top-k 检索
4. 可选关键词补充召回（hybrid）
5. 可选 rerank
6. 上下文组装（去重、截断）

### 3.6 Generation（生成）
职责：使用 LLM 基于检索内容回答。

v0 Prompt 约束：
- 只基于给定 context 作答
- 信息不足时明确说“不确定/未找到”
- 输出引用（doc_id/chunk_id）

输出结构建议：
- `answer`
- `citations[]`
- `confidence`（规则分数）
- `trace_id`

### 3.7 Evaluation（评估）
先做离线评估集：
- 指标：Recall@k、MRR、Answer Faithfulness、Citation Precision
- 数据：人工构造 30~100 条问答对（先小样本）

---

## 4. 关键数据模型（草案）

```text
RawDocument
- source_id (PK)
- source_type
- source_uri
- file_name
- file_ext
- checksum
- size_bytes
- last_modified

ParsedDocument
- source_id (PK)
- doc_type
- title
- language
- page_items(json)
- parse_status
- parse_error

CleanedDocument
- source_id (PK)
- title
- cleaned_blocks(json)
- cleaning_rules(json)
- cleaning_log(json)

StructuredDocument
- doc_id (PK)
- source_id
- title
- outline(json)
- sections(json)
- doc_metadata(json)

Chunk / IndexChunk
- chunk_id (PK)
- doc_id (FK)
- section_id
- chunk_index
- text
- token_count
- section_path
- checksum
- page_range
- source_spans(json)

EmbeddingRecord
- chunk_id (PK part)
- model_version (PK part)
- vector
- created_at

QueryLog
- trace_id (PK)
- query
- retrieved_chunk_ids
- final_answer
- latency_ms
- created_at
```

---

## 5. API 设计（v0）

### 5.1 写入与索引
- `POST /v1/documents:ingest`：提交文档源
- `POST /v1/index:build`：触发全量/增量索引

### 5.2 检索与问答
- `POST /v1/retrieve`
  - input: `query`, `top_k`, `filters`
  - output: `chunks[]`
- `POST /v1/answer`
  - input: `query`, `top_k`, `use_rerank`
  - output: `answer`, `citations`, `trace_id`

### 5.3 观测与调试
- `GET /v1/traces/{trace_id}`：查看一次问答链路

---

## 6. 非功能要求（v0）

### 6.1 性能
- P95 问答延迟：< 3s（小规模数据）
- 单次召回：Top-5 / Top-10 可配置

### 6.2 可靠性
- 索引任务可重试
- 每步产出可落盘（便于断点恢复）

### 6.3 安全
- 基础鉴权（API Key / 内网）
- 日志脱敏（用户输入中的敏感字段）

### 6.4 可观测性
- 指标：QPS、检索耗时、生成耗时、失败率
- 日志：trace 级别贯通 ingest -> retrieve -> generate

---

## 7. 技术栈建议（v0，偏 Python）

- 服务框架：FastAPI
- 文本处理：unstructured / pypdf / markdown-it-py
- Embedding & LLM 调用：统一 provider adapter
- 向量库：Milvus / pgvector / Qdrant（三选一）
- 元数据存储：PostgreSQL
- 任务队列（可选）：Celery / RQ
- 观测：Prometheus + Grafana + OpenTelemetry（后续）

> v0 可先“单体服务 + 本地任务调度”，验证效果后再拆分。

---

## 8. 端到端流程（v0）

1. 导入文档到 Ingestion
2. 解析清洗并切分 chunk
3. 生成 embedding 并写入向量库
4. 用户发起 query
5. 检索 Top-k chunk（+可选 rerank）
6. 将 chunk 作为上下文喂给 LLM
7. 返回答案 + 引用 + trace
8. 将 query/结果写入日志用于评估

---

## 9. 里程碑计划（建议）

### M1：可运行最小闭环（1~3 天）
- 文档导入、切分、向量化、检索、回答全链路跑通
- 支持命令行或简单 API

### M2：效果优化（3~7 天）
- 调 chunk 参数
- 引入 rerank
- 建立小规模评估集并跑指标

### M3：工程化（1~2 周）
- 增量索引
- 可观测性完善
- 基础鉴权与稳定性增强

---

## 10. 已知风险与待决策

本轮统一迭代清单见：
- [docs/iterations/version-1.0-iteration-checklist.md](/Users/weiluo/study/RecallX/docs/iterations/version-1.0-iteration-checklist.md)

1. **向量库选型**：本地开发优先 pgvector，规模上来可迁 Milvus/Qdrant
2. **chunk 策略**：对效果影响大，需要基于评估集迭代
3. **rerank 成本**：提升精度但增加延迟和调用成本
4. **幻觉控制**：必须强制“仅基于检索上下文”并提供引用
5. **RawDocument 语义拆分**：当前 `index_text` 的原始文档对象同时承载来源信息、原文内容和少量运行时字段，后续接入多来源输入时容易出现字段语义混用、扩展受限和增量索引判断不清的问题，因此下一轮需要拆成“来源元信息 + 原始载荷 + 扩展 metadata”三层。

### 10.1 本次迭代事项：RawDocument 结构优化

- 拆分 `RawDocument` 的职责，明确区分来源标识、内容载荷和可扩展元数据，原因是现在的单体字段模型无法稳定覆盖文件、文本、URL、API 等多种输入形态。
- 新增 `content_type` / `mime_type` 一类字段，原因是后续解析路由需要根据内容类型做明确分发，否则同名文件扩展名或非文件输入会让解析逻辑变脆弱。
- 引入统一的扩展 `metadata` 容器，原因是作者、标签、业务域、外部 ID、语言等信息不应继续挤在固定字段里，否则每增加一种来源都要改数据结构。
- 区分 `ingested_at` 与 `last_modified`，原因是当前时间字段同时承担“源文件修改时间”和“入库时间”的含义，容易影响增量索引、重试和去重判断。
- 为 `index_text` 定义更稳定的入参契约，原因是不同入口（本地文本、上传文本、URL 抓取）现在依赖同一构造逻辑，若输入模型不统一，后续会在解析、清洗和报告生成阶段反复补兼容分支。

### 10.2 本次迭代事项：解析层升级

- 将当前 `parse raw` 的按行切分实现改为按文档类型路由的 parser 体系，原因是单一解析逻辑只能处理纯文本，遇到 Markdown、HTML、PDF 时会丢失标题层级、列表、代码块和页面位置等关键信息；好处是下游清洗、结构化和 chunking 能拿到更稳定的结构输入。
- Markdown 解析主选 `markdown-it-py + mdit-py-plugins`，原因是它对 CommonMark / GFM 兼容度高、插件机制成熟，适合稳定提取标题、列表、代码块、表格、脚注和任务列表；好处是 Markdown 不再被粗暴按行处理，结构层级更完整。
- HTML / URL 正文抽取主选 `trafilatura`，原因是它专门处理网页正文提取、去导航/广告/脚本噪声，并保留标题与段落结构；好处是 URL 导入时不会把整页模板噪声一并入库，检索信噪比更高。
- PDF 解析主选 `unstructured.partition_pdf(strategy="auto")`，原因是它对复杂版面、标题、列表、表格和扫描件场景的覆盖明显强于单纯文本抽取；好处是后续可以统一走 element 级解析，而不是只拿到一整段松散文本。
- 对复杂或扫描型 PDF，预留 `unstructured` 的 `hi_res` 与 `ocr_only` 路径；必要时以 `PyMuPDF` 作为轻量补充，原因是纯 `pypdf` 更适合简单数字化 PDF，不适合作为复杂 PDF 的主解析器；好处是能覆盖生产环境中更常见的非规整文档。
- 增加 parser fallback 与失败隔离，原因是复杂文档不应因为单个解析器失败而整条链路中断；好处是系统可以先降级产出可用结果，再逐步补全更高质量解析。
- 为解析结果补充 `parse_status`、`parse_error` 和 warnings，原因是生产环境必须能区分成功、部分成功和失败文档；好处是排障更快，也便于后续做质量统计和自动重试。
- 保留标题层级、页码、行号和正文位置元信息，原因是 RAG 检索不仅需要文本，还需要可追溯出处；好处是后续引用展示、定位原文和增量更新都会更可靠。

### 10.3 本次迭代事项：清洗层升级

- 将当前仅做空格归一化和短行过滤的 `clean` 层升级为“编码修复 + Unicode 归一化 + 模板去噪 + 敏感信息处理 + 近重复检测”的多阶段清洗管线，原因是生产环境里的脏数据问题远不止空格；好处是可以显著提升 chunk 质量和检索稳定性。
- 编码污染修复主选 `ftfy`，原因是它专门处理 mojibake、错误解码和异常字符修复；好处是可以减少网页抓取、PDF 抽取和跨系统复制文本中的乱码污染。
- Unicode 兼容归一化主选 Python 标准库 `unicodedata.normalize("NFKC")`，原因是它适合统一全角/半角、兼容字符和部分视觉等价字符；好处是检索前的文本更一致，embedding 与关键词召回更稳定。
- HTML 残留噪声清洗优先复用 `trafilatura` 的正文抽取结果，补充使用 `lxml_html_clean` 去除脚本、样式和危险标签，原因是很多 URL/HTML 文档在 parse 后仍会带模板残留；好处是减少导航、页脚、脚本碎片进入 chunk。
- 对敏感知识库预留 `Microsoft Presidio` 做 PII 检测与匿名化，原因是企业知识库常包含手机号、邮箱、证件号、地址等敏感字段；好处是后续上线时可以降低隐私泄露风险。
- 近重复文本检测预留 `datasketch` 的 `MinHash/LSH` 路径，原因是文档页眉页脚、重复模板和多版本复制文本会污染向量库；好处是可降低重复 chunk 对召回排序的干扰。
- 清洗结果需要输出 `cleaning_rules`、`cleaning_log`、warnings 和 drop reason，原因是生产级清洗必须可解释、可回溯；好处是可以快速判断“哪些内容被改了、删了、为什么删”。

### 10.4 本次迭代事项：结构化层升级

- 将当前只生成单一章节的 `StructureService` 升级为基于 `DoclingDocument` 的统一结构中间表示，原因是单章节模型无法表达真实文档中的标题层级、正文块、列表、表格和阅读顺序；好处是后续检索和展示都能建立在更准确的结构树上。
- 优先使用 Docling 的 `body` 树、`groups`、`texts` 和 `tables` 组织结构，原因是它本身就是面向文档转换和布局理解的生产级结构模型；好处是不同格式文档可以统一映射到一套 IR，减少为每种格式分别写结构逻辑的成本。
- 保留段落、表格、列表、图片说明和章节路径，原因是 RAG 不只需要“读到文本”，更需要“知道文本属于哪里”；好处是 chunk 边界更自然，引用定位更准确。
- 为结构化结果补充 `outline`、`section_path`、`parent_section_id` 和结构质量日志，原因是生产环境需要排查章节断裂、标题误判和阅读顺序错乱；好处是结构问题可以被快速定位和修复。
- 对复杂 PDF、Word、HTML 文档优先走 Docling 结构化路径，原因是它比手写树构建更适合处理复杂版面和跨格式转换；好处是后续可以把结构层和 chunk 层解耦，减少链路耦合。

#### 10.4.1 结构模型字段扩展

- `StructuredDocument` 需要从当前的 `title + sections + outline + doc_metadata` 扩展为同时保留 `body_items`、`tables`、`figures`、`furniture`、`structure_warnings` 和 `provenance_summary`，原因是生产级结构层不应只输出章节树，还要显式标记哪些内容属于正文、表格、图片说明和非正文区域；好处是 chunk、引用和展示层可以分别消费不同元素。
- `Section` 需要补充 `child_section_ids`、`content_block_ids`、`page_range`、`block_types` 和 `source_spans`，原因是只有标题文本不足以支撑后续精确切块和引用；好处是 section 可以真正成为 chunk 的自然边界。

#### 10.4.2 DoclingDocument 到 StructuredDocument 的映射规则

- Docling 的 `Title / Section Header / Paragraph / List Item / Code` 默认映射到正文 section 流，原因是这些元素最适合组成可检索主上下文；好处是主 chunk 流保持高相关、低噪声。
- Docling 的 `Table` 不直接并入普通段落，而是单独保留为结构化 table 元素，并按需要生成表格摘要或单独 table chunk，原因是表格若直接扁平化为正文通常会破坏语义边界；好处是后续可以按表格问答、表格检索或表格摘要单独处理。
- Docling 的 `Picture / Caption` 作为 figure side channel 保留，caption 可按配置并入邻近 section，原因是图片说明有时有检索价值，但图片占位本身不适合直接进入普通 chunk；好处是既保留多模态扩展空间，也不污染主文本流。
- Docling 的 `furniture`（页眉、页脚、页码、重复装饰文本）默认不进入主 chunk 流，原因是这类内容高度重复、低信息密度；好处是减少重复 chunk 和模板噪声。

#### 10.4.3 Chunk 消费契约

- `chunk` 层默认只消费 section 内的正文段落、列表和代码块，并遵循阅读顺序拼接，原因是主 chunk 应围绕语义连续正文构建；好处是召回结果更稳定、上下文更自然。
- 表格、图片说明和附录元信息使用独立 chunk 策略，不与普通正文共享同一种切分规则，原因是不同元素的信息密度和边界规则完全不同；好处是可针对不同元素做差异化检索与生成。
- `chunk` 生成时必须保留 `section_path`、`block_types`、`page_range` 和 `source_spans`，原因是结构层提供的信息必须完整传递给检索层；好处是回答引用、原文定位和 chunk 调试会更可靠。

#### 10.4.4 结构质量验证

- 结构层需要输出 `structure_warnings`，至少覆盖“孤立标题”“空 section”“阅读顺序异常”“重复 furniture 误入正文”等问题，原因是结构化质量不会天然正确；好处是问题可以在索引阶段提前暴露，而不是到检索质量下降时才排查。
- 为结构层增加最小评测指标，例如 section 数、平均 section 深度、非正文占比、table/figure 命中率，原因是没有指标就无法判断结构优化是否真的生效；好处是结构优化可以进入可度量迭代，而不是凭感觉改。

---

## 11. 下一步建议

先按 v0 快速起一个“最小可用实现”，并同步确定 3 个关键参数默认值：
- `chunk_size`
- `chunk_overlap`
- `top_k`

确定后即可进入代码实现阶段。
