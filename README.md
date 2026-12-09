# wx-workbench

Turn your own WeChat chat history into insight: group engagement & topic mining, DM focus comparison,
and a **Moments （朋友圈） backup exporter** for macOS — all local, no cloud, no LLM API cost.

Built on top of [wx-cli](https://github.com/pandorafuture/wx-cli) (macOS WeChat decryption).
Chat data never leaves your machine: everything is derived from wx-cli's local decrypted cache,
and all data directories are git-ignored by design.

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

从微信聊天记录挖掘价值信息：群聊互动/话题/金句、私聊关注点对比、深度洞察报告。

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
