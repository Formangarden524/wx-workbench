#!/usr/bin/env python3
"""最稳妥退群清单：交叉"我全部历史 0 发言"与"群价值评分"。

分级：
- 安全退出：我 0 发言 且 90 天价值分 < 45（零社交成本 + 低价值）
- 可退可留：我 0 发言 但价值分 >= 45（纯围观位，退出无损但内容可能有用）
- 建议退出：价值分 < 35（不论我是否发言，群本身已死/低质）
- 观察：35-54；保留：>=55
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import analyze
import group_audit
import parse_export
import timerange
import wxcli


def main() -> int:
    ap = argparse.ArgumentParser(description="最稳妥退群清单")
    ap.add_argument("--me", default=None,
                    help="我的名字匹配串（默认自动从 wx-cli status 探测）")
    ap.add_argument("--days", type=int, default=90)
    ap.add_argument("--out", default="safe-exit")
    args = ap.parse_args()
    me = args.me if args.me else wxcli.current_display_name()
    if not me:
        print("警告: 无法探测当前账号显示名，'我的参与'计 0（可用 --me 指定）")

    data = ROOT / "data"
    insights = ROOT / "insights"
    insights.mkdir(exist_ok=True)
    overview = json.loads((data / "overview.json").read_text(encoding="utf-8"))
    meta = json.loads((data / "build_meta.json").read_text(encoding="utf-8"))
    tr = timerange.parse_range(f"{args.days}d")

    groups = [o for o in overview if o["type"] == "group"]
    tmp_root = data / ".safe_exit_tmp"
    rows = []
    for i, o in enumerate(groups, 1):
        print(f"[{i}/{len(groups)}] {o['name']}", flush=True)
        try:
            tmp = tmp_root / o["session_id"].replace("/", "_")
            export_path = wxcli.export_session(o["session_id"], tmp)
        except Exception as e:
            print(f"  跳过: {e}", flush=True)
            continue
        my_total = 0
        msgs = []
        for msg in parse_export.iter_messages(export_path):
            if msg.is_me:
                my_total += 1
            if timerange.in_range(tr, msg.create_time):
                msgs.append(msg)
                if msg.variant == "MergedMessages":
                    msgs.extend(parse_export.expand_merged(msg))
        row = group_audit.score_group(
            analyze.build_group_pack(msgs, o["session_id"], o["name"],
                                     {"since": tr.since, "until": tr.until}),
            o, me)
        row["my_all_time"] = my_total
        if my_total == 0 and row["score"] < 45:
            row["verdict"] = "安全退出"
        elif my_total == 0:
            row["verdict"] = "可退可留"
        rows.append(row)

    import shutil
    shutil.rmtree(tmp_root, ignore_errors=True)

    order = {"安全退出": 0, "建议退出": 1, "可退可留": 2, "观察": 3, "保留": 4}
    rows.sort(key=lambda r: (order.get(r["verdict"], 9), r["score"]))

    import time as _t
    counts = {}
    for r in rows:
        counts[r["verdict"]] = counts.get(r["verdict"], 0) + 1

    lines = [
        "# 最稳妥退群清单（零发言 × 低价值 交叉）",
        "",
        f"范围：{len(rows)} 个群（{meta.get('label', '')}窗口内有消息者）；"
        f"我的发言统计为全部历史。分级：" +
        " / ".join(f"{k} {v} 个" for k, v in sorted(counts.items(), key=lambda kv: order.get(kv[0], 9))),
        "",
        "执行建议：**安全退出**可立即执行；**可退可留**先免打扰两周再决定；"
        "退出前先翻一眼有无未收割的资料。",
        "",
        "| 群名 | 90天消息 | 链接占比 | 价值分 | 我全部历史发言 | 分级 |",
        "|---|---|---|---|---|---|",
    ]
    for r in rows:
        lines.append(
            f"| {r['name']} | {r['msgs']} | {r['link_ratio']:.0%} "
            f"| {r['score']} | {r['my_all_time']} | {r['verdict']} |")

    for verdict in ("安全退出", "建议退出", "可退可留"):
        part = [r for r in rows if r["verdict"] == verdict]
        if not part:
            continue
        lines += ["", f"## {verdict}（{len(part)} 个）", ""]
        for r in part:
            lines.append(f"### {r['name']}（{r['score']} 分）")
            for e in r["evidence"]:
                lines.append(f"- {e}")
            lines.append(f"- 我全部历史发言 {r['my_all_time']} 条")
            lines.append("")

    doc = {
        "title": f"最稳妥退群清单：" +
                 " / ".join(f"{k}{v}" for k, v in sorted(counts.items(), key=lambda kv: order.get(kv[0], 9)) if k != "保留") +
                 f"（{len(rows)} 群）",
        "session": f"{len(rows)} 个群",
        "themes": {
            "需求": [], "金句": [], "知识": [],
            "痛点": [
                f"{r['name']}（{r['score']} 分）：90天 {r['msgs']} 条、链接占 {r['link_ratio']:.0%}、我历史发言 {r['my_all_time']} 条 → {r['verdict']}"
                for r in rows if r["verdict"] in ("安全退出", "建议退出")
            ][:15],
            "行为": [
                f"{r['name']}：{r['verdict']}" for r in rows
                if r["verdict"] in ("安全退出", "可退可留", "建议退出")
            ][:25],
        },
        "created_at": _t.strftime("%Y-%m-%d %H:%M"),
    }
    (insights / f"{args.out}.md").write_text("\n".join(lines), encoding="utf-8")
    (insights / f"{args.out}.json").write_text(
        json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"完成：{counts}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
