"""统计计算：群聊/私聊数据包。所有口径见设计文档 3.6。"""
from __future__ import annotations

import math
import re
from collections import Counter
from datetime import datetime, timedelta, timezone

from parse_export import Message

import jieba

for _w in ("大模型", "大语言模型", "智能体", "AIGC", "AGI", "Agent", "ChatGPT", "GPT"):
    jieba.add_word(_w)

CN_TZ = timezone(timedelta(hours=8))

_BASE_STOPWORDS = frozenset("""
的 了 和 是 这 那 有 在 就 都 也 与 及 或 但 而 且 如果 因为 所以 然后 还是 不是 没有 一个 什么 怎么 这么 那么 可以 可能 应该 已经 现在 今天 明天 昨天 时候 东西 问题 事情 工作 知道 觉得 感觉 大家 我们 你们 他们 自己 这个 那个 这些 那些 真的 比较 还是 就是 的话 一下 这样 那样 不过 而且 哈哈 哈哈哈 嗯 哦 好 好的 行 谢谢 感谢 收到 明白 了解 对 是的 是的呢 图片 表情 视频 语音 链接 文件 撤回 消息
""".split())

_SINGLE_OK = {"我", "你", "他", "她"}
_CJK_RE = re.compile(r"[一-鿿]")
_ALPHA_RE = re.compile(r"[A-Za-z]")
_AT_RE = re.compile(r"@([^\s@，,。.!！?？:：；;、]+)")
_URL_RE = re.compile(r"(?:https?://|www\.)\S+")

TYPE_NAME = {1: "text", 3: "image", 34: "voice", 43: "video", 48: "location",
             49: "app", 10000: "system", 47: "emoji", 42: "card"}


def load_stopwords(extra: list[str] | None = None) -> frozenset[str]:
    return _BASE_STOPWORDS | frozenset(extra or [])


def tokenize(text: str, stopwords: frozenset[str]) -> list[str]:
    text = _URL_RE.sub(" ", text)
    out = []
    for tok in jieba.lcut(text):
        tok = tok.strip()
        if not tok:
            continue
        if len(tok) == 1 and tok not in _SINGLE_OK:
            continue
        if tok.isdigit() or tok in stopwords:
            continue
        if not (_CJK_RE.search(tok) or _ALPHA_RE.search(tok)):
            continue
        out.append(tok)
    return out


def _local_dt(ts: int) -> datetime:
    return datetime.fromtimestamp(ts, CN_TZ)


def _heat_and_trend(msgs: list[Message]):
    heat = [[0] * 24 for _ in range(7)]
    daily: Counter[int] = Counter()
    for msg in msgs:
        dt = _local_dt(msg.create_time)
        heat[dt.weekday()][dt.hour] += 1
        day_ts = int(datetime(dt.year, dt.month, dt.day, tzinfo=CN_TZ).timestamp())
        daily[day_ts] += 1
    trend = [{"ts": ts, "count": c} for ts, c in sorted(daily.items())]
    return heat, trend


def _collect_texts(msgs: list[Message]):
    """返回 (可统计文本消息列表, 引用计数 by 原文内容)。折叠内层引用只计互动，不计 quoted_count。"""
    texts = [m for m in msgs if m.text and m.msg_type == 1]
    refs: Counter[str] = Counter()
    for msg in msgs:
        if msg.variant == "Quote" and msg.refer_content:
            refs[msg.refer_content.strip()] += 1
    return texts, refs


def _tfidf_top_words(texts: list[Message], per_member: dict[str, Counter],
                     stopwords: frozenset[str], top_n: int):
    """以成员为文档粒度计算 TF-IDF，返回 [{word, tfidf, sample_msg_ids}]。"""
    df: Counter[str] = Counter()
    for counter in per_member.values():
        for w in counter:
            df[w] += 1
    n_docs = max(len(per_member), 1)
    total: Counter[str] = Counter()
    samples: dict[str, list[str]] = {}
    for msg in texts:
        for w in set(tokenize(msg.text, stopwords)):
            total[w] += 1
            samples.setdefault(w, [])
            if len(samples[w]) < 3 and msg.server_id:
                samples[w].append(msg.server_id)
    denom = max(sum(total.values()), 1)
    scored = []
    for w, c in total.items():
        tf = c / denom
        idf = math.log((1 + n_docs) / (1 + df[w])) + 1
        scored.append({"word": w, "tfidf": round(tf * idf * 1000, 4),
                       "sample_msg_ids": samples[w]})
    scored.sort(key=lambda x: x["tfidf"], reverse=True)
    return scored[:top_n]


def _bigrams(texts: list[Message], stopwords: frozenset[str], top_n: int = 30):
    counter: Counter[str] = Counter()
    for msg in texts:
        toks = tokenize(msg.text, stopwords)
        for a, b in zip(toks, toks[1:]):
            if len(a) >= 2 and len(b) >= 2:
                counter[f"{a}·{b}"] += 1
    return [{"phrase": p, "count": c} for p, c in counter.most_common(top_n)]


def _interactions(msgs: list[Message]):
    at: Counter[tuple[str, str]] = Counter()
    quotes: Counter[tuple[str, str]] = Counter()
    for msg in msgs:
        if msg.text:
            for name in _AT_RE.findall(msg.text):
                if name != msg.sender_name:
                    at[(msg.sender_name, name)] += 1
        if msg.refer_sender and msg.refer_sender != msg.sender_name:
            quotes[(msg.sender_name, msg.refer_sender)] += 1

    def rows(c: Counter):
        return [{"from": f, "to": t, "count": n}
                for (f, t), n in c.most_common(50)]
    return {"at_pairs": rows(at), "quote_pairs": rows(quotes)}


def _quotes_candidates(texts: list[Message], refs: Counter[str]):
    cands = []
    for msg in texts:
        t = msg.text.strip()
        if not (15 <= len(t) <= 200):
            continue
        if _URL_RE.search(t) or t.startswith("["):
            continue
        punct_end = t.endswith(("。", "！", "？", "…", "!", "?", "."))
        exclaim = min(t.count("！") + t.count("!") + t.count("？") + t.count("?"), 3)
        score = len(t) / 20 + (1.5 if punct_end else 0) + exclaim \
            + 3 * refs.get(t, 0)
        cands.append({"text": t, "sender": msg.sender_name,
                      "ts": msg.create_time, "score": round(score, 2),
                      "quoted_count": refs.get(t, 0)})
    cands.sort(key=lambda x: x["score"], reverse=True)
    return cands[:30]


def _shares(msgs: list[Message]):
    links, files, miniprograms = [], [], []
    for msg in msgs:
        if msg.variant == "Link" and msg.payload:
            links.append({"url": msg.payload.get("url", ""),
                          "title": msg.payload.get("title") or msg.payload.get("des") or "链接",
                          "sender": msg.sender_name, "ts": msg.create_time})
        elif msg.variant == "File" and msg.payload:
            files.append({"name": msg.payload.get("title", "文件"),
                          "sender": msg.sender_name, "ts": msg.create_time})
        elif msg.variant == "MiniProgram" and msg.payload:
            miniprograms.append({"name": msg.payload.get("title", "小程序"),
                                 "sender": msg.sender_name, "ts": msg.create_time})
    key = lambda r: -r["ts"]
    return {"links": sorted(links, key=key)[:100],
            "files": sorted(files, key=key)[:100],
            "miniprograms": sorted(miniprograms, key=key)[:100]}


def _type_dist(msgs: list[Message]):
    c = Counter()
    for msg in msgs:
        c[TYPE_NAME.get(msg.msg_type, f"type{msg.msg_type}")] += 1
    return [{"type": t, "count": n} for t, n in c.most_common()]


def _member_rows(msgs: list[Message], stopwords: frozenset[str]):
    per: dict[str, dict] = {}
    for msg in msgs:
        bucket = per.setdefault(msg.sender_name, {
            "name": msg.sender_name, "msg_count": 0, "char_count": 0,
            "days": set(), "tokens": Counter(), "links": 0, "files": 0,
            "from_merged": False,
        })
        bucket["msg_count"] += 1
        bucket["char_count"] += len(msg.text or "")
        bucket["days"].add(_local_dt(msg.create_time).date().isoformat())
        if msg.nested_from:
            bucket["from_merged"] = True
        if msg.variant == "Link":
            bucket["links"] += 1
        elif msg.variant == "File":
            bucket["files"] += 1
        if msg.text:
            bucket["tokens"].update(tokenize(msg.text, stopwords))
    rows = []
    for b in per.values():
        total = max(sum(b["tokens"].values()), 1)
        top = [{"word": w, "tf": round(c / total, 6)}
               for w, c in b["tokens"].most_common(20)]
        rows.append({"name": b["name"], "msg_count": b["msg_count"],
                     "char_count": b["char_count"],
                     "days_active": len(b["days"]),
                     "top_words": top, "links_shared": b["links"],
                     "files_shared": b["files"],
                     "from_merged": b["from_merged"]})
    rows.sort(key=lambda x: x["msg_count"], reverse=True)
    return rows, {b["name"]: b["tokens"] for b in per.values()}


def build_group_pack(msgs: list[Message], session_id: str, name: str,
                     range_info: dict,
                     extra_stopwords: list[str] | None = None) -> dict:
    stopwords = load_stopwords(extra_stopwords)
    texts, refs = _collect_texts(msgs)
    members, per_member_tokens = _member_rows(msgs, stopwords)
    heat, trend = _heat_and_trend(msgs)
    return {
        "session_id": session_id, "name": name, "range": range_info,
        "members": members,
        "activity_heatmap": heat,
        "hourly_trend": trend,
        "topics": {
            "top_words": _tfidf_top_words(texts, per_member_tokens, stopwords, 30),
            "bigrams": _bigrams(texts, stopwords),
        },
        "interactions": _interactions(msgs),
        "quotes_candidates": _quotes_candidates(texts, refs),
        "shares": _shares(msgs),
        "msg_type_dist": _type_dist(msgs),
        "merged_expanded_count": sum(1 for m in msgs if m.nested_from),
    }


def build_dm_pack(msgs: list[Message], session_id: str, name: str,
                  range_info: dict,
                  extra_stopwords: list[str] | None = None) -> dict:
    stopwords = load_stopwords(extra_stopwords)
    heat, trend = _heat_and_trend(msgs)
    sides = []
    for who, pred in (("me", lambda m: m.is_me), ("other", lambda m: not m.is_me)):
        side_msgs = [m for m in msgs if pred(m)]
        names = Counter(m.sender_name for m in side_msgs)
        display = names.most_common(1)[0][0] if names else ("我" if who == "me" else name)
        tokens: Counter = Counter()
        for m in side_msgs:
            if m.text:
                tokens.update(tokenize(m.text, stopwords))
        total = max(sum(tokens.values()), 1)
        sides.append({
            "who": who, "name": display,
            "msg_count": len(side_msgs),
            "char_count": sum(len(m.text or "") for m in side_msgs),
            "top_words": [{"word": w, "tf": round(c / total, 6), "count": c}
                          for w, c in tokens.most_common(50)],
        })
    return {
        "session_id": session_id, "name": name, "range": range_info,
        "sides": sides,
        "hourly_trend": trend,
        "activity_heatmap": heat,
        "shares": _shares(msgs),
    }
