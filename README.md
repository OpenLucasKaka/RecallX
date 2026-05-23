# RecallX

工程化最小 RAG 骨架（本地索引 + 检索 + 生成）。

## 当前迭代事项

统一迭代清单见：
- [docs/iterations/version-1.0-iteration-checklist.md](/Users/weiluo/study/RecallX/docs/iterations/version-1.0-iteration-checklist.md)

当前已完成的第一阶段实现：
- `RawDocument` 已升级为更稳定的输入模型，并新增 `RawDocumentBuilder` 统一收口 `text/file/upload/url` 来源构造逻辑。
- `ParserService` 已改为 registry 路由，第一阶段已落地 `TextParser`、`MarkdownParser`、`HtmlParser`。
- `CleanerService` 已落地 `ftfy` 编码修复、`NFKC` Unicode 归一化和空白归一化三阶段基础清洗。
- `StructureService` 已从单 section 升级为基于标题块的多 section 结构构建。

- 重构 `RawDocument` 的来源与载荷定义，拆分原始内容、来源元信息和扩展 metadata，解决后续接入 PDF / HTML / URL / API 时字段语义混乱、扩展能力不足的问题。
- 为 `index_text` 补充更稳定的文档输入契约，减少不同来源内容在解析、清洗、入库阶段的兼容分支，降低后续维护成本。
- 升级 `parse raw` 的解析层，把当前按行切分的占位实现改成按类型路由的 parser 体系，支持 `txt / markdown / html / pdf` 的差异化处理，解决不同文档格式被同一种逻辑粗暴处理导致的结构丢失、噪声过多和检索质量不稳定问题。
- 明确解析组件选型：Markdown 统一用 `markdown-it-py + mdit-py-plugins`（`front_matter / gfm / footnote / deflist / tasklists`），HTML / URL 统一用 `trafilatura`，PDF 主解析统一用 `unstructured.partition_pdf(strategy="auto")`，解决“文本能抽到但结构、正文和版面信息不稳定”的实际问题，并让不同格式的解析策略可维护、可替换。
- 对复杂或扫描型 PDF 保留 `unstructured` 的 `hi_res / ocr_only` 降级路径，必要时再用更轻量的 `PyMuPDF` 作为结构补充，解决纯文本抽取无法覆盖图片型、双栏型和表格型 PDF 的问题。
- 升级 `clean` 清洗层，避免只做空格归一化；明确引入 `ftfy` 处理 mojibake 和编码污染、`unicodedata.normalize("NFKC")` 处理全半角与 Unicode 兼容归一化、`trafilatura` / `lxml_html_clean` 处理 HTML 残留噪声，解决“文本看似可读但脏字符、模板噪声、控制字符和格式污染会拉低检索质量”的问题。
- 对敏感知识库预留 `Microsoft Presidio` 的 PII 检测与匿名化能力，对重复内容预留 `datasketch` 的 `MinHash/LSH` 去重路径，解决知识入库中的隐私泄漏风险和近重复 chunk 污染问题。
- 升级 `structure` 层，改为以 `DoclingDocument` 作为统一结构中间表示，利用其 `body` 树、`groups`、`texts`、`tables` 和阅读顺序信息构建章节层级，解决当前只生成单一章节、无法表达真实文档层次和元素关系的问题。
- 对复杂 PDF、Word、HTML 等文档优先走 Docling 的结构化表示，原因是它本身就是面向文档转换和布局理解的生产级工具；好处是标题层级、表格、图片、列表和正文顺序可以在同一结构模型里统一处理，后续 chunk 和引用也更稳定。
- 将结构层进一步细化为“结构 IR 映射规则 + 元素分流规则 + chunk 消费契约”：章节标题、正文段落、列表默认进入主 chunk 流；表格、图片说明、页眉页脚和附录元信息分别保留独立通道，解决所有内容被混入一个 section 后检索噪声高、引用边界不清的问题。
- 为解析结果补充状态、告警和回退信息，便于定位坏文档、半成功文档和低质量抽取结果，减少线上排查成本。
- 同步更新文档设计说明，确保代码实现、项目介绍和迭代计划三者保持一致，避免“实现已变更但文档仍停留在旧模型”的问题。

## 目录结构

- `src/rag_app/api`: FastAPI 路由与依赖装配
- `src/rag_app/core`: 配置
- `src/rag_app/domain`: 核心领域对象
- `src/rag_app/services`: 解析/清洗/结构化/切分
- `src/rag_app/infra`: 外部依赖适配（LLM/Embedding/Vector）
- `src/rag_app/pipelines`: 端到端索引与问答流程
- `src/rag_app/schemas`: API 请求响应对象
- `tests`: 基础测试

## 快速开始

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e .
cp .env.example .env
./scripts/run_server.sh
```

## API

1. `POST /v1/documents:ingest`
```json
{"file_path":"/abs/path/to/file.md"}
```
2. `POST /v1/answer`
```json
{"query":"这份文档讲了什么？","top_k":5}
```
