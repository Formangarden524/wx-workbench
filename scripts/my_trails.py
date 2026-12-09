#!/usr/bin/env python3
"""我在各群的聊天记录：逐群导出，只保留我的发言，产出报告。

覆盖范围：data/overview.json 中列出的会话（由最近一次 build_data 构建）。
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import parse_export
import wxcli


def collect_mine(export_path: Path, sample_n: int) -> dict:
    total = 0
    texts: list[tuple[int, str]] = []  # (ts, text) 保留最近 sample_n 条文本
    links = 0
    for msg in parse_export.iter_messages(export_path):
        if not msg.is_me:
            continue
        total += 1
        if msg.variant == "Link":
            links += 1
        if msg.text:
            texts.append((msg.create_time, msg.text))
    texts.sort(key=lambda x: x[0])
    return {"total": total, "texts": texts[-sample_n:],
            "first_ts": texts[0][0] if texts else None,
            "last_ts": texts[-1][0] if texts else None,
            "links": links}


def main() -> int:
    ap = argparse.ArgumentParser(description="我在各群的聊天记录")
    ap.add_argument("--sample", type=int, default=10, help="每群展示的最近文本条数")
    ap.add_argument("--out", default="my-trails", help="insights/ 下的 slug")
    ap.add_argument("--types", default="group", help="group|dm|all")
    args = ap.parse_args()

    data = ROOT / "data"
    insights = ROOT / "insights"
    insights.mkdir(exist_ok=True)
    overview = json.loads((data / "overview.json").read_text(encoding="utf-8"))
    meta = json.loads((data / "build_meta.json").read_text(encoding="utf-8"))

    sessions = [o for o in overview
                if args.types == "all" or o["type"] == args.types]

    rows = []
    tmp = data / ".my_trails_tmp"
    tmp.mkdir(exist_ok=True)
    for i, o in enumerate(sessions, 1):
        name = o["name"]
        print(f"[{i}/{len(sessions)}] {name}", flush=True)
        try:
            session_tmp = tmp / o["session_id"].replace("/", "_")
            export_path = wxcli.export_session(o["session_id"], session_tmp)
            mine = collect_mine(export_path, args.sample)
        except Exception as e:
            print(f"  跳过: {e}", flush=True)
            continue
        if mine["total"] == 0:
            continue
        rows.append({"name": name, **mine})

    rows.sort(key=lambda r: r["total"], reverse=True)

    import time as _t
    lines = [
        f"# 我在各群的聊天记录",
        "",
        f"覆盖最近构建（{meta.get('label', '')}）涉及的 {len(sessions)} 个群，"
        f"其中我有发言的 {len(rows)} 个；我的发言统计为**全部历史**，不受时间窗限制。",
        f"每群展示最近 {args.sample} 条文本，完整记录可用 wx-cli 导出。",
        "",
    ]
    for r in rows:
        lines += [
            f"## {r['name']}（我共 {r['total']} 条，链接 {r['links']} 条）",
            "",
        ]
        for ts, text in r["texts"]:
            when = _t.strftime("%m-%d %H:%M", _t.localtime(ts))
            one_line = " ".join(text.split())
            lines.append(f"- **{when}** {one_line}")
        lines.append("")

    doc = {
        "title": f"我在各群的聊天记录：{len(rows)} 个群有发言（{meta.get('label', '')}）",
        "session": f"{len(rows)}/{len(sessions)} 群",
        "themes": {
            "需求": [], "痛点": [], "行为": [], "金句": [], "知识": [],
            "发言统计": [
                f"{r['name']}：我发言 {r['total']} 条（链接 {r['links']}）"
                for r in rows
            ][:30],
        },
        "created_at": _t.strftime("%Y-%m-%d %H:%M"),
    }
    (insights / f"{args.out}.md").write_text("\n".join(lines), encoding="utf-8")
    (insights / f"{args.out}.json").write_text(
        json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
    import shutil
    shutil.rmtree(tmp, ignore_errors=True)
    print(f"完成：{len(rows)} 个群有我的发言，报告写入 insights/{args.out}.md")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
