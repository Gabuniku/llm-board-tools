#!/usr/bin/env python3
"""同期 transport: git生操作と gh (GitHub CLI) 経由の切替。

- BOARD_TRANSPORT=git|gh|auto (既定 auto)。設定ファイルの "transport" でも可。
- auto: gh が使えて認証済み、かつ remote が GitHub なら gh、でなければ git。
- gh 側でやること: gh auth の認証を使った clone / pull / push
  (git に credential helper として `gh auth git-credential` を渡す)、
  リポ存在確認 (gh repo view)、未作成なら gh repo create --private の試行。
- ローカル commit 等の git 必須部分は常に git。gh が無い/未認証でも
  git にフォールバックして壊れない。
"""
import os
import re
import shutil
import subprocess
from pathlib import Path

MODES = ("git", "gh", "auto")


def _run(cmd, timeout=120):
    try:
        # git の出力は UTF-8。Windows (cp932) では既定のlocaleデコードで
        # reader thread が UnicodeDecodeError を起こすため明示する
        return subprocess.run(cmd, capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as e:
        class R:  # subprocess.CompletedProcess の最小互換
            returncode = 127
            stdout = ""
            stderr = str(e)
        return R()


def parse_github_remote(url):
    """remote URL から owner/repo を取り出す。GitHubでなければ None。"""
    if not url:
        return None
    url = url.strip()
    m = re.match(r"(?:https?://|ssh://git@|git@)github\.com[:/]([^/]+)/(.+?)(?:\.git)?/?$", url)
    if not m:
        return None
    return f"{m.group(1)}/{m.group(2)}"


def gh_status():
    """(ghがPATHにあるか, 認証済みか)"""
    if not shutil.which("gh"):
        return False, False
    r = _run(["gh", "auth", "status"], timeout=30)
    return True, r.returncode == 0


def remote_url(root, name="origin"):
    r = _run(["git", "-C", str(root), "remote", "get-url", name])
    return r.stdout.strip() if r.returncode == 0 else None


def resolve(root, requested="auto"):
    """使う transport を決める。返り値は表示・分岐用の dict。"""
    requested = (requested or "auto").lower()
    if requested not in MODES:
        requested = "auto"
    url = remote_url(root) if root and (Path(root) / ".git").exists() else None
    slug = parse_github_remote(url)
    gh_present, gh_authed = gh_status()
    info = {"requested": requested, "remote_url": url, "repo": slug,
            "gh_present": gh_present, "gh_authed": gh_authed}
    if requested == "git":
        info.update(mode="git", reason="BOARD_TRANSPORT=git")
    elif requested == "gh":
        if gh_present and gh_authed:
            info.update(mode="gh", reason="BOARD_TRANSPORT=gh")
        else:
            why = "ghが無い" if not gh_present else "gh未認証"
            info.update(mode="git", reason=f"gh指定だが{why}のためgitにフォールバック")
    else:  # auto
        if gh_present and gh_authed and slug:
            info.update(mode="gh", reason=f"auto: gh認証済み+GitHub remote ({slug})")
        elif not slug:
            info.update(mode="git", reason="auto: remoteがGitHubでない/未設定")
        else:
            why = "ghが無い" if not gh_present else "gh未認証"
            info.update(mode="git", reason=f"auto: {why}")
    return info


def describe(info):
    return f"transport: {info['mode']} ({info['reason']})"


def _git_net(root, *args):
    """pull/push/clone 用 git。gh モードでは gh auth の認証を渡す。"""
    return _run(["git", "-C", str(root),
                 "-c", "credential.helper=",
                 "-c", "credential.helper=!gh auth git-credential",
                 *args])


def ensure_repo(info):
    """gh モードで remote リポの存在確認。無ければ private で作成を試みる。
    返り値は表示用文字列 (問題なければ None)。"""
    if info["mode"] != "gh" or not info["repo"]:
        return None
    r = _run(["gh", "repo", "view", info["repo"], "--json", "name"], timeout=60)
    if r.returncode == 0:
        return None
    r = _run(["gh", "repo", "create", info["repo"], "--private"], timeout=60)
    if r.returncode == 0:
        return f"gh: リポ {info['repo']} が無かったので private で作成した"
    return (f"gh: リポ {info['repo']} が確認できず、作成も失敗 "
            f"({(r.stderr or r.stdout).strip().splitlines()[-1] if (r.stderr or r.stdout).strip() else '不明'})。"
            " PATに作成権限が無い場合は本人が空リポを作ること")


def pull(root, info):
    if info["mode"] == "gh":
        return _git_net(root, "pull", "--rebase", "--autostash")
    return _run(["git", "-C", str(root), "pull", "--rebase", "--autostash"])


def push(root, info):
    if info["mode"] == "gh":
        return _git_net(root, "push")
    return _run(["git", "-C", str(root), "push"])


def clone(source, dest, requested="auto"):
    """owner/repo 形式かURLからクローン。ghが使えれば gh repo clone。"""
    slug = source if re.fullmatch(r"[^/\s]+/[^/\s]+", source) else parse_github_remote(source)
    gh_present, gh_authed = gh_status()
    use_gh = requested != "git" and slug and gh_present and gh_authed
    if requested == "gh" and not use_gh:
        why = "ghが無い" if not gh_present else "gh未認証" if not gh_authed else "GitHubリポ指定でない"
        print(f"[board] gh指定だが{why}ためgit cloneにフォールバック")
    if use_gh:
        return _run(["gh", "repo", "clone", slug, str(dest)]), "gh"
    url = source if "://" in source or source.startswith("git@") else f"https://github.com/{source}.git"
    return _run(["git", "clone", url, str(dest)]), "git"
