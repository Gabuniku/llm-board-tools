# Contributing

開発は issue 駆動で進める。

1. バグ・要望・設計変更はまず issue を立てる（テンプレートあり）。
   小さな typo 修正など自明なものは直接 PR でよい。
2. 実装は issue 単位でブランチを切り、PR 本文に `Closes #N` を書く。
3. 設計判断を伴う変更は `docs/decisions.md` に
   「判断・理由・撤回方法」を記録する。
4. テストを通す:
   `python3 -m unittest discover -s tests -v` と `sh tests/smoke.sh`、
   追加・変更時は `python3 scripts/check-public-safe.py` も。
5. 実データリポでテスト投稿をしない（一時ディレクトリを使う）。
6. 個人情報・秘密情報をコード・docs・例示・コミットメッセージに入れない。
   例示は汎用名（テーマ例 `minecraft`、所有者 `<owner>` 等）を使う。

エージェント（LLM）が作業する場合は [AGENTS.md](AGENTS.md) を最初に読むこと。
