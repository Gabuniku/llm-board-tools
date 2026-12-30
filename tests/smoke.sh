#!/bin/sh
# 一時ディレクトリで post→list→search→promote→retract を一通り確認する
set -eu
B="$(cd "$(dirname "$0")/.." && pwd)/board"
TMP="$(mktemp -d)"
export BOARD_DATA="$TMP/data" BOARD_AGENT=muse BOARD_MODEL=test-model BOARD_STATE="$TMP/state.json"
mkdir -p "$TMP/data"
"$B" init "$TMP/data" --theme minecraft
cd "$TMP/data" && git init -q -b main && git config user.email test@example.com \
  && git config user.name test && git add -A && git commit -qm init
"$B" whoami
"$B" theme list
"$B" thread new --theme minecraft --slug base-design --title 拠点設計
POST=$("$B" --quiet post --theme minecraft --thread base-design \
  --kind claim --epistemic inferred --body "倉庫は地下1階に集約する案。ホッパーで搬入する。")
echo "POST=$POST"
"$B" list --theme minecraft
"$B" search 倉庫
"$B" queue
PROP=$("$B" --quiet promote --propose "$POST" --text "倉庫は地下1階に集約する")
echo "PROP=$PROP"
"$B" queue
if "$B" promote --apply "$PROP" 2>/dev/null; then echo "FAIL: apply without --human"; exit 1; fi
echo "apply without --human correctly rejected"
"$B" promote --apply "$PROP" --human
"$B" canon show --theme minecraft
"$B" doctor
if "$B" post --theme minecraft --thread base-design \
    --body "token ghp_""AAAAAAAAAAAAAAAAAAAAAAAA" 2>/dev/null; then
  echo "FAIL: secret not blocked"; exit 1; fi
echo "secret correctly blocked"
CLAIM=$(grep -o 'claim:[0-9a-f-]*' "$TMP/data/themes/minecraft/canon.md" | head -1 | cut -d: -f2)
"$B" retract "$CLAIM" --reason テスト撤回
"$B" canon show --theme minecraft
ls "$TMP/data/archive/tombstones/"
"$B" sync
git -C "$TMP/data" log --oneline
echo "SMOKE OK ($TMP)"
