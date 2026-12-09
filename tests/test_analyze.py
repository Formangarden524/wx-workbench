"""统计计算测试。构造合成消息，断言各统计口径。"""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import analyze
from parse_export import Message


def m(server_id, sender_name, text=None, create_time=1796000000, is_me=False,
      msg_type=1, sub_type=0, variant=None, payload=None,
      refer_sender=None, refer_content=None, nested_from=None):
    return Message(
        server_id=server_id, msg_type=msg_type, sub_type=sub_type,
        sender=f"id_{sender_name}", sender_name=sender_name, is_me=is_me,
        create_time=create_time, text=text, variant=variant, payload=payload,
        refer_sender=refer_sender, refer_content=refer_content, nested_from=nested_from,
    )


RANGE = {"since": None, "until": None}


def test_member_ranking_counts_msgs_and_chars():
    msgs = [m(str(i), "甲", text="早上好朋友们") for i in range(3)]
    msgs += [m("9", "乙", text="你好")]
    pack = analyze.build_group_pack(msgs, "g1", "测试群", RANGE)
    ranks = {x["name"]: x for x in pack["members"]}
    assert ranks["甲"]["msg_count"] == 3
    assert ranks["甲"]["char_count"] == 18  # 3 × 6 字
    assert pack["members"][0]["name"] == "甲"  # 按 msg_count 降序
    assert pack["members"][0]["top_words"], "应产出成员高频词"


def test_heatmap_and_trend():
    # 2026-12-01 20:00 (+08:00) = 1796126400 → 周二(weekday=1，0=周一)
    msgs = [m(str(i), "甲", text="晚上好", create_time=1796126400 + i) for i in range(5)]
    pack = analyze.build_group_pack(msgs, "g1", "测试群", RANGE)
    assert pack["activity_heatmap"][1][20] == 5  # 周二 20 点
    assert pack["hourly_trend"][0]["count"] == 5


def test_topics_contain_expected_words():
    msgs = [m(str(i), "甲", text="大模型时代 大模型应用 智能体") for i in range(4)]
    msgs += [m("x", "乙", text="今天天气不错")]
    msgs += [m("y", "乙", text="看看 https://example.com/abc 这个链接")]
    pack = analyze.build_group_pack(msgs, "g1", "测试群", RANGE)
    words = [w["word"] for w in pack["topics"]["top_words"]]
    assert "大模型" in words
    assert "https" not in words and "example" not in words
    assert "天气" not in words or words.index("大模型") < words.index("天气")
    top = pack["topics"]["top_words"][0]
    assert set(top) == {"word", "tfidf", "sample_msg_ids"}


def test_at_and_quote_interactions():
    msgs = [
        m("1", "甲", text="@乙 看看这个"),
        m("2", "甲", text="@乙 再看这个"),
        m("3", "丙", text="@甲 收到"),
        m("4", "丁", text="回复你", variant="Quote", payload={},
          refer_sender="乙", refer_content="原话"),
    ]
    pack = analyze.build_group_pack(msgs, "g1", "测试群", RANGE)
    at = {(p["from"], p["to"]): p["count"] for p in pack["interactions"]["at_pairs"]}
    assert at[("甲", "乙")] == 2 and at[("丙", "甲")] == 1
    quotes = pack["interactions"]["quote_pairs"]
    assert quotes == [{"from": "丁", "to": "乙", "count": 1}]


def test_quotes_candidates_and_quoted_count():
    original = m("1", "甲", text="真正的认知觉醒，在于知道如何保持内在动力。")
    quoting = m("2", "乙", text="说得太对了", variant="Quote", payload={},
                refer_sender="甲", refer_content="真正的认知觉醒，在于知道如何保持内在动力。")
    pack = analyze.build_group_pack([original, quoting], "g1", "测试群", RANGE)
    cand = pack["quotes_candidates"][0]
    assert "认知觉醒" in cand["text"]
    assert cand["quoted_count"] == 1
    assert cand["score"] > 0


def test_shares_and_type_dist():
    msgs = [
        m("1", "甲", msg_type=49, sub_type=5, variant="Link",
          payload={"title": "好文", "url": "https://a.b"}),
        m("2", "乙", msg_type=49, sub_type=6, variant="File",
          payload={"title": "报告.pdf", "file_size": 1024}),
        m("3", "丙", msg_type=49, sub_type=33, variant="MiniProgram",
          payload={"title": "小工具"}),
        m("4", "丁", text="hi"),
    ]
    pack = analyze.build_group_pack(msgs, "g1", "测试群", RANGE)
    assert pack["shares"]["links"][0]["title"] == "好文"
    assert pack["shares"]["files"][0]["name"] == "报告.pdf"
    assert pack["shares"]["miniprograms"][0]["name"] == "小工具"
    types = {d["type"]: d["count"] for d in pack["msg_type_dist"]}
    assert types["text"] == 1 and types["app"] == 3


def test_merged_expanded_member_flag():
    inner = m("9", "路人甲", text="折叠里的话", nested_from="outer")
    pack = analyze.build_group_pack([inner], "g1", "测试群", RANGE)
    assert pack["merged_expanded_count"] == 1
    member = [x for x in pack["members"] if x["name"] == "路人甲"][0]
    assert member["from_merged"] is True


def test_dm_pack_sides():
    msgs = [m("1", "我自己", text="大模型 智能体", is_me=True),
            m("2", "张三", text="大模型 创业", is_me=False)]
    pack = analyze.build_dm_pack(msgs, "u1", "张三", RANGE)
    sides = {s["who"]: s for s in pack["sides"]}
    assert sides["me"]["name"] == "我自己"
    assert sides["other"]["name"] == "张三"
    assert any(w["word"] == "大模型" for w in sides["me"]["top_words"])
    assert pack["session_id"] == "u1"


def test_tokenize_keeps_whitelisted_single_chars():
    sw = analyze.load_stopwords()
    toks = analyze.tokenize("我 你 他 她 好", sw)
    assert {"我", "你", "他", "她"} <= set(toks)
    assert "好" not in toks  # 好 在停用词表，单字应被过滤
