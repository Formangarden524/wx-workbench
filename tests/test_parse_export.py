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


def _merged_item_with_raw_xml(inner):
    payload = {"MergedMessages": {"title": "群聊天记录", "raw_xml": inner}}
    return parse_export.parse_item(_item(msg_type=49, sub_type=19, server_id="outer-x",
                                         content=payload))


def test_expand_merged_without_recorditem_returns_empty():
    msg = _merged_item_with_raw_xml("<msg><appmsg><type>19</type></appmsg></msg>")
    assert parse_export.expand_merged(msg) == []


def test_expand_merged_skips_non_text_dataitem():
    inner = (
        "<recordinfo><datalist count=\"1\">"
        '<dataitem htmlid="b1" datatype="2" dataid="b1">'
        "<datadesc>[图片]</datadesc><sourcename>乙</sourcename>"
        "</dataitem></datalist></recordinfo>"
    )
    raw = f"<msg><appmsg><type>19</type></appmsg></msg><recorditem>{html.escape(html.escape(inner))}</recorditem>"
    assert parse_export.expand_merged(_merged_item_with_raw_xml(raw)) == []


def test_expand_merged_bad_timestamp_falls_back():
    inner = (
        "<recordinfo><datalist count=\"1\">"
        '<dataitem htmlid="a1" datatype="1" dataid="a1">'
        "<srcMsgCreateTime>2026-12-04 11:05</srcMsgCreateTime>"
        "<datadesc>文本</datadesc><sourcename>乙</sourcename>"
        "</dataitem></datalist></recordinfo>"
    )
    raw = f"<msg><appmsg><type>19</type></appmsg></msg><recorditem>{html.escape(html.escape(inner))}</recorditem>"
    outer = _merged_item_with_raw_xml(raw)
    inner_msgs = parse_export.expand_merged(outer)
    assert len(inner_msgs) == 1
    assert inner_msgs[0].text == "文本"
    assert inner_msgs[0].create_time == outer.create_time


def test_expand_merged_nested_two_levels():
    """聊天记录里转发的聊天记录：两层文本都被提取，nested_from 均为最外层。"""
    deep = (
        "<recordinfo><title>内层记录</title><desc>y: hello</desc>"
        '<datalist count="1">'
        '<dataitem htmlid="c1" datatype="1" dataid="c1">'
        "<fromnewmsgid>111</fromnewmsgid>"
        "<srcMsgCreateTime>1796353600</srcMsgCreateTime>"
        "<datadesc>内层文本</datadesc><sourcename>深层</sourcename>"
        "</dataitem></datalist></recordinfo>"
    )
    nested_record = f"<recorditem>{html.escape(deep)}</recorditem>"
    inner = (
        "<recordinfo><title>外层记录</title>"
        '<datalist count="2">'
        '<dataitem htmlid="a1" datatype="1" dataid="a1">'
        "<fromnewmsgid>222</fromnewmsgid>"
        "<srcMsgCreateTime>1796353500</srcMsgCreateTime>"
        "<datadesc>外层文本</datadesc><sourcename>甲</sourcename>"
        "</dataitem>"
        '<dataitem htmlid="a2" datatype="19" dataid="a2">'
        f"<datadesc>{html.escape(nested_record)}</datadesc>"
        "<sourcename>乙</sourcename>"
        "</dataitem>"
        "</datalist></recordinfo>"
    )
    raw = f"<msg><appmsg><type>19</type></appmsg></msg><recorditem>{html.escape(html.escape(inner))}</recorditem>"
    outer = _merged_item_with_raw_xml(raw)
    inner_msgs = parse_export.expand_merged(outer)
    texts = [m.text for m in inner_msgs]
    assert "外层文本" in texts and "内层文本" in texts
    deep_msg = next(m for m in inner_msgs if m.text == "内层文本")
    assert deep_msg.nested_from == "outer-x"  # 记最外层 server_id
    assert deep_msg.sender_name == "深层"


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
