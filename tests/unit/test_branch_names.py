"""Branches follow <type>/<short-description>, and a finished branch is not reused."""

import subprocess
from pathlib import Path

import pytest
from test_guard_main import GIT_ENV, ROOT, ask_hook, git, repo  # noqa: F401

CHECK = ROOT / ".githooks" / "branch-name"
STATUS = ROOT / ".claude" / "hooks" / "branch_status.sh"

GOOD = [
    "feature/phase-2-kb-shim",
    "fix/sync-job-conflict",
    "docs/routing-plan",
    "chore/ci",
    "spike/phase-1-cdk-floci",
    "feature/" + "a" * 50,
]
BAD = [
    "",
    "main",
    "new-work",
    "feature",
    "feature/",
    "Feature/search",
    "feature/Search",
    "feature/add_search",
    "feature/add--search",
    "feature/-search",
    "feature/search-",
    "feature/search/api",
    "wip/search",
    "feature/" + "a" * 51,
]


@pytest.fixture
def project(repo):  # noqa: F811
    """A clone that uses the naming rule, as this repository does."""
    (repo / ".githooks").mkdir()
    (repo / ".githooks" / "branch-name").touch()
    return repo


@pytest.mark.parametrize("name", GOOD)
def test_good_names(name):
    assert subprocess.run([CHECK, name], check=False).returncode == 0


@pytest.mark.parametrize("name", BAD)
def test_bad_names_explain_the_rule(name):
    result = subprocess.run([CHECK, name], capture_output=True, text=True, check=False)
    assert result.returncode == 1
    assert "feature/" in result.stderr and "spike/" in result.stderr


CREATES = [
    "git switch -c {}",
    "git switch -c {} --no-track origin/main",
    "git switch --no-track --create {} origin/main",
    "git switch --create={}",
    "git checkout -b {} origin/main",
    "git checkout origin/main -b {}",
    "git checkout -B {}",
    "git branch {}",
    "git branch --no-track {} origin/main",
    "git branch -m {}",
    "git branch -m feature {}",
    "git branch --copy feature {}",
    "git worktree add ../other -b {}",
    "git fetch origin && git switch -c {}",
]


@pytest.mark.parametrize("command", CREATES)
def test_claude_hook_checks_new_branches(project, command):
    bad = ask_hook(project, command.format("new-work"))
    assert bad.returncode == 2, command
    assert "new-work" in bad.stderr and "hook error" not in bad.stderr
    good = ask_hook(project, command.format("feature/new-work"))
    assert good.returncode == 0, good.stderr


@pytest.mark.parametrize(
    "command",
    [
        "git branch",
        "git branch -a",
        "git branch --list new-work",
        "git branch -d old-work",
        "git branch -D old-work",
        "git branch --contains HEAD",
        "git branch -u origin/main feature",
        "git branch -f feature origin/main",
        "git switch feature",
        "git checkout main",
        "git checkout -- README.md",
        "git checkout -B main origin/main",
        'git switch -c "$NAME"',
        "git commit -m 'git switch -c new-work'",
    ],
)
def test_claude_hook_ignores_everything_else(project, command):
    result = ask_hook(project, command)
    assert result.returncode == 0, result.stderr


def test_other_repositories_keep_their_own_names(repo):  # noqa: F811
    assert ask_hook(repo, "git switch -c new-work").returncode == 0


def test_git_hook_checks_pushed_names(repo):  # noqa: F811
    git(repo, "push", "-q", "origin", "main:old-work")  # from before the rule
    git(repo, "config", "core.hooksPath", str(ROOT / ".githooks"))

    refused = git(repo, "push", "origin", "HEAD:new-work", check=False)
    assert refused.returncode != 0
    assert "new-work" in refused.stderr

    assert git(repo, "push", "origin", "HEAD:feature/new-work", check=False).returncode == 0
    assert git(repo, "push", "origin", "--delete", "old-work", check=False).returncode == 0
    git(repo, "tag", "v1")
    assert git(repo, "push", "origin", "v1", check=False).returncode == 0


def status(clone: Path) -> str:
    return subprocess.run(
        [STATUS, str(clone)], env=GIT_ENV, capture_output=True, text=True, check=True
    ).stdout


def commit(clone: Path, name: str) -> None:
    (clone / name).write_text(name)
    git(clone, "add", name)
    git(clone, "commit", "-q", "-m", name)


def test_status_warns_on_main(repo):  # noqa: F811
    assert "start-branch" in status(repo)


def test_status_is_quiet_on_a_branch_in_progress(repo):  # noqa: F811
    git(repo, "switch", "-q", "-c", "fix/new-work")
    assert status(repo).strip() == "Branch: fix/new-work"
    commit(repo, "a.txt")
    assert status(repo).strip() == "Branch: fix/new-work"


@pytest.mark.parametrize("how", ["--squash", "--no-ff"])
def test_status_warns_on_a_merged_branch(repo, how):  # noqa: F811
    git(repo, "switch", "-q", "-c", "fix/done")
    commit(repo, "a.txt")
    commit(repo, "b.txt")
    git(repo, "switch", "-q", "main")
    git(repo, "merge", "-q", how, "fix/done")
    if how == "--squash":
        git(repo, "commit", "-q", "-m", "done (#1)")
    commit(repo, "later.txt")
    git(repo, "push", "-q", "origin", "main")
    git(repo, "switch", "-q", "fix/done")
    assert "already merged" in status(repo)
    commit(repo, "more.txt")
    assert "already merged" not in status(repo)


def test_status_without_a_repository(tmp_path):
    assert status(tmp_path) == ""
