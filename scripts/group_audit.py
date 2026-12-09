#!/usr/bin/env python3
"""群价值体检：读取 data/*.json，为每个群打分并给出 保留/观察/退出 建议。

评分维度（满分 100，全部可由数据包复算）：
- 活跃度 30：90 天消息数 log 缩放（>=2000 条满分）
- 我的参与 30：我发言 15（20 条满分）+ 与我互动 15（5 次满分，@我或引用我）
- 信噪比 20：链接/小程序占比越低越高（占比 50% 归零）
- 内容密度 20：活跃发言者占比 8 + 金句候选 6 + 文件分享 6

分级：>=55 保留，35-54 观察，<35 建议退出
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import wxcli


def clip(x: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, x))


def score_group(pack: dict, overview: dict, me: str) -> dict:
    msgs = overview.get("msg_count", 0)
    members_n = overview.get("member_count") or 0
    members = pack.get("members", [])
    speakers = len(members)
    my_row = next((m for m in members if me and me in m["name"]), None)
    my_msgs = my_row["msg_count"] if my_row else 0

    inter = pack.get("interactions", {})
    with_me = 0
    if me:
        with_me = sum(
            p["count"] for p in inter.get("at_pairs", [])
            if me in p["to"] or me in p["from"]
        ) + sum(
            p["count"] for p in inter.get("quote_pairs", [])
            if me in p["to"] or me in p["from"]
        )

    shares = pack.get("shares", {})
    link_like = len(shares.get("links", [])) + len(shares.get("miniprograms", []))
    link_ratio = link_like / msgs if msgs else 0.0
    files_total = sum(m.get("files_shared", 0) for m in members)
    quotes_n = len(pack.get("quotes_candidates", []))

    s_active = 30 * min(1.0, math.log10(1 + msgs) / math.log10(1 + 2000))
    s_mine = min(15, my_msgs / 20 * 15) + min(15, with_me * 3)
    s_noise = 20 * (1 - clip(link_ratio, 0, 0.5) / 0.5)
    s_dense = 8 * min(1.0, speakers / max(min(members_n, 50), 1)) \
        + min(6, quotes_n / 5 * 6) + min(6, files_total / 3 * 6)
    score = round(s_active + s_mine + s_noise + s_dense, 1)

    if score >= 55:
        verdict = "保留"
    elif score >= 35:
        verdict = "观察"
    else:
        verdict = "建议退出"

    evidence = [
        f"90天消息 {msgs} 条、活跃发言者 {speakers}/{members_n} 人",
        f"我发言 {my_msgs} 条、与我互动 {with_me} 次",
        f"链接/小程序类 {link_like} 条（占 {link_ratio:.0%}）、文件分享 {files_total} 个、金句候选 {quotes_n} 条",
    ]
    return {
        "name": overview["name"],
        "session_id": overview["session_id"],
        "msgs": msgs, "members": members_n, "speakers": speakers,
        "my_msgs": my_msgs, "with_me": with_me,
        "link_ratio": round(link_ratio, 3),
        "score": score, "verdict": verdict, "evidence": evidence,
    }


def build_report(rows: list[dict], label: str, me: str) -> tuple[str, dict]:
    rows = sorted(rows, key=lambda r: r["score"])
    n_exit = sum(1 for r in rows if r["verdict"] == "建议退出")
    n_watch = sum(1 for r in rows if r["verdict"] == "观察")
    n_keep = sum(1 for r in rows if r["verdict"] == "保留")

    lines = [
        f"# 微信群价值体检与退出建议（{label}）",
        "",
        f"扫描 {len(rows)} 个群，我的身份匹配：{me}。分级：**保留 {n_keep} 个 / 观察 {n_watch} 个 / 建议退出 {n_exit} 个**。",
        "",
        "评分口径：活跃度 30（消息量 log 缩放）+ 我的参与 30（我发言 15 + 与我互动 15）"
        "+ 信噪比 20（链接/广告占比越低越高）+ 内容密度 20（活跃发言者/金句/文件分享）。"
        "分数只是证据汇总，最终去留请结合人情与潜在机会人工终审。",
        "",
        "## 分级清单（按分数从低到高，最该退的在前）",
        "",
        "| 群名 | 消息 | 成员 | 活跃发言者 | 我发言 | 与我互动 | 链接占比 | 总分 | 建议 |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for r in rows:
        lines.append(
            f"| {r['name']} | {r['msgs']} | {r['members']} | {r['speakers']} "
            f"| {r['my_msgs']} | {r['with_me']} | {r['link_ratio']:.0%} "
            f"| {r['score']} | {r['verdict']} |"
        )

    for title, verdict in (("建议退出", "建议退出"), ("观察", "观察")):
        group = [r for r in rows if r["verdict"] == verdict]
        if not group:
            continue
        lines += ["", f"## {title}（{len(group)} 个）", ""]
        for r in group:
            lines.append(f"### {r['name']}（{r['score']} 分）")
            for e in r["evidence"]:
                lines.append(f"- {e}")
            lines.append("")

    doc = {
        "title": f"群价值体检：{n_exit} 个建议退出 / {n_watch} 个观察（{len(rows)} 群，{label}）",
        "session": f"{len(rows)} 个群",
        "themes": {
            "需求": [],
            "痛点": [
                f"{r['name']}（{r['score']} 分）：{r['evidence'][0]}；{r['evidence'][1]}"
                for r in rows if r["verdict"] == "建议退出"
            ][:10],
            "行为": [
                f"{r['name']}：{r['verdict']}" for r in rows
            ][:20],
            "金句": [],
            "知识": [
                f"{r['name']}（{r['score']} 分）：{r['evidence'][1]}；{r['evidence'][2]}"
                for r in rows if r["verdict"] == "保留"
            ][:10],
        },
        "created_at": __import__("time").strftime("%Y-%m-%d %H:%M"),
    }
    return "\n".join(lines), doc


def main() -> int:
    ap = argparse.ArgumentParser(description="群价值体检")
    ap.add_argument("--me", default=None,
                    help="我的名字匹配串（默认自动从 wx-cli status 探测）")
    ap.add_argument("--out", default="group-audit", help="insights/ 下的 slug")
    args = ap.parse_args()
    me = args.me if args.me else wxcli.current_display_name()
    if not me:
        print("警告: 无法探测当前账号显示名，'我的参与'计 0（可用 --me 指定）")

    data = ROOT / "data"
    insights = ROOT / "insights"
    insights.mkdir(exist_ok=True)
    overview = json.loads((data / "overview.json").read_text(encoding="utf-8"))
    meta = json.loads((data / "build_meta.json").read_text(encoding="utf-8"))

    rows = []
    for item in overview:
        if item["type"] != "group":
            continue
        safe = item["session_id"].replace("/", "_")
        pack_file = data / f"group_{safe}.json"
        if not pack_file.exists():
            continue
        pack = json.loads(pack_file.read_text(encoding="utf-8"))
        rows.append(score_group(pack, item, me))

    md, doc = build_report(rows, meta.get("label", ""), me)
    (insights / f"{args.out}.md").write_text(md, encoding="utf-8")
    (insights / f"{args.out}.json").write_text(
        json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"报告已写入 insights/{args.out}.md/json：共 {len(rows)} 群，"
          f"退出 {sum(1 for r in rows if r['verdict'] == '建议退出')}，"
          f"观察 {sum(1 for r in rows if r['verdict'] == '观察')}，"
          f"保留 {sum(1 for r in rows if r['verdict'] == '保留')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
