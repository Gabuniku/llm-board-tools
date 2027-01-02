#!/usr/bin/env python3
"""board CLI の単体テスト (一時ディレクトリのみ使用、実データは触らない)。
実行: python3 -m unittest discover -s tests -v
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BOARD = ROOT / "board"


class BoardTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        tmp = Path(self.tmp.name)
        self.data = tmp / "data"
        self.env = dict(os.environ,
                        BOARD_DATA=str(self.data), BOARD_AGENT="muse",
                        BOARD_MODEL="test-model", BOARD_STATE=str(tmp / "state.json"),
                        BOARD_INDEX=str(tmp / "index.sqlite3"))
        self.run_board("init", str(self.data), "--theme", "minecraft")
        self.run_board("thread", "new", "--theme", "minecraft",
                       "--slug", "base-design", "--title", "拠点設計")

    def tearDown(self):
        self.tmp.cleanup()

    def run_board(self, *args, check=True, stdin=None):
        r = subprocess.run([str(BOARD), "--quiet", *args], env=self.env,
                           capture_output=True, text=True, input=stdin)
        if check and r.returncode != 0:
            self.fail(f"board {args} failed: {r.stdout} {r.stderr}")
        return r

    def post(self, body, **kw):
        args = ["post", "--theme", "minecraft",
                "--thread", "base-design", "--body", body]
        for k, v in kw.items():
            args += [f"--{k.replace('_', '-')}", v]
        return self.run_board(*args).stdout.strip()

    def test_search_bigram_and_default_filter(self):
        self.post("倉庫は地下1階に集約する案", kind="claim")
        self.run_board("post", "--theme", "minecraft",
                       "--layer", "ephemeral", "--body", "倉庫の雑談メモ")
        out = self.run_board("search", "倉庫").stdout
        self.assertIn("地下1階", out)
        self.assertNotIn("雑談メモ", out)  # 揮発は既定除外
        out_all = self.run_board("search", "倉庫", "--all").stdout
        self.assertIn("雑談メモ", out_all)
        # 2文字バイグラム + AND
        self.assertIn("地下1階", self.run_board("search", "倉庫 地下").stdout)
        self.assertIn("ヒットなし", self.run_board("search", "存在しない語句").stdout)

    def test_render_anchors_badges_private(self):
        p1 = self.post("### 見出し\n\n倉庫は地下に集約する\n二行目\n\n次の段落",
                       kind="claim", epistemic="inferred")
        self.post(f">>{p1[:8]} 賛成。>>1 の案で進める", kind="note")
        self.run_board("post", "--theme", "minecraft",
                       "--thread", "base-design", "--body", "秘密のメモ本文",
                       "--sensitivity", "private")
        out = Path(self.tmp.name) / "ui"
        self.run_board("render", "--out", str(out))
        html = (out / "index.html").read_text(encoding="utf-8")
        self.assertIn("拠点設計", html)
        self.assertIn('class="badge inferred"', html)
        self.assertIn('href="#minecraft-base-design-1"', html)
        self.assertNotIn("秘密のメモ本文", html)
        self.assertIn("private: 本文非表示", html)
        self.assertIn("<h5>見出し</h5>倉庫は地下に集約する<br>二行目<br><br>次の段落<br>", html)
        self.assertNotIn("<br>\n", html)
        self.assertNotIn("white-space:pre-wrap", html)

    def test_mcp_tools_and_no_apply(self):
        reqs = [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize",
             "params": {"protocolVersion": "2024-11-05"}},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
            {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
             "params": {"name": "post", "arguments": {
                 "theme": "minecraft", "thread": "base-design",
                 "kind": "claim", "body": "MCP経由の投稿テスト"}}},
            {"jsonrpc": "2.0", "id": 4, "method": "tools/call",
             "params": {"name": "search", "arguments": {"query": "MCP経由"}}},
            {"jsonrpc": "2.0", "id": 5, "method": "tools/call",
             "params": {"name": "promote_apply", "arguments": {}}},
        ]
        stdin = "\n".join(json.dumps(r) for r in reqs) + "\n"
        r = self.run_board("mcp", stdin=stdin)
        resp = {json.loads(l)["id"]: json.loads(l) for l in r.stdout.splitlines()}
        names = [t["name"] for t in resp[2]["result"]["tools"]]
        self.assertEqual(names, ["post", "search", "get", "canon", "queue", "promote_propose"])
        self.assertFalse(resp[3]["result"]["isError"])
        self.assertIn("MCP経由の投稿テスト", resp[4]["result"]["content"][0]["text"])
        self.assertTrue(resp[5]["result"]["isError"])  # apply は公開されていない

    def test_doctor_catches_broken(self):
        self.post("正常な投稿", kind="claim")
        self.assertEqual(self.run_board("doctor").returncode, 0)
        # enum違反の投稿を手で置く
        bad = self.data / "themes/minecraft/threads/base-design/p-bad.md"
        bad.write_text("---\nid: 01a2c8de-0000-7000-8000-000000000001\nschema: 1\n"
                       "author: x@y\nauthor_type: llm\nmodel: m\n"
                       "theme: minecraft\nthread: base-design\n"
                       "layer: thread\nkind: bogus\nepistemic: inferred\n"
                       "status: draft\ncreated_at: 2026-12-31T00:00:00+09:00\n"
                       "sensitivity: normal\n---\n壊れた投稿\n", encoding="utf-8")
        r = self.run_board("doctor", check=False)
        self.assertEqual(r.returncode, 1)
        self.assertIn("kind 不正", r.stdout)


if __name__ == "__main__":
    unittest.main()


class TransportTest(unittest.TestCase):
    """gh対応: gh不在/未認証でも壊れずgitにフォールバックすること。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        tmp = Path(self.tmp.name)
        self.data = tmp / "data"
        self.env = dict(os.environ, BOARD_DATA=str(self.data),
                        BOARD_AGENT="muse", BOARD_MODEL="test-model",
                        BOARD_STATE=str(tmp / "state.json"))
        subprocess.run([str(BOARD), "--quiet", "init", str(self.data),
                        "--theme", "minecraft"],
                       env=self.env, capture_output=True, text=True, check=True)
        subprocess.run(["git", "init", "-q", "-b", "main", str(self.data)], check=True)
        subprocess.run(["git", "-C", str(self.data), "remote", "add", "origin",
                        "https://github.com/example-owner/llm-board.git"], check=True)

    def tearDown(self):
        self.tmp.cleanup()

    def run_board_env(self, env, *args):
        return subprocess.run([sys.executable, str(ROOT / "board.py"), "--quiet", *args],
                              env=env, capture_output=True, text=True)

    def test_parse_github_remote(self):
        sys.path.insert(0, str(ROOT))
        import transport
        self.assertEqual(transport.parse_github_remote(
            "https://github.com/example-owner/llm-board.git"), "example-owner/llm-board")
        self.assertEqual(transport.parse_github_remote(
            "git@github.com:example-owner/llm-board.git"), "example-owner/llm-board")
        self.assertIsNone(transport.parse_github_remote("https://example.com/x/y.git"))
        self.assertIsNone(transport.parse_github_remote(None))

    def test_forced_git(self):
        env = dict(self.env, BOARD_TRANSPORT="git")
        r = self.run_board_env(env, "doctor")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("transport: git", r.stdout)

    def test_gh_missing_falls_back(self):
        # PATHを空にしてgh不在を再現 (python/gitは絶対パスで起動される想定外なので
        # doctorのtransport表示と終了コードだけを見る)
        env = dict(self.env, BOARD_TRANSPORT="gh", PATH="/nonexistent")
        r = self.run_board_env(env, "doctor")
        self.assertIn("transport: git", r.stdout)
        self.assertIn("フォールバック", r.stdout)

    def test_sync_no_remote_with_gh(self):
        subprocess.run(["git", "-C", str(self.data), "remote", "remove", "origin"],
                       check=True)
        env = dict(self.env, BOARD_TRANSPORT="gh")
        r = self.run_board_env(env, "sync")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("remote未設定", r.stdout)
