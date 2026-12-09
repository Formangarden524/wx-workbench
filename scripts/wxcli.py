"""wx-cli 子进程封装。JSON 走 stdout；诊断与导出行走 stderr。

注意实测：wx-cli export 的 "Exported N messages → path" 打在 stderr，
stdout 为空——export_session 因此解析 stderr。
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path


class WxCliError(RuntimeError):
    pass


def _run_capture(args: list[str], timeout: int) -> tuple[str, str]:
    if not shutil.which("wx-cli"):
        raise WxCliError("wx-cli 不在 PATH 中，请先安装 wx-cli 并确认 ~/.local/bin 在 PATH")
    try:
        proc = subprocess.run(
            ["wx-cli", *args],
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired as e:
        raise WxCliError(f"wx-cli {' '.join(args)} 超时({timeout}s)") from e
    if proc.returncode != 0:
        raise WxCliError(f"wx-cli {' '.join(args)} 失败: {proc.stderr.strip()[:500]}")
    return proc.stdout, proc.stderr


def _run(args: list[str], timeout: int) -> str:
    return _run_capture(args, timeout)[0]


def run_wxcli(*args: str, timeout: int = 600) -> str:
    return _run(list(args), timeout)


# 路径可能含空格（如 macOS 中文用户目录），不能用 \S+；捕获到行尾换行前为止
_EXPORT_PATH_RE = re.compile(r"Exported \d+ messages.*?→\s*(.+?\.json)\s*$", re.S | re.M)


def export_session(session: str, out_dir: Path, timeout: int = 3600) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    _, stderr = _run_capture(
        ["export", session, "-o", str(out_dir),
         "--all", "--no-media", "--format", "json"], timeout)
    m = _EXPORT_PATH_RE.search(stderr)
    if m:
        p = Path(m.group(1))
        if p.exists():
            return p
    files = list(out_dir.glob("*.json"))
    if len(files) == 1:
        return files[0]
    raise WxCliError(f"无法定位 {session!r} 的导出文件")


def list_sessions(limit: int = 100) -> list[dict]:
    out = run_wxcli("sessions", "--limit", str(limit), "--format", "json")
    return json.loads(out)["items"]


def count_messages(session: str) -> int:
    out = run_wxcli("query", session, "--limit", "1", "--format", "json",
                    timeout=60)
    return int(json.loads(out)["paging"]["total"])


_STATUS_NAME_RE = re.compile(r"^\s*\S+\s+\(([^)]+)\).*key ✅", re.M)


def current_display_name() -> str:
    """从 wx-cli status 探测当前已解密账号的显示名，失败返回 ""。"""
    try:
        out = run_wxcli("status", timeout=30)
    except WxCliError:
        return ""
    m = _STATUS_NAME_RE.search(out)
    return m.group(1) if m else ""
