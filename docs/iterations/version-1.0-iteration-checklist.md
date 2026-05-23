# RecallX Version 1.0 迭代设计

> 当前分支：`version1.0`
> 文档目的：作为 `version1.0` 分支的统一迭代设计入口，明确本轮要优化的内容、设计方案、具体实现方式、选型原因、预期收益和验证方法。

---

## 1. 本轮迭代目标

当前 RecallX 已具备最小可运行链路：

- 文本进入 `index_text`
- 经过 `parse -> clean -> structure -> chunk`
- 生成 embedding 并写入向量库
- 通过问答接口完成最小 RAG 闭环

但现阶段整体仍属于“demo 级骨架”，核心问题不是“不能运行”，而是“输入模型、解析质量、清洗质量、结构质量都不足以支撑生产级文档”。

因此 `version1.0` 的目标不是继续堆功能，而是先把**文档入库前的基础处理链路**做扎实，形成后续检索优化、rerank、评测和线上化的稳定基础。

本轮明确聚焦四层基础能力：

1. `RawDocument` 输入模型升级
2. `parse` 解析层升级
3. `clean` 清洗层升级
4. `structure` 结构化层升级

本轮暂不进入：

- 检索策略优化
- rerank
- 生成层 Prompt 设计增强
- 多租户权限体系
- 调度系统拆分

原因：
- 现在最主要的问题不是“检索算法不够强”，而是“上游文本处理质量太低”。
- 如果输入模型、解析层和结构层不稳定，后面的检索与生成优化很容易建立在脏数据上，投入大但收益不稳。

---

## 2. 当前问题总览

### 2.1 输入层问题

当前 `RawDocument` 同时承载：

- 来源信息
- 文件信息
- 时间信息
- 原始文本载荷

这会导致几个直接问题：

- 字段职责混杂，后续接入 `file / upload / url / api` 时会越来越难扩展
- `file_ext` 被过度用于推断内容类型，不够可靠
- `last_modified` 语义不清，混淆了“源内容修改时间”和“入库处理时间”
- 作者、标签、语言、业务域、外部 ID 等可变信息没有正式位置

### 2.2 解析层问题

当前 `ParserService` 的核心逻辑本质上是：

- `splitlines()`
- `normalize_whitespace()`
- 如果以 `#` 开头就视为标题

这只适合最简单的纯文本场景，不适合：

- Markdown 真实结构
- HTML / URL 正文抽取
- PDF 复杂版面
- 表格、列表、代码块、标题层级、扫描件

### 2.3 清洗层问题

当前 `CleanerService` 只做了：

- 空格归一化
- 过滤过短文本

这无法解决生产中更常见的问题：

- 编码污染、乱码、mojibake
- Unicode 不一致
- HTML 模板噪声和残留标签
- 敏感信息泄漏
- 重复模板和近重复 chunk 污染

### 2.4 结构层问题

当前 `StructureService` 会把所有内容塞进一个 section：

- 没有真实章节树
- 没有 section 父子关系
- 没有表格/图片说明/页眉页脚分流
- 没有结构质量评估

这意味着：

- chunk 边界不自然
- 引用定位不稳定
- 复杂文档结构几乎全部丢失

---

## 3. 迭代总原则

本轮实施遵循以下原则：

### 3.1 先建立稳定中间表示，再谈效果优化

先保证：

- 输入模型稳定
- 解析结构稳定
- 清洗规则可解释
- 结构树可追溯

原因：
- 检索和生成质量上限高度依赖上游文档结构质量。

### 3.2 不用“一个通用库打天下”

不同文档类型采用不同主能力：

- Markdown：结构语法优先
- HTML / URL：正文抽取优先
- PDF：布局和元素识别优先

原因：
- 各文档类型问题不同，统一处理往往会劣化为最低公共能力。

### 3.3 中间结果必须可解释

每一层都要能回答：

- 输入是什么
- 输出是什么
- 丢了什么
- 为什么丢
- 哪一步失败

原因：
- 生产级链路不怕复杂，怕的是出了问题无法定位。

---

## 4. 模块一：RawDocument 输入模型升级

### 4.1 迭代目标

将当前“单体字段模型”升级为“来源元信息 + 内容载荷 + 扩展 metadata”的稳定输入契约。

### 4.2 当前问题

当前 `RawDocument` 的字段设计过于扁平，导致：

- 来源和载荷混在一起
- 时间字段语义不明确
- 内容类型推断过于依赖扩展名
- 业务元信息没有正式位置

### 4.3 具体怎么做

#### 方案 A：重构 `RawDocument` 字段

将 `RawDocument` 调整为至少包含以下语义分组：

- 来源标识：
  - `source_id`
  - `source_type`
  - `source_uri`
- 展示与识别信息：
  - `source_name`
  - `file_ext`
  - `content_type`
  - `mime_type`
- 时间信息：
  - `last_modified`
  - `ingested_at`
- 内容载荷：
  - `raw_text`
  - 后续可扩展 `raw_bytes` / `raw_path`
- 扩展元数据：
  - `metadata: dict[str, Any]`

#### 方案 B：统一 `index_text` 输入契约

将目前来自：

- `index_file`
- `ingest_upload`
- `ingest_text`
- `ingest_url`

这些入口的构造逻辑统一到一个稳定的 raw document builder 中。

### 4.4 为什么这样做

- 当前系统还在扩展期，输入来源会持续增加。
- 如果不先统一输入模型，后面 parse / clean / structure 层会不断出现“针对来源做特判”的分支。
- 这类分支越积越多，最终会让整个链路非常脆。

### 4.5 预期收益

- 输入模型语义更清晰
- 后续来源扩展成本下降
- 解析分发更可靠
- 增量索引和去重判断基础更稳定

### 4.6 验证方式

- 为 `index_text` 和 `index_file` 增加输入模型测试
- 验证不同来源构造出的 `RawDocument` 字段完整且语义一致
- 验证 `content_type/mime_type` 分发逻辑符合预期

---

## 5. 模块二：Parse 解析层升级

### 5.1 迭代目标

把当前占位解析器升级为“按文档类型路由的生产级 parser 体系”。

### 5.2 设计核心

解析层要做的不是简单“把文本拆开”，而是为后续 clean / structure 提供**高质量、低歧义、可追溯的结构块**。

因此解析层应该具备：

- 不同文档类型独立 parser
- 统一输出 `ParsedDocument / ParsedBlock`
- 可回退、可告警、可追踪

### 5.3 明确选型

#### Markdown

主解析器：

- `markdown-it-py`
- `mdit-py-plugins`

启用方向：

- 标题层级
- 列表
- 代码块
- 表格
- 脚注
- task list

为什么选它：

- 对 CommonMark / GFM 支持成熟
- 有稳定插件体系
- 比手写 `#` 判断更可靠

#### HTML / URL

主解析器：

- `trafilatura`

为什么选它：

- 专注正文抽取
- 能较好去除导航、广告、脚本等模板噪声
- 比只靠 DOM 清洗更适合作为 RAG 文本入口

#### PDF

主解析器：

- `unstructured.partition_pdf(strategy="auto")`

补充路径：

- `hi_res`
- `ocr_only`
- `PyMuPDF`

为什么这样选：

- `unstructured` 更适合复杂版面、表格、扫描件和布局理解
- `PyMuPDF` 可用于轻量补充和特殊场景
- `pypdf` 不适合作为复杂 PDF 主解析器

### 5.4 具体怎么做

#### 方案 A：引入 parser registry

实现一层 parser registry / adapter：

- `TextParser`
- `MarkdownParser`
- `HtmlParser`
- `PdfParser`

由 `content_type / mime_type / file_ext` 决定路由顺序。

#### 方案 B：统一输出模型

所有 parser 输出统一的：

- `ParsedDocument`
- `ParsedBlock`

并补充：

- `parse_status`
- `parse_error`
- `warnings`
- `parser_name`

#### 方案 C：保留可追溯位置

尽可能保留：

- 标题层级
- 页码
- 行号
- block type
- bbox / provenance（能拿到时）

### 5.5 为什么这样做

- parse 是所有后续模块的输入基准。
- 如果 parse 质量差，clean 再强也很难弥补结构丢失。
- 生产级文档解析的核心不是“抽到字”，而是“抽到结构正确的字”。

### 5.6 预期收益

- 真实文档结构保留更多
- chunk 质量显著提升
- 出现坏文档时更容易定位解析器问题

### 5.7 验证方式

- 为 txt / markdown / html / pdf 分别建立 parser 测试样例
- 验证标题、列表、代码块、表格和页码等是否能正确输出
- 验证 fallback 生效时能记录原因

---

## 6. 模块三：Clean 清洗层升级

### 6.1 迭代目标

把当前“空格归一化”升级为“多阶段清洗管线”。

### 6.2 清洗层职责边界

清洗层不负责重新理解文档结构，它负责：

- 修复脏字符
- 统一文本表现形式
- 去除明显噪声
- 脱敏
- 去近重复污染
- 输出可解释清洗日志

### 6.3 明确选型

#### 编码污染修复

主选：

- `ftfy`

用途：

- 修复 mojibake
- 修复错误解码
- 修复异常字符

#### Unicode 归一化

主选：

- `unicodedata.normalize("NFKC")`

用途：

- 统一全角 / 半角
- 统一兼容字符
- 减少视觉相近但编码不同导致的检索偏差

#### HTML 残留清洗

主选：

- `trafilatura` 正文结果优先
- `lxml_html_clean` 作为残留 HTML 清洗补充

用途：

- 去脚本
- 去样式
- 去模板残留

#### 敏感信息处理

预留：

- `Microsoft Presidio`

用途：

- 检测和匿名化手机号、邮箱、证件号、地址等 PII

#### 近重复检测

预留：

- `datasketch`
- `MinHash / MinHashLSH`

用途：

- 检测页眉页脚重复
- 检测模板文重复段
- 检测多版本内容重复污染

### 6.4 具体怎么做

将 `CleanerService` 拆成多 stage：

1. `encoding_fix_stage`
2. `unicode_normalize_stage`
3. `whitespace_and_control_stage`
4. `html_residue_clean_stage`
5. `pii_stage`（可配置）
6. `near_duplicate_stage`（可配置）
7. `quality_filter_stage`

每个 stage 都输出：

- 应用规则名
- 修改计数
- 删除计数
- warning

### 6.5 为什么这样做

- 文本脏数据的来源复杂，不能继续靠一个函数处理所有问题。
- 分 stage 可以让每类问题用最合适的工具解决。
- 后续如果某一步效果不好，可以单独调优或关闭，不影响整个清洗层。

### 6.6 预期收益

- 文本一致性更强
- 模板噪声减少
- 向量库污染下降
- 后续上线时隐私风险更可控

### 6.7 验证方式

- 建立包含乱码、全角字符、HTML 残留、敏感字段、重复段的测试样例
- 验证 `cleaning_rules`、`cleaning_log`、warnings 是否完整输出
- 验证清洗前后文本是否更适合 chunk 和 embedding

---

## 7. 模块四：Structure 结构化层升级

### 7.1 迭代目标

将当前“所有内容只进一个 section”的结构层，升级为“基于统一 IR 的生产级结构化层”。

### 7.2 明确选型

主结构中间表示：

- `DoclingDocument`

为什么选它：

- 它天然支持 document hierarchy
- 支持正文树、groups、texts、tables、pictures、furniture
- 更适合承接复杂文档的结构表达

### 7.3 具体怎么做

#### 方案 A：扩展 `StructuredDocument`

从当前仅包含：

- `title`
- `sections`
- `outline`
- `doc_metadata`

扩展为显式区分：

- `sections`
- `body_items`
- `tables`
- `figures`
- `furniture`
- `structure_warnings`
- `provenance_summary`

#### 方案 B：扩展 `Section`

新增字段：

- `child_section_ids`
- `content_block_ids`
- `page_range`
- `block_types`
- `source_spans`

#### 方案 C：明确元素映射规则

正文主流：

- Title
- Section Header
- Paragraph
- List Item
- Code

独立 side channel：

- Table
- Picture / Caption
- furniture（页眉页脚页码）

#### 方案 D：和 chunk 层建立明确契约

主 chunk 流只消费：

- section 内正文
- 列表
- 代码块

独立策略消费：

- 表格
- 图片说明
- 附录元信息

### 7.4 为什么这样做

- 结构层的作用不是“多包一层对象”，而是把文档组织关系变成后续可利用的信号。
- 如果表格、页眉页脚、图片说明全部混到正文里，检索质量会持续下降。
- 如果 section 没有父子关系和来源范围，引用和 chunk 都会变脆。

### 7.5 预期收益

- 章节边界更真实
- chunk 更自然
- 表格和正文不互相污染
- 回答引用更容易回到原文位置

### 7.6 结构质量验证

结构层要输出至少以下质量信息：

- `structure_warnings`
- section 数
- 平均 section 深度
- 非正文占比
- table / figure 命中率

原因：

- 没有结构指标，就无法判断结构优化是否真的有效。

### 7.7 验证方式

- 为 markdown / html / pdf 建立结构化测试样例
- 验证多级标题是否生成父子 section
- 验证表格是否被正确分流
- 验证 furniture 是否默认不进入主 chunk 流

---

## 8. 实施顺序

本轮建议按以下顺序推进：

### 第 1 步：RawDocument 输入模型升级

原因：

- parse / clean / structure 都依赖输入契约

### 第 2 步：Parse 解析层升级

原因：

- 解析层决定 clean 和 structure 能拿到什么质量的输入

### 第 3 步：Clean 清洗层升级

原因：

- 先有高质量 parse，再做针对性清洗收益更高

### 第 4 步：Structure 结构化层升级

原因：

- 结构层依赖 parse 和 clean 的结果稳定下来后再建统一 IR 更合理

---

## 9. 本轮文档同步要求

后续 `version1.0` 分支上的每次实现都必须同步更新：

- `README.md`
- `docs/rag-system-design-v0.md`
- `docs/iterations/version-1.0-iteration-checklist.md`

更新规则：

- 如果实现方案变更，更新本设计文档中的“具体怎么做”和“为什么这样做”
- 如果只是实现进度变化，补充当前状态
- 如果引入新依赖，必须在设计文档中记录选型原因

---

## 10. 当前状态

- [x] `version1.0` 分支已建立
- [x] `version1.0` 统一迭代设计已建立
- [x] `RawDocument` 输入模型第一阶段已实现：字段升级、`RawDocumentBuilder`、`index_raw()` 链路已落地
- [x] `parse` 解析层第一阶段已实现：`ParserService` registry、`TextParser`、`MarkdownParser`、`HtmlParser` 已落地
- [x] `clean` 清洗层第一阶段已实现：`ftfy + NFKC + whitespace` 三阶段已落地
- [x] `structure` 结构化层第一阶段已实现：按标题块切分的多 `section` 版本已落地
- [ ] `pdf` 完整解析链路未开始
- [ ] `Docling` 原生结构接入未开始
- [ ] `Presidio` / `datasketch` 可选能力未开始

---

## 11. 技术落地设计

这一节用于补足“实现细节”，明确本轮实际要改哪些文件、引入哪些依赖、增加哪些类和函数，以及调用链如何变化。目标是让后续实现时不再依赖口头解释。

### 11.1 依赖选型与引入策略

本轮计划引入的核心依赖如下：

#### 解析层

- `markdown-it-py`
- `mdit-py-plugins`
- `trafilatura`
- `unstructured[pdf]`
- `pymupdf`

用途说明：

- `markdown-it-py + mdit-py-plugins`：用于 Markdown token 级解析，提取标题、列表、代码块、表格、脚注和 task list。
- `trafilatura`：用于 HTML / URL 正文抽取，优先获得较干净的正文和标题。
- `unstructured[pdf]`：作为复杂 PDF 主解析器，提供 element 级输出。
- `pymupdf`：作为 PDF 轻量补充路径，用于部分布局或性能敏感场景。

#### 清洗层

- `ftfy`
- `lxml_html_clean`
- `datasketch`

预留或按需接入：

- `presidio-analyzer`
- `presidio-anonymizer`

用途说明：

- `ftfy`：修复编码污染和 mojibake。
- `lxml_html_clean`：做 HTML 残留标签清洗。
- `datasketch`：近重复段检测。
- `Presidio`：敏感字段检测和匿名化，默认设计为可选开关。

#### 结构层

- `docling`

用途说明：

- 作为结构中间表示和复杂文档结构统一映射目标。

依赖引入策略：

- 第一批必须落地：`markdown-it-py`、`mdit-py-plugins`、`trafilatura`、`ftfy`
- 第二批随 PDF/结构层实现引入：`unstructured[pdf]`、`pymupdf`、`docling`
- 第三批按开关接入：`presidio-*`、`datasketch`

这样分批的原因：

- 避免一次引入过多重依赖导致排障困难。
- 先把 Markdown / HTML / 基础 clean 路径做稳定，再推进 PDF 和结构层。

### 11.2 文件改动范围

本轮会涉及以下核心文件：

#### 需要修改

- `pyproject.toml`
- `src/rag_app/domain/models.py`
- `src/rag_app/pipelines/index_pipeline.py`
- `src/rag_app/api/routes.py`
- `src/rag_app/services/parser_service.py`
- `src/rag_app/services/cleaner_service.py`
- `src/rag_app/services/structure_service.py`

#### 预计新增

- `src/rag_app/services/raw_document_builder.py`
- `src/rag_app/services/parsers/base.py`
- `src/rag_app/services/parsers/text_parser.py`
- `src/rag_app/services/parsers/markdown_parser.py`
- `src/rag_app/services/parsers/html_parser.py`
- `src/rag_app/services/parsers/pdf_parser.py`
- `src/rag_app/services/cleaning_stages.py`
- `src/rag_app/services/structure_mappers.py`
- `tests/test_raw_document_builder.py`
- `tests/test_parser_service.py`
- `tests/test_cleaner_service.py`
- `tests/test_structure_service.py`

文件职责说明：

- `raw_document_builder.py`：统一构造 `RawDocument`，收口各入口的输入拼装。
- `services/parsers/*`：按类型拆分 parser，避免 `ParserService` 继续膨胀。
- `cleaning_stages.py`：把清洗逻辑拆为独立 stage 函数，方便组合与测试。
- `structure_mappers.py`：专门负责 `DoclingDocument -> StructuredDocument` 的映射。

### 11.3 RawDocument 技术设计

#### 数据模型调整

`RawDocument` 建议调整为：

```python
@dataclass
class RawDocument:
    source_id: str
    source_type: str
    source_uri: str
    source_name: str
    file_ext: str
    content_type: str
    mime_type: str
    checksum: str
    size_bytes: int
    last_modified: datetime | None
    ingested_at: datetime
    raw_text: str
    metadata: dict[str, Any] = field(default_factory=dict)
```

补充说明：

- `source_name` 替代当前更偏文件语义的 `file_name`
- `content_type` 用于内部业务分类，例如 `text / markdown / html / pdf`
- `mime_type` 保留真实 MIME，例如 `text/markdown`、`text/html`
- `last_modified` 允许为空，因为 inline text / upload 不一定有可信源时间

#### 构造入口

新增 `RawDocumentBuilder`：

```python
class RawDocumentBuilder:
    def from_text(...)
    def from_file(...)
    def from_upload(...)
    def from_url(...)
```

调用关系：

- `routes.py` 不再自己猜 `file_ext`
- `index_pipeline.py` 不再直接手写 `RawDocument(...)`
- 所有入口统一调用 `RawDocumentBuilder`

#### content_type 判定规则

优先级：

1. 显式传入的 `mime_type`
2. `source_type`
3. `file_ext`
4. 内容启发式判断

启发式判断规则：

- 包含 `<html` / `<!doctype html` / 明显标签结构：判为 `html`
- 扩展名 `.md` / `.markdown`：判为 `markdown`
- 扩展名 `.pdf`：判为 `pdf`
- 默认：`text`

这样设计的原因：

- 不能再只依赖扩展名
- 但也不能完全依赖正文猜测，所以需要多层兜底

### 11.4 Parse 技术设计

#### 总体架构

`ParserService` 调整为“路由器”而不是“实际解析器”：

```python
class ParserService:
    def __init__(self) -> None:
        self.parsers = {
            "text": TextParser(),
            "markdown": MarkdownParser(),
            "html": HtmlParser(),
            "pdf": PdfParser(),
        }

    def parse(self, raw: RawDocument) -> ParsedDocument:
        parser = self._resolve_parser(raw)
        return parser.parse(raw)
```

新增统一接口：

```python
class BaseParser(Protocol):
    parser_name: str
    def parse(self, raw: RawDocument) -> ParsedDocument: ...
```

#### ParsedBlock 字段扩展

建议把 `ParsedBlock` 扩展为：

```python
@dataclass
class ParsedBlock:
    page_no: int
    block_type: str
    text: str
    heading_level: int = 0
    line_no_start: int = 0
    line_no_end: int = 0
    bbox: tuple[float, float, float, float] | None = None
    metadata: dict[str, Any] = field(default_factory=dict)
```

原因：

- 结构层后续需要显式拿到标题层级
- PDF / HTML 可能需要 bbox 或 provenance 辅助结构化

#### ParsedDocument 字段扩展

建议补充：

```python
@dataclass
class ParsedDocument:
    source_id: str
    doc_type: str
    title: str
    language: str
    page_items: list[ParsedBlock]
    parse_status: str
    parse_error: str = ""
    parser_name: str = ""
    warnings: list[str] = field(default_factory=list)
```

#### 各 parser 实现细节

##### TextParser

职责：

- 处理最简单纯文本
- 保留按行块和基本标题猜测

实现方式：

- 继续基于 `splitlines`
- 但只作为兜底 parser

##### MarkdownParser

职责：

- 使用 `markdown-it-py` token 流构造 `ParsedBlock`

实现方式：

- 读取 token stream
- `heading_open/close` 提取标题及 `heading_level`
- `paragraph_open/close` 提取段落
- `bullet_list` / `ordered_list` 提取列表项
- `fence` / `code_block` 提取代码块

理由：

- 不能继续按行判断 Markdown 结构

##### HtmlParser

职责：

- 先用 `trafilatura.extract()` 抽正文
- 再基于清洗后的正文或 HTML 片段生成块

实现方式：

- 优先抽取 title + main text
- 若正文抽取失败，回退到去标签纯文本路径
- 记录 warnings，例如 `trafilatura_failed_fallback_to_plaintext`

##### PdfParser

职责：

- 优先 `unstructured.partition_pdf(strategy="auto")`
- 将 element 映射为 `ParsedBlock`

fallback：

1. `strategy="auto"`
2. `strategy="hi_res"` 或 `ocr_only`（按配置）
3. `PyMuPDF` 提取文本
4. 再失败则返回 `parse_status="failed"`

原因：

- PDF 是最不稳定的输入类型，必须显式设计 fallback

### 11.5 Clean 技术设计

#### 总体架构

`CleanerService` 改为管线式：

```python
class CleanerService:
    def clean(self, parsed: ParsedDocument) -> CleanedDocument:
        blocks = parsed.page_items
        blocks = self._encoding_fix(blocks)
        blocks = self._unicode_normalize(blocks)
        blocks = self._whitespace_clean(blocks)
        blocks = self._html_residue_clean(blocks)
        blocks = self._quality_filter(blocks)
        ...
```

更稳的拆法：

- `cleaning_stages.py` 中放纯函数
- `CleanerService` 只负责 orchestrate 和记录日志

#### CleanedBlock 字段扩展

建议增加：

```python
@dataclass
class CleanedBlock:
    block_id: str
    block_type: str
    text: str
    page_no: int
    line_no_start: int
    line_no_end: int
    section_hint: str = ""
    drop_reason: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)
```

#### CleanedDocument 字段扩展

建议增加：

```python
@dataclass
class CleanedDocument:
    source_id: str
    title: str
    cleaned_blocks: list[CleanedBlock]
    cleaning_rules: list[str]
    cleaning_log: dict[str, int]
    warnings: list[str] = field(default_factory=list)
```

#### 各 stage 实现细节

##### encoding_fix_stage

技术：

- `ftfy.fix_text(text)`

输出：

- 统计修复次数
- 若修复前后差异过大，记录 warning

##### unicode_normalize_stage

技术：

- `unicodedata.normalize("NFKC", text)`

##### whitespace_and_control_stage

技术：

- 统一空白
- 清理不可见控制字符
- 保留段落必要换行

##### html_residue_clean_stage

技术：

- 若 block 标记为 HTML 残留，使用 `Cleaner` 去脚本/样式
- 再抽纯文本

##### quality_filter_stage

规则：

- 过滤过短纯噪声块
- 过滤仅符号块
- 过滤重复页眉页脚块

##### pii_stage / duplicate_stage

实现方式：

- 先设计接口，不默认强启
- 通过配置决定是否启用

### 11.6 Structure 技术设计

#### 总体架构

当前 `StructureService` 直接构一个 section，这一层要拆成两步：

1. `cleaned blocks -> intermediate structure hints`
2. `Docling-like structure mapping -> StructuredDocument`

考虑到当前系统未直接从 parser 输出 `DoclingDocument`，第一版实施方式建议是：

- 保持项目内 `StructuredDocument`
- 引入 `structure_mappers.py`
- 先按 Docling 的结构理念扩展本地模型
- 后续再逐步接 Docling 原生对象

这样做的原因：

- 直接把全链路一次性切到 Docling 风险太大
- 先让本地结构模型和 Docling 对齐，后续迁移成本更低

#### StructuredDocument 字段扩展

建议改为：

```python
@dataclass
class StructuredDocument:
    doc_id: str
    source_id: str
    title: str
    sections: list[Section]
    outline: list[str]
    doc_metadata: dict[str, str]
    body_items: list[CleanedBlock] = field(default_factory=list)
    tables: list[dict[str, Any]] = field(default_factory=list)
    figures: list[dict[str, Any]] = field(default_factory=list)
    furniture: list[CleanedBlock] = field(default_factory=list)
    structure_warnings: list[str] = field(default_factory=list)
    provenance_summary: dict[str, Any] = field(default_factory=dict)
```

#### Section 构建规则

第一版规则：

- `block_type == "title"` 触发新 section
- `heading_level` 决定父子关系
- 非标题块归属最近的可见 section

需要维护一个 heading stack：

```python
stack: list[Section]
```

算法：

1. 遇到更深层标题，压栈为子 section
2. 遇到同层标题，关闭当前 section，创建兄弟 section
3. 遇到更浅层标题，回退到对应层级后创建新 section

#### 元素分流规则

正文主流：

- `title`
- `paragraph`
- `list_item`
- `code`

独立 side channel：

- `table`
- `figure_caption`
- `furniture`

页眉页脚识别策略：

- 页码重复
- 多页出现相同短文本
- 低信息密度且固定位置重复

#### chunk 消费契约

`ChunkerService` 后续默认只消费：

- section 内主正文 block

不直接消费：

- `furniture`
- 原始 `tables`
- `figures`

表格和图片说明后续可扩为独立 chunk 类型。

### 11.7 调用链变更

改造后的索引链路建议变为：

```text
routes/api
  -> RawDocumentBuilder
  -> IndexPipeline.index_raw(raw)
  -> ParserService.parse(raw)
  -> CleanerService.clean(parsed)
  -> StructureService.structure(cleaned)
  -> ChunkerService.chunk(structured)
  -> embed + upsert
```

对应实现建议：

- `IndexPipeline` 新增 `index_raw(raw: RawDocument)`
- `index_text()` 只负责委托 builder + `index_raw()`
- 所有 ingest 入口统一先构造 raw，再进入统一索引链路

### 11.8 测试设计

#### RawDocument

- `test_build_raw_from_text`
- `test_build_raw_from_upload`
- `test_build_raw_from_url`

验证点：

- `content_type`
- `mime_type`
- `metadata`
- `ingested_at / last_modified`

#### Parser

- `test_markdown_parser_preserves_heading_levels`
- `test_html_parser_extracts_main_content`
- `test_pdf_parser_fallback_records_warning`

#### Cleaner

- `test_cleaner_fixes_mojibake`
- `test_cleaner_applies_nfkc`
- `test_cleaner_drops_noise_blocks`

#### Structure

- `test_structure_builds_nested_sections_from_headings`
- `test_structure_routes_furniture_out_of_main_sections`
- `test_structure_preserves_section_paths`

### 11.9 第一阶段实现边界

为了避免一次性改动过大，第一阶段只落以下内容：

- `RawDocument` 字段升级
- `RawDocumentBuilder`
- `ParserService` registry
- `TextParser`
- `MarkdownParser`
- `HtmlParser`
- `CleanerService` 的 `ftfy + NFKC + whitespace` 三阶段
- `StructureService` 的 heading stack 多 section 版本

暂缓到第二阶段：

- `PdfParser` 的完整 `unstructured` 路径
- `Presidio`
- `datasketch`
- `Docling` 原生对象深度接入

这样做的原因：

- 第一阶段可以先把最常见的 text / markdown / html 路径做稳定
- 先解决 80% 的结构和清洗问题，再进入更重的 PDF / Docling 依赖

### 11.10 第一阶段已实现结果

本轮已实际落地的技术点如下：

- `RawDocument` 已增加 `source_name`、`content_type`、`mime_type`、`ingested_at`、`metadata`
- 新增 `RawDocumentBuilder`，并由 `IndexPipeline.index_text()` 统一改为 `builder -> index_raw()` 调用链
- `ParsedBlock` 已增加 `heading_level` 与 `metadata`
- `ParsedDocument` 已增加 `parser_name` 与 `warnings`
- 新增 `TextParser`、`MarkdownParser`、`HtmlParser`，并由 `ParserService` 按 `content_type` 路由
- `CleanerService` 已接入 `ftfy.fix_text()`、`unicodedata.normalize("NFKC")` 和基础空白清洗
- `CleanedBlock` / `CleanedDocument` 已补充 `metadata`、`warnings` 等基础可解释字段
- `StructureService` 已从单 section 模型升级为基于标题块的多 section 构建方式
- `IndexPipeline` 报告中已补充 `raw_content_type`、`parse_warnings`、`clean_warnings`
- 已新增覆盖 builder / parser / cleaner / structure / index pipeline 的测试

### 11.11 Chunk 迭代补充：语义切分（生产级）

为解决“互斥事实被合并到同一 chunk”的问题，`version1.0` 增加语义切分子迭代，明确技术方案如下：

- 主技术：`LlamaIndex SemanticSplitterNodeParser`
- 依赖：`llama-index-core`
- 语义 embedding：复用项目现有 `EmbeddingClient`（通过适配器包装为 splitter 可用接口）
- 切分规则：默认保持 `block-first`，即先按 `CleanedBlock` 边界隔离，再在单 block 内做语义切分
- 回退策略：当语义切分依赖不可用、调用失败或结果为空时，自动回退到当前窗口切分

推荐初始参数：

- `semantic_breakpoint_percentile=92`
- `semantic_min_chunk_tokens=80`
- `semantic_max_chunk_tokens=280`
- `semantic_buffer_size=1`
- `semantic_chunking_enabled=false`（默认关闭，按环境逐步启用）

为什么这样做：

- 直接全局语义切分会引入额外依赖和调用成本，先做“可开关 + 可回退”更稳
- 先保住 block 边界，可以避免短事实、冲突事实被跨块错误拼接
- 语义切分只作用在 block 内，能在不破坏结构层输出的前提下提升 chunk 语义完整度

验证标准：

- 冲突事实样例（如两个不同降水量）不得进入同一 chunk
- 启用语义切分后，chunk 数量与 token 长度分布可控
- 关闭语义切分时行为与当前 block-first 逻辑一致

已验证测试：

- `tests/test_raw_document_builder.py`
- `tests/test_parser_service.py`
- `tests/test_cleaner_service.py`
- `tests/test_structure_service.py`
- `tests/test_index_pipeline.py`
- `tests/test_chunker.py`

### 11.12 Query 迭代补充：去硬编码兜底 + 混合检索（生产可用）

为避免“写死判断导致误判”，本轮在问答链路补充以下改造：

- 去掉生成层固定兜底规则：不再在 prompt 中强制输出“未在资料中找到答案”
- 检索未命中时由 pipeline 统一处理：返回“请补充信息边界（时间范围/数据来源/对象范围）”的反问
- 引入真正的混合召回：`vector recall + lexical recall`，再统一重排，而不是只在向量 top-k 内做重排

明确实现方式：

- 向量召回：保留现有 `VectorStore.search`
- 关键词召回：新增 `VectorStore.iter_chunks()` 快照接口，在应用层执行 CJK n-gram + alnum term 的 overlap 打分
- 候选融合：按 `chunk_id` 去重并合并向量候选与关键词候选
- 最终排序：采用混合分数（向量分 + 词法分）排序后截断到 `top_k`

为什么这样做：

- 固定兜底文案属于“写死策略”，会把“可追问场景”错误收敛成“无答案”
- 纯向量召回在短事实问答中容易漏召回关键词强匹配片段
- 将“是否反问”从 prompt 迁到 pipeline，可保证行为稳定且可测试

预期收益：

- 检索不到时不再生硬失败，而是引导用户补充边界
- 对短事实/关键字型问题的召回稳定性更高
- 行为可通过单测验证，减少模型随机性影响
