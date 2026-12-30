"""CJKバイグラム FTS 索引 (sqlite3 標準ライブラリのみ)。

索引は派生データ。正本は Markdown で、索引はいつでも削除・再構築できる。
既定の置き場はデータリポ外のキャッシュ (~/.cache/llm-board/) で、
git には入れない。BOARD_INDEX で上書き可。

トークン化:
- CJK 文字列はバイグラム (2文字) に分割する。1文字だけの場合はそのまま。
- それ以外 (英数字等) は単語単位で小文字化する。
検索はトークンの AND。ランキングは FTS5 の bm25。
"""
import hashlib
import os
import re
import sqlite3
from pathlib import Path

import board as B

CJK = re.compile(r"[぀-ヿ㐀-䶿一-鿿豈-﫿]")
WORD = re.compile(r"[A-Za-z0-9_]+")


def tokenize(text):
    tokens = []
    i = 0
    text = text or ""
    while i < len(text):
        if CJK.match(text[i]):
            j = i
            while j < len(text) and CJK.match(text[j]):
                j += 1
            run = text[i:j]
            if len(run) == 1:
                tokens.append(run)
            else:
                tokens.extend(run[k:k + 2] for k in range(len(run) - 1))
            i = j
        else:
            m = WORD.match(text, i)
            if m:
                tokens.append(m.group(0).lower())
                i = m.end()
            else:
                i += 1
    return tokens


def index_path(root):
    if os.environ.get("BOARD_INDEX"):
        return Path(os.environ["BOARD_INDEX"]).expanduser()
    key = hashlib.sha256(str(Path(root).resolve()).encode()).hexdigest()[:16]
    base = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
    return base / "llm-board" / key / "index.sqlite3"


def _docs(root):
    """索引対象ドキュメントを列挙する (正本の主張行 + 全投稿)。
    既定フィルタは検索時に適用するので、索引自体は全部入れる。"""
    for t in B.list_themes(root):
        canon = B.theme_dir(root, t["slug"]) / "canon.md"
        if canon.exists():
            _, body = B.read_doc(canon)
            for n, line in enumerate(body.splitlines()):
                if "[claim:" in line:
                    cid = re.search(r"\[claim:([0-9a-f-]{36})\]", line)
                    yield {
                        "doc_id": f"canon:{t['slug']}:{cid.group(1) if cid else n}",
                        "theme": t["slug"], "thread": None, "layer": "canon",
                        "status": "active", "author": None, "kind": "claim",
                        "epistemic": "decided", "created_at": None,
                        "path": str(canon.relative_to(root)), "body": line.strip(),
                    }
    for p in B.iter_posts(root):
        yield {
            "doc_id": p["id"], "theme": p.get("theme"),
            "thread": p.get("thread"), "layer": p.get("layer"),
            "status": p.get("status"), "author": p.get("author"),
            "kind": p.get("kind"), "epistemic": p.get("epistemic"),
            "created_at": p.get("created_at"),
            "path": str(Path(p["_path"]).relative_to(root)), "body": p["_body"],
        }


def _fingerprint(root):
    h = hashlib.sha256()
    for p in sorted(Path(root).rglob("*.md")):
        if ".git" in p.parts:
            continue
        st = p.stat()
        h.update(f"{p.relative_to(root)}:{st.st_mtime_ns}:{st.st_size}\n".encode())
    return h.hexdigest()


def build(root, force=False):
    path = index_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    fp = _fingerprint(root)
    con = sqlite3.connect(path)
    try:
        con.execute("CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT)")
        row = con.execute("SELECT v FROM meta WHERE k='fingerprint'").fetchone()
        if row and row[0] == fp and not force:
            n = con.execute("SELECT COUNT(*) FROM docs").fetchone()[0]
            return path, n, False
        con.executescript("""
            DROP TABLE IF EXISTS docs;
            DROP TABLE IF EXISTS fts;
            CREATE TABLE docs (
                doc_id TEXT PRIMARY KEY, theme TEXT, thread TEXT, layer TEXT,
                status TEXT, author TEXT, kind TEXT, epistemic TEXT,
                created_at TEXT, path TEXT, body TEXT);
            CREATE VIRTUAL TABLE fts USING fts5(doc_id UNINDEXED, tokens);
        """)
        n = 0
        for d in _docs(root):
            con.execute(
                "INSERT OR REPLACE INTO docs VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (d["doc_id"], d["theme"], d["thread"], d["layer"], d["status"],
                 d["author"], d["kind"], d["epistemic"], d["created_at"],
                 d["path"], d["body"]))
            con.execute("INSERT INTO fts VALUES (?,?)",
                        (d["doc_id"], " ".join(tokenize(d["body"]))))
            n += 1
        con.execute("INSERT OR REPLACE INTO meta VALUES ('fingerprint',?)", (fp,))
        con.execute("INSERT OR REPLACE INTO meta VALUES ('schema',?)", (str(B.SCHEMA),))
        con.commit()
        return path, n, True
    finally:
        con.close()


def search(root, query, theme=None, include_all=False, limit=50):
    """[(doc dict, snippet)] を bm25 順で返す。索引が古ければ自動再構築。"""
    build(root)
    tokens = tokenize(query)
    if not tokens:
        return []
    match = " AND ".join('"' + t.replace('"', "") + '"' for t in tokens)
    con = sqlite3.connect(index_path(root))
    con.row_factory = sqlite3.Row
    try:
        sql = """
            SELECT d.*, bm25(fts) AS score
            FROM fts JOIN docs d ON d.doc_id = fts.doc_id
            WHERE fts MATCH ?
        """
        params = [match]
        if theme:
            sql += " AND d.theme = ?"
            params.append(theme)
        if not include_all:
            # 既定: 正本 + activeスレッドの draft/active のみ
            sql += """ AND (d.layer = 'canon'
                        OR (d.layer = 'thread' AND d.status IN ('draft','active')))"""
        sql += " ORDER BY score LIMIT ?"
        params.append(limit)
        rows = [dict(r) for r in con.execute(sql, params)]
    finally:
        con.close()
    for r in rows:
        r["snippet"] = _snippet(r["body"], query)
    return rows


def _snippet(body, query, width=90):
    body = " ".join((body or "").split())
    pos = body.lower().find(query.lower())
    if pos == -1:
        # バイグラム検索で当たった場合は先頭付近を出す
        return body[:width] + ("…" if len(body) > width else "")
    start = max(0, pos - width // 3)
    end = min(len(body), pos + width)
    return ("…" if start else "") + body[start:end] + ("…" if end < len(body) else "")
