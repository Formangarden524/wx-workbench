"""群价值体检评分测试。"""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import group_audit


def _pack(my_msgs=0, with_me=0, links=0, miniprograms=0, files=0,
          quotes=0, speakers=None):
    members = speakers if speakers else []
    return {
        "members": [{"name": "甲", "msg_count": 50, "files_shared": files}]
                    + ([{"name": "刘金斌（djzxljb）", "msg_count": my_msgs,
                         "files_shared": 0}] if my_msgs or with_me or not members else []),
        "interactions": {
            "at_pairs": ([{"from": "甲", "to": "刘金斌（djzxljb）", "count": with_me}]
                         if with_me else []),
            "quote_pairs": [],
        },
        "shares": {"links": [{}] * links, "miniprograms": [{}] * miniprograms,
                   "files": []},
        "quotes_candidates": [{}] * quotes,
        "members_count_helper": members,
    }


def _overview(msgs=100, members=50):
    return {"name": "测试群", "session_id": "g1", "type": "group",
            "msg_count": msgs, "member_count": members}


def test_dead_group_scores_low_and_exit():
    pack = _pack()
    pack["members"] = [{"name": "甲", "msg_count": 5, "files_shared": 0}]
    r = group_audit.score_group(pack, _overview(msgs=10, members=100), "刘金斌")
    assert r["score"] < 35 and r["verdict"] == "建议退出"
    assert r["my_msgs"] == 0 and r["with_me"] == 0


def test_active_engaged_group_scores_high():
    speakers = [{"name": f"成员{i}", "msg_count": 20} for i in range(30)]
    pack = _pack(my_msgs=30, with_me=6, files=6, quotes=10, speakers=speakers)
    pack["members"] = speakers + [{"name": "刘金斌（djzxljb）", "msg_count": 30,
                                   "files_shared": 0}]
    r = group_audit.score_group(pack, _overview(msgs=3000, members=80), "刘金斌")
    assert r["score"] >= 55 and r["verdict"] == "保留"


def test_link_heavy_group_loses_noise_points():
    quiet = _pack(my_msgs=25, with_me=4)
    quiet["shares"]["links"] = [{}] * 50  # 占比 50% → 信噪比 0 分
    loud = _pack(my_msgs=25, with_me=4)
    r_quiet = group_audit.score_group(quiet, _overview(msgs=100, members=30), "刘金斌")
    r_loud = group_audit.score_group(loud, _overview(msgs=100, members=30), "刘金斌")
    assert r_quiet["score"] == r_loud["score"] - 20


def test_empty_me_scores_zero_participation():
    from parse_export import Message
    import analyze
    msg = Message(server_id="1", msg_type=1, sub_type=0, sender="id_甲",
                  sender_name="甲", is_me=False, create_time=1796000000,
                  text="早上好朋友们", variant=None, payload=None)
    pack = analyze.build_group_pack([msg], "g1", "测试群",
                                    {"since": None, "until": None})
    r = group_audit.score_group(pack, _overview(msgs=100), "")
    assert r["my_msgs"] == 0 and r["with_me"] == 0


def test_report_orders_low_first_and_counts():
    rows = [
        {"name": "A", "session_id": "a", "msgs": 5, "members": 10, "speakers": 1,
         "my_msgs": 0, "with_me": 0, "link_ratio": 0.0, "score": 10.0,
         "verdict": "建议退出", "evidence": ["e1", "e2", "e3"]},
        {"name": "B", "session_id": "b", "msgs": 5000, "members": 100, "speakers": 50,
         "my_msgs": 30, "with_me": 8, "link_ratio": 0.1, "score": 80.0,
         "verdict": "保留", "evidence": ["e1", "e2", "e3"]},
    ]
    md, doc = group_audit.build_report(rows, "最近90天", "刘金斌")
    assert md.index("| A |") < md.index("| B |")
    assert "保留 1 个 / 观察 0 个 / 建议退出 1 个" in md
    assert doc["themes"]["痛点"] and "A" in doc["themes"]["痛点"][0]
    assert doc["themes"]["知识"] and "B" in doc["themes"]["知识"][0]
