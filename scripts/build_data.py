#!/usr/bin/env python3
"""微信聊天记录分析工作台 · 数据生成器。

用法：
  ./.venv/bin/python scripts/build_data.py                 # 交互选择时间范围（回车=最近90天）
  ./.venv/bin/python scripts/build_data.py --range all
  ./.venv/bin/python scripts/build_data.py --range 2024,2025-03 --sessions 时令养生群,张三
"""
from __future__ import annotations

import argparse
import json
import shutil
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

    items = wxcli.list_sessions(limit=500)
    by_name = {i.get("display_name", ""): i for i in items}
    by_username = {i.get("username", ""): i for i in items}

    picked: dict[str, dict] = {}
    for n in named:
        hit = by_name.get(n) or by_username.get(n)
        if hit:
            picked[hit.get("username", n)] = dict(hit)
            continue
        # 兜底：点名会话不在最近会话列表时，直接查库确认存在后按原名导出
        try:
            out = wxcli.run_wxcli("query", n, "--limit", "1", "--format", "json", timeout=60)
            env = json.loads(out)
            if env["paging"]["total"] > 0:
                items0 = env.get("items") or []
                talker = items0[0].get("talker") if items0 else None
                username = talker or n
                picked[username] = {
                    "username": username,
                    "display_name": n,
                    "is_group": bool(talker and talker.endswith(GROUP_SUFFIX)),
                }
                continue
        except Exception:
            pass
        warnings.append(f"配置中点名的会话未找到：{n}")

    top_n = int(cfg.get("include_top_sessions", 10))
    if top_n > 0:
        candidates = [i for i in items
                      if i.get("username") not in excluded
                      and i.get("username") not in picked]
        candidates.sort(key=lambda i: i.get("sort_timestamp") or 0, reverse=True)
        ranked = []
        for i in candidates[:60]:  # 只对最近活跃的 60 个会话做计数，控制开销
            username = i.get("username")
            if not username:
                continue
            try:
                ranked.append((wxcli.count_messages(username), i))
            except Exception as e:  # 计数失败不中断，wx-cli 输出形状异常也降级为警告
                warnings.append(f"计数失败 {i.get('display_name', i.get('username', '?'))}: {e}")
        ranked.sort(key=lambda x: x[0], reverse=True)
        for total, i in ranked[:top_n]:
            if total > 0 and i.get("username"):
                picked.setdefault(i["username"], dict(i))
    return list(picked.values())


def in_range_msg(msg, tr: timerange.TimeRange) -> bool:
    return timerange.in_range(tr, msg.create_time)


def build_session(session: dict, tr: timerange.TimeRange,
                  warnings: list[str],
                  extra_stopwords: list[str] | None = None
                  ) -> tuple[dict | None, int]:
    talker = session.get("username", "")
    if not talker:
        warnings.append(f"会话缺少 username，已跳过：{session.get('display_name', '?')}")
        return None, 0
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
    merged_truncated = False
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
            if merged_total >= 5000:
                merged_truncated = True  # 达到上限后停止展开，消息本身仍计入
                continue
            expanded = parse_export.expand_merged(msg)
            merged_total += len(expanded)
            msgs.extend(expanded)

    if not msgs:
        warnings.append(f"{name}: 时间范围内无消息，已跳过")
        return None, 0

    range_info = {"since": tr.since, "until": tr.until}
    if is_group:
        pack = analyze.build_group_pack(msgs, talker, name, range_info,
                                        extra_stopwords)
    else:
        pack = analyze.build_dm_pack(msgs, talker, name, range_info,
                                     extra_stopwords)

    prefix = "group" if is_group else "dm"
    out = DATA_DIR / f"{prefix}_{talker.replace('/', '_')}.json"
    out.write_text(json.dumps(pack, ensure_ascii=False), encoding="utf-8")

    if "topics" in pack:
        top_words = [w["word"] for w in pack["topics"]["top_words"][:3]]
    else:  # DM 包：合并双方 top_words，按 word 去重（保留 count 最大者）
        best: dict[str, dict] = {}
        for s in pack.get("sides", []):
            for w in s.get("top_words", []):
                cur = best.get(w["word"])
                if cur is None or w.get("count", 0) > cur.get("count", 0):
                    best[w["word"]] = w
        merged_words = sorted(best.values(),
                              key=lambda w: w.get("count", 0), reverse=True)
        top_words = [w["word"] for w in merged_words[:3]]
    overview = {
        "session_id": talker, "name": name,
        "type": "group" if is_group else "dm",
        "msg_count": len([m for m in msgs if not m.nested_from]),
        "member_count": len(pack.get("members", [])) or None,
        "last_active": max((m.create_time for m in msgs), default=None),
        "top_topic_words": top_words,
    }
    if merged_truncated:
        warnings.append(f"{name}: 折叠穿透展开达到 5000 条上限，已停止继续展开，请留意统计口径")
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
    shutil.rmtree(TMP_DIR, ignore_errors=True)  # 清理上次异常退出的残留
    TMP_DIR.mkdir(parents=True, exist_ok=True)
    extra_stopwords = load_config().get("stopwords_extra") or []
    overviews = []
    total_msgs = 0
    t0 = time.time()
    print("[3/3] 导出并统计...")
    try:
        for idx, s in enumerate(sessions, 1):
            name = s.get("display_name") or s.get("username", "?")
            print(f"      ({idx}/{len(sessions)}) {name} ...", flush=True)
            try:
                ov, n = build_session(s, tr, warnings, extra_stopwords)
            except Exception as e:  # 单会话失败不中断整体构建
                warnings.append(f"构建失败 {name}: {e}")
                continue
            if ov:
                overviews.append(ov)
                total_msgs += n
                print(f"            → {ov['msg_count']} 条消息", flush=True)
    finally:
        shutil.rmtree(TMP_DIR, ignore_errors=True)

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
