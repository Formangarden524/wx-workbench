"""wx-cli 导出 JSON → 规范化 Message 流，支持 MergedMessages 折叠穿透。

实测结构（wx-cli 0.7.4）：
- content 为 tagged union：{"Text": str} / {"Link": {...}} / {"Quote": {...}} / ...
- MergedMessages.payload.raw_xml 中 <recorditem> 内容被双重 HTML escape（基于 wx-cli 0.7.4 实测格式的版本假设），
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


def _to_int(value: str | None, default: int) -> int:
    try:
        return int(value) if value else default
    except (TypeError, ValueError):
        return default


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
        msg_type=_to_int(item.get("msg_type"), 0),
        sub_type=_to_int(item.get("sub_type"), 0),
        sender=str(item.get("sender", "")),
        sender_name=str(item.get("sender_display_name") or item.get("sender") or "未知"),
        is_me=item.get("direction") == "outgoing",
        create_time=_to_int(item.get("create_time"), 0),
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


def _expand_record_xml(raw: str, root: Message, depth: int) -> list[Message]:
    m = _RECORDITEM_RE.search(raw)
    if not m:
        return []
    inner = html.unescape(html.unescape(m.group(1)))
    out: list[Message] = []
    for dm in _DATAITEM_RE.finditer(inner):
        block = dm.group(0)
        head = block[: block.index(">") + 1]
        if 'datatype="1"' in head:
            text = _tag(block, "datadesc")
            if not text:
                continue
            name = _tag(block, "sourcename") or "未知"
            ts = _to_int(_tag(block, "srcMsgCreateTime"), root.create_time)
            out.append(Message(
                server_id=_tag(block, "fromnewmsgid") or "",
                msg_type=1, sub_type=0,
                sender=f"merged:{name}", sender_name=name,
                is_me=False, create_time=ts,
                text=text, variant=None, payload=None,
                refer_sender=_tag(block, "displayname"),
                nested_from=root.server_id,
            ))
        # 二次 unescape 后 block 内仍含 <recorditem>：嵌套的"聊天记录转发"
        if depth < 2 and _RECORDITEM_RE.search(html.unescape(block)):
            out.extend(_expand_record_xml(html.unescape(block), root, depth + 1))
    return out


def expand_merged(msg: Message, depth: int = 0) -> list[Message]:
    """穿透 [聊天记录] 合并转发，返回内层文本消息列表（递归展开，最深 2 层）。

    无法解析返回 []。depth 为内部递归用，公开调用保持 expand_merged(msg)。"""
    if msg.variant != "MergedMessages" or not msg.payload:
        return []
    return _expand_record_xml(msg.payload.get("raw_xml") or "", msg, depth)
