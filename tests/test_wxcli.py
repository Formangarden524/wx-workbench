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


def test_export_session_parses_stderr_path(monkeypatch, tmp_path):
    # 实测：wx-cli 把 "Exported ..." 行打到 stderr，stdout 为空
    target = tmp_path / "某群_2026-12-08.json"
    target.write_text("{}")
    err = f"Auto-detected account: x\nExported 123 messages, 0 media files → {target}\n"
    monkeypatch.setattr(wxcli, "_run_capture", lambda args, timeout: ("", err))
    assert wxcli.export_session("某群", tmp_path) == target


def test_export_session_parses_path_with_spaces(monkeypatch, tmp_path):
    # 实测：macOS 中文用户目录可能含空格，\S+ 类正则无法匹配完整路径
    target = tmp_path / "群 名_2026-12-09.json"
    target.write_text("{}")
    err = f"Exported 5 messages, 0 media files → {target}\n"
    monkeypatch.setattr(wxcli, "_run_capture", lambda args, timeout: ("", err))
    assert wxcli.export_session("某群", tmp_path) == target


def test_export_session_falls_back_to_glob(monkeypatch, tmp_path):
    monkeypatch.setattr(wxcli, "_run_capture", lambda args, timeout: ("", "no path here"))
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


def test_current_display_name(monkeypatch):
    status = (
        "Accounts:\n"
        "  wxid_other_1234  key ✗  no cache\n"
        "  djzxljb_f3d3 (测试者甲)  key ✅  32 DBs  last decrypt 1d ago\n"
    )
    monkeypatch.setattr(wxcli, "run_wxcli", lambda *a, **k: status)
    assert wxcli.current_display_name() == "测试者甲"


def test_current_display_name_failure(monkeypatch):
    def boom(*a, **k):
        raise wxcli.WxCliError("wx-cli missing")
    monkeypatch.setattr(wxcli, "run_wxcli", boom)
    assert wxcli.current_display_name() == ""


def test_run_missing_wxcli(monkeypatch):
    monkeypatch.setattr(wxcli.shutil, "which", lambda name: None)
    with pytest.raises(wxcli.WxCliError, match="安装"):
        wxcli._run(["status"], 10)


def test_run_nonzero_exit(monkeypatch):
    monkeypatch.setattr(wxcli.shutil, "which", lambda name: "/usr/bin/wx-cli")

    class Proc:
        returncode = 1
        stderr = "database locked"
        stdout = ""

    monkeypatch.setattr(wxcli.subprocess, "run", lambda *a, **k: Proc())
    with pytest.raises(wxcli.WxCliError, match="database locked"):
        wxcli._run(["query", "x"], 10)


def test_run_timeout(monkeypatch):
    monkeypatch.setattr(wxcli.shutil, "which", lambda name: "/usr/bin/wx-cli")

    def fake_run(*a, **k):
        raise wxcli.subprocess.TimeoutExpired(cmd="wx-cli", timeout=10)
    monkeypatch.setattr(wxcli.subprocess, "run", fake_run)
    with pytest.raises(wxcli.WxCliError, match=r"超时\(10s\)"):
        wxcli._run(["export", "x"], 10)
