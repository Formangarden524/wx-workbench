#!/usr/bin/env python3
"""生产静态服务器：web/dist + /data + /insights。无第三方依赖。"""
from __future__ import annotations

import argparse
import http.server
import pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
DIST = ROOT / "web" / "dist"
DATA_DIR = (ROOT / "data").resolve()
INSIGHTS_DIR = (ROOT / "insights").resolve()
MOMENTS_DIR = (ROOT / "moments").resolve()
NOT_FOUND = pathlib.PurePosixPath("/__404__")  # 哨兵路径，不映射到任何真实文件


class Handler(http.server.SimpleHTTPRequestHandler):
    def translate_path(self, path: str) -> str:
        p = path.split("?", 1)[0].split("#", 1)[0]
        if p.startswith("/data/") or p.startswith("/insights/") or p.startswith("/moments/"):
            if p.startswith("/moments/") and p.endswith("/"):
                return str(MOMENTS_DIR / "index.html")
            base = (DATA_DIR if p.startswith("/data/")
                    else MOMENTS_DIR if p.startswith("/moments/")
                    else INSIGHTS_DIR)
            resolved = (base / p.lstrip("/").split("/", 1)[1]).resolve()
            if resolved != base and base not in resolved.parents:
                return str(NOT_FOUND)
            if resolved.is_dir():
                return str(resolved / "index.html")
            return str(resolved)
        if p in ("/", ""):
            p = "/index.html"
        resolved = (DIST / p.lstrip("/")).resolve()
        if resolved != DIST and DIST not in resolved.parents:
            return str(NOT_FOUND)
        return str(resolved)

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
