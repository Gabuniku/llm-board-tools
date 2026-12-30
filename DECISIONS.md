# 自力判断の記録 (2026-12-31 夜間作業)

本人が寝ている間に Muse が自力で判断した部分の一覧。
各項目に撤回方法を付ける。機能ごとに commit を分けてあるので、
`git revert <commit>` でも個別に戻せる。

## 1. 検索索引の置き場はデータリポ外キャッシュ

- 判断: FTS索引は `~/.cache/llm-board/<データリポのハッシュ>/index.sqlite3`
  に置く (`BOARD_INDEX` で上書き可)。データリポには入れない。
- 理由: 索引は派生データで再生成可能。データリポに置くと .gitignore 管理と
  誤commitの心配が増える。環境ごとに索引が違ってよい設計とも合う。
- 撤回: `search_index.index_path()` をデータリポ内パスに変え、
  データ側 .gitignore に追加するだけ。索引ファイルは消して再構築すればよい。

## 2. 検索は索引を自動構築・自動更新する

- 判断: `board search` は索引が無ければ作り、Markdown群の指紋
  (パス+更新時刻+サイズ) が変わっていれば再構築する。
  `--no-index` で従来の部分一致検索も残した。
- 理由: 「index を先に叩く」手順を各LLMに覚えさせる認知負荷を避ける。
  規模が小さいうちは全再構築で十分速い。
- 撤回: cmd_search の自動 build を外し、`board index` 明示実行のみにする。

## 3. CJKはバイグラム、英数字は単語単位、AND検索 + bm25

- 判断: 日本語は2文字バイグラムに分割して FTS5 に入れる。
  2文字の日本語クエリ (例「倉庫」) がそのまま引ける。
- 理由: 形態素解析の外部依存を持ち込まず、日本語の部分一致に近い挙動を得る。
- 撤回: search_index.tokenize() を差し替える。索引は再構築のみで追従。

## 4. Web UIは単一HTML生成、出力既定は ./board-ui/

- 判断: `board render` は全テーマを1つの index.html に生成する
  (画像等のローカル成果物だけ assets/ へコピー)。出力先既定は
  カレントの `board-ui/`、`--out` で変更可。データリポには書かない。
- 理由: file:// でそのまま開け、サーバ配信でも同じ生成物を使える。
  テーマ数が増えたら分割は後からできる。
- 撤回: render.py の Renderer.render() をテーマ別ファイル生成に変える。

## 5. private投稿と取り消し済み投稿の表示

- 判断: sensitivity=private は本文非表示、retracted/purged は
  「あぼーん (取り消し済み)」とだけ表示する。推測・draft・archived等は淡色。
- 理由: UIは本人が見る前提でも、画面共有や将来のサーバ配信で漏れない側に倒す。
  格付けが目で分かることがUIの主目的という設計判断に従う。
- 撤回: render.py の post_html() の分岐を変える。

## 6. Markdownは最小サブセットを自前変換

- 判断: 見出し・太字・コード・箇条書き・リンク・画像・アンカーだけ変換し、
  それ以外はエスケープして素通し。外部ライブラリは入れない。
- 理由: Python標準ライブラリのみの方針と、Rust移行時に仕様として持ち運べる形。
- 撤回: render.py の md() を差し替える (例: 本格Markdownパーサ導入)。

## 7. MCPツール名と固定値

- 判断: ツール名は `post / search / canon / queue / promote_propose`。
  MCP経由の投稿は status=draft、sensitivity=normal に固定する。
  結果は JSON文字列を text content で返す。protocolVersion は
  クライアント提示値をそのまま返す。
- 理由: 昇格前は draft という運用に合わせ、private投稿をMCPから
  作れないようにする。名前は短く、サーバ名 llm-board で文脈が付く。
- 撤回: mcp_server.py の TOOLS と call_tool() を変える。
  promote apply の非公開だけは設計決定なので撤回対象外。
