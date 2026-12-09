"""朋友圈备份导出工具：sns.db → 自包含静态页（moments.js + index.html）。

数据源为 wx-cli 解密缓存中的朋友圈库：
~/Library/Caches/wx-cli/<account>/db_storage/sns/sns.db
"""
import argparse
import glob
import json
import os
import re
import sqlite3
import sys
import time
import xml.etree.ElementTree as ET
from collections import defaultdict

TEXT_LIMIT = 500


def signed_id(id_str):
    """把无符号 64 位字符串 id 转为有符号整数（与 SnsMessage_tmp3.feed_id 对齐）。"""
    try:
        v = int(id_str)
    except (TypeError, ValueError):
        return None
    return v - (1 << 64) if v >= (1 << 63) else v


def _text(el):
    if el is None:
        return ""
    return "".join(el.itertext()).strip()


def _media_from(container, kind_default="image"):
    media = []
    for m in container.findall("./mediaList/media") if container is not None else []:
        kind = kind_default
        if m.findtext("mediaType") == "4" or _is_nonzero(m.findtext("videoDuration")):
            kind = "video"
        url = m.findtext("url") or ""
        thumb = m.findtext("thumb") or m.findtext("thumbUrl") or ""
        if url or thumb:
            media.append({"kind": kind, "url": url, "thumb": thumb})
    return media


def _is_nonzero(v):
    if v is None:
        return False
    try:
        return float(v) != 0.0
    except ValueError:
        return bool(v)


def _parse_timeline_object(tl, item):
    item["id"] = tl.findtext("id") or ""
    item["author_id"] = tl.findtext("username") or ""
    try:
        item["ts"] = int(tl.findtext("createTime") or 0)
    except ValueError:
        item["ts"] = 0
    item["text"] = _text(tl.find("contentDesc"))[:TEXT_LIMIT]
    item["source"] = tl.findtext("sourceNickName") or ""
    loc = tl.find("location")
    item["location"] = bool(
        loc is not None
        and _is_nonzero(loc.get("latitude"))
        and _is_nonzero(loc.get("longitude")))
    co = tl.find("ContentObject")
    try:
        item["content_type"] = int(co.findtext("type")) if co is not None else 0
    except ValueError:
        item["content_type"] = 0
    media = _media_from(co)
    finder = tl.find("./ContentObject/finderFeed")
    if finder is not None:
        if not item["source"]:
            item["source"] = "视频号"
        media.extend(_media_from(finder, kind_default="finder"))
    return media


def parse_moment(xml_text):
    """解析单条 SnsTimeLine.content；失败返回 None。"""
    if not xml_text or "<TimelineObject>" not in xml_text:
        return None
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        # 部分数据含非法字符引用（如 &#02;），剔除后重试一次
        cleaned = re.sub(r"&#(\d+);",
                         lambda m: m.group(0)
                         if int(m.group(1)) in (9, 10, 13) or int(m.group(1)) >= 32
                         else "", xml_text)
        if cleaned == xml_text:
            return None
        try:
            root = ET.fromstring(cleaned)
        except ET.ParseError:
            return None
    tl = root if root.tag == "TimelineObject" else root.find("TimelineObject")
    if tl is None:
        return None
    item = {}
    media = _parse_timeline_object(tl, item)
    # 转发朋友圈：realTimelineObject 套娃，递归取内层内容
    inner = tl.find("./realTimelineObject/TimelineObject")
    if inner is not None:
        inner_item = {}
        inner_media = _parse_timeline_object(inner, inner_item)
        if not item["text"] and inner_item["text"]:
            item["text"] = inner_item["text"]
        if not media and inner_media:
            media = inner_media
        if not item["source"] and inner_item["source"]:
            item["source"] = inner_item["source"]
    item["media"] = media
    item["likes"] = []
    item["comments"] = []
    item.setdefault("location", False)
    item.setdefault("content_type", 0)
    return item


def parse_moments(rows, me_id=""):
    """rows: (tid, user_name, content) 迭代器 → (items, stats)。"""
    items, failed = [], 0
    for _tid, _user_name, content in rows:
        item = parse_moment(content)
        if item is None or not item["id"]:
            failed += 1
            continue
        item["is_me"] = bool(me_id) and item["author_id"] == me_id
        item["author_name"] = item["author_id"]
        items.append(item)
    items.sort(key=lambda i: i["ts"], reverse=True)
    tss = [i["ts"] for i in items if i["ts"]]
    stats = {
        "total": len(items),
        "parsed": len(items),
        "failed": failed,
        "author_count": len({i["author_id"] for i in items}),
        "ts_min": min(tss) if tss else 0,
        "ts_max": max(tss) if tss else 0,
    }
    return items, stats


def load_names(contact_db=None, names_json=None):
    """wxid → 显示名（优先备注，其次昵称）；自定义 JSON 覆盖库中结果。"""
    names = {}
    if contact_db and os.path.exists(contact_db):
        try:
            conn = sqlite3.connect(contact_db)
            for username, remark, nick in conn.execute(
                    "SELECT username, remark, nick_name FROM contact"):
                name = (remark or "").strip() or (nick or "").strip()
                if username and name:
                    names[username] = name
            conn.close()
        except sqlite3.Error:
            pass
    if names_json and os.path.exists(names_json):
        with open(names_json, encoding="utf-8") as f:
            names.update(json.load(f))
    return names


def load_interactions(db_path):
    """SnsMessage_tmp3 → {feed_id: {"likes": [名...], "comments": [{user,text,ts}]}}。"""
    result = defaultdict(lambda: {"likes": [], "comments": []})
    try:
        conn = sqlite3.connect(db_path)
        rows = conn.execute(
            "SELECT type, feed_id, from_nickname, from_username, create_time, "
            "content FROM SnsMessage_tmp3 WHERE type IN (1,2)")
        for typ, feed_id, nickname, username, cts, content in rows:
            name = (nickname or "").strip() or (username or "")
            if typ == 1:
                if name:
                    result[feed_id]["likes"].append(name)
            elif typ == 2:
                result[feed_id]["comments"].append(
                    {"user": name, "text": (content or ""), "ts": cts or 0})
        conn.close()
    except sqlite3.Error:
        pass
    return result


def find_default_db():
    pattern = os.path.expanduser(
        "~/Library/Caches/wx-cli/*/db_storage/sns/sns.db")
    candidates = [p for p in glob.glob(pattern) if os.path.exists(p)]
    if not candidates:
        return None, ""

    def sns_rows(path):
        try:
            import sqlite3
            with sqlite3.connect(f"file:{path}?mode=ro", uri=True) as conn:
                return conn.execute("SELECT count(*) FROM SnsTimeLine").fetchone()[0]
        except Exception:
            return -1

    # 优先数据量最大的库（多账号时避免误选只有几十条的次要账号）
    best = max(candidates, key=lambda p: (sns_rows(p), os.path.getmtime(p)))
    account = os.path.basename(os.path.dirname(os.path.dirname(os.path.dirname(best))))
    return best, account.split("_")[0]


HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>朋友圈备份</title>
<style>
:root { --bg:#0f1115; --card:#1a1d24; --line:#2a2e38; --fg:#e6e6e6; --dim:#8a8f9c; --accent:#5b9dff; }
* { box-sizing:border-box; margin:0; padding:0; }
body { background:var(--bg); color:var(--fg); font:14px/1.7 -apple-system,"PingFang SC","Microsoft YaHei",sans-serif; }
.wrap { max-width:760px; margin:0 auto; padding:16px; }
header { padding:20px 0 12px; }
h1 { font-size:20px; }
.meta { color:var(--dim); font-size:12px; margin-top:4px; }
.controls { display:flex; gap:8px; flex-wrap:wrap; margin:14px 0; position:sticky; top:0; background:var(--bg); padding:10px 0; z-index:9; }
.controls input, .controls select, .controls button {
  background:var(--card); color:var(--fg); border:1px solid var(--line); border-radius:8px; padding:7px 10px; font-size:13px; }
.controls input { flex:1; min-width:160px; }
.controls button.active { border-color:var(--accent); color:var(--accent); }
.card { background:var(--card); border:1px solid var(--line); border-radius:12px; padding:12px 14px; margin-bottom:10px; cursor:pointer; }
.card .head { display:flex; gap:8px; align-items:baseline; flex-wrap:wrap; font-size:12px; color:var(--dim); }
.card .head .author { color:var(--accent); font-size:13px; font-weight:600; }
.card .text { margin-top:6px; white-space:pre-wrap; word-break:break-word; }
.card .badges { margin-top:6px; display:flex; gap:6px; flex-wrap:wrap; }
.badge { font-size:11px; color:var(--dim); border:1px solid var(--line); border-radius:6px; padding:1px 6px; }
.badge.me { color:#ffd166; border-color:#ffd16655; }
.detail { display:none; margin-top:10px; border-top:1px solid var(--line); padding-top:10px; font-size:13px; }
.card.open .detail { display:block; }
.detail a { color:var(--accent); word-break:break-all; display:block; margin:4px 0; }
.detail .cm { color:var(--dim); margin:3px 0; }
.detail .cm b { color:var(--fg); font-weight:600; }
.empty { text-align:center; color:var(--dim); padding:40px 0; }
</style>
</head>
<body>
<div class="wrap">
<header>
  <h1>朋友圈备份</h1>
  <div class="meta" id="meta">加载中…</div>
</header>
<div class="controls">
  <input id="q" type="search" placeholder="搜索全文…">
  <select id="author"><option value="">全部作者</option></select>
  <button id="btnAll" class="active">全部</button>
  <button id="btnMe">仅自己</button>
</div>
<div id="list"></div>
<div class="empty" id="empty" style="display:none">没有匹配的朋友圈</div>
</div>
<script src="moments.js"></script>
<script>
const D = window.MOMENTS, items = D.items;
const esc = s => String(s??"").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const fmt = ts => ts ? new Date(ts*1000).toLocaleString("zh-CN",{hour12:false}) : "";
const state = { q:"", author:"", meOnly:false };
const meId = (items.find(i=>i.is_me)||{}).author_id || "";

document.getElementById("meta").textContent =
  `共 ${D.meta.total} 条 · ${D.meta.author_count} 位作者 · ` +
  `${fmt(D.meta.ts_min)} ~ ${fmt(D.meta.ts_max)}`;

const sel = document.getElementById("author");
[...new Set(items.map(i=>i.author_name||i.author_id))].sort().forEach(a=>{
  const o=document.createElement("option"); o.value=o.textContent=a; sel.appendChild(o);
});
document.getElementById("q").oninput = e => { state.q = e.target.value; render(); };
sel.onchange = e => { state.author = e.target.value; render(); };
const bAll=document.getElementById("btnAll"), bMe=document.getElementById("btnMe");
bAll.onclick = () => { state.meOnly=false; bAll.classList.add("active"); bMe.classList.remove("active"); render(); };
bMe.onclick = () => { state.meOnly=true; bMe.classList.add("active"); bAll.classList.remove("active"); render(); };

function filtered(){
  return items.filter(i=>{
    if(state.meOnly && !i.is_me) return false;
    if(state.author && (i.author_name||i.author_id)!==state.author) return false;
    if(state.q){
      const hay = (i.text+" "+(i.author_name||i.author_id)+" "+
        i.comments.map(c=>c.user+" "+c.text).join(" "));
      if(!hay.toLowerCase().includes(state.q.toLowerCase())) return false;
    }
    return true;
  });
}

function render(){
  const list=document.getElementById("list");
  const rows=filtered();
  document.getElementById("empty").style.display = rows.length?"none":"block";
  list.innerHTML = rows.map((i,idx)=>`
  <div class="card" data-i="${idx}">
    <div class="head">
      <span class="author">${esc(i.author_name||i.author_id)}</span>
      ${i.is_me?'<span class="badge me">我</span>':""}
      <span>${esc(fmt(i.ts))}</span>
      ${i.location?'<span class="badge">📍有定位</span>':""}
      ${i.source?`<span class="badge">来源：${esc(i.source)}</span>`:""}
    </div>
    <div class="text">${esc(i.text)||'<span style="color:var(--dim)">（无文字）</span>'}</div>
    <div class="badges">
      ${i.media.length?`<span class="badge">媒体 × ${i.media.length}</span>`:""}
      ${i.likes.length?`<span class="badge">赞 ${i.likes.length}</span>`:""}
      ${i.comments.length?`<span class="badge">评论 ${i.comments.length}</span>`:""}
    </div>
    <div class="detail">
      ${i.media.map(m=>`<a href="${esc(m.url||m.thumb)}" target="_blank" rel="noopener">[${esc(m.kind)}] ${esc(m.thumb||m.url)}</a>`).join("")}
      ${i.likes.length?`<div class="cm">❤ ${esc(i.likes.join("、"))}</div>`:""}
      ${i.comments.map(c=>`<div class="cm"><b>${esc(c.user)}</b>：${esc(c.text)} <span style="opacity:.7">${esc(fmt(c.ts))}</span></div>`).join("")}
    </div>
  </div>`).join("");
  list.querySelectorAll(".card").forEach(el=>el.onclick=()=>el.classList.toggle("open"));
}
render();
</script>
</body>
</html>
"""


def write_output(out_dir, items, stats, me_id):
    os.makedirs(out_dir, exist_ok=True)
    payload = {"meta": dict(stats, me=me_id, generated=int(time.time())), "items": items}
    js_path = os.path.join(out_dir, "moments.js")
    with open(js_path, "w", encoding="utf-8") as f:
        f.write("window.MOMENTS = ")
        json.dump(payload, f, ensure_ascii=False, separators=(",", ":"))
        f.write(";\n")
    html_path = os.path.join(out_dir, "index.html")
    with open(html_path, "w", encoding="utf-8") as f:
        f.write(HTML_TEMPLATE)
    return js_path, html_path


def main(argv=None):
    ap = argparse.ArgumentParser(description="朋友圈备份导出：sns.db → 静态页")
    ap.add_argument("--db", help="sns.db 路径（默认自动发现最新账号）")
    ap.add_argument("--out", default="moments", help="输出目录（默认 moments/）")
    ap.add_argument("--me", default="", help="自己的 wxid（用于 is_me 与 --me-only）")
    ap.add_argument("--me-only", action="store_true", help="只导出自己的朋友圈")
    ap.add_argument("--limit", type=int, default=0, help="最多导出条数（0=不限）")
    ap.add_argument("--names", help="自定义 wxid→显示名 JSON 映射")
    args = ap.parse_args(argv)

    db_path = args.db
    me_id = args.me
    contact_db = None
    if not db_path:
        db_path, inferred_me = find_default_db()
        if not db_path:
            print("未找到 sns.db，请用 --db 指定", file=sys.stderr)
            return 1
        if not me_id:
            me_id = inferred_me
        contact_db = os.path.join(os.path.dirname(os.path.dirname(db_path)),
                                  "contact", "contact.db")
    elif not me_id:
        # 从 --db 路径反推账号目录
        parts = os.path.normpath(db_path).split(os.sep)
        if "db_storage" in parts:
            acct = parts[parts.index("db_storage") - 1]
            me_id = acct.split("_")[0]

    conn = sqlite3.connect(db_path)
    sql = "SELECT tid, user_name, content FROM SnsTimeLine"
    if args.me_only and me_id:
        # 自己的行 user_name 即为 wxid；仍需 XML 校验，交给解析层过滤
        pass
    rows = conn.execute(sql).fetchall()
    conn.close()

    if args.me_only and me_id:
        rows = [r for r in rows if r[1] == me_id]
    if args.limit:
        rows = rows[:args.limit]

    t0 = time.time()
    items, stats = parse_moments(rows, me_id)

    names = load_names(contact_db, args.names)
    for i in items:
        i["author_name"] = names.get(i["author_id"], i["author_id"])

    interactions = load_interactions(db_path)
    matched = 0
    for i in items:
        key = signed_id(i["id"])
        inter = interactions.get(key)
        if inter:
            matched += 1
            i["likes"] = inter["likes"]
            i["comments"] = inter["comments"]
    stats["with_interactions"] = matched

    js_path, html_path = write_output(args.out, items, stats, me_id)

    elapsed = time.time() - t0
    print(f"解析成功 {stats['parsed']} 条，失败 {stats['failed']} 条")
    print(f"作者数 {stats['author_count']}，时间范围 "
          f"{time.strftime('%Y-%m-%d', time.localtime(stats['ts_min'])) if stats['ts_min'] else '-'} ~ "
          f"{time.strftime('%Y-%m-%d', time.localtime(stats['ts_max'])) if stats['ts_max'] else '-'}")
    print(f"互动匹配 {matched} 条（赞/评）")
    for p in (js_path, html_path):
        print(f"输出 {p}（{os.path.getsize(p)/1024:.0f} KB）")
    print(f"耗时 {elapsed:.1f}s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
