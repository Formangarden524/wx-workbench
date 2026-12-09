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
