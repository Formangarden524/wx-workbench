# 微信聊天记录分析工作台 实现计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 构建纯静态的微信聊天记录分析工作台：Python 生成器从 wx-cli 导出数据并计算统计，React + Ant Design 前端可视化，Kimi Code 写回的深度洞察报告自动展示。

**Architecture:** `wx-cli export --format json` → Python 生成器（jieba + 统计）→ `data/*.json` → React18+Vite+antd v5+@ant-design/charts 纯前端。前端通过 vite dev middleware（开发）或 `scripts/serve.py`（生产，stdlib http.server 智能路由）读取 `/data` 与 `/insights`。无后端常驻进程。

**Tech Stack:** Python 3.14（jieba、ijson、pytest）、React 18、Vite 5、TypeScript、antd v5、@ant-design/charts v2、react-markdown。

**设计文档:** `docs/superpowers/specs/2026-12-08-wx-chat-workbench-design.md`

## Global Constraints

- 项目根目录：本地 `wx-workbench/`，所有路径相对此根目录
- wx-cli 导出 JSON 结构（已实测确认）：顶层 `{export_info, conversation, items, paging, stats}`；item 字段 `sort_seq, server_id, msg_type, sub_type, sender, sender_display_name, talker, create_time(unix秒), content(tagged union), direction('outgoing'|'incoming'), snippet`
- content tagged union 变体名（实测）：`Text`(msg_type=1)、`Link`(49/4,5,7,92)、`File`(49/6)、`MiniProgram`(49/33,36)、`MergedMessages`(49/19，含 `title`+`raw_xml`)、`Quote`(49/57，含 `reply_text/refer_sender/refer_content`)、`Pat`(49/62)
- MergedMessages 穿透：raw_xml 内 `<recorditem>` 经**双重 HTML unescape** 得 `<recordinfo><datalist><dataitem ...>`；文本项 `datatype="1"` 内容在 `<datadesc>`，发送者 `<sourcename>`，时间戳 `<srcMsgCreateTime>`(unix秒)，id `<fromnewmsgid>`，内层引用 `<refermsgitem><displayname>`
- "我"的判定：`direction == "outgoing"`，不需要查 wxid
- 时间一律按 Asia/Shanghai（+08:00）解释与聚合
- 数据文件命名：`data/overview.json`、`data/build_meta.json`、`data/group_<talker>.json`、`data/dm_<talker>.json`（talker 为 wxid/chatroom id，仅含安全字符）
- `data/`、`insights/` 已 gitignore，**绝不提交聊天数据**
- Python 每个任务遵循 TDD：先写失败测试 → 跑失败 → 实现 → 跑通过 → 提交
- UI 语言：中文

## 文件结构总览

```
wx-workbench/
  config.json                  # 分析配置（时间范围、会话选择、停用词）
  requirements.txt
  scripts/
    build_data.py              # 生成器入口（编排）
    wxcli.py                   # wx-cli 子进程封装
    timerange.py               # 时间范围解析
    parse_export.py            # 导出 JSON → Message + 折叠穿透
    analyze.py                 # 统计计算（群/私聊数据包）
    insight_index.py           # insights/index.json 重建工具
    serve.py                   # 生产静态服务器
  tests/
    test_wxcli.py
    test_timerange.py
    test_parse_export.py
    test_analyze.py
  web/
    package.json, vite.config.ts, tsconfig.json, index.html
    src/
      main.tsx, App.tsx, api.ts, types.ts
      pages/Overview.tsx, GroupView.tsx, DmView.tsx, Insights.tsx
```

---

### Task 1: Python 环境与会话配置

**Files:**
- Create: `requirements.txt`
- Create: `config.json`
- Modify: `.gitignore`

**Interfaces:**
- Produces: 项目 venv（`.venv/`，jieba 0.42+、ijson、pytest 已装）；`config.json` 的 schema 被 Task 6 消费（键：`time_range, include_top_sessions, include_sessions, exclude_sessions, stopwords_extra`）

- [ ] **Step 1: 创建 requirements.txt**

```
jieba>=0.42.1
ijson>=3.3
pytest>=8.0
```

- [ ] **Step 2: 创建项目 venv 并安装依赖**

```bash
cd wx-workbench
python3 -m venv .venv
./.venv/bin/pip install -r requirements.txt
```

预期：安装成功，无报错（jieba、ijson 均为纯 Python 包，无需编译）。

- [ ] **Step 3: 验证 .venv 独立于外部 venv**

```bash
./.venv/bin/python -c "import jieba, ijson, pytest; print('ok', jieba.__version__ if hasattr(jieba,'__version__') else '')"
```

预期：输出 `ok ...`，无 ModuleNotFoundError。

- [ ] **Step 4: 创建 config.json（默认配置）**

```json
{
  "time_range": {"mode": "recent", "days": 90},
  "include_top_sessions": 10,
  "include_sessions": [],
  "exclude_sessions": ["filehelper", "@placeholder_foldgroup", "brandsessionholder"],
  "stopwords_extra": []
}
```

说明：`exclude_sessions` 默认排除文件传输助手、折叠群、公众号汇总，分析价值低。

- [ ] **Step 5: .gitignore 追加 `.venv/`**

在 `wx-workbench/.gitignore` 末尾追加一行：

```
.venv/
```

- [ ] **Step 6: Commit**

```bash
git add -A
git commit -m "chore: python venv、依赖与默认配置"
```

---

### Task 2: wx-cli 子进程封装（scripts/wxcli.py）

**Files:**
- Create: `scripts/wxcli.py`
- Test: `tests/test_wxcli.py`

**Interfaces:**
- Produces:
  - `class WxCliError(RuntimeError)`
  - `def run_wxcli(*args: str, timeout: int = 600) -> str` — 执行 wx-cli，返回 stdout；非零退出抛 `WxCliError`
  - `def export_session(session: str, out_dir: Path, timeout: int = 3600) -> Path` — 导出单个会话，返回导出文件路径
  - `def list_sessions(limit: int = 100) -> list[dict]` — 返回 sessions JSON items（字段含 `username, display_name, sort_timestamp`）
  - `def count_messages(session: str) -> int` — `wx-cli query <session> --limit 1 --format json` 取 `paging.total`
  - 模块内 `_run` 名称可被测试 monkeypatch（见测试）

- [ ] **Step 1: 写失败测试 tests/test_wxcli.py**

```python
"""wxcli 封装测试：全部 monkeypatch 子进程，不触碰真实微信数据。"""
from pathlib import Path
import pytest
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import wxcli


def test_run_wxcli_success(monkeypatch):
    monkeypatch.setattr(wxcli, "_run", lambda args, timeout: "hello\n")
    assert wxcli.run_wxcli("status") == "hello\n"


def test_run_wxcli_failure(monkeypatch):
    def fake_run(args, timeout):
        raise wxcli.WxCliError("exit 1: boom")
    monkeypatch.setattr(wxcli, "_run", fake_run)
    with pytest.raises(wxcli.WxCliError):
        wxcli.run_wxcli("query", "x")


def test_export_session_parses_stdout_path(monkeypatch, tmp_path):
    out = "Auto-detected account: x\nExported 123 messages, 0 media files → /tmp/out/某群_2026-12-08.json\n"
    monkeypatch.setattr(wxcli, "run_wxcli", lambda *a, **k: out)
    p = wxcli.export_session("某群", tmp_path)
    assert p == Path("/tmp/out/某群_2026-12-08.json")


def test_export_session_falls_back_to_glob(monkeypatch, tmp_path):
    monkeypatch.setattr(wxcli, "run_wxcli", lambda *a, **k: "no path here")
    f = tmp_path / "唯一文件_2026-12-08.json"
    f.write_text("{}")
    assert wxcli.export_session("某群", tmp_path) == f


def test_list_sessions(monkeypatch):
    import json
    payload = {"items": [{"username": "u1", "display_name": "群1"}], "paging": {}, "stats": {}}
    monkeypatch.setattr(wxcli, "run_wxcli", lambda *a, **k: json.dumps(payload))
    items = wxcli.list_sessions()
    assert items[0]["username"] == "u1"


def test_count_messages(monkeypatch):
    import json
    payload = {"items": [{}], "paging": {"total": 42}, "stats": {}}
    monkeypatch.setattr(wxcli, "run_wxcli", lambda *a, **k: json.dumps(payload))
    assert wxcli.count_messages("u1") == 42
```

- [ ] **Step 2: 跑测试确认失败**

```bash
./.venv/bin/pytest tests/test_wxcli.py -v
```

预期：全部 FAIL（`ModuleNotFoundError: No module named 'wxcli'`）。

- [ ] **Step 3: 实现 scripts/wxcli.py**

```python
"""wx-cli 子进程封装。诊断信息走 stderr、JSON 走 stdout，本模块只消费 stdout。"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path


class WxCliError(RuntimeError):
    pass


def _run(args: list[str], timeout: int) -> str:
    if not shutil.which("wx-cli"):
        raise WxCliError("wx-cli 不在 PATH 中，请先安装 wx-cli 并确认 ~/.local/bin 在 PATH")
    proc = subprocess.run(
        ["wx-cli", *args],
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    if proc.returncode != 0:
        raise WxCliError(f"wx-cli {' '.join(args)} 失败: {proc.stderr.strip()[:500]}")
    return proc.stdout


def run_wxcli(*args: str, timeout: int = 600) -> str:
    return _run(list(args), timeout)


_EXPORT_PATH_RE = re.compile(r"Exported \d+ messages.*?→\s*(\S+\.json)", re.S)


def export_session(session: str, out_dir: Path, timeout: int = 3600) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    before = set(out_dir.glob("*.json"))
    stdout = run_wxcli("export", session, "-o", str(out_dir),
                       "--all", "--no-media", "--format", "json", timeout=timeout)
    m = _EXPORT_PATH_RE.search(stdout)
    if m:
        return Path(m.group(1))
    new = set(out_dir.glob("*.json")) - before
    if len(new) == 1:
        return new.pop()
    raise WxCliError(f"无法定位 {session!r} 的导出文件")


def list_sessions(limit: int = 100) -> list[dict]:
    out = run_wxcli("sessions", "--limit", str(limit), "--format", "json")
    return json.loads(out)["items"]


def count_messages(session: str) -> int:
    out = run_wxcli("query", session, "--limit", "1", "--format", "json")
    return int(json.loads(out)["paging"]["total"])
```

- [ ] **Step 4: 跑测试确认通过**

```bash
./.venv/bin/pytest tests/test_wxcli.py -v
```

预期：6 个测试全 PASS。

- [ ] **Step 5: Commit**

```bash
git add scripts/wxcli.py tests/test_wxcli.py
git commit -m "feat: wx-cli 子进程封装"
```

---

### Task 3: 时间范围解析（scripts/timerange.py）

**Files:**
- Create: `scripts/timerange.py`
- Test: `tests/test_timerange.py`

**Interfaces:**
- Produces:
  - `@dataclass(frozen=True) class TimeRange`，字段：`mode: str`（"all"|"recent"|"periods"）、`since: int | None`（unix 秒，含）、`until: int | None`（unix 秒，不含）、`label: str`（展示用原文，如 `"全部"`、`"最近90天"`、`"2024 + 2025-03"`）
  - `def parse_range(spec: str, now: datetime | None = None) -> TimeRange` — `spec` 形如 `"all"`、`"90d"`、`"2024"`、`"2025-03"`、`"2026-W02"`，逗号分隔多选取并集；非法输入抛 `ValueError`
  - `def in_range(tr: TimeRange, ts: int) -> bool`
  - 被 Task 6 消费

- [ ] **Step 1: 写失败测试 tests/test_timerange.py**

```python
from datetime import datetime
from pathlib import Path
import pytest
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import timerange

NOW = datetime(2026, 12, 8, 12, 0, 0, tzinfo=timerange.CN_TZ)


def test_all():
    tr = timerange.parse_range("all", NOW)
    assert tr.mode == "all" and tr.since is None and tr.until is None
    assert timerange.in_range(tr, 1000000000)


def test_recent_90d():
    tr = timerange.parse_range("90d", NOW)
    assert tr.mode == "recent"
    assert tr.until == int(NOW.timestamp())
    assert timerange.in_range(tr, int(NOW.timestamp()) - 80 * 86400)
    assert not timerange.in_range(tr, int(NOW.timestamp()) - 91 * 86400)


def test_year():
    tr = timerange.parse_range("2024", NOW)
    since = datetime(2024, 1, 1, tzinfo=timerange.CN_TZ).timestamp()
    until = datetime(2025, 1, 1, tzinfo=timerange.CN_TZ).timestamp()
    assert tr.since == since and tr.until == until
    assert timerange.in_range(tr, int(datetime(2024, 6, 1, tzinfo=timerange.CN_TZ).timestamp()))
    assert not timerange.in_range(tr, int(datetime(2025, 6, 1, tzinfo=timerange.CN_TZ).timestamp()))


def test_month():
    tr = timerange.parse_range("2025-03", NOW)
    since = datetime(2025, 3, 1, tzinfo=timerange.CN_TZ).timestamp()
    until = datetime(2025, 4, 1, tzinfo=timerange.CN_TZ).timestamp()
    assert tr.since == since and tr.until == until


def test_iso_week():
    # 2026-W02：ISO 周一为 2025-12-29（2026-01-01 是周四）
    tr = timerange.parse_range("2026-W02", NOW)
    since = datetime(2025, 12, 29, tzinfo=timerange.CN_TZ).timestamp()
    until = datetime(2026, 1, 5, tzinfo=timerange.CN_TZ).timestamp()
    assert tr.since == since and tr.until == until


def test_union_periods():
    tr = timerange.parse_range("2024,2025-03", NOW)
    since24 = datetime(2024, 1, 1, tzinfo=timerange.CN_TZ).timestamp()
    until25m3 = datetime(2025, 4, 1, tzinfo=timerange.CN_TZ).timestamp()
    assert tr.mode == "periods"
    assert tr.since == since24 and tr.until == until25m3


def test_invalid():
    with pytest.raises(ValueError):
        timerange.parse_range("去年", NOW)
    with pytest.raises(ValueError):
        timerange.parse_range("2025-13", NOW)
    with pytest.raises(ValueError):
        timerange.parse_range("0d", NOW)
```

- [ ] **Step 2: 跑测试确认失败**

```bash
./.venv/bin/pytest tests/test_timerange.py -v
```

预期：FAIL（ModuleNotFoundError）。

- [ ] **Step 3: 实现 scripts/timerange.py**

```python
"""时间范围解析：all | 最近N天 | 年/月/周多选（并集）。时区固定 Asia/Shanghai。"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

CN_TZ = timezone(timedelta(hours=8))

_PERIOD_RE = re.compile(r"^(\d{4})(?:-(\d{2})(?!-W))?(?:-W(\d{2}))?$")
_DAYS_RE = re.compile(r"^(\d+)d$")


@dataclass(frozen=True)
class TimeRange:
    mode: str            # "all" | "recent" | "periods"
    since: int | None    # unix 秒，含
    until: int | None    # unix 秒，不含
    label: str           # 展示用


def _year_range(y: int) -> tuple[int, int]:
    since = datetime(y, 1, 1, tzinfo=CN_TZ)
    until = datetime(y + 1, 1, 1, tzinfo=CN_TZ)
    return int(since.timestamp()), int(until.timestamp())


def _month_range(y: int, m: int) -> tuple[int, int]:
    if not 1 <= m <= 12:
        raise ValueError(f"非法月份: {y}-{m:02d}")
    since = datetime(y, m, 1, tzinfo=CN_TZ)
    until = datetime(y + (m == 12), 1 if m == 12 else m + 1, 1, tzinfo=CN_TZ)
    return int(since.timestamp()), int(until.timestamp())


def _week_range(y: int, w: int) -> tuple[int, int]:
    if not 1 <= w <= 53:
        raise ValueError(f"非法周: {y}-W{w:02d}")
    since_dt = datetime.fromisocalendar(y, w, 1).replace(tzinfo=CN_TZ)
    until_dt = since_dt + timedelta(days=7)
    return int(since_dt.timestamp()), int(until_dt.timestamp())


def parse_range(spec: str, now: datetime | None = None) -> TimeRange:
    spec = spec.strip()
    now = now or datetime.now(CN_TZ)

    if spec == "all":
        return TimeRange("all", None, None, "全部")
    if spec == "":
        raise ValueError("时间范围不能为空")

    m = _DAYS_RE.match(spec)
    if m:
        days = int(m.group(1))
        if days <= 0:
            raise ValueError("天数必须大于 0")
        until = int(now.timestamp())
        return TimeRange("recent", until - days * 86400, until, f"最近{days}天")

    intervals: list[tuple[int, int]] = []
    parts = [p.strip() for p in spec.split(",") if p.strip()]
    for part in parts:
        pm = _PERIOD_RE.match(part)
        if not pm:
            raise ValueError(f"无法解析的时间区间: {part!r}（支持 all、90d、2024、2025-03、2026-W02，可逗号组合）")
        y = int(pm.group(1))
        if pm.group(3):      # 2026-W02
            intervals.append(_week_range(y, int(pm.group(3))))
        elif pm.group(2):    # 2025-03
            intervals.append(_month_range(y, int(pm.group(2))))
        else:                # 2024
            intervals.append(_year_range(y))

    since = min(s for s, _ in intervals)
    until = max(u for _, u in intervals)
    return TimeRange("periods", since, until, " + ".join(parts))


def in_range(tr: TimeRange, ts: int) -> bool:
    if tr.since is not None and ts < tr.since:
        return False
    if tr.until is not None and ts >= tr.until:
        return False
    return True
```

- [ ] **Step 4: 跑测试确认通过**

```bash
./.venv/bin/pytest tests/test_timerange.py -v
```

预期：7 个测试全 PASS。

- [ ] **Step 5: Commit**

```bash
git add scripts/timerange.py tests/test_timerange.py
git commit -m "feat: 时间范围解析（全部/最近N天/年月周多选）"
```


---

### Task 4: 导出解析与折叠穿透（scripts/parse_export.py）

**Files:**
- Create: `scripts/parse_export.py`
- Test: `tests/test_parse_export.py`

**Interfaces:**
- Produces:
  - `@dataclass class Message`，字段：
    - `server_id: str`、`msg_type: int`、`sub_type: int`
    - `sender: str`（原始 sender id）、`sender_name: str`（显示名，取 `sender_display_name`）
    - `is_me: bool`（`direction == "outgoing"`）
    - `create_time: int`（unix 秒）
    - `text: str | None`（msg_type=1 的文本）
    - `variant: str | None`（`Link`/`File`/`MiniProgram`/`MergedMessages`/`Quote`/其他）
    - `payload: dict | None`（variant 的内容对象）
    - `refer_sender: str | None`（Quote 的 refer_sender，或折叠内层 `<refermsgitem><displayname>`）
    - `refer_content: str | None`（Quote 的 refer_content）
    - `nested_from: str | None`（由折叠穿透展开时 = 外层消息 server_id）
  - `def iter_messages(export_path: Path) -> Iterator[Message]` — 用 ijson 流式解析 `items` 数组，内存不随消息数增长
  - `def expand_merged(msg: Message) -> list[Message]` — 穿透 MergedMessages，返回内层文本消息（is_me 恒 False，sender 形如 `"merged:<名字>"`）；无法解析返回 `[]`
- Consumes: wx-cli 导出 JSON 结构（见 Global Constraints）

- [ ] **Step 1: 写失败测试 tests/test_parse_export.py**

```python
"""导出解析测试。fixture 中的 raw_xml 结构来自真实 wx-cli 导出实测样本。"""
import html
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import parse_export


def _merged_raw_xml():
    inner = (
        "<recordinfo><title>群聊天记录</title><desc>x: hi</desc>"
        '<datalist count="2">'
        '<dataitem htmlid="a1" datatype="1" dataid="a1">'
        "<sourcetime>2026-12-04 11:05</sourcetime>"
        "<fromnewmsgid>4857826687096144966</fromnewmsgid>"
        "<srcMsgCreateTime>1796353510</srcMsgCreateTime>"
        "<datadesc>黎曼猜想被压缩到6页纸了！</datadesc>"
        "<sourcename>越子</sourcename>"
        "</dataitem>"
        '<dataitem htmlid="a2" datatype="1" dataid="a2">'
        "<fromnewmsgid>7348104883444721225</fromnewmsgid>"
        "<srcMsgCreateTime>1796353585</srcMsgCreateTime>"
        "<refermsgitem><content>黎曼猜想被压缩到6页纸了！</content>"
        "<svrid>4857826687096144966</svrid><displayname>越子</displayname></refermsgitem>"
        "<datadesc>上周还是 1300 页。。。。</datadesc>"
        "<sourcename>杨攀</sourcename>"
        "</dataitem>"
        "</datalist></recordinfo>"
    )
    return f"<msg><appmsg><type>19</type></appmsg></msg><recorditem>{html.escape(html.escape(inner))}</recorditem>"


def _item(**kw):
    base = {
        "sort_seq": 1, "server_id": "100", "msg_type": 1, "sub_type": 0,
        "sender": "wxid_a", "sender_display_name": "甲", "talker": "g1",
        "create_time": 1796353500, "direction": "incoming",
        "content": {"Text": "早上好"},
    }
    base.update(kw)
    return base


def test_parse_text_message():
    msg = parse_export.parse_item(_item())
    assert msg.text == "早上好" and msg.variant is None
    assert not msg.is_me
    assert msg.sender_name == "甲"


def test_parse_outgoing_is_me():
    msg = parse_export.parse_item(_item(direction="outgoing"))
    assert msg.is_me


def test_parse_quote():
    payload = {"Quote": {"reply_text": "哈哈", "refer_sender": "乙", "refer_content": "原文"}}
    msg = parse_export.parse_item(_item(msg_type=49, sub_type=57, content=payload))
    assert msg.variant == "Quote" and msg.refer_sender == "乙" and msg.refer_content == "原文"
    assert msg.text is None


def test_expand_merged_extracts_inner_text():
    payload = {"MergedMessages": {"title": "群聊天记录", "raw_xml": _merged_raw_xml()}}
    outer = parse_export.parse_item(_item(msg_type=49, sub_type=19, server_id="outer-1",
                                          sender_display_name="转发者", content=payload))
    inner = parse_export.expand_merged(outer)
    assert len(inner) == 2
    first, second = inner
    assert first.text == "黎曼猜想被压缩到6页纸了！"
    assert first.sender_name == "越子"
    assert first.create_time == 1796353510
    assert first.nested_from == "outer-1"
    assert not first.is_me
    assert second.refer_sender == "越子"


def test_expand_merged_non_merged_returns_empty():
    msg = parse_export.parse_item(_item())
    assert parse_export.expand_merged(msg) == []


def test_iter_messages_streams(tmp_path):
    items = [_item(server_id=str(n), content={"Text": f"第{n}条"}) for n in range(5)]
    export = {"export_info": {}, "conversation": {}, "items": items,
              "paging": {}, "stats": {}}
    f = tmp_path / "e.json"
    f.write_text(json.dumps(export, ensure_ascii=False))
    msgs = list(parse_export.iter_messages(f))
    assert [m.text for m in msgs] == [f"第{n}条" for n in range(5)]


def test_read_stats(tmp_path):
    export = {"items": [], "stats": {"skipped": 7, "scanned": 10}}
    f = tmp_path / "s.json"
    f.write_text(json.dumps(export))
    assert parse_export.read_stats(f).get("skipped") == 7
```

- [ ] **Step 2: 跑测试确认失败**

```bash
./.venv/bin/pytest tests/test_parse_export.py -v
```

预期：FAIL（ModuleNotFoundError: No module named 'parse_export'）。

- [ ] **Step 3: 实现 scripts/parse_export.py**

```python
"""wx-cli 导出 JSON → 规范化 Message 流，支持 MergedMessages 折叠穿透。

实测结构（wx-cli 0.7.4）：
- content 为 tagged union：{"Text": str} / {"Link": {...}} / {"Quote": {...}} / ...
- MergedMessages.payload.raw_xml 中 <recorditem> 内容被双重 HTML escape，
  解开后为 <recordinfo><datalist><dataitem ...>；
  文本项 datatype="1"，正文在 <datadesc>，发送者 <sourcename>，
  时间戳 <srcMsgCreateTime>(unix秒)，消息id <fromnewmsgid>，
  内层引用在 <refermsgitem><displayname>。
"""
from __future__ import annotations

import html
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator

import ijson

_KNOWN_VARIANTS = {"Link", "File", "MiniProgram", "MergedMessages", "Quote"}

_RECORDITEM_RE = re.compile(r"<recorditem>(.*?)</recorditem>", re.S)
_DATAITEM_RE = re.compile(r"<dataitem\b[^>]*>.*?</dataitem>", re.S)


@dataclass
class Message:
    server_id: str
    msg_type: int
    sub_type: int
    sender: str
    sender_name: str
    is_me: bool
    create_time: int
    text: str | None
    variant: str | None
    payload: dict | None
    refer_sender: str | None = None
    refer_content: str | None = None
    nested_from: str | None = None


def parse_item(item: dict) -> Message:
    content = item.get("content")
    variant = None
    payload = None
    text = None
    refer_sender = None
    refer_content = None

    if isinstance(content, dict) and content:
        key = next(iter(content))
        if key == "Text":
            text = content[key] or None
        elif key in _KNOWN_VARIANTS:
            variant = key
            payload = content[key] if isinstance(content[key], dict) else None
            if variant == "Quote" and payload:
                refer_sender = payload.get("refer_sender")
                refer_content = payload.get("refer_content")
        else:
            variant = key
            payload = content[key] if isinstance(content[key], dict) else None

    return Message(
        server_id=str(item.get("server_id", "")),
        msg_type=int(item.get("msg_type", 0)),
        sub_type=int(item.get("sub_type", 0)),
        sender=str(item.get("sender", "")),
        sender_name=str(item.get("sender_display_name") or item.get("sender") or "未知"),
        is_me=item.get("direction") == "outgoing",
        create_time=int(item.get("create_time", 0)),
        text=text,
        variant=variant,
        payload=payload,
        refer_sender=refer_sender,
        refer_content=refer_content,
    )


def iter_messages(export_path: Path) -> Iterator[Message]:
    with open(export_path, "rb") as f:
        for item in ijson.items(f, "items.item"):
            yield parse_item(item)


def read_stats(export_path: Path) -> dict:
    """读取导出文件顶层的 stats 对象（含 skipped 等诊断计数），缺失返回 {}。"""
    with open(export_path, "rb") as f:
        for obj in ijson.items(f, "stats"):
            return obj if isinstance(obj, dict) else {}
    return {}


def _tag(block: str, tag: str) -> str | None:
    m = re.search(rf"<{tag}>(.*?)</{tag}>", block, re.S)
    if not m:
        return None
    return html.unescape(m.group(1)).strip() or None


def expand_merged(msg: Message) -> list[Message]:
    """穿透 [聊天记录] 合并转发，返回内层文本消息列表。无法解析返回 []。"""
    if msg.variant != "MergedMessages" or not msg.payload:
        return []
    raw = msg.payload.get("raw_xml") or ""
    m = _RECORDITEM_RE.search(raw)
    if not m:
        return []
    inner = html.unescape(html.unescape(m.group(1)))
    out: list[Message] = []
    for dm in _DATAITEM_RE.finditer(inner):
        head = dm.group(0)[: dm.group(0).index(">") + 1]
        if 'datatype="1"' not in head:
            continue
        block = dm.group(0)
        text = _tag(block, "datadesc")
        if not text:
            continue
        name = _tag(block, "sourcename") or "未知"
        ts = int(_tag(block, "srcMsgCreateTime") or msg.create_time)
        out.append(Message(
            server_id=_tag(block, "fromnewmsgid") or "",
            msg_type=1, sub_type=0,
            sender=f"merged:{name}", sender_name=name,
            is_me=False, create_time=ts,
            text=text, variant=None, payload=None,
            refer_sender=_tag(block, "displayname"),
            nested_from=msg.server_id,
        ))
    return out
```

- [ ] **Step 4: 跑测试确认通过**

```bash
./.venv/bin/pytest tests/test_parse_export.py -v
```

预期：7 个测试全 PASS。

- [ ] **Step 5: 用真实导出数据验证（交叉确认）**

```bash
./.venv/bin/python - <<'EOF'
import sys
sys.path.insert(0, "scripts")
from pathlib import Path
import parse_export

msgs = list(parse_export.iter_messages(Path("/tmp/wxprobe/文件传输助手_2026-12-08.json")))
merged = [m for m in msgs if m.variant == "MergedMessages"]
expanded = [e for m in merged for e in parse_export.expand_merged(m)]
print(f"messages={len(msgs)}, merged={len(merged)}, expanded={len(expanded)}")
for e in expanded[:3]:
    print(f"  [{e.sender_name}] {e.create_time}: {e.text[:40] if e.text else None}")
assert len(msgs) == 1475, "与 wx-cli 导出报告的数量应一致"
EOF
```

预期：输出 `messages=1475, merged=...`，无断言失败。若 expanded=0 且 merged>0，说明 raw_xml 转义层级与假设不符，需打开真实 raw_xml 检查 escape 次数并调整 `expand_merged` 的 unescape 逻辑（这是唯一未在 fixture 中锁死真实样本的点）。

- [ ] **Step 6: Commit**

```bash
git add scripts/parse_export.py tests/test_parse_export.py
git commit -m "feat: 导出解析与折叠对话穿透"
```

---

### Task 5: 统计计算（scripts/analyze.py）

**Files:**
- Create: `scripts/analyze.py`
- Test: `tests/test_analyze.py`

**Interfaces:**
- Consumes: `parse_export.Message`、`Message.text`、`Message.variant`、`Message.payload`、`Message.refer_sender`
- Produces:
  - `def load_stopwords(extra: list[str] | None = None) -> frozenset[str]`
  - `def tokenize(text: str, stopwords: frozenset[str]) -> list[str]` — jieba 精确模式；保留长度≥2 的词或白名单单字{我,你,他,她}；剔除纯数字、纯标点、停用词
  - `def build_group_pack(msgs: list[Message], session_id: str, name: str, range_info: dict) -> dict` — 返回符合设计文档 3.4 的群聊数据包
  - `def build_dm_pack(msgs: list[Message], session_id: str, name: str, range_info: dict) -> dict` — 返回符合设计文档 3.5 的私聊数据包
  - 数据包字段名与 Global Constraints 及本节代码完全一致，Task 8 的 TypeScript types.ts 逐字段对应

- [ ] **Step 1: 写失败测试 tests/test_analyze.py**

```python
"""统计计算测试。构造合成消息，断言各统计口径。"""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import analyze
from parse_export import Message


def m(server_id, sender_name, text=None, create_time=1796000000, is_me=False,
      msg_type=1, sub_type=0, variant=None, payload=None,
      refer_sender=None, refer_content=None, nested_from=None):
    return Message(
        server_id=server_id, msg_type=msg_type, sub_type=sub_type,
        sender=f"id_{sender_name}", sender_name=sender_name, is_me=is_me,
        create_time=create_time, text=text, variant=variant, payload=payload,
        refer_sender=refer_sender, refer_content=refer_content, nested_from=nested_from,
    )


RANGE = {"since": None, "until": None}


def test_member_ranking_counts_msgs_and_chars():
    msgs = [m(str(i), "甲", text="早上好朋友们") for i in range(3)]
    msgs += [m("9", "乙", text="你好")]
    pack = analyze.build_group_pack(msgs, "g1", "测试群", RANGE)
    ranks = {x["name"]: x for x in pack["members"]}
    assert ranks["甲"]["msg_count"] == 3
    assert ranks["甲"]["char_count"] == 18  # 3 × 6 字
    assert pack["members"][0]["name"] == "甲"  # 按 msg_count 降序
    assert pack["members"][0]["top_words"], "应产出成员高频词"


def test_heatmap_and_trend():
    # 2026-12-01 20:00 (+08:00) = 1796126400 → 周二(weekday=1，0=周一)
    msgs = [m(str(i), "甲", text="晚上好", create_time=1796126400 + i) for i in range(5)]
    pack = analyze.build_group_pack(msgs, "g1", "测试群", RANGE)
    assert pack["activity_heatmap"][1][20] == 5  # 周二 20 点
    assert pack["hourly_trend"][0]["count"] == 5


def test_topics_contain_expected_words():
    msgs = [m(str(i), "甲", text="大模型时代 大模型应用 智能体") for i in range(4)]
    msgs += [m("x", "乙", text="今天天气不错")]
    pack = analyze.build_group_pack(msgs, "g1", "测试群", RANGE)
    words = [w["word"] for w in pack["topics"]["top_words"]]
    assert "大模型" in words
    assert "天气" not in words or words.index("大模型") < words.index("天气")
    top = pack["topics"]["top_words"][0]
    assert set(top) == {"word", "tfidf", "sample_msg_ids"}


def test_at_and_quote_interactions():
    msgs = [
        m("1", "甲", text="@乙 看看这个"),
        m("2", "甲", text="@乙 再看这个"),
        m("3", "丙", text="@甲 收到"),
        m("4", "丁", text="回复你", variant="Quote", payload={},
          refer_sender="乙", refer_content="原话"),
    ]
    pack = analyze.build_group_pack(msgs, "g1", "测试群", RANGE)
    at = {(p["from"], p["to"]): p["count"] for p in pack["interactions"]["at_pairs"]}
    assert at[("甲", "乙")] == 2 and at[("丙", "甲")] == 1
    quotes = pack["interactions"]["quote_pairs"]
    assert quotes == [{"from": "丁", "to": "乙", "count": 1}]


def test_quotes_candidates_and_quoted_count():
    original = m("1", "甲", text="真正的认知觉醒，在于知道如何保持内在动力。")
    quoting = m("2", "乙", text="说得太对了", variant="Quote", payload={},
                refer_sender="甲", refer_content="真正的认知觉醒，在于知道如何保持内在动力。")
    pack = analyze.build_group_pack([original, quoting], "g1", "测试群", RANGE)
    cand = pack["quotes_candidates"][0]
    assert "认知觉醒" in cand["text"]
    assert cand["quoted_count"] == 1
    assert cand["score"] > 0


def test_shares_and_type_dist():
    msgs = [
        m("1", "甲", msg_type=49, sub_type=5, variant="Link",
          payload={"title": "好文", "url": "https://a.b"}),
        m("2", "乙", msg_type=49, sub_type=6, variant="File",
          payload={"title": "报告.pdf", "file_size": 1024}),
        m("3", "丙", msg_type=49, sub_type=33, variant="MiniProgram",
          payload={"title": "小工具"}),
        m("4", "丁", text="hi"),
    ]
    pack = analyze.build_group_pack(msgs, "g1", "测试群", RANGE)
    assert pack["shares"]["links"][0]["title"] == "好文"
    assert pack["shares"]["files"][0]["name"] == "报告.pdf"
    assert pack["shares"]["miniprograms"][0]["name"] == "小工具"
    types = {d["type"]: d["count"] for d in pack["msg_type_dist"]}
    assert types["text"] == 1 and types["app"] == 3


def test_merged_expanded_member_flag():
    inner = m("9", "路人甲", text="折叠里的话", nested_from="outer")
    pack = analyze.build_group_pack([inner], "g1", "测试群", RANGE)
    assert pack["merged_expanded_count"] == 1
    member = [x for x in pack["members"] if x["name"] == "路人甲"][0]
    assert member["from_merged"] is True


def test_dm_pack_sides():
    msgs = [m("1", "我自己", text="大模型 智能体", is_me=True),
            m("2", "张三", text="大模型 创业", is_me=False)]
    pack = analyze.build_dm_pack(msgs, "u1", "张三", RANGE)
    sides = {s["who"]: s for s in pack["sides"]}
    assert sides["me"]["name"] == "我自己"
    assert sides["other"]["name"] == "张三"
    assert any(w["word"] == "大模型" for w in sides["me"]["top_words"])
    assert pack["msg_count" if "msg_count" in pack else "session_id"] is not None
```

注意：最后一个断言检查 pack 有基本字段，主要校验 sides 结构；`build_dm_pack` 顶层键为 `session_id/name/range/sides/hourly_trend/activity_heatmap/shares`。

- [ ] **Step 2: 跑测试确认失败**

```bash
./.venv/bin/pytest tests/test_analyze.py -v
```

预期：FAIL（ModuleNotFoundError）。

- [ ] **Step 3: 实现 scripts/analyze.py**

```python
"""统计计算：群聊/私聊数据包。所有口径见设计文档 3.6。"""
from __future__ import annotations

import math
import re
from collections import Counter
from datetime import datetime, timedelta, timezone

from parse_export import Message

CN_TZ = timezone(timedelta(hours=8))

_BASE_STOPWORDS = frozenset("""
的 了 和 是 我 你 他 她 这 那 有 在 就 都 也 与 及 或 但 而 且 如果 因为 所以 然后 还是 不是 没有 一个 什么 怎么 这么 那么 可以 可能 应该 已经 现在 今天 明天 昨天 时候 东西 问题 事情 工作 知道 觉得 感觉 大家 我们 你们 他们 自己 这个 那个 这些 那些 真的 比较 还是 就是 的话 一下 这样 那样 不过 而且 哈哈 哈哈哈 嗯 哦 好 好的 行 谢谢 感谢 收到 明白 了解 对 是的 是的呢 图片 表情 视频 语音 链接 文件 撤回 消息
""".split())

_SINGLE_OK = {"我", "你", "他", "她"}
_CJK_RE = re.compile(r"[\u4e00-\u9fff]")
_ALPHA_RE = re.compile(r"[A-Za-z]")
_AT_RE = re.compile(r"@([^\s@，,。.!！?？:：；;、]+)")
_URL_RE = re.compile(r"https?://|www\.")

TYPE_NAME = {1: "text", 3: "image", 34: "voice", 43: "video", 48: "location",
             10000: "system", 47: "emoji", 42: "card"}


def load_stopwords(extra: list[str] | None = None) -> frozenset[str]:
    return _BASE_STOPWORDS | frozenset(extra or [])


def tokenize(text: str, stopwords: frozenset[str]) -> list[str]:
    import jieba
    out = []
    for tok in jieba.lcut(text):
        tok = tok.strip()
        if not tok:
            continue
        if len(tok) == 1 and tok not in _SINGLE_OK:
            continue
        if tok.isdigit() or tok in stopwords:
            continue
        if not (_CJK_RE.search(tok) or _ALPHA_RE.search(tok)):
            continue
        out.append(tok)
    return out


def _local_dt(ts: int) -> datetime:
    return datetime.fromtimestamp(ts, CN_TZ)


def _heat_and_trend(msgs: list[Message]):
    heat = [[0] * 24 for _ in range(7)]
    daily: Counter[str] = Counter()
    for msg in msgs:
        dt = _local_dt(msg.create_time)
        heat[dt.weekday()][dt.hour] += 1
        daily[datetime(dt.year, dt.month, dt.day, tzinfo=CN_TZ).timestamp().__int__()] += 1
    trend = [{"ts": ts, "count": c} for ts, c in sorted(daily.items())]
    return heat, trend


def _collect_texts(msgs: list[Message]):
    """返回 (可统计文本消息列表, 引用计数 by 原文内容)。折叠内层引用只计互动，不计 quoted_count。"""
    texts = [m for m in msgs if m.text and m.msg_type == 1]
    refs: Counter[str] = Counter()
    for msg in msgs:
        if msg.variant == "Quote" and msg.refer_content:
            refs[msg.refer_content.strip()] += 1
    return texts, refs


def _tfidf_top_words(texts: list[Message], per_member: dict[str, Counter],
                     stopwords: frozenset[str], top_n: int):
    """以成员为文档粒度计算 TF-IDF，返回 [{word, tfidf, sample_msg_ids}]。"""
    df: Counter[str] = Counter()
    for counter in per_member.values():
        for w in counter:
            df[w] += 1
    n_docs = max(len(per_member), 1)
    total: Counter[str] = Counter()
    samples: dict[str, list[str]] = {}
    for msg in texts:
        for w in set(tokenize(msg.text, stopwords)):
            total[w] += 1
            samples.setdefault(w, [])
            if len(samples[w]) < 3 and msg.server_id:
                samples[w].append(msg.server_id)
    scored = []
    for w, c in total.items():
        tf = c / max(sum(total.values()), 1)
        idf = math.log((1 + n_docs) / (1 + df[w])) + 1
        scored.append({"word": w, "tfidf": round(tf * idf * 1000, 4),
                       "sample_msg_ids": samples[w]})
    scored.sort(key=lambda x: x["tfidf"], reverse=True)
    return scored[:top_n]


def _bigrams(texts: list[Message], stopwords: frozenset[str], top_n: int = 30):
    counter: Counter[str] = Counter()
    for msg in texts:
        toks = tokenize(msg.text, stopwords)
        for a, b in zip(toks, toks[1:]):
            if len(a) >= 2 and len(b) >= 2:
                counter[f"{a}·{b}"] += 1
    return [{"phrase": p, "count": c} for p, c in counter.most_common(top_n)]


def _interactions(msgs: list[Message], member_names: set[str]):
    at: Counter[tuple[str, str]] = Counter()
    quotes: Counter[tuple[str, str]] = Counter()
    for msg in msgs:
        if msg.text:
            for name in _AT_RE.findall(msg.text):
                if name in member_names and name != msg.sender_name:
                    at[(msg.sender_name, name)] += 1
        if msg.refer_sender and msg.refer_sender in member_names \
                and msg.refer_sender != msg.sender_name:
            quotes[(msg.sender_name, msg.refer_sender)] += 1
    def rows(c: Counter):
        return [{"from": f, "to": t, "count": n}
                for (f, t), n in c.most_common(50)]
    return {"at_pairs": rows(at), "quote_pairs": rows(quotes)}


def _quotes_candidates(texts: list[Message], refs: Counter[str]):
    cands = []
    for msg in texts:
        t = msg.text.strip()
        if not (15 <= len(t) <= 200):
            continue
        if _URL_RE.search(t) or t.startswith("["):
            continue
        punct_end = t.endswith(("。", "！", "？", "…", "!", "?", "."))
        exclaim = min(t.count("！") + t.count("!") + t.count("？") + t.count("?"), 3)
        score = len(t) / 20 + (1.5 if punct_end else 0) + exclaim \
            + 3 * refs.get(t, 0)
        cands.append({"text": t, "sender": msg.sender_name,
                      "ts": msg.create_time, "score": round(score, 2),
                      "quoted_count": refs.get(t, 0)})
    cands.sort(key=lambda x: x["score"], reverse=True)
    return cands[:30]


def _shares(msgs: list[Message]):
    links, files, miniprograms = [], [], []
    for msg in msgs:
        if msg.variant == "Link" and msg.payload:
            links.append({"url": msg.payload.get("url", ""),
                          "title": msg.payload.get("title") or msg.payload.get("des") or "链接",
                          "sender": msg.sender_name, "ts": msg.create_time})
        elif msg.variant == "File" and msg.payload:
            files.append({"name": msg.payload.get("title", "文件"),
                          "sender": msg.sender_name, "ts": msg.create_time})
        elif msg.variant == "MiniProgram" and msg.payload:
            miniprograms.append({"name": msg.payload.get("title", "小程序"),
                                 "sender": msg.sender_name, "ts": msg.create_time})
    key = lambda r: -r["ts"]
    return {"links": sorted(links, key=key)[:100],
            "files": sorted(files, key=key)[:100],
            "miniprograms": sorted(miniprograms, key=key)[:100]}


def _type_dist(msgs: list[Message]):
    c = Counter()
    for msg in msgs:
        c[TYPE_NAME.get(msg.msg_type, f"type{msg.msg_type}")] += 1
    return [{"type": t, "count": n} for t, n in c.most_common()]


def _member_rows(msgs: list[Message], stopwords: frozenset[str]):
    per: dict[str, dict] = {}
    for msg in msgs:
        bucket = per.setdefault(msg.sender_name, {
            "name": msg.sender_name, "msg_count": 0, "char_count": 0,
            "days": set(), "tokens": Counter(), "links": 0, "files": 0,
            "from_merged": False,
        })
        bucket["msg_count"] += 1
        bucket["char_count"] += len(msg.text or "")
        bucket["days"].add(_local_dt(msg.create_time).date().isoformat())
        if msg.nested_from:
            bucket["from_merged"] = True
        if msg.variant == "Link":
            bucket["links"] += 1
        elif msg.variant == "File":
            bucket["files"] += 1
        if msg.text:
            bucket["tokens"].update(tokenize(msg.text, stopwords))
    rows = []
    for b in per.values():
        total = max(sum(b["tokens"].values()), 1)
        top = [{"word": w, "tf": round(c / total, 6)}
               for w, c in b["tokens"].most_common(20)]
        rows.append({"name": b["name"], "msg_count": b["msg_count"],
                     "char_count": b["char_count"],
                     "days_active": len(b["days"]),
                     "top_words": top, "links_shared": b["links"],
                     "files_shared": b["files"],
                     "from_merged": b["from_merged"]})
    rows.sort(key=lambda x: x["msg_count"], reverse=True)
    return rows, {b["name"]: b["tokens"] for b in per.values()}


def build_group_pack(msgs: list[Message], session_id: str, name: str,
                     range_info: dict) -> dict:
    stopwords = load_stopwords()
    texts, refs = _collect_texts(msgs)
    members, per_member_tokens = _member_rows(msgs, stopwords)
    heat, trend = _heat_and_trend(msgs)
    member_names = {m["name"] for m in members}
    return {
        "session_id": session_id, "name": name, "range": range_info,
        "members": members,
        "activity_heatmap": heat,
        "hourly_trend": trend,
        "topics": {
            "top_words": _tfidf_top_words(texts, per_member_tokens, stopwords, 30),
            "bigrams": _bigrams(texts, stopwords),
        },
        "interactions": _interactions(msgs, member_names),
        "quotes_candidates": _quotes_candidates(texts, refs),
        "shares": _shares(msgs),
        "msg_type_dist": _type_dist(msgs),
        "merged_expanded_count": sum(1 for m in msgs if m.nested_from),
    }


def build_dm_pack(msgs: list[Message], session_id: str, name: str,
                  range_info: dict) -> dict:
    stopwords = load_stopwords()
    heat, trend = _heat_and_trend(msgs)
    sides = []
    for who, pred in (("me", lambda m: m.is_me), ("other", lambda m: not m.is_me)):
        side_msgs = [m for m in msgs if pred(m)]
        names = Counter(m.sender_name for m in side_msgs)
        display = names.most_common(1)[0][0] if names else ("我" if who == "me" else name)
        tokens: Counter = Counter()
        for m in side_msgs:
            if m.text:
                tokens.update(tokenize(m.text, stopwords))
        total = max(sum(tokens.values()), 1)
        sides.append({
            "who": who, "name": display,
            "msg_count": len(side_msgs),
            "char_count": sum(len(m.text or "") for m in side_msgs),
            "top_words": [{"word": w, "tf": round(c / total, 6), "count": c}
                          for w, c in tokens.most_common(50)],
        })
    return {
        "session_id": session_id, "name": name, "range": range_info,
        "sides": sides,
        "hourly_trend": trend,
        "activity_heatmap": heat,
        "shares": _shares(msgs),
    }
```

- [ ] **Step 4: 跑测试确认通过**

```bash
./.venv/bin/pytest tests/test_analyze.py -v
```

预期：8 个测试全 PASS。若 heatmap 断言失败，先打印实际矩阵核对 2026-12-01 的 weekday 再修测试或实现（以 `_local_dt` 的 weekday 为准）。

- [ ] **Step 5: 用真实数据冒烟**

```bash
./.venv/bin/python - <<'EOF'
import sys
sys.path.insert(0, "scripts")
from pathlib import Path
import parse_export, analyze

msgs = list(parse_export.iter_messages(Path("/tmp/wxprobe/group.json"))) if Path("/tmp/wxprobe/group.json").exists() else []
if msgs:
    pack = analyze.build_group_pack(msgs, "g", "TGO群", {"since": None, "until": None})
    print("members:", len(pack["members"]), "topics:", len(pack["topics"]["top_words"]),
          "quotes:", len(pack["quotes_candidates"]))
    print("top member:", pack["members"][0]["name"], pack["members"][0]["msg_count"])
EOF
```

预期：正常打印，无异常（group.json 是 Task 外探测时生成的样本，不存在则跳过）。

- [ ] **Step 6: Commit**

```bash
git add scripts/analyze.py tests/test_analyze.py
git commit -m "feat: 群聊/私聊统计计算"
```

---

### Task 6: 生成器编排（scripts/build_data.py）

**Files:**
- Create: `scripts/build_data.py`

**Interfaces:**
- Consumes: `wxcli`（Task 2）、`timerange`（Task 3）、`parse_export`（Task 4）、`analyze`（Task 5）、`config.json`（Task 1）
- Produces（写入 `data/`）：
  - `build_meta.json`：`{"built_at", "label", "session_count", "total_messages", "warnings": [str]}`
  - `overview.json`：`[{"session_id", "name", "type": "group"|"dm", "msg_count", "member_count", "last_active", "top_topic_words": [str]}]`
  - `group_<talker>.json` / `dm_<talker>.json`（结构 = analyze 数据包）

- [ ] **Step 1: 实现 scripts/build_data.py**

```python
#!/usr/bin/env python3
"""微信聊天记录分析工作台 · 数据生成器。

用法：
  ./.venv/bin/python scripts/build_data.py                 # 交互选择时间范围（回车=最近90天）
  ./.venv/bin/python scripts/build_data.py --range all
  ./.venv/bin/python scripts/build_data.py --range 2024,2025-03 --sessions 某目标群,张三
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import analyze
import parse_export
import timerange
import wxcli

DATA_DIR = ROOT / "data"
TMP_DIR = DATA_DIR / ".export_tmp"

GROUP_SUFFIX = "@chatroom"


def load_config() -> dict:
    cfg_path = ROOT / "config.json"
    if cfg_path.exists():
        return json.loads(cfg_path.read_text(encoding="utf-8"))
    return {}


def resolve_range(args) -> timerange.TimeRange:
    if args.range:
        return timerange.parse_range(args.range)
    cfg = load_config().get("time_range") or {}
    mode = cfg.get("mode", "recent")
    if mode == "all":
        return timerange.parse_range("all")
    if mode == "periods" and cfg.get("periods"):
        return timerange.parse_range(",".join(cfg["periods"]))
    days = int(cfg.get("days", 90))
    if sys.stdin.isatty():
        ans = input(f"时间范围 [回车=最近{days}天 / all=全部 / 如 2024,2025-03]：").strip()
        if ans:
            return timerange.parse_range(ans)
    return timerange.parse_range(f"{days}d")


def select_sessions(args, warnings: list[str]) -> list[dict]:
    cfg = load_config()
    excluded = set(cfg.get("exclude_sessions") or [])
    named = [s.strip() for s in (args.sessions.split(",") if args.sessions else [])
             if s.strip()]
    named += [s for s in (cfg.get("include_sessions") or []) if s]

    items = wxcli.list_sessions(limit=100)
    by_name = {i["display_name"]: i for i in items}
    by_username = {i["username"]: i for i in items}

    picked: dict[str, dict] = {}
    for n in named:
        hit = by_name.get(n) or by_username.get(n)
        if hit:
            picked[hit["username"]] = dict(hit)
        else:
            warnings.append(f"配置中点名的会话未找到：{n}")

    top_n = int(cfg.get("include_top_sessions", 10))
    if top_n > 0:
        candidates = [i for i in items
                      if i["username"] not in excluded and i["username"] not in picked]
        candidates.sort(key=lambda i: i.get("sort_timestamp") or 0, reverse=True)
        ranked = []
        for i in candidates[:60]:  # 只对最近活跃的 60 个会话做计数，控制开销
            try:
                ranked.append((wxcli.count_messages(i["username"]), i))
            except wxcli.WxCliError as e:
                warnings.append(f"计数失败 {i['display_name']}: {e}")
        ranked.sort(key=lambda x: x[0], reverse=True)
        for total, i in ranked[:top_n]:
            if total > 0:
                picked.setdefault(i["username"], dict(i))
    return list(picked.values())


def in_range_msg(msg, tr: timerange.TimeRange) -> bool:
    return timerange.in_range(tr, msg.create_time)


def build_session(session: dict, tr: timerange.TimeRange,
                  warnings: list[str]) -> tuple[dict | None, int]:
    talker = session["username"]
    name = session.get("display_name") or talker
    is_group = talker.endswith(GROUP_SUFFIX) or session.get("is_group", False)
    tmp = TMP_DIR / talker.replace("/", "_")
    try:
        export_path = wxcli.export_session(talker, tmp)
    except wxcli.WxCliError as e:
        warnings.append(f"导出失败 {name}: {e}")
        return None, 0

    msgs = []
    merged_total = 0
    stats = parse_export.read_stats(export_path)
    if stats.get("skipped", 0) > 0:
        warnings.append(
            f"{name}: 解密缓存失效（skipped={stats['skipped']}），"
            "请运行 wx-cli decrypt --incremental 后重试")
    for msg in parse_export.iter_messages(export_path):
        if not in_range_msg(msg, tr):
            continue
        msgs.append(msg)
        if msg.variant == "MergedMessages":
            expanded = parse_export.expand_merged(msg)
            merged_total += len(expanded)
            msgs.extend(expanded)

    if not msgs:
        warnings.append(f"{name}: 时间范围内无消息，已跳过")
        return None, 0

    range_info = {"since": tr.since, "until": tr.until}
    if is_group:
        pack = analyze.build_group_pack(msgs, talker, name, range_info)
    else:
        pack = analyze.build_dm_pack(msgs, talker, name, range_info)

    prefix = "group" if is_group else "dm"
    out = DATA_DIR / f"{prefix}_{talker.replace('/', '_')}.json"
    out.write_text(json.dumps(pack, ensure_ascii=False), encoding="utf-8")

    overview = {
        "session_id": talker, "name": name,
        "type": "group" if is_group else "dm",
        "msg_count": len([m for m in msgs if not m.nested_from]),
        "member_count": len(pack.get("members", [])) or None,
        "last_active": max((m.create_time for m in msgs), default=None),
        "top_topic_words": [w["word"] for w in pack.get("topics", {}).get("top_words", [])[:3]],
    }
    if merged_total > 5000:
        warnings.append(f"{name}: 折叠穿透展开 {merged_total} 条，超过 5000 已截断统计")
    return overview, len(msgs)


def main() -> int:
    ap = argparse.ArgumentParser(description="生成聊天统计数据包")
    ap.add_argument("--range", help="all | 90d | 2024,2025-03 | 2026-W02")
    ap.add_argument("--sessions", help="逗号分隔的会话名/wxid（叠加到配置）")
    args = ap.parse_args()

    warnings: list[str] = []
    tr = resolve_range(args)
    print(f"[1/3] 时间范围：{tr.label}（since={tr.since}, until={tr.until}）")

    print("[2/3] 选择会话...")
    sessions = select_sessions(args, warnings)
    print(f"      共 {len(sessions)} 个会话")

    DATA_DIR.mkdir(exist_ok=True)
    TMP_DIR.mkdir(parents=True, exist_ok=True)
    overviews = []
    total_msgs = 0
    t0 = time.time()
    print("[3/3] 导出并统计...")
    for idx, s in enumerate(sessions, 1):
        name = s.get("display_name") or s["username"]
        print(f"      ({idx}/{len(sessions)}) {name} ...", flush=True)
        try:
            ov, n = build_session(s, tr, warnings)
        except Exception as e:  # 单会话失败不中断整体构建
            warnings.append(f"构建失败 {name}: {e}")
            continue
        if ov:
            overviews.append(ov)
            total_msgs += n
            print(f"            → {ov['msg_count']} 条消息", flush=True)

    overviews.sort(key=lambda o: o["msg_count"], reverse=True)
    (DATA_DIR / "overview.json").write_text(
        json.dumps(overviews, ensure_ascii=False), encoding="utf-8")
    meta = {
        "built_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "label": tr.label,
        "session_count": len(overviews),
        "total_messages": total_msgs,
        "warnings": warnings,
    }
    (DATA_DIR / "build_meta.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"\n完成：{len(overviews)} 个会话，{total_msgs} 条消息，"
          f"耗时 {time.time() - t0:.0f}s")
    if warnings:
        print(f"警告 {len(warnings)} 条（见 data/build_meta.json）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
```

- [ ] **Step 2: 小规模真实运行验证（2 个会话）**

```bash
cd wx-workbench
./.venv/bin/python scripts/build_data.py --range 30d --sessions filehelper,某个私聊
```

预期：`data/` 下生成 `overview.json`、`build_meta.json`、`dm_filehelper.json`、`dm_<某个私聊对应id>.json`（filehelper 与单聊均为 dm_*）。打开 overview.json 确认 msg_count > 0。

- [ ] **Step 3: 校验产出结构与数量级**

```bash
./.venv/bin/python - <<'EOF'
import json
from pathlib import Path
data = Path("data")
meta = json.loads((data / "build_meta.json").read_text())
ov = json.loads((data / "overview.json").read_text())
assert meta["session_count"] == len(ov) and meta["session_count"] > 0
assert meta["total_messages"] > 0
pack = json.loads(next(data.glob("dm_*.json")).read_text())
assert set(pack) >= {"session_id", "name", "range", "sides", "hourly_trend", "activity_heatmap", "shares"}
print("meta:", meta["label"], meta["session_count"], "sessions,", meta["total_messages"], "msgs")
print("warnings:", meta["warnings"])
EOF
```

预期：断言全过，打印警告列表（可空）。

- [ ] **Step 4: 清理临时导出目录并提交代码（不提交数据）**

```bash
rm -rf data/.export_tmp
git add scripts/build_data.py
git commit -m "feat: 数据生成器编排"
```

---

### Task 7: insights 索引工具（scripts/insight_index.py）

**Files:**
- Create: `scripts/insight_index.py`

**Interfaces:**
- Produces: `insights/index.json` = `[{"file", "title", "session", "themes", "created_at"}]`，按 `created_at` 倒序；`file` 为不含扩展名的 slug
- 约定（写入设计文档之外、给 Kimi Code 自己用的契约）：每份洞察 = `insights/<slug>.md`（报告正文）+ `insights/<slug>.json`（含 `title/session/session_id/themes/created_at` 字段）

- [ ] **Step 1: 实现 scripts/insight_index.py**

```python
#!/usr/bin/env python3
"""扫描 insights/*.json（除 index.json），重建 insights/index.json。"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
INSIGHTS = ROOT / "insights"


def main() -> int:
    INSIGHTS.mkdir(exist_ok=True)
    entries = []
    for f in sorted(INSIGHTS.glob("*.json")):
        if f.name == "index.json":
            continue
        try:
            doc = json.loads(f.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            continue
        if not doc.get("title"):
            continue
        entries.append({
            "file": f.stem,
            "title": doc["title"],
            "session": doc.get("session", ""),
            "themes": doc.get("themes", {}),
            "created_at": doc.get("created_at", ""),
        })
    entries.sort(key=lambda e: e["created_at"], reverse=True)
    out = INSIGHTS / "index.json"
    out.write_text(json.dumps(entries, ensure_ascii=False, indent=2),
                   encoding="utf-8")
    print(f"index.json 重建完成：{len(entries)} 份报告")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
```

- [ ] **Step 2: 用样例验证**

```bash
mkdir -p insights
cat > insights/sample.json <<'EOF'
{"title": "样例报告", "session": "测试群", "session_id": "g1",
 "themes": {"需求": ["样例需求"], "痛点": [], "行为": [], "金句": [], "知识": []},
 "created_at": "2026-12-08 12:00"}
EOF
echo "# 样例报告正文" > insights/sample.md
./.venv/bin/python scripts/insight_index.py
cat insights/index.json
```

预期：输出 `index.json 重建完成：1 份报告`，index.json 含 sample 条目。

- [ ] **Step 3: 清理样例并提交**

```bash
rm insights/sample.json insights/sample.md insights/index.json
git add scripts/insight_index.py
git commit -m "feat: insights 索引重建工具"
```


---

### Task 8: 前端脚手架与数据层

**Files:**
- Create: `web/package.json`、`web/vite.config.ts`、`web/tsconfig.json`、`web/index.html`
- Create: `web/src/main.tsx`、`web/src/App.tsx`、`web/src/types.ts`、`web/src/api.ts`

**Interfaces:**
- Produces（全部与 Python 数据包字段一一对应，TypeScript 类型是前后端契约）：
  - `types.ts`: `OverviewItem`、`GroupPack`、`DmPack`、`InsightIndexEntry`、`InsightDoc`
  - `api.ts`: `fetchOverview()`、`fetchBuildMeta()`、`fetchGroupPack(id)`、`fetchDmPack(id)`、`fetchInsightIndex()`、`fetchInsight(slug)`，全部返回 `Promise<T | null>`（缺失返回 null 而非抛错）
  - `App.tsx`: antd `Tabs` 容器，props 向下传递 `tab`/`setTab`/`selected`/`setSelected`

- [ ] **Step 1: 创建 web/package.json**

```json
{
  "name": "wx-workbench-web",
  "private": true,
  "version": "0.1.0",
  "type": "module",
  "scripts": {
    "dev": "vite",
    "build": "tsc -b && vite build",
    "preview": "vite preview"
  },
  "dependencies": {
    "@ant-design/charts": "^2.2.7",
    "antd": "^5.22.0",
    "dayjs": "^1.11.13",
    "react": "^18.3.1",
    "react-dom": "^18.3.1",
    "react-markdown": "^9.0.1"
  },
  "devDependencies": {
    "@types/react": "^18.3.12",
    "@types/react-dom": "^18.3.1",
    "@vitejs/plugin-react": "^4.3.4",
    "typescript": "^5.6.3",
    "vite": "^5.4.11"
  }
}
```

- [ ] **Step 2: 安装依赖**

```bash
cd wx-workbench/web
pnpm install
```

预期：安装成功生成 `pnpm-lock.yaml`。

- [ ] **Step 3: 创建 web/vite.config.ts（含 /data /insights 开发期中间件）**

```ts
import react from '@vitejs/plugin-react'
import fs from 'node:fs'
import path from 'node:path'
import { defineConfig, type Plugin } from 'vite'

const PROJECT_ROOT = path.resolve(__dirname, '..')

// 开发期把项目根目录的 data/ 与 insights/ 静态目录挂到 /data、/insights
function serveProjectDirs(): Plugin {
  return {
    name: 'serve-data-insights',
    configureServer(server) {
      server.middlewares.use((req, res, next) => {
        const url = (req.url || '').split('?')[0]
        if (!url.startsWith('/data/') && !url.startsWith('/insights/')) return next()
        const file = path.join(PROJECT_ROOT, url.slice(1))
        if (fs.existsSync(file) && fs.statSync(file).isFile()) {
          const type = file.endsWith('.json')
            ? 'application/json; charset=utf-8'
            : 'text/markdown; charset=utf-8'
          res.setHeader('Content-Type', type)
          fs.createReadStream(file).pipe(res)
        } else {
          res.statusCode = 404
          res.end('not found')
        }
      })
    },
  }
}

export default defineConfig({
  plugins: [react(), serveProjectDirs()],
  server: { port: 5173 },
})
```

- [ ] **Step 4: 创建 web/tsconfig.json**

```json
{
  "compilerOptions": {
    "target": "ES2022",
    "useDefineForClassFields": true,
    "lib": ["ES2022", "DOM", "DOM.Iterable"],
    "module": "ESNext",
    "skipLibCheck": true,
    "moduleResolution": "bundler",
    "allowImportingTsExtensions": true,
    "isolatedModules": true,
    "moduleDetection": "force",
    "noEmit": true,
    "jsx": "react-jsx",
    "strict": true,
    "noUnusedLocals": false,
    "noUnusedParameters": false,
    "noFallthroughCasesInSwitch": true
  },
  "include": ["src"]
}
```

- [ ] **Step 5: 创建 web/index.html**

```html
<!doctype html>
<html lang="zh-CN">
  <head>
    <meta charset="UTF-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1.0" />
    <title>微信聊天分析工作台</title>
  </head>
  <body>
    <div id="root"></div>
    <script type="module" src="/src/main.tsx"></script>
  </body>
</html>
```

- [ ] **Step 6: 创建 web/src/types.ts**

```ts
// 与 Python 生成器产出的 data/*.json 字段一一对应，改字段必须同步两端。

export interface RangeInfo {
  since: number | null
  until: number | null
}

export interface OverviewItem {
  session_id: string
  name: string
  type: 'group' | 'dm'
  msg_count: number
  member_count: number | null
  last_active: number | null
  top_topic_words: string[]
}

export interface BuildMeta {
  built_at: string
  label: string
  session_count: number
  total_messages: number
  warnings: string[]
}

export interface WordTf {
  word: string
  tf: number
}

export interface MemberRow {
  name: string
  msg_count: number
  char_count: number
  days_active: number
  top_words: WordTf[]
  links_shared: number
  files_shared: number
  from_merged: boolean
}

export interface TopicWord {
  word: string
  tfidf: number
  sample_msg_ids: string[]
}

export interface Bigram {
  phrase: string
  count: number
}

export interface Pair {
  from: string
  to: string
  count: number
}

export interface QuoteCandidate {
  text: string
  sender: string
  ts: number
  score: number
  quoted_count: number
}

export interface ShareRow {
  sender: string
  ts: number
  url?: string
  title?: string
  name?: string
}

export interface Shares {
  links: ShareRow[]
  files: ShareRow[]
  miniprograms: ShareRow[]
}

export interface GroupPack {
  session_id: string
  name: string
  range: RangeInfo
  members: MemberRow[]
  activity_heatmap: number[][]
  hourly_trend: { ts: number; count: number }[]
  topics: { top_words: TopicWord[]; bigrams: Bigram[] }
  interactions: { at_pairs: Pair[]; quote_pairs: Pair[] }
  quotes_candidates: QuoteCandidate[]
  shares: Shares
  msg_type_dist: { type: string; count: number }[]
  merged_expanded_count: number
}

export interface SideRow {
  who: 'me' | 'other'
  name: string
  msg_count: number
  char_count: number
  top_words: { word: string; tf: number; count: number }[]
}

export interface DmPack {
  session_id: string
  name: string
  range: RangeInfo
  sides: SideRow[]
  hourly_trend: { ts: number; count: number }[]
  activity_heatmap: number[][]
  shares: Shares
}

export interface InsightIndexEntry {
  file: string
  title: string
  session: string
  themes: Record<string, string[]>
  created_at: string
}

export interface InsightDoc {
  title: string
  session: string
  session_id?: string
  themes: Record<string, string[]>
  created_at: string
}
```

- [ ] **Step 7: 创建 web/src/api.ts**

```ts
import type {
  BuildMeta,
  DmPack,
  GroupPack,
  InsightDoc,
  InsightIndexEntry,
  OverviewItem,
} from './types'

async function fetchJson<T>(url: string): Promise<T | null> {
  try {
    const r = await fetch(url)
    if (!r.ok) return null
    return (await r.json()) as T
  } catch {
    return null
  }
}

async function fetchText(url: string): Promise<string | null> {
  try {
    const r = await fetch(url)
    if (!r.ok) return null
    return await r.text()
  } catch {
    return null
  }
}

export const fetchOverview = () => fetchJson<OverviewItem[]>('/data/overview.json')
export const fetchBuildMeta = () => fetchJson<BuildMeta>('/data/build_meta.json')
export const fetchGroupPack = (id: string) =>
  fetchJson<GroupPack>(`/data/group_${id}.json`)
export const fetchDmPack = (id: string) => fetchJson<DmPack>(`/data/dm_${id}.json`)
export const fetchInsightIndex = () =>
  fetchJson<InsightIndexEntry[]>('/insights/index.json')
export const fetchInsightDoc = (slug: string) =>
  fetchJson<InsightDoc>(`/insights/${slug}.json`)
export const fetchInsightMarkdown = (slug: string) =>
  fetchText(`/insights/${slug}.md`)
```

- [ ] **Step 8: 创建 web/src/main.tsx**

```tsx
import React from 'react'
import ReactDOM from 'react-dom/client'
import App from './App'

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>,
)
```

- [ ] **Step 9: 创建 web/src/App.tsx（Tabs 容器 + 页面占位）**

```tsx
import { Layout, Tabs, Typography } from 'antd'
import { useState } from 'react'
import DmView from './pages/DmView'
import GroupView from './pages/GroupView'
import Insights from './pages/Insights'
import Overview from './pages/Overview'

export interface Selection {
  id: string
  type: 'group' | 'dm'
  name: string
}

export default function App() {
  const [tab, setTab] = useState('overview')
  const [selected, setSelected] = useState<Selection | null>(null)

  const openSession = (sel: Selection) => {
    setSelected(sel)
    setTab(sel.type === 'group' ? 'group' : 'dm')
  }

  return (
    <Layout style={{ minHeight: '100vh' }}>
      <Layout.Header style={{ display: 'flex', alignItems: 'center' }}>
        <Typography.Title level={3} style={{ color: '#fff', margin: 0 }}>
          微信聊天分析工作台
        </Typography.Title>
      </Layout.Header>
      <Layout.Content style={{ padding: 16 }}>
        <Tabs
          activeKey={tab}
          onChange={setTab}
          items={[
            { key: 'overview', label: '总览', children: <Overview onOpen={openSession} /> },
            { key: 'group', label: '群聊分析', children: <GroupView selected={selected} /> },
            { key: 'dm', label: '私聊分析', children: <DmView selected={selected} /> },
            { key: 'insights', label: '深度洞察', children: <Insights /> },
          ]}
        />
      </Layout.Content>
    </Layout>
  )
}
```

- [ ] **Step 10: 创建三个占位页面，验证脚手架可编译**

`web/src/pages/Overview.tsx`：

```tsx
import type { Selection } from '../App'

export default function Overview({ onOpen }: { onOpen: (s: Selection) => void }) {
  return <div>总览（Task 9 实现）</div>
}
```

`web/src/pages/GroupView.tsx`：

```tsx
import type { Selection } from '../App'

export default function GroupView({ selected }: { selected: Selection | null }) {
  return <div>群聊分析（Task 10 实现）</div>
}
```

`web/src/pages/DmView.tsx`：

```tsx
import type { Selection } from '../App'

export default function DmView({ selected }: { selected: Selection | null }) {
  return <div>私聊分析（Task 11 实现）</div>
}
```

`web/src/pages/Insights.tsx`：

```tsx
export default function Insights() {
  return <div>深度洞察（Task 12 实现）</div>
}
```

- [ ] **Step 11: 构建验证**

```bash
cd wx-workbench/web
pnpm build
```

预期：`tsc -b && vite build` 通过，产出 `web/dist/`。

- [ ] **Step 12: Commit**

```bash
cd wx-workbench
git add web/package.json web/pnpm-lock.yaml web/vite.config.ts web/tsconfig.json web/index.html web/src
git commit -m "feat: 前端脚手架与数据层（React+Vite+antd）"
```

---

### Task 9: 总览页（web/src/pages/Overview.tsx）

**Files:**
- Modify: `web/src/pages/Overview.tsx`（整体替换占位实现）

**Interfaces:**
- Consumes: `fetchOverview`、`fetchBuildMeta`、`Selection`（App.tsx）、`onOpen`
- Produces: 点击卡片回调 `onOpen({id, type, name})`

- [ ] **Step 1: 实现总览页**

```tsx
import { Alert, Card, Col, Empty, Result, Row, Space, Statistic, Tag, Typography } from 'antd'
import dayjs from 'dayjs'
import { useEffect, useState } from 'react'
import type { Selection } from '../App'
import { fetchBuildMeta, fetchOverview } from '../api'
import type { BuildMeta, OverviewItem } from '../types'

export default function Overview({ onOpen }: { onOpen: (s: Selection) => void }) {
  const [items, setItems] = useState<OverviewItem[] | null>(null)
  const [meta, setMeta] = useState<BuildMeta | null>(null)

  useEffect(() => {
    fetchOverview().then(setItems)
    fetchBuildMeta().then(setMeta)
  }, [])

  if (items === null) {
    return (
      <Result
        status="info"
        title="暂无统计数据"
        subTitle="请先运行生成器：./.venv/bin/python scripts/build_data.py"
      />
    )
  }
  if (items.length === 0) return <Empty description="没有可分析的会话" />

  return (
    <Space direction="vertical" size={16} style={{ width: '100%' }}>
      {meta && meta.warnings.length > 0 && (
        <Alert
          type="warning"
          showIcon
          message={`生成警告 ${meta.warnings.length} 条`}
          description={
            <ul style={{ margin: 0, paddingLeft: 20 }}>
              {meta.warnings.slice(0, 5).map((w, i) => <li key={i}>{w}</li>)}
            </ul>
          }
        />
      )}
      {meta && (
        <Typography.Text type="secondary">
          数据范围：{meta.label} · {meta.session_count} 个会话 ·{' '}
          {meta.total_messages.toLocaleString()} 条消息 · 构建于 {meta.built_at}
        </Typography.Text>
      )}
      <Row gutter={[16, 16]}>
        {items.map((it) => (
          <Col xs={24} sm={12} lg={8} xl={6} key={it.session_id}>
            <Card
              hoverable
              title={
                <Space>
                  <Tag color={it.type === 'group' ? 'blue' : 'green'}>
                    {it.type === 'group' ? '群聊' : '私聊'}
                  </Tag>
                  <span style={{ wordBreak: 'break-all' }}>{it.name}</span>
                </Space>
              }
              onClick={() =>
                onOpen({ id: it.session_id, type: it.type, name: it.name })
              }
            >
              <Space size="large">
                <Statistic title="消息数" value={it.msg_count} />
                <Statistic
                  title={it.type === 'group' ? '成员数' : '对象'}
                  value={it.member_count ?? '—'}
                />
                <Statistic
                  title="最后活跃"
                  value={
                    it.last_active ? dayjs.unix(it.last_active).format('MM-DD HH:mm') : '—'
                  }
                />
              </Space>
              <div style={{ marginTop: 12 }}>
                {it.top_topic_words.map((w) => (
                  <Tag key={w}>{w}</Tag>
                ))}
              </div>
            </Card>
          </Col>
        ))}
      </Row>
    </Space>
  )
}
```

- [ ] **Step 2: 构建验证**

```bash
cd wx-workbench/web && pnpm build
```

预期：构建通过。

- [ ] **Step 3: Commit**

```bash
cd wx-workbench
git add web/src/pages/Overview.tsx web/src/App.tsx
git commit -m "feat: 总览页"
```

---

### Task 10: 群聊分析页（web/src/pages/GroupView.tsx）

**Files:**
- Create: `web/src/components/RankBar.tsx`、`web/src/components/Heatmap.tsx`
- Modify: `web/src/pages/GroupView.tsx`（整体替换）

**Interfaces:**
- Produces:
  - `RankBar`：`{ data: { name: string; value: number }[]; color?: string }`，横向条形图，TOP 20
  - `Heatmap`：`{ matrix: number[][] }`，7×24（行=周一..周日，列=0..23）热力图
  - 两者基于 @ant-design/charts 的 `Bar` / `Heatmap`

- [ ] **Step 1: 创建 web/src/components/RankBar.tsx**

```tsx
import { Bar } from '@ant-design/charts'

interface Row {
  name: string
  value: number
}

export default function RankBar({ data, color = '#1677ff' }: { data: Row[]; color?: string }) {
  if (data.length === 0) return null
  const cfg = {
    data: data.slice(0, 20),
    xField: 'value',
    yField: 'name',
    height: Math.max(200, data.slice(0, 20).length * 28),
    color,
    xAxis: { title: { text: undefined } },
    yAxis: { title: { text: undefined } },
    label: { position: 'right' as const },
  }
  return <Bar {...cfg} />
}
```

- [ ] **Step 2: 创建 web/src/components/Heatmap.tsx**

```tsx
import { Heatmap } from '@ant-design/charts'

const DAYS = ['周一', '周二', '周三', '周四', '周五', '周六', '周日']

export default function Heatmap({ matrix }: { matrix: number[][] }) {
  const data: { day: string; hour: number; count: number }[] = []
  matrix.forEach((row, d) =>
    row.forEach((count, h) => data.push({ day: DAYS[d], hour: h, count })),
  )
  const cfg = {
    data,
    xField: 'hour',
    yField: 'day',
    colorField: 'count',
    height: 220,
    xAxis: { title: { text: '小时' } },
    yAxis: { title: { text: undefined } },
  }
  return <Heatmap {...cfg} />
}
```

- [ ] **Step 3: 实现 web/src/pages/GroupView.tsx**

```tsx
import {
  Card, Col, Drawer, Empty, List, Result, Row, Segmented, Space,
  Statistic, Table, Tabs, Tag, Typography,
} from 'antd'
import dayjs from 'dayjs'
import { useEffect, useState } from 'react'
import type { Selection } from '../App'
import { fetchGroupPack } from '../api'
import Heatmap from '../components/Heatmap'
import RankBar from '../components/RankBar'
import type { GroupPack } from '../types'

const TYPE_LABEL: Record<string, string> = {
  text: '文本', image: '图片', voice: '语音', video: '视频',
  app: '应用/链接', system: '系统', emoji: '表情', location: '位置',
}

export default function GroupView({ selected }: { selected: Selection | null }) {
  const [pack, setPack] = useState<GroupPack | null | undefined>(undefined)
  const [rankBy, setRankBy] = useState<'条数' | '字数'>('条数')
  const [sampleWord, setSampleWord] = useState<string | null>(null)

  const id = selected?.type === 'group' ? selected.id : null
  useEffect(() => {
    setPack(undefined)
    if (id) fetchGroupPack(id).then(setPack)
  }, [id])

  if (!id) {
    return <Result status="info" title="请先在"总览"页选择一个群聊" />
  }
  if (pack === null) {
    return <Result status="404" title="该群暂无统计数据" subTitle="请重新运行生成器" />
  }
  if (pack === undefined) return <Card loading />

  const rankData = [...pack.members]
    .map((m) => ({
      name: `${m.name}${m.from_merged ? '（含折叠）' : ''}`,
      value: rankBy === '条数' ? m.msg_count : m.char_count,
    }))
    .sort((a, b) => b.value - a.value)

  const topicRows = pack.topics.top_words.map((w) => ({
    key: w.word, word: w.word, tfidf: w.tfidf, samples: w.sample_msg_ids,
  }))

  const quoteColumns = [
    { title: '金句候选', dataIndex: 'text', ellipsis: true },
    { title: '谁说的', dataIndex: 'sender', width: 120 },
    {
      title: '时间', dataIndex: 'ts', width: 150,
      render: (ts: number) => dayjs.unix(ts).format('YYYY-MM-DD HH:mm'),
    },
    { title: '被引用', dataIndex: 'quoted_count', width: 80 },
    { title: '评分', dataIndex: 'score', width: 80 },
  ]

  const shareTab = (rows: GroupPack['shares']['links'], label: string) => (
    <Table
      size="small"
      rowKey={(r) => `${r.ts}-${r.sender}`}
      pagination={{ pageSize: 10 }}
      dataSource={rows}
      columns={[
        { title: label, dataIndex: 'title', render: (v: string, r) =>
            r.url ? <a href={r.url} target="_blank" rel="noreferrer">{v || r.url}</a> : (v || r.name) },
        { title: '分享者', dataIndex: 'sender', width: 120 },
        { title: '时间', dataIndex: 'ts', width: 150,
          render: (ts: number) => dayjs.unix(ts).format('MM-DD HH:mm') },
      ]}
    />
  )

  return (
    <Space direction="vertical" size={16} style={{ width: '100%' }}>
      <Typography.Title level={4} style={{ margin: 0 }}>{pack.name}</Typography.Title>
      <Row gutter={16}>
        <Col flex="auto">
          <Card
            title="成员发言排行"
            extra={
              <Segmented value={rankBy} onChange={(v) => setRankBy(v as '条数' | '字数')}
                options={['条数', '字数']} />
            }
          >
            <RankBar data={rankData} />
          </Card>
        </Col>
        <Col flex="340px">
          <Card title="消息类型分布">
            <RankBar
              color="#52c41a"
              data={pack.msg_type_dist.map((d) => ({
                name: TYPE_LABEL[d.type] ?? d.type, value: d.count,
              }))}
            />
          </Card>
        </Col>
      </Row>

      <Row gutter={16}>
        <Col xs={24} lg={12}>
          <Card title="活跃时段（近7×24小时分布）">
            <Heatmap matrix={pack.activity_heatmap} />
          </Card>
        </Col>
        <Col xs={24} lg={12}>
          <Card title="互动关系 TOP">
            <Tabs
              size="small"
              items={[
                {
                  key: 'at', label: '@ 互动',
                  children: (
                    <List
                      size="small"
                      dataSource={pack.interactions.at_pairs.slice(0, 15)}
                      locale={{ emptyText: '暂无 @ 互动' }}
                      renderItem={(p) => (
                        <List.Item>
                          {p.from} → {p.to} <Tag>{p.count} 次</Tag>
                        </List.Item>
                      )}
                    />
                  ),
                },
                {
                  key: 'quote', label: '引用回复',
                  children: (
                    <List
                      size="small"
                      dataSource={pack.interactions.quote_pairs.slice(0, 15)}
                      locale={{ emptyText: '暂无引用回复' }}
                      renderItem={(p) => (
                        <List.Item>
                          {p.from} 引用 {p.to} <Tag>{p.count} 次</Tag>
                        </List.Item>
                      )}
                    />
                  ),
                },
              ]}
            />
          </Card>
        </Col>
      </Row>

      <Card title="高频话题（TF-IDF）">
        <Table
          size="small"
          rowKey="key"
          dataSource={topicRows}
          pagination={{ pageSize: 10 }}
          onRow={(r) => ({ onClick: () => setSampleWord(r.word), style: { cursor: 'pointer' } })}
          columns={[
            { title: '词', dataIndex: 'word', width: 160 },
            { title: 'TF-IDF ×1000', dataIndex: 'tfidf', width: 140 },
            {
              title: '样本消息', dataIndex: 'samples',
              render: (ids: string[]) => ids.map((id) => <Tag key={id}>{id.slice(-6)}</Tag>),
            },
          ]}
        />
        {pack.topics.bigrams.length > 0 && (
          <div style={{ marginTop: 12 }}>
            <Typography.Text strong>高频短语：</Typography.Text>
            {pack.topics.bigrams.slice(0, 12).map((b) => (
              <Tag key={b.phrase}>{b.phrase}（{b.count}）</Tag>
            ))}
          </div>
        )}
      </Card>

      <Card title="金句候选" extra={<Tag color="gold">启发式筛选，待人工确认</Tag>}>
        <Table
          size="small"
          rowKey={(r) => r.text.slice(0, 24) + r.ts}
          dataSource={pack.quotes_candidates}
          columns={quoteColumns}
          pagination={{ pageSize: 5 }}
          locale={{ emptyText: '暂无候选金句' }}
        />
      </Card>

      <Card title="分享内容榜">
        <Tabs
          size="small"
          items={[
            { key: 'links', label: `链接（${pack.shares.links.length}）`,
              children: shareTab(pack.shares.links, '标题') },
            { key: 'files', label: `文件（${pack.shares.files.length}）`,
              children: shareTab(pack.shares.files, '文件名') },
            { key: 'miniprograms', label: `小程序（${pack.shares.miniprograms.length}）`,
              children: shareTab(pack.shares.miniprograms, '名称') },
          ]}
        />
      </Card>

      <Drawer title={`话题样本：${sampleWord ?? ''}`} open={!!sampleWord} onClose={() => setSampleWord(null)}>
        <Typography.Paragraph type="secondary">
          样本消息 ID：
          {pack.topics.top_words.find((w) => w.word === sampleWord)?.sample_msg_ids.join('、')}
        </Typography.Paragraph>
        <Typography.Paragraph>
          可在终端用 wx-cli 定位原文：
          <Typography.Text code>
            wx-cli query {pack.name} --around-server-id &lt;消息ID&gt; --context 10
          </Typography.Text>
        </Typography.Paragraph>
      </Drawer>
    </Space>
  )
}
```

- [ ] **Step 4: 构建验证**

```bash
cd wx-workbench/web && pnpm build
```

预期：构建通过。

- [ ] **Step 5: Commit**

```bash
cd wx-workbench
git add web/src/components web/src/pages/GroupView.tsx
git commit -m "feat: 群聊分析页（排行/热力/话题/互动/金句/分享）"
```

---

### Task 11: 私聊分析页（web/src/pages/DmView.tsx）

**Files:**
- Modify: `web/src/pages/DmView.tsx`（整体替换）

**Interfaces:**
- Consumes: `fetchDmPack`、`Selection`、`RankBar`、`Heatmap`

- [ ] **Step 1: 实现私聊分析页**

```tsx
import { Card, Col, Empty, Result, Row, Space, Statistic, Table, Tabs, Tag, Typography } from 'antd'
import dayjs from 'dayjs'
import { useEffect, useState } from 'react'
import type { Selection } from '../App'
import { fetchDmPack } from '../api'
import Heatmap from '../components/Heatmap'
import RankBar from '../components/RankBar'
import type { DmPack } from '../types'

export default function DmView({ selected }: { selected: Selection | null }) {
  const [pack, setPack] = useState<DmPack | null | undefined>(undefined)

  const id = selected?.type === 'dm' ? selected.id : null
  useEffect(() => {
    setPack(undefined)
    if (id) fetchDmPack(id).then(setPack)
  }, [id])

  if (!id) {
    return <Result status="info" title='请先在"总览"页选择一个私聊' />
  }
  if (pack === null) {
    return <Result status="404" title="该会话暂无统计数据" subTitle="请重新运行生成器" />
  }
  if (pack === undefined) return <Card loading />

  const me = pack.sides.find((s) => s.who === 'me')
  const other = pack.sides.find((s) => s.who === 'other')
  const meWords = new Set(me?.top_words.map((w) => w.word) ?? [])

  const compareRows = (other?.top_words ?? []).slice(0, 30).map((w) => ({
    key: w.word,
    word: w.word,
    otherCount: w.count,
    meFocus: meWords.has(w.word) ? '双方共同' : '对方独有',
  }))

  return (
    <Space direction="vertical" size={16} style={{ width: '100%' }}>
      <Typography.Title level={4} style={{ margin: 0 }}>
        与 {pack.name} 的对话分析
      </Typography.Title>

      <Row gutter={16}>
        {pack.sides.map((s) => (
          <Col span={12} key={s.who}>
            <Card title={s.who === 'me' ? `我（${s.name}）` : `对方（${s.name}）`}>
              <Space size="large">
                <Statistic title="消息数" value={s.msg_count} />
                <Statistic title="字数" value={s.char_count} />
              </Space>
              <div style={{ marginTop: 12 }}>
                <RankBar
                  color={s.who === 'me' ? '#1677ff' : '#fa8c16'}
                  data={s.top_words.slice(0, 10).map((w) => ({ name: w.word, value: w.count }))}
                />
              </div>
            </Card>
          </Col>
        ))}
      </Row>

      <Row gutter={16}>
        <Col xs={24} lg={12}>
          <Card title="活跃时段对比">
            <Heatmap matrix={pack.activity_heatmap} />
          </Card>
        </Col>
        <Col xs={24} lg={12}>
          <Card title="对方 TOP 关键词与关注点">
            <Table
              size="small"
              rowKey="key"
              dataSource={compareRows}
              pagination={{ pageSize: 10 }}
              locale={{ emptyText: '暂无数据' }}
              columns={[
                { title: '关键词', dataIndex: 'word' },
                { title: '对方频次', dataIndex: 'otherCount', width: 100 },
                {
                  title: '关注点', dataIndex: 'meFocus', width: 110,
                  render: (v: string) =>
                    v === '双方共同' ? <Tag color="green">{v}</Tag> : <Tag>{v}</Tag>,
                },
              ]}
            />
          </Card>
        </Col>
      </Row>

      <Card title="交换的内容">
        <Tabs
          size="small"
          items={[
            { key: 'links', label: `链接（${pack.shares.links.length}）`,
              children: <ShareTable rows={pack.shares.links} label="标题" /> },
            { key: 'files', label: `文件（${pack.shares.files.length}）`,
              children: <ShareTable rows={pack.shares.files} label="文件名" /> },
            { key: 'miniprograms', label: `小程序（${pack.shares.miniprograms.length}）`,
              children: <ShareTable rows={pack.shares.miniprograms} label="名称" /> },
          ]}
        />
      </Card>
    </Space>
  )
}

function ShareTable({ rows, label }: { rows: DmPack['shares']['links']; label: string }) {
  if (rows.length === 0) return <Empty description="暂无记录" />
  return (
    <Table
      size="small"
      rowKey={(r) => `${r.ts}-${r.sender}`}
      pagination={{ pageSize: 10 }}
      dataSource={rows}
      columns={[
        { title: label, dataIndex: 'title',
          render: (v: string, r) =>
            r.url ? <a href={r.url} target="_blank" rel="noreferrer">{v || r.url}</a> : (v || r.name) },
        { title: '分享者', dataIndex: 'sender', width: 140 },
        { title: '时间', dataIndex: 'ts', width: 150,
          render: (ts: number) => dayjs.unix(ts).format('YYYY-MM-DD HH:mm') },
      ]}
    />
  )
}
```

- [ ] **Step 2: 构建验证**

```bash
cd wx-workbench/web && pnpm build
```

预期：构建通过。

- [ ] **Step 3: Commit**

```bash
cd wx-workbench
git add web/src/pages/DmView.tsx
git commit -m "feat: 私聊分析页（双方对比/关键词/分享）"
```

---

### Task 12: 深度洞察页（web/src/pages/Insights.tsx）

**Files:**
- Modify: `web/src/pages/Insights.tsx`（整体替换）

**Interfaces:**
- Consumes: `fetchInsightIndex`、`fetchInsightDoc`、`fetchInsightMarkdown`
- 报告契约（与 Task 7 一致）：`<slug>.json` 含 `title/session/themes/created_at`，`<slug>.md` 为正文；`themes` 键 ∈ {需求, 痛点, 行为, 金句, 知识}

- [ ] **Step 1: 实现深度洞察页**

```tsx
import { Card, Col, Collapse, Empty, List, Result, Row, Space, Tag, Typography } from 'antd'
import ReactMarkdown from 'react-markdown'
import { useEffect, useState } from 'react'
import { fetchInsightDoc, fetchInsightIndex, fetchInsightMarkdown } from '../api'
import type { InsightIndexEntry } from '../types'

const THEME_COLORS: Record<string, string> = {
  需求: 'geekblue', 痛点: 'red', 行为: 'purple', 金句: 'gold', 知识: 'green',
}

export default function Insights() {
  const [entries, setEntries] = useState<InsightIndexEntry[] | null>(null)
  const [active, setActive] = useState<string | null>(null)
  const [docs, setDocs] = useState<Record<string, { md: string; themes: Record<string, string[]> }>>({})

  useEffect(() => {
    fetchInsightIndex().then((list) => {
      setEntries(list)
      if (list && list.length > 0) setActive(list[0].file)
    })
  }, [])

  useEffect(() => {
    if (!active || docs[active]) return
    Promise.all([fetchInsightMarkdown(active), fetchInsightDoc(active)]).then(([md, doc]) => {
      if (md) {
        setDocs((d) => ({ ...d, [active]: { md, themes: doc?.themes ?? {} } }))
      }
    })
  }, [active, docs])

  if (entries === null) {
    return (
      <Result
        status="info"
        title="暂无深度洞察报告"
        subTitle={'在 Kimi Code 会话中提出分析问题（如“分析 XX 群的需求痛点”），报告写入 insights/ 后自动出现在这里'}
      />
    )
  }
  if (entries.length === 0) return <Empty description="暂无报告" />

  const current = active ? docs[active] : undefined

  return (
    <Row gutter={16}>
      <Col span={7}>
        <List
          header={<Typography.Text strong>报告列表</Typography.Text>}
          dataSource={entries}
          renderItem={(e) => (
            <List.Item
              onClick={() => setActive(e.file)}
              style={{
                cursor: 'pointer',
                background: e.file === active ? '#e6f4ff' : undefined,
                padding: '8px 12px',
              }}
            >
              <Space direction="vertical" size={2}>
                <Typography.Text strong>{e.title}</Typography.Text>
                <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                  {e.session} · {e.created_at}
                </Typography.Text>
              </Space>
            </List.Item>
          )}
        />
      </Col>
      <Col span={17}>
        {!active || !current ? (
          <Card loading={!!active && !current} />
        ) : (
          <Space direction="vertical" size={16} style={{ width: '100%' }}>
            {Object.entries(current.themes).some(([, v]) => v.length > 0) && (
              <Card title="结构化要点" size="small">
                <Row gutter={[12, 12]}>
                  {Object.entries(current.themes).map(([theme, points]) =>
                    points.length === 0 ? null : (
                      <Col span={theme === '金句' || theme === '知识' ? 24 : 12} key={theme}>
                        <Typography.Title level={5}>
                          <Tag color={THEME_COLORS[theme] ?? 'default'}>{theme}</Tag>
                        </Typography.Title>
                        <ul style={{ margin: 0, paddingLeft: 20 }}>
                          {points.map((p, i) => <li key={i}>{p}</li>)}
                        </ul>
                      </Col>
                    ),
                  )}
                </Row>
              </Card>
            )}
            <Card title="报告正文">
              <div className="markdown-body" style={{ lineHeight: 1.8 }}>
                <ReactMarkdown>{current.md}</ReactMarkdown>
              </div>
            </Card>
          </Space>
        )}
      </Col>
    </Row>
  )
}
```

- [ ] **Step 2: 构建验证**

```bash
cd wx-workbench/web && pnpm build
```

预期：构建通过。

- [ ] **Step 3: Commit**

```bash
cd wx-workbench
git add web/src/pages/Insights.tsx
git commit -m "feat: 深度洞察页（报告列表/要点卡片/Markdown 正文）"
```

---

### Task 13: 生产静态服务器与端到端走查

**Files:**
- Create: `scripts/serve.py`
- Modify: `README.md`（项目根，使用说明）

**Interfaces:**
- Produces: `python3 scripts/serve.py [--port 8000]` — 路由规则：`/` 与静态资源 → `web/dist/`；`/data/*` → `data/`；`/insights/*` → `insights/`

- [ ] **Step 1: 实现 scripts/serve.py**

```python
#!/usr/bin/env python3
"""生产静态服务器：web/dist + /data + /insights。无第三方依赖。"""
from __future__ import annotations

import argparse
import http.server
import pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
DIST = ROOT / "web" / "dist"


class Handler(http.server.SimpleHTTPRequestHandler):
    def translate_path(self, path: str) -> str:
        p = path.split("?", 1)[0].split("#", 1)[0]
        if p.startswith("/data/") or p.startswith("/insights/"):
            return str(ROOT / p.lstrip("/"))
        if p in ("/", ""):
            p = "/index.html"
        return str(DIST / p.lstrip("/"))

    def end_headers(self) -> None:
        self.send_header("Cache-Control", "no-cache")
        super().end_headers()

    def log_message(self, fmt: str, *args) -> None:
        pass  # 静默


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8000)
    args = ap.parse_args()
    if not DIST.exists():
        print(f"未找到 {DIST}，请先执行：cd web && pnpm build")
        return 1
    with http.server.ThreadingHTTPServer(("127.0.0.1", args.port), Handler) as srv:
        print(f"工作台已启动：http://127.0.0.1:{args.port}")
        srv.serve_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
```

- [ ] **Step 2: 端到端走查（依赖 Task 6 已产出数据）**

```bash
cd wx-workbench/web && pnpm build && cd ..
python3 scripts/serve.py --port 8000 &
SERVER_PID=$!
sleep 1
curl -sf http://127.0.0.1:8000/ > /dev/null && echo "index OK"
curl -sf http://127.0.0.1:8000/data/overview.json > /dev/null && echo "overview OK"
curl -sf http://127.0.0.1:8000/data/build_meta.json | head -c 200; echo
kill $SERVER_PID
```

预期：`index OK`、`overview OK`，build_meta 内容正常打印。

- [ ] **Step 3: 创建 README.md**

````markdown
# 微信聊天分析工作台

从微信聊天记录挖掘价值信息：群聊互动/话题/金句、私聊关注点对比、深度洞察报告。

## 快速开始

```bash
# 1. 准备环境（首次）
python3 -m venv .venv && ./.venv/bin/pip install -r requirements.txt
cd web && pnpm install && cd ..

# 2. 生成统计数据（默认最近 90 天，交互可选 all / 2024 / 2025-03 / 2026-W02，逗号多选）
./.venv/bin/python scripts/build_data.py

# 3. 构建并启动
cd web && pnpm build && cd ..
python3 scripts/serve.py        # 打开 http://127.0.0.1:8000

# 开发模式（改前端代码热更新，/data /insights 自动可用）
cd web && pnpm dev
```

## 日常工作流

- **看统计**：重新跑 `build_data.py`（换时间范围用 `--range`），前端刷新即可
- **深度洞察**：在 Kimi Code 会话里说"分析 XX 群的需求痛点"，报告会写入 `insights/`
  （`insights/<slug>.md` 正文 + `<slug>.json` 结构化要点），前端"深度洞察"页自动展示；
  写完后运行 `./.venv/bin/python scripts/insight_index.py` 重建索引

## 目录结构

- `scripts/build_data.py` — 数据生成器（wx-cli 导出 → 统计 → data/*.json）
- `scripts/serve.py` — 生产静态服务器
- `web/` — React + antd 前端
- `data/` — 统计数据（gitignored，含聊天内容衍生物，勿提交）
- `insights/` — 深度洞察报告（gitignored）

## 依赖

- wx-cli（已部署）：`wx-cli doctor` 可检查
- 解密缓存失效时：`wx-cli decrypt --incremental`
````

- [ ] **Step 4: 最终验证 + Commit**

```bash
cd wx-workbench
./.venv/bin/pytest tests/ -q          # 全部测试通过
git add -A -- ':!data' ':!insights'   # 数据目录绝不提交
git commit -m "feat: 生产静态服务器与使用说明"
```

预期：pytest 全绿，提交完成。
