"""朋友圈备份导出工具测试。"""
import json
import sqlite3
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import moments_export as me

FULL_XML = """<SnsDataItem><TimelineObject><id>14641621514297414141</id><username>wxid_friend1</username><createTime>1745417298</createTime><contentDesc>今天天气不错，去爬山了。</contentDesc><location latitude="39.9042" longitude="116.4074" poiScale="0"/><sourceNickName></sourceNickName><ContentObject><type>3</type><mediaList><media><id>m1</id><type>2</type><thumb>http://thumb1/150</thumb><url>http://img1/0</url></media><media><id>m2</id><type>2</type><thumb>http://thumb2/150</thumb><url>http://img2/0</url></media></mediaList></ContentObject></TimelineObject><LocalExtraInfo><nickname>朋友甲</nickname></LocalExtraInfo></SnsDataItem>"""

IMG_ONLY_XML = """<SnsDataItem><TimelineObject><id>13075725167753367655</id><username>wxid_friend2</username><createTime>1700000000</createTime><contentDesc></contentDesc><location latitude="0" longitude="0"/><sourceNickName></sourceNickName><ContentObject><type>3</type><mediaList><media><id>mm</id><type>2</type><thumb>http://t/150</thumb><url>http://u/0</url></media></mediaList></ContentObject></TimelineObject><LocalExtraInfo><nickname></nickname></LocalExtraInfo></SnsDataItem>"""

FINDER_XML = """<SnsDataItem><TimelineObject><id>14641530131279845505</id><username>djzxljb</username><createTime>1745417287</createTime><contentDesc>转一个</contentDesc><location latitude="0" longitude="0"/><sourceNickName>视频号</sourceNickName><ContentObject><type>28</type><mediaList/><finderFeed><nickname>万集科技</nickname><desc>盛大开幕</desc><mediaList><media><mediaType>4</mediaType><url>http://video-url</url><thumbUrl>http://video-thumb</thumbUrl></media></mediaList></finderFeed></ContentObject></TimelineObject><LocalExtraInfo><nickname>测试者</nickname></LocalExtraInfo></SnsDataItem>"""

NESTED_XML = """<SnsDataItem><TimelineObject><id>999888777</id><username>wxid_friend3</username><createTime>1710000000</createTime><contentDesc></contentDesc><location latitude="0" longitude="0"/><sourceNickName></sourceNickName><ContentObject><type>1</type><mediaList/></ContentObject><realTimelineObject><TimelineObject><id>111222333</id><username>wxid_original</username><createTime>1709900000</createTime><contentDesc>这是被转发的原文内容</contentDesc><ContentObject><type>1</type><mediaList/></ContentObject></TimelineObject></realTimelineObject></TimelineObject><LocalExtraInfo><nickname>朋友丙</nickname></LocalExtraInfo></SnsDataItem>"""

BAD_XML = "<SnsDataItem><TimelineObject><id>abc"
NO_WRAP_XML = "<TimelineObject><id>1</id><username>x</username><createTime>1</createTime><ContentObject><type>1</type></ContentObject></TimelineObject>"


class TestParseMoment:
    def test_full_sample(self):
        item = me.parse_moment(FULL_XML)
        assert item is not None
        assert item["id"] == "14641621514297414141"
        assert item["author_id"] == "wxid_friend1"
        assert item["ts"] == 1745417298
        assert "爬山" in item["text"]
        assert item["location"] is True
        assert item["content_type"] == 3
        assert len(item["media"]) == 2
        assert item["media"][0]["url"] == "http://img1/0"
        assert item["media"][0]["thumb"] == "http://thumb1/150"

    def test_image_only_no_text(self):
        item = me.parse_moment(IMG_ONLY_XML)
        assert item["text"] == ""
        assert len(item["media"]) == 1

    def test_finder_video(self):
        item = me.parse_moment(FINDER_XML)
        assert item["content_type"] == 28
        assert item["source"] == "视频号"
        assert item["media"][0]["url"] == "http://video-url"
        assert item["media"][0]["thumb"] == "http://video-thumb"

    def test_real_timeline_object_unwraps_one_level(self):
        item = me.parse_moment(NESTED_XML)
        assert item is not None
        # 外层保留作者与时间
        assert item["author_id"] == "wxid_friend3"
        assert item["ts"] == 1710000000
        # 内层提供文字内容
        assert "原文内容" in item["text"]

    def test_bad_xml_returns_none(self):
        assert me.parse_moment(BAD_XML) is None
        assert me.parse_moment("") is None
        assert me.parse_moment(None) is None

    def test_content_without_snsdataitem_wrap(self):
        item = me.parse_moment(NO_WRAP_XML)
        assert item is not None and item["id"] == "1"

    def test_text_truncated_to_500(self):
        xml = FULL_XML.replace("今天天气不错，去爬山了。", "字" * 800)
        item = me.parse_moment(xml)
        assert len(item["text"]) == 500

    def test_signed_id_conversion(self):
        assert me.signed_id("14641621514297414141") == 14641621514297414141 - (1 << 64)
        assert me.signed_id("123") == 123


class TestNamesAndMe:
    def test_load_names_prefers_remark(self, tmp_path):
        db = tmp_path / "contact.db"
        conn = sqlite3.connect(db)
        conn.execute("CREATE TABLE contact(id INTEGER PRIMARY KEY, username TEXT, "
                     "remark TEXT, nick_name TEXT)")
        conn.executemany("INSERT INTO contact VALUES(?,?,?,?)",
                         [(1, "wxid_a", "备注A", "昵称A"),
                          (2, "wxid_b", "", "昵称B"),
                          (3, "wxid_c", None, None)])
        conn.commit()
        names = me.load_names(str(db))
        assert names["wxid_a"] == "备注A"
        assert names["wxid_b"] == "昵称B"
        assert "wxid_c" not in names

    def test_custom_names_json_overrides(self, tmp_path):
        f = tmp_path / "names.json"
        f.write_text(json.dumps({"wxid_a": "自定义"}, ensure_ascii=False))
        assert me.load_names(None, str(f))["wxid_a"] == "自定义"

    def test_is_me_flag(self):
        items, _ = me.parse_moments(
            [(1, "djzxljb", FULL_XML.replace("wxid_friend1", "djzxljb")),
             (2, "x", IMG_ONLY_XML)], "djzxljb")
        assert items[0]["is_me"] is True and items[0]["author_name"] == "djzxljb"
        assert items[1]["is_me"] is False


class TestStats:
    def test_parse_stats_success_fail_and_range(self):
        rows = [(1, "a", FULL_XML), (2, "b", IMG_ONLY_XML),
                (3, "c", BAD_XML), (4, "d", None)]
        items, stats = me.parse_moments(rows)
        assert stats["parsed"] == 2
        assert stats["failed"] == 2
        assert stats["author_count"] == 2
        assert stats["ts_min"] == 1700000000 and stats["ts_max"] == 1745417298


def _make_sns_db(tmp_path):
    db = tmp_path / "sns.db"
    conn = sqlite3.connect(db)
    conn.execute("CREATE TABLE SnsTimeLine(tid INTEGER PRIMARY KEY DESC, "
                 "user_name TEXT, content TEXT, pack_info_buf TEXT)")
    conn.execute("CREATE TABLE SnsMessage_tmp3(local_id INTEGER PRIMARY KEY "
                 "AUTOINCREMENT, create_time INTEGER, type INTEGER, "
                 "feed_id INTEGER, from_username TEXT, from_nickname TEXT, "
                 "to_username TEXT, content TEXT)")
    conn.executemany("INSERT INTO SnsTimeLine VALUES(?,?,?,?)",
                     [(1, "djzxljb", FULL_XML.replace("wxid_friend1", "djzxljb"), None),
                      (2, "x", IMG_ONLY_XML, None)])
    big_id = 14641621514297414141
    signed = big_id - (1 << 64)
    conn.executemany("INSERT INTO SnsMessage_tmp3(create_time,type,feed_id,"
                     "from_username,from_nickname,to_username,content) "
                     "VALUES(?,?,?,?,?,?,?)",
                     [(1745417300, 2, signed, "wxid_u1", "评论人甲", "djzxljb", "好棒"),
                      (1745417305, 1, signed, "wxid_u2", "点赞人乙", "djzxljb", ""),
                      (1745417310, 1, signed, "wxid_u3", "点赞人丙", "djzxljb", "")])
    conn.commit()
    conn.close()
    return db


class TestEndToEnd:
    def test_export_writes_js_and_html(self, tmp_path, capsys):
        db = _make_sns_db(tmp_path)
        out = tmp_path / "out"
        rc = me.main(["--db", str(db), "--out", str(out), "--me", "djzxljb"])
        assert rc == 0
        js = (out / "moments.js").read_text(encoding="utf-8")
        assert js.startswith("window.MOMENTS = ")
        data = json.loads(js[len("window.MOMENTS = "):].rstrip().rstrip(";"))
        assert data["meta"]["total"] == 2
        mine = [i for i in data["items"] if i["is_me"]]
        assert mine[0]["likes"] == ["点赞人乙", "点赞人丙"]
        assert mine[0]["comments"][0]["user"] == "评论人甲"
        html = (out / "index.html").read_text(encoding="utf-8")
        assert "window.MOMENTS" in html or "moments.js" in html
        assert "搜索" in html

    def test_me_only_filter(self, tmp_path):
        db = _make_sns_db(tmp_path)
        out = tmp_path / "out2"
        me.main(["--db", str(db), "--out", str(out), "--me", "djzxljb",
                 "--me-only"])
        js = (out / "moments.js").read_text(encoding="utf-8")
        data = json.loads(js[len("window.MOMENTS = "):].rstrip().rstrip(";"))
        assert data["meta"]["total"] == 1
        assert all(i["is_me"] for i in data["items"])

    def test_limit(self, tmp_path):
        db = _make_sns_db(tmp_path)
        out = tmp_path / "out3"
        me.main(["--db", str(db), "--out", str(out), "--limit", "1"])
        data = json.loads((out / "moments.js")
                          .read_text(encoding="utf-8")[len("window.MOMENTS = "):]
                          .rstrip().rstrip(";"))
        assert len(data["items"]) == 1
