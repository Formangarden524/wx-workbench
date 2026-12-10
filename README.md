# wx-workbench

Turn your own WeChat chat history into insight: group engagement & topic mining, DM focus comparison,
and a **Moments （朋友圈） backup exporter** for macOS — all local, no cloud, no LLM API cost.

Built on top of [wx-cli](https://github.com/pandorafuture/wx-cli) (macOS WeChat decryption).
Chat data never leaves your machine: everything is derived from wx-cli's local decrypted cache,
and all data directories are git-ignored by design.

**What it gives you:**

1. **Full local access** to your own WeChat data — chat history (friends & groups) and Moments
   timeline; text exported and analyzed at scale, media referenced by index/link
2. **Analysis & visualization** — member rankings, activity heatmaps, TF-IDF topics, @/quote
   interaction networks, quote candidates, DM focus comparison, searchable Moments archive
3. **Group triage** — a 4-dimension value score (activity / your engagement / signal-to-noise /
   content density) with evidence-based keep-or-leave recommendations
4. **Deep mining** — an insights loop for secondary analysis: needs, pain points, behavior
   patterns and knowledge, verified against raw messages via an AI agent

- `scripts/build_data.py` — export & analyze chats (member ranking, TF-IDF topics, interactions, quotes, shares)
- `scripts/moments_export.py` — export cached Moments to a searchable offline HTML page
- `scripts/group_audit.py` / `safe_exit.py` — group value scoring and "which groups should I leave" evidence
- `web/` — React + Ant Design workbench (overview / group / DM / insights pages)

## Quick start

```bash
python3 -m venv .venv && ./.venv/bin/pip install -r requirements.txt
cp config.example.json config.json   # then edit include_sessions to your own groups
cd web && pnpm install && pnpm build && cd ..
./.venv/bin/python scripts/build_data.py --range 90d
python3 scripts/serve.py             # http://127.0.0.1:8000
```

Requires: macOS, WeChat (decrypted via wx-cli), Node/pnpm for the web UI.
MIT License. 中文说明见下文。

---

# 微信聊天分析工作台

![wx-workbench 信息图](docs/images/infographic.png)


把你自己的微信数据（聊天记录 + 朋友圈）变成一个**可查询、可分析、可决策的个人知识资产**——全程本地运行，数据不出机，无需任何云端 API。

## 这个项目能给你什么

### 1. 全量访问自己的微信数据

基于 [wx-cli](https://github.com/pandorafuture/wx-cli) 的解密能力，本地读取**聊天记录（好友/群聊）与朋友圈时间线**：文字全量导出与统计，图片/语音/视频/文件以索引与链接形式呈现（媒体本体不下载）。实测可处理 3 万+ 条朋友圈（时间跨度 14 年）、9 万+ 条群消息，穿透"聊天记录"合并转发读到被折叠的内层消息。

### 2. 分析与可视化

浏览器里的工作台（React + Ant Design）：

- **总览**：全部会话的消息量/成员/活跃时间卡片
- **群聊分析**：发言排行、活跃时段热力图、TF-IDF 高频话题（带样本消息定位）、@/引用互动网络、金句候选、分享内容榜
- **私聊分析**：双方消息量与关键词对比，"关注点差异"一目了然
- **朋友圈**：万条级时间线的全文搜索、按作者筛选、"全部/仅自己"双视角，点赞评论随卡片展开

### 3. 群取舍决策

- **群价值体检**：活跃度、你的参与度、信噪比、内容密度四维评分（满分 100），输出 **保留 / 观察 / 建议退出** 分级清单，每条附证据（"90天消息 X 条、我发言 N 条、与我互动 M 次、链接占比"）
- **最稳妥退群清单**：交叉"你全部历史 0 发言"与低分群，标出**零社交成本**的退出候选——数据给证据，去留你来定

### 4. 二次分析与内容挖掘

统计之外，内置**深度洞察闭环**：对指定群/人/主题做纵深挖掘——需求、痛点、行为模式、金句、知识沉淀，由 AI Agent（如 Kimi Code）结合 wx-cli 直查原文完成交叉验证，报告自动呈现在工作台"深度洞察"页。典型场景：

- "分析 XX 群成员的真实需求与痛点" → 附原文证据的结构化报告
- 对比两个群的话题差异，找合作/切入点
- 挖掘自己 N 年朋友圈（或聊天记录）的主题变迁与高频关切

## 前置：安装与配置 wx-cli

本项目完全基于 [wx-cli](https://github.com/pandorafuture/wx-cli) 的解密能力，请先完成其安装与首次配置（细节以 wx-cli 官方文档为准）。

### 1. 系统准备（密钥提取需要）

提取数据库密钥需要 **SIP 已禁用**（Recovery 模式执行 `csrutil disable`），并启用开发者工具：

```bash
sudo DevToolsSecurity -enable
sudo dscl . append /Groups/_developer GroupMembership $USER
xcode-select --install   # 提供 lldb 和 python3
```

> 若只是使用他人已解密的缓存副本，可跳过本步。

### 2. 安装 wx-cli

推荐直接下载预编译二进制（macOS arm64）：

```bash
curl -fSL "$(curl -fsSL https://api.github.com/repos/pandorafuture/wx-cli/releases/latest \
  | grep -o '"browser_download_url": "[^"]*macos-arm64[^"]*"' | cut -d'"' -f4)" -o wx-cli.tar.gz
tar xzf wx-cli.tar.gz && mkdir -p ~/.local/bin && mv wx-cli ~/.local/bin/ && chmod +x ~/.local/bin/wx-cli
echo 'export PATH="$HOME/.local/bin:$PATH"' >> ~/.zshrc && source ~/.zshrc
wx-cli --version
```

或从源码构建（需要 Rust 工具链）：`cargo build --release`，产物在 `target/release/wx-cli`。

### 3. 首次配置（每个微信账号一次）

```bash
wx-cli doctor                 # 前置条件自检，按提示修复
wx-cli key extract            # 提取密钥（会重启微信，需 SIP 已禁用）
wx-cli decrypt                # 解密全部数据库到本地缓存
wx-cli sessions               # 验证：能看到会话列表即成功
```

### 4. 日常维护

- 聊天记录有更新后：`wx-cli decrypt --incremental` 增量解密，再跑本项目的数据生成器
- 朋友圈备份直接读本项目的解密缓存，无需额外操作；新刷的朋友圈先让微信缓存，再 `decrypt --incremental`

## 快速开始

```bash
# 1. 准备环境（首次）
python3 -m venv .venv && ./.venv/bin/pip install -r requirements.txt
cd web && pnpm install && cd ..

# 2. 生成统计数据（默认最近 90 天；交互可选 all / 2024 / 2025-03 / 2026-W02，逗号多选）
./.venv/bin/python scripts/build_data.py

# 3. 构建并启动
cd web && pnpm build && cd ..
python3 scripts/serve.py        # 打开 http://127.0.0.1:8000

# 开发模式（改前端代码热更新，/data /insights 自动可用）
cd web && pnpm dev
```

## 日常工作流

- **看统计**：重新跑 `build_data.py`（换时间范围用 `--range`，如 `--range all`、`--range 2024,2025-03`），前端刷新即可
- **深度洞察**：在 Kimi Code 会话中说"分析 XX 群的需求痛点"，Kimi Code 会调 wx-cli 深挖并把报告写入 `insights/`（`<slug>.md` 正文 + `<slug>.json` 结构化要点），然后运行 `./.venv/bin/python scripts/insight_index.py` 重建索引，前端"深度洞察"页即可见

## 目录结构

- `scripts/build_data.py` — 数据生成器（wx-cli 导出 → 统计 → data/*.json）
- `scripts/serve.py` — 生产静态服务器
- `scripts/insight_index.py` — 洞察报告索引重建
- `web/` — React + antd 前端
- `data/` — 统计数据（gitignored，含聊天内容衍生物，勿提交）
- `insights/` — 深度洞察报告（gitignored）

## 依赖

- wx-cli（本机已部署）：`wx-cli doctor` 可检查
- 解密缓存失效时：`wx-cli decrypt --incremental`
