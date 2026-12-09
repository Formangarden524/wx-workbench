# 微信聊天记录分析工作台 — 设计文档

- 日期：2026-12-08
- 状态：已确认（方案二：纯静态前端 + 数据预生成）
- 目标用户：本人（单用户、本地使用）

## 1. 背景与目标

wx-cli 已在本机部署，可直接读取解密后的微信数据库。本工作台的核心目的是**从聊天记录中挖掘有价值的信息**：群聊中的互动结构、热点话题、金句；私聊中的关注点差异；以及更深层次的需求、痛点、行为模式与高密度知识。

### 成功标准

- 跑一次生成器，能在浏览器里看到所有重点会话的统计可视化（发言排行、活跃热力、话题词、互动关系）
- 私聊能直观对比双方的关注点（关键词差异）
- 深度洞察报告（由我分析写回）能在工作台中自动展示
- 全程零 API 费用，数据不出本机

## 2. 架构

```
wx-cli（加密库直读，macOS 本机）
   ↓  wx-cli export --format json
Python 生成器  scripts/build_data.py  （jieba 分词 + 统计计算）
   ↓
data/*.json          insights/*.md + *.json（Kimi Code 写回）
   ↓
React 18 + Vite + antd v5 + @ant-design/charts  纯静态前端
```

**关键决策：**

- **无后端常驻进程**。前端是纯静态构建产物；数据由生成器离线产出。换时间范围/换会话 → 改配置重跑生成器。
- **深度分析不由程序内嵌 LLM 完成**，而是由 Kimi Code agent 在会话中按需分析、把报告写入 `insights/`，前端只负责读取渲染。
- 分析引擎用 Python：jieba 分词、TF/TF-IDF、时间聚合均在 `build_data.py` 内完成，不引入额外服务。

## 3. 数据生成器

### 3.1 配置

`config.json`（与生成器同目录）：

| 字段 | 默认 | 说明 |
|------|------|------|
| `time_range` | `{"mode": "recent", "days": 90}` | 见下方时间范围语法 |
| `include_top_sessions` | 10 | 自动纳入消息量 TOP N 的会话 |
| `include_sessions` | [] | 点名纳入的会话（名称或 wxid，群/私聊均可） |
| `exclude_sessions` | [] | 排除列表（如 filehelper、折叠群） |
| `stopwords_extra` | [] | 追加停用词 |

**时间范围语法**（`time_range` 字段，三选一）：

- `{"mode": "recent", "days": 90}` — 最近 N 天（默认）
- `{"mode": "all"}` — 全部历史
- `{"mode": "periods", "periods": ["2024", "2025-03", "2026-W02"]}` — 按年 / 月 / 周粒度多选，任意组合；多个区间做并集

为便于使用，`build_data.py` 同时支持等价命令行参数（如 `--range all`、`--range 90d`、`--range 2024,2025-03`），不带参数运行时进入交互式选择（默认回车 = 最近 90 天）。命令行覆盖 config.json。

### 3.2 拉取方式

对每个目标会话执行 `wx-cli export "<会话>" -o <tmp> --all --no-media --format json`，解析 JSON 信封提取消息列表。`export --all` 内部分批拉取，无 2 万条截断问题，单会话 5 万条以上也可完整导出。解密缓存失效时（`stats.skipped > 0`）先提示运行 `wx-cli decrypt --incremental`。

**折叠对话穿透**：导出 JSON 中 `msg_type=49` 且 sub_type=19（`[聊天记录]` 合并转发）的消息，其结构化 content 内含被折叠的内层消息列表。生成器必须递归展开（最深 2 层，防循环引用）：

- 内层消息的文本纳入分词、话题、金句候选统计，并记录来源 `nested_from: <外层消息 server_id>`
- 内层消息的发言者单独计数（计入 members，标记 `from_merged: true`），使折叠对话里的互动可见
- 展开消息总数记入 `merged_expanded_count`，超过 5000 条/会话时截断并记警告

### 3.3 产出文件

- `data/overview.json` — 会话总览：`[{session_id, name, type: group|dm, msg_count, member_count?, last_active, top_topic_words: [...]}]`
- `data/group_<session_id>.json` — 群聊分析包（结构见 3.4）
- `data/dm_<session_id>.json` — 私聊分析包（结构见 3.5）
- `data/build_meta.json` — 构建时间、消息总数、会话数、警告列表（空会话、skipped、导出失败）

### 3.4 群聊分析包结构

```jsonc
{
  "session_id": "...", "name": "...", "range": {"since": ..., "until": ...},
  "members": [
    {"name": "...", "msg_count": 120, "char_count": 5600, "days_active": 30,
     "top_words": [{"word": "...", "tf": 0.012}], "links_shared": 5, "files_shared": 2}
  ],
  "activity_heatmap": [[/* 7×24 消息数矩阵 */]],
  "hourly_trend": [{"ts": ..., "count": 8}],
  "topics": {
    "top_words": [{"word": "...", "tfidf": 3.2, "sample_msg_ids": ["..."]}],
    "bigrams": [{"phrase": "...", "count": 12}]
  },
  "interactions": {
    "at_pairs": [{"from": "...", "to": "...", "count": 5}],      // @ 关系
    "quote_pairs": [{"from": "...", "to": "...", "count": 3}]    // 引用回复关系
  },
  "quotes_candidates": [
    {"text": "...", "sender": "...", "ts": ..., "score": 8.2, "quoted_count": 1}
  ],
  "shares": {
    "links": [{"url": "...", "title": "...", "sender": "...", "ts": ...}],
    "files": [{"name": "...", "sender": "...", "ts": ...}],
    "miniprograms": [{"name": "...", "sender": "...", "ts": ...}]
  },
  "msg_type_dist": [{"type": "text", "count": 900}, ...],
  "merged_expanded_count": 230
}
```

### 3.5 私聊分析包结构

```jsonc
{
  "session_id": "...", "name": "...", "range": {...},
  "sides": [
    {"who": "me|other", "name": "...", "msg_count": 300, "char_count": 9000,
     "top_words": [{"word": "...", "tf": 0.02, "count": 45}]},
    ...
  ],
  "hourly_trend": [...],
  "activity_heatmap": [[...]],
  "shares": {...}   // 同群聊
}
```

### 3.6 统计口径

- **分词**：jieba 精确模式；过滤单字（除“我你他她”外）、纯数字、停用词（内置中文常用停用词 + 配置追加）。
- **top_words**：词频 TF，按 count 降序取 TOP 50（成员级 TOP 20）。
- **topics.top_words**：TF-IDF（以会话内成员/时间段为文档粒度），取 TOP 30，附样本消息引用以便下钻原文。
- **quotes_candidates 启发式**：长度 15–200 字、含完整句末标点、感叹/疑问密度、被引用次数（from quote 消息解析）、非链接非转发。仅作候选，最终金句由 Kimi Code 人工（agent）把关后写回 insights。
- **互动**：@ 关系从文本中的 `@昵称` 解析；引用回复关系从 `msg_type=49 sub_type=57` 消息解析出被回复者。
- **身份判定**：以 `/api/v1/health` 的 `current_account.wxid` 对应账号的 wxid 判定"我"（生成器通过 `wx-cli status` 自动检测当前账号）。
- **折叠对话**：穿透展开的内层消息参与全部统计（分词、话题、金句候选、发言计数、互动解析），通过 `nested_from` 可回溯到外层合并消息；外层 `[聊天记录]` 壳本身不计入文本统计。

### 3.7 规模与性能

- 单会话不设条数上限（`export --all` 分批拉全量）；5 万条消息的会话，生成器处理目标 < 60 秒；整体 < 10 个会话时全量构建 < 5 分钟。内存上采用流式解析（逐条 ijson 式处理或分批加载），不将整个导出文件读入内存
- 导出用 `--no-media`（媒体不进统计）。

## 4. 前端

### 4.1 技术栈与结构

React 18 + Vite 5 + antd v5 + @ant-design/charts + dayjs。目录：

```
web/
  src/
    App.tsx            // Layout + Tabs 容器
    api.ts             // fetch data/*.json 与 insights/*.json 的封装（含缺失兜底）
    pages/
      Overview.tsx     // 总览
      GroupView.tsx    // 群聊分析
      DmView.tsx       // 私聊分析
      Insights.tsx     // 深度洞察
    components/        // 图表封装（RankBar、Heatmap、WordTable...）
  index.html
```

构建产物 `web/dist/` 通过 `python3 -m http.server` 或任意静态服务器打开；开发期用 `pnpm dev`。

### 4.2 页面设计

**总览**：会话卡片网格（antd Card），显示名称、消息量、人数、最近活跃、TOP3 话题词；点击跳转对应详情页。卡片支持按消息量/最近活跃排序。

**群聊分析**：
- 成员发言排行：横向柱状图（TOP 20），可切换"按条数/按字数"
- 活跃时段热力图：7×24 矩阵热力图 + 近 30 天趋势线
- 话题：TF-IDF 词表（可点词查看样本消息抽屉 Drawer）；高频二元组短语表
- 互动：TOP @ 关系对、TOP 引用回复对（成对列表 + 次数）
- 金句榜：候选金句卡片列表（来自数据包；标注"候选"，insights 中的"已确认金句"单独展示）
- 分享榜：链接/文件/小程序三张表（谁、什么、何时）

**私聊分析**：
- 双方消息量/字数对比双柱图
- 双方 TOP 关键词对比表（左我右对方，差异标色）
- 活跃时段叠加对比、分享记录表

**深度洞察**：
- 读取 `insights/index.json`（报告清单：`[{file, title, session, themes, created_at}]`，themes 为按主题分组的要点 dict）
- 报告详情：Markdown 渲染（react-markdown）+ 结构化要点卡片（来自同名 `.json`：分主题的要点数组）
- 新报告放入目录即出现，无需重新构建前端

### 4.3 兜底与空态

- 数据文件缺失 → Result 组件提示"该会话暂无统计数据，请先运行生成器"
- `build_meta.json` 中有警告 → 总览页顶部 Alert 展示
- 图表数据为空 → Empty 组件

## 5. 深度洞察闭环（Kimi Code 作为分析引擎）

1. 生成器跑完，构建摘要（会话、消息规模、数据文件路径）在会话中可见
2. 用户提出分析问题（如"分析某目标群的需求痛点"）
3. Kimi Code 直接调 wx-cli 补查原文、交叉验证统计数据
4. 产出写入 `insights/`：
   - `<slug>.md` — 报告正文（背景、方法、发现、原文证据引用）
   - `<slug>.json` — `{"title", "session", "session_id", "themes", "created_at"}`；`themes` 为 `Record<string, string[]>`（键 ∈ {需求, 痛点, 行为, 金句, 知识}），结构化要点按主题分组
   - 更新 `insights/index.json`
5. 前端"深度洞察"页自动展示

约束：洞察结论必须可回溯——每条要点尽量附消息时间/发送者证据；无证据的推断明确标注"推断"。

## 6. 错误处理

| 场景 | 处理 |
|------|------|
| `wx-cli` 不在 PATH | 生成器启动即检查并给出安装指引 |
| 密钥缺失/解密缓存失效 | 打印警告并提示 `wx-cli decrypt --incremental`，跳过该会话 |
| 单会话导出失败 | 记入 `build_meta.json` 警告，继续其余会话 |
| 空会话（0 条消息） | 跳过，不出数据包 |
| 前端数据文件 404 | 空态兜底，不白屏 |

## 7. 验证方案

- **生成器**：构建后用 `python3 -c` 抽查 overview.json 的会话数与消息总数，与 `wx-cli sessions` 交叉核对数量级
- **统计正确性**：选一个群，人工对照 `wx-cli query` 输出核对发言排行 TOP3 的成员与条数；另选一个含大量"聊天记录"转发的群，核对 `merged_expanded_count` 与穿透后的发言计数变化
- **前端**：`pnpm build` 通过；用真实数据包打开四个页面人工走查（含空态）
- **端到端**：完整流程跑通——生成器 → 前端可视化 → 我写一份洞察报告 → 前端"深度洞察"页可见

## 8. 明确的非目标（YAGNI）

- 不做实时监听/推送（不替代 `wx-cli watch`）
- 不做多账号切换 UI（默认当前活跃账号，配置可指定）
- 不做消息原文全文检索页（`wx-cli search` 已在终端覆盖）
- 不做媒体文件预览（图片/语音/视频不进工作台）
- 不做用户系统/权限（本地单用户）

## 9. 待办假设（实现时确认）

- 项目目录：本地任意目录下的 `wx-workbench/`
- 前端 UI 语言：中文
- 重点会话初始集合：消息量 TOP 10（生成器自动），配置文件可改
- antd 主题：默认亮色主题
