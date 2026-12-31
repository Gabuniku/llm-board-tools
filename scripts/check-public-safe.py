#!/usr/bin/env python3
"""公開安全チェック: 追跡ファイルに個人情報・秘密情報らしき文字列が無いか走査する。
検出パターンの定義行そのもの（board.py の SECRET_PATTERNS 等）は除外する。"""
import re, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PATTERNS = [
    (r"github_pat_[A-Za-z0-9_]{20,}", "GitHub PAT"),
    (r"ghp_[A-Za-z0-9]{20,}", "GitHub token"),
    (r"sk-[A-Za-z0-9_-]{20,}", "API key"),
    (r"AKIA[0-9A-Z]{16}", "AWS access key"),
    (r"-----BEGIN [A-Z ]*PRIVATE KEY-----", "private key"),
    (r"xox[baprs]-[A-Za-z0-9-]{10,}", "Slack token"),
    (r"[\w.+-]+@(gmail|yahoo|outlook|hotmail)\.com", "personal email"),
    (r"/home/[a-z][a-z0-9_-]*/", "local home path"),
    (r"C:\\\\Users\\\\", "local windows path"),
]
# パターン定義を含むファイルは定義行のみ除外
ALLOW_LINE = re.compile(r"SECRET_PATTERNS|check-public-safe|PATTERNS\s*=")
files = subprocess.run(["git", "-C", str(ROOT), "ls-files"],
                       capture_output=True, text=True).stdout.splitlines()
bad = 0
for rel in files:
    p = ROOT / rel
    try:
        lines = p.read_text(errors="ignore").splitlines()
    except OSError:
        continue
    for i, line in enumerate(lines, 1):
        if ALLOW_LINE.search(line) or 'r"' in line and "\\\\" in line:
            continue
        for pat, label in PATTERNS:
            if re.search(pat, line):
                print(f"{rel}:{i}: {label}: {line.strip()[:100]}")
                bad += 1
print("NG" if bad else "OK: 公開安全チェック通過")
sys.exit(1 if bad else 0)
