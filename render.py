"""board render: 2ch風の読み取り専用 静的HTML生成。

板=テーマ、スレ一覧、レス番号、アンカー (>>番号 / >>投稿ID短縮)、
名前欄=author/コテハン、ID欄=UUID短縮、格付けバッジ、淡色表示。
画像は遅延読み込み+クリック拡大、PDF/成果物はカード表示。
生成物は派生データで、データリポには入れない (既定 ./board-ui/)。
sensitivity: private の投稿は本文を出さない。
"""
import hashlib
import html
import json
import re
import shutil
from pathlib import Path

import board as B

CSS = """
body{font-family:"Hiragino Kaku Gothic ProN","Noto Sans JP",sans-serif;background:#efefef;color:#111;margin:0}
header{background:#222;color:#fff;padding:10px 16px}header h1{font-size:18px;margin:0}
main{max-width:900px;margin:0 auto;padding:12px}
.board,.thread,.canon,.queue{background:#fff;border:1px solid #ccc;border-radius:6px;padding:12px 16px;margin:12px 0}
.board h2{margin:4px 0}.slug{color:#666;font-size:12px}
.thread-list{list-style:none;padding:0}.thread-list li{padding:4px 0;border-bottom:1px dotted #ddd}
.count{color:#666;font-size:12px}
.post{border-top:1px solid #e3e3e3;padding:8px 0}
.post .head{font-size:13px}.num{font-weight:bold}
.name{color:#008000;font-weight:bold}.id{color:#666;font-family:monospace}
.badge{display:inline-block;font-size:11px;padding:0 6px;border-radius:8px;background:#eef;border:1px solid #ccd;margin-left:4px}
.badge.inferred{background:#fff3cd;border-color:#e6c87a}
.badge.draft{background:#f0f0f0;color:#555}
.badge.retracted,.badge.archived,.badge.superseded{background:#f8d7da;border-color:#e0a3ab;color:#842029}
.badge.canon{background:#d1e7dd;border-color:#a3cfbb}
.post.muted{opacity:.45}
.body{word-break:break-word;margin:6px 0 6px 18px;line-height:1.6}
.body h3,.body h4,.body h5{margin:.8em 0 .3em}
.body code{background:#f4f4f4;padding:0 4px;border-radius:3px}
.body pre{background:#f4f4f4;padding:8px;border-radius:4px;overflow-x:auto}
.body img{max-width:min(480px,100%);border-radius:6px;cursor:zoom-in;display:block;margin:6px 0}
.body img.zoom{max-width:100%;cursor:zoom-out}
.body table{border-collapse:collapse;margin:8px 0;display:block;overflow-x:auto}
.body th,.body td{border:1px solid #ccc;padding:4px 8px;text-align:left}
.body th{background:#f4f4f4}
a.anchor{color:#00c;text-decoration:none}
.artifact{display:inline-block;border:1px solid #bbb;border-radius:6px;padding:6px 10px;margin:4px 0;background:#fafafa}
details{margin:8px 0}summary{cursor:pointer;color:#444}
.hidden{display:none}
.searchbox{background:#fff;border:1px solid #ccc;border-radius:6px;padding:12px 16px;margin:12px 0}
.searchbox input{width:100%;padding:10px;box-sizing:border-box;border:1px solid #bbb;border-radius:6px;font-size:16px}
.mode button{padding:4px 12px;border:1px solid #bbb;background:#f4f4f4;border-radius:12px;cursor:pointer;margin:8px 4px 0 0}
.mode button.on{background:#222;color:#fff}
.result{border-top:1px solid #e3e3e3;padding:8px 0}.result .snippet{color:#444;font-size:13px}
.theme-card{display:block;text-decoration:none;color:#111}
.theme-card:hover{border-color:#888}
.back{font-size:13px}
#filter{width:100%;padding:8px;box-sizing:border-box;border:1px solid #bbb;border-radius:6px}
footer{color:#888;font-size:12px;text-align:center;padding:16px}

body.dark{background:#16181d;color:#e6e6e6}
body.dark header{background:#000}
body.dark .board,body.dark .thread,body.dark .canon,body.dark .queue,body.dark .searchbox{background:#1f2229;border-color:#3a3f4a}
body.dark .theme-card{color:#e6e6e6}body.dark .theme-card:hover{border-color:#888}
body.dark .slug,body.dark .count,body.dark .id{color:#9aa0aa}
body.dark .post{border-top-color:#333842}
body.dark .name{color:#7ee787}
body.dark .badge{background:#2a2f3a;border-color:#454c5c;color:#cfd6e4}
body.dark .badge.inferred{background:#4a3d14;border-color:#8a7326;color:#f0d98c}
body.dark .badge.draft{background:#2a2f3a;color:#9aa0aa}
body.dark .badge.retracted,body.dark .badge.archived,body.dark .badge.superseded{background:#4a1f24;border-color:#7a343d;color:#f3b8bf}
body.dark .badge.canon{background:#173d2c;border-color:#2c6b4c;color:#a7e8c5}
body.dark .body code,body.dark .body pre{background:#2a2f3a}
body.dark .body th{background:#2a2f3a}body.dark .body th,body.dark .body td{border-color:#3a4152}
body.dark a{color:#7ab8ff}body.dark a.anchor{color:#7ab8ff}
body.dark .artifact{background:#262b34;border-color:#454c5c}
body.dark .searchbox input,body.dark #filter{background:#16181d;color:#e6e6e6;border-color:#454c5c}
body.dark .mode button{background:#2a2f3a;color:#e6e6e6;border-color:#454c5c}
body.dark .mode button.on{background:#e6e6e6;color:#16181d}
body.dark .result{border-top-color:#333842}body.dark .result .snippet{color:#b8bec9}
body.dark .thread-list li{border-bottom-color:#333842}
body.dark summary{color:#b8bec9}
#theme-toggle{float:right;background:none;border:1px solid #666;color:#fff;border-radius:12px;padding:2px 10px;cursor:pointer}
"""


def esc(s):
    return html.escape(str(s if s is not None else ""))


def fmt_time(iso):
    """ISO時刻を表示用 yyyy/mm/dd hh:MM:ss に。解釈できなければそのまま。"""
    if not iso:
        return ""
    try:
        from datetime import datetime
        return datetime.fromisoformat(str(iso)).strftime("%Y/%m/%d %H:%M:%S")
    except ValueError:
        return str(iso)


class Renderer:
    def __init__(self, root, out):
        self.root = Path(root)
        self.out = Path(out)
        self.posts = list(B.iter_posts(root))
        self.by_id = {p["id"]: p for p in self.posts}
        # スレッド内レス番号
        self.resnum = {}
        by_thread = {}
        for p in self.posts:
            by_thread.setdefault((p.get("theme"), p.get("thread")), []).append(p)
        for key, ps in by_thread.items():
            for i, p in enumerate(sorted(ps, key=lambda x: x.get("created_at") or ""), 1):
                self.resnum[p["id"]] = i

    def asset(self, src):
        """ローカル画像/成果物を out/assets へコピーして相対パスを返す。"""
        src = Path(src)
        if not src.exists():
            return None
        h = hashlib.sha256(src.read_bytes()).hexdigest()[:12]
        dest = self.out / "assets" / f"{h}-{src.name}"
        dest.parent.mkdir(parents=True, exist_ok=True)
        if not dest.exists():
            shutil.copyfile(src, dest)
        return f"assets/{dest.name}"

    def md(self, text, theme=None, thread=None):
        """最小Markdown: コードブロック/インライン、太字、見出し、箇条書き、
        リンク、画像、アンカー。それ以外はエスケープして素通し。"""
        blocks = re.split(r"```(\w*)\n(.*?)```", text or "", flags=re.S)
        out = []
        for i, chunk in enumerate(blocks):
            if i % 3 == 2:
                out.append(f"<pre>{esc(chunk)}</pre>")
            elif i % 3 == 0:
                out.append(self._md_inline(chunk, theme, thread))
        return "".join(out)

    def _md_inline(self, text, theme, thread):
        lines = []
        previous_was_heading = False
        src = text.splitlines()
        i = 0
        while i < len(src):
            line = src[i]
            # GFMテーブル: ヘッダ行 + 区切り行 (|---|---|)
            if "|" in line and i + 1 < len(src) and re.fullmatch(
                    r"\|?[\s:|-]+\|?", src[i + 1]) and "-" in src[i + 1]:
                def cells(row):
                    row = row.strip()
                    if row.startswith("|"):
                        row = row[1:]
                    if row.endswith("|"):
                        row = row[:-1]
                    return [c.strip() for c in row.split("|")]
                head = cells(line)
                rows = []
                i += 2
                while i < len(src) and "|" in src[i] and src[i].strip():
                    rows.append(cells(src[i]))
                    i += 1
                def cell_html(c):
                    c = esc(c)
                    c = re.sub(r"`([^`]+)`", r"<code>\1</code>", c)
                    c = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", c)
                    return c
                th = "".join(f"<th>{cell_html(c)}</th>" for c in head)
                trs = "".join(
                    "<tr>" + "".join(f"<td>{cell_html(c)}</td>" for c in r) + "</tr>"
                    for r in rows)
                lines.append(f"<table><thead><tr>{th}</tr></thead>"
                             f"<tbody>{trs}</tbody></table>")
                previous_was_heading = False
                continue
            i += 1
            s = esc(line)
            # 画像 ![alt](path)
            def img_repl(m):
                alt, src = m.group(1), html.unescape(m.group(2))
                if src.startswith(("http://", "https://")):
                    url = src
                else:
                    cand = [self.root / src]
                    if theme:
                        cand += [B.theme_dir(self.root, theme) / src,
                                 B.theme_dir(self.root, theme) / "artifacts" / Path(src).name]
                    url = next((self.asset(c) for c in cand if c.exists()), None)
                    if url is None:
                        return f'<span class="artifact">画像なし: {esc(src)}</span>'
                return (f'<img src="{esc(url)}" alt="{alt}" loading="lazy" '
                        f'onclick="this.classList.toggle(\'zoom\')">')
            s = re.sub(r"!\[([^\]]*)\]\(([^)]+)\)", img_repl, s)
            # リンク [text](url) — PDF等はカード風に
            def link_repl(m):
                label, url = m.group(1), html.unescape(m.group(2))
                if url.lower().endswith((".pdf", ".zip", ".typ", ".yaml", ".py", ".rs")) \
                        and not url.startswith(("http://", "https://")):
                    cand = [self.root / url]
                    if theme:
                        cand += [B.theme_dir(self.root, theme) / url,
                                 B.theme_dir(self.root, theme) / "artifacts" / Path(url).name]
                    copied = next((self.asset(c) for c in cand if c.exists()), None)
                    if copied:
                        return f'<a class="artifact" href="{esc(copied)}">📎 {label}</a>'
                    return f'<span class="artifact">📎 {label} (ファイルなし)</span>'
                if url.startswith(("http://", "https://", "#")):
                    return f'<a href="{esc(url)}">{label}</a>'
                return label
            s = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", link_repl, s)
            s = re.sub(r"`([^`]+)`", r"<code>\1</code>", s)
            s = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", s)
            # アンカー >>番号 / >>投稿ID(短縮可)
            def anchor_repl(m):
                ref = m.group(1)
                if ref.isdigit() and thread:
                    return f'<a class="anchor" href="#{esc(theme)}-{esc(thread)}-{ref}">&gt;&gt;{ref}</a>'
                hits = [p for p in self.posts if p["id"].startswith(ref)]
                if len(hits) == 1:
                    p = hits[0]
                    n = self.resnum.get(p["id"], 0)
                    return (f'<a class="anchor" href="#{esc(p.get("theme"))}-'
                            f'{esc(p.get("thread") or p.get("layer"))}-{n}">'
                            f'&gt;&gt;{esc(ref)}</a>')
                return f"&gt;&gt;{esc(ref)}"
            s = re.sub(r"&gt;&gt;([0-9a-fA-F-]{1,36})", anchor_repl, s)
            if line.startswith("### "):
                lines.append(f"<h5>{s[4:]}</h5>")
                previous_was_heading = True
            elif line.startswith("## "):
                lines.append(f"<h4>{s[3:]}</h4>")
                previous_was_heading = True
            elif line.startswith("# "):
                lines.append(f"<h3>{s[2:]}</h3>")
                previous_was_heading = True
            elif line.lstrip().startswith(("- ", "* ")):
                lines.append(f"<div>・{s.lstrip()[2:]}</div>")
                previous_was_heading = False
            elif line == "":
                if not previous_was_heading:
                    lines.append("<br>")
                previous_was_heading = False
            else:
                lines.append(s + "<br>")
                previous_was_heading = False
        return "".join(lines)

    def badges(self, p):
        out = []
        for key in ("epistemic", "status", "kind", "layer"):
            v = p.get(key)
            if v:
                out.append(f'<span class="badge {esc(v)}">{esc(v)}</span>')
        return "".join(out)

    def post_html(self, p):
        n = self.resnum.get(p["id"], 0)
        anchor = f"{p.get('theme')}-{p.get('thread') or p.get('layer')}-{n}"
        muted = p.get("status") in ("retracted", "archived", "superseded", "cold", "purged") \
            or p.get("epistemic") == "inferred"
        name = p.get("handle") or p.get("author") or "名無し"
        if p.get("sensitivity") == "private":
            body = "<i>(private: 本文非表示)</i>"
        elif p.get("status") in ("retracted", "purged"):
            body = "<i>あぼーん (取り消し済み)</i>"
        else:
            body = self.md(p["_body"], p.get("theme"), p.get("thread"))
        return f"""
<div class="post{' muted' if muted else ''}" id="{esc(anchor)}">
  <div class="head"><span class="num">{n}</span>
    名前：<span class="name">{esc(name)}</span>
    <span class="id">ID:{esc(p['id'][:8])}</span>
    <span class="count">{esc(fmt_time(p.get('created_at')))}</span>{self.badges(p)}</div>
  <div class="body">{body}</div>
</div>"""

    def search_index(self):
        idx = []
        for t in B.list_themes(self.root):
            slug = t["slug"]
            canon = B.theme_dir(self.root, slug) / "canon.md"
            _, cbody = B.read_doc(canon) if canon.exists() else ({}, "")
            if cbody.strip():
                idx.append({"kind": "正本", "theme": slug, "title": t.get("title") or slug,
                            "text": cbody, "href": f"#board-{slug}"})
            for th in B.list_threads(self.root, slug):
                idx.append({"kind": "スレ", "theme": slug,
                            "title": th.get("title") or th["slug"], "text": th["slug"],
                            "href": f"#thread-{slug}-{th['slug']}"})
        for p in self.posts:
            if p.get("sensitivity") == "private" or p.get("status") in ("retracted", "purged"):
                continue
            n = self.resnum.get(p["id"], 0)
            idx.append({"kind": "レス", "theme": p.get("theme"),
                        "title": f"{p.get('thread') or p.get('layer')} >>{n} {p.get('handle') or p.get('author') or ''}",
                        "text": p["_body"],
                        "href": f"#{p.get('theme')}-{p.get('thread') or p.get('layer')}-{n}"})
        return idx

    def render(self):
        self.out.mkdir(parents=True, exist_ok=True)
        themes = B.list_themes(self.root)
        parts = [f"""<!DOCTYPE html>
<html lang="ja"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>llm-board</title><style>{CSS}</style></head><body>
<header><button id="theme-toggle" onclick="toggleTheme()">dark</button><h1><a href="#" style="color:#fff;text-decoration:none">llm-board</a></h1></header><main>
<div id="top">
<div class="searchbox">
<input id="q" type="search" placeholder="スレ・レスを検索">
<div class="mode">
<button id="m-exact" class="on" onclick="setMode('exact')">一致検索</button>
<button id="m-fuzzy" onclick="setMode('fuzzy')">曖昧検索</button>
<span class="count" id="hits"></span>
</div>
<div id="results"></div>
</div>
"""]
        for t in themes:
            slug = t["slug"]
            npost = len([p for p in self.posts if p.get("theme") == slug])
            nth = len(B.list_threads(self.root, slug))
            parts.append(f'<a class="board theme-card" href="#board-{esc(slug)}">'
                         f'<h2>{esc(t.get("title") or slug)}</h2>'
                         f'<div class="slug">板: {esc(slug)} / {esc(t.get("status"))} / '
                         f'スレ{nth} / レス{npost}</div></a>')
        if not themes:
            parts.append('<div class="board">(テーマなし)</div>')
        parts.append("</div>")
        for t in themes:
            slug = t["slug"]
            parts.append(f'<section class="board hidden" id="board-{esc(slug)}">'
                         f'<div class="back"><a href="#">← トップ</a></div>'
                         f'<h2>{esc(t.get("title") or slug)}</h2>'
                         f'<div class="slug">板: {esc(slug)} / {esc(t.get("status"))}</div>')
            canon = B.theme_dir(self.root, slug) / "canon.md"
            _, cbody = B.read_doc(canon) if canon.exists() else ({}, "")
            parts.append('<div class="canon"><h3>正本 <span class="badge canon">canon</span></h3>')
            shown = False
            if cbody.strip():
                for line in cbody.splitlines():
                    if "[claim:" in line:
                        shown = True
                        line = re.sub(r"\[claim:[0-9a-f-]{36}\]\s*", "", line)
                        line = re.sub(r"根拠:\s*\[post:([0-9a-f-]{36})\]",
                                      lambda m: f'根拠: >>{m.group(1)[:13]}', line)
                        parts.append(f"<div>{self.md(line, slug)}</div>")
            if not shown:
                parts.append("<div>(正本は空)</div>")
            parts.append("</div>")
            props = B.pending_proposals(self.root, slug)
            if props:
                parts.append('<div class="queue"><h3>昇格キュー</h3>')
                for p in props:
                    parts.append(f"<div>{esc(p['id'][:13])}: "
                                 f"{esc(p['_body'].strip().splitlines()[0][:100])}</div>")
                parts.append("</div>")
            threads = B.list_threads(self.root, slug)
            parts.append('<ul class="thread-list">')
            for th in threads:
                n = len([p for p in self.posts
                         if p.get("theme") == slug and p.get("thread") == th["slug"]])
                parts.append(f'<li><a href="#thread-{esc(slug)}-{esc(th["slug"])}">'
                             f'{esc(th.get("title") or th["slug"])}</a> '
                             f'<span class="count">({n}) {esc(th.get("status"))} '
                             f'part {esc(th.get("part", 1))}</span></li>')
            if not threads:
                parts.append('<li class="count">(スレッドなし)</li>')
            parts.append("</ul>")
            for th in threads:
                ps = sorted([p for p in self.posts
                             if p.get("theme") == slug and p.get("thread") == th["slug"]],
                            key=lambda x: x.get("created_at") or "")
                parts.append(f'<div class="thread hidden" id="thread-{esc(slug)}-{esc(th["slug"])}">'
                             f'<div class="back"><a href="#board-{esc(slug)}">← 板へ</a></div>'
                             f'<h3>{esc(th.get("title") or th["slug"])}</h3>')
                if not ps:
                    parts.append('<div class="count">(投稿なし)</div>')
                for p in ps:
                    parts.append(self.post_html(p))
                parts.append("</div>")
            eph = sorted([p for p in self.posts
                          if p.get("theme") == slug and p.get("layer") == "ephemeral"],
                         key=lambda x: x.get("created_at") or "")
            if eph:
                parts.append(f"<details><summary>揮発 ({len(eph)}件)</summary>")
                for p in eph:
                    parts.append(self.post_html(p))
                parts.append("</details>")
            parts.append("</section>")
        idx = json.dumps(self.search_index(), ensure_ascii=False).replace("</", "<\\/")
        parts.append(f"""</main><footer>生成: {esc(B.now_iso())} / 読み取り専用</footer>
<script>
const INDEX={idx};
let mode='exact';
function setMode(m){{mode=m;
 document.getElementById('m-exact').classList.toggle('on',m==='exact');
 document.getElementById('m-fuzzy').classList.toggle('on',m==='fuzzy');search();}}
function bigrams(s){{s=s.toLowerCase().replace(/\\s+/g,'');const r=new Set();
 for(let i=0;i<s.length-1;i++)r.add(s.slice(i,i+2));return r;}}
function esc(s){{return s.replace(/[&<"]/g,c=>({{'&':'&amp;','<':'&lt;','"':'&quot;'}}[c]));}}
function search(){{
 const q=document.getElementById('q').value.trim();
 const box=document.getElementById('results'),hits=document.getElementById('hits');
 if(!q){{box.innerHTML='';hits.textContent='';return;}}
 let res=[];
 if(mode==='exact'){{
  const terms=q.toLowerCase().split(/\\s+/);
  res=INDEX.filter(e=>terms.every(t=>(e.title+' '+e.text).toLowerCase().includes(t)))
           .map(e=>({{e,score:1}}));
 }}else{{
  const qb=bigrams(q);
  res=INDEX.map(e=>{{const eb=bigrams(e.title+' '+e.text);
    let inter=0;qb.forEach(b=>{{if(eb.has(b))inter++;}});
    return {{e,score:qb.size?inter/qb.size:0}};}})
   .filter(r=>r.score>=0.3).sort((a,b)=>b.score-a.score).slice(0,50);
 }}
 hits.textContent=res.length+'件';
 box.innerHTML=res.map(({{e,score}})=>{{
  const i=e.text.toLowerCase().indexOf(q.toLowerCase().split(/\\s+/)[0]);
  const snip=i>=0?e.text.slice(Math.max(0,i-40),i+80):e.text.slice(0,120);
  return `<div class="result"><span class="badge">${{esc(e.kind)}}</span> `+
   `<a href="${{esc(e.href)}}">${{esc(e.theme)}} / ${{esc(e.title)}}</a>`+
   (mode==='fuzzy'?` <span class="count">${{Math.round(score*100)}}%</span>`:'')+
   `<div class="snippet">${{esc(snip)}}</div></div>`;}}).join('');
}}
document.getElementById('q').addEventListener('input',search);
function route(){{
 const h=location.hash.slice(1);
 const top=document.getElementById('top');
 document.querySelectorAll('section.board,.thread').forEach(e=>e.classList.add('hidden'));
 if(!h){{top.classList.remove('hidden');return;}}
 top.classList.add('hidden');
 const el=document.getElementById(h);
 if(el){{
  if(el.classList.contains('thread')){{
   el.closest('section.board').classList.remove('hidden');
   el.classList.remove('hidden');
  }}else if(el.classList.contains('post')){{
   el.closest('section.board').classList.remove('hidden');
   const th=el.closest('.thread');if(th)th.classList.remove('hidden');
   const det=el.closest('details');if(det)det.open=true;
  }}else el.classList.remove('hidden');
  el.scrollIntoView();
 }}else top.classList.remove('hidden');
}}
addEventListener('hashchange',route);route();
function applyTheme(t){{document.body.classList.toggle('dark',t==='dark');
 document.getElementById('theme-toggle').textContent=t==='dark'?'light':'dark';}}
function toggleTheme(){{const t=document.body.classList.contains('dark')?'light':'dark';
 localStorage.setItem('board-theme',t);applyTheme(t);}}
applyTheme(localStorage.getItem('board-theme')||
 (matchMedia('(prefers-color-scheme: dark)').matches?'dark':'light'));
</script></body></html>""")
        dest = self.out / "index.html"
        dest.write_text("\n".join(parts), encoding="utf-8")
        return dest


def render(root, out):
    return Renderer(root, out).render()
