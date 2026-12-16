"""Nothing may push to main: not a person (Git hook), and not Claude working around it (Claude hook)."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
HOOK = ROOT / ".claude" / "hooks" / "guard_main.py"
GIT_ENV = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")} | {
    "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_AUTHOR_NAME": "t",
    "GIT_AUTHOR_EMAIL": "t@example.com",
    "GIT_COMMITTER_NAME": "t",
    "GIT_COMMITTER_EMAIL": "t@example.com",
}


def git(repo: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", "-C", str(repo), *args], env=GIT_ENV, capture_output=True, text=True, check=check
    )


@pytest.fixture
def repo(tmp_path):
    """A clone with one commit on main, an existing 'feature' branch, and main checked out."""
    remote, clone = tmp_path / "remote.git", tmp_path / "my clone"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(remote)], env=GIT_ENV, check=True)
    subprocess.run(["git", "init", "-q", "-b", "main", str(clone)], env=GIT_ENV, check=True)
    git(clone, "remote", "add", "origin", str(remote))
    git(clone, "commit", "-q", "--allow-empty", "-m", "first")
    git(clone, "push", "-q", "-u", "origin", "main")
    git(clone, "branch", "feature")
    return clone


def ask_hook(repo: Path, command: str) -> subprocess.CompletedProcess:
    event = {"tool_name": "Bash", "cwd": str(repo), "tool_input": {"command": command}}
    return subprocess.run(
        [sys.executable, str(HOOK)],
        input=json.dumps(event),
        env=GIT_ENV,
        capture_output=True,
        text=True,
        check=False,
    )


BLOCKED_ANYWHERE = [
    "git push origin main",
    "git push origin HEAD:main",
    "git push origin feature:main",
    "git push origin feature:refs/heads/main",
    "git push -f origin +main",
    "git push --force-with-lease origin main",
    "git push origin :main",
    "git push origin --delete main",
    "git push -o ci.skip origin main",
    "git push origin feature main",
    "git push --all",
    "git push --mirror origin",
    "git push origin 'refs/heads/*:refs/heads/*'",
    "git push --no-verify origin feature",
    "git -c core.hooksPath=/dev/null push origin feature",
    "git config core.hooksPath /dev/null",
    "git config --unset core.hooksPath",
    "GIT_CONFIG_COUNT=1 git push origin feature",
    "git switch main && git push",
    "git checkout main; git push origin HEAD",
    "git add -A && git commit -m x && git push origin main",
    "git fetch\ngit push origin main",
    "bash -c 'git push origin main'",
    'echo "$(git push origin main)"',
    "gh api -X PATCH repos/o/r/git/refs/heads/main -f sha=abc",
    "echo it's; git push origin main",
    "bash <<'E'\ngit push origin main\nE",
]

ALLOWED_ANYWHERE = [
    "git push origin feature",
    "git push -u origin feature",
    "git push origin feature/main-menu",
    "git push origin main:feature",
    "git switch feature && git push",
    "git switch -c new-work && git push -u origin HEAD",
    "git fetch origin main:main",
    "git pull origin main",
    "git log origin/main",
    "git commit -m 'never git push origin main'",
    "git commit -F - <<'E'\nDo not run:\ngit push origin main\nE",
    "git config core.hooksPath .githooks",
    "git config core.hooksPath",
    "gh api repos/o/r/git/refs/heads/main",
    "gh pr create --base main",
    "ls",
]


@pytest.mark.parametrize("command", BLOCKED_ANYWHERE)
def test_claude_hook_blocks(repo, command):
    git(repo, "switch", "-q", "feature")
    result = ask_hook(repo, command)
    assert result.returncode == 2, command
    assert "Blocked by guard_main" in result.stderr
    assert "hook error" not in result.stderr


@pytest.mark.parametrize("command", ALLOWED_ANYWHERE)
def test_claude_hook_allows(repo, command):
    git(repo, "switch", "-q", "feature")
    result = ask_hook(repo, command)
    assert result.returncode == 0, f"{command}: {result.stderr}"


@pytest.mark.parametrize(
    "command", ["git push", "git push origin", "git push origin HEAD", "git push origin @"]
)
def test_implicit_push_depends_on_the_current_branch(repo, command):
    assert ask_hook(repo, command).returncode == 2
    git(repo, "switch", "-q", "feature")
    assert ask_hook(repo, command).returncode == 0


def test_branch_that_tracks_main_is_blocked(repo):
    git(repo, "switch", "-q", "-c", "sneaky", "--track", "origin/main")
    git(repo, "config", "push.default", "upstream")
    assert ask_hook(repo, "git push").returncode == 2


def test_other_directory_is_followed(repo):
    """The session can be elsewhere while the command moves into a repo that is on main."""
    parent = repo.parent
    assert ask_hook(parent, f"cd '{repo}' && git push").returncode == 2
    assert ask_hook(parent, f"git -C '{repo}' push").returncode == 2


def test_git_hook_protects_main_for_everyone(repo):
    git(repo, "config", "core.hooksPath", str(ROOT / ".githooks"))
    before = git(repo, "ls-remote", "origin", "refs/heads/main").stdout
    git(repo, "commit", "-q", "--allow-empty", "-m", "second")

    for args in (["main"], ["HEAD:main"], ["--force", "main"], [":main"], ["--all"]):
        result = git(repo, "push", "origin", *args, check=False)
        assert result.returncode != 0, args
        assert "do not push to main" in result.stderr
    assert git(repo, "ls-remote", "origin", "refs/heads/main").stdout == before

    assert git(repo, "push", "origin", "HEAD:feature/ok", check=False).returncode == 0
