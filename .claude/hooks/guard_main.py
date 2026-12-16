#!/usr/bin/env python3
"""PreToolUse hook: stop Claude from pushing to main or switching off the Git hook that prevents it.

.githooks/pre-push is the exact check, because Git tells it the real destination. This hook adds what
that one cannot see: --no-verify, a changed core.hooksPath, clones where it is not enabled, and
updates to main through the GitHub API. It also checks the name of a new branch when Claude creates it,
before any work is done there.

Exit code 2 blocks the command and shows stderr to Claude.
"""

import json
import os
import re
import subprocess
import sys
from pathlib import Path

from guard_aws import ASSIGNMENT, SHELLS, SUBSTITUTION, WRAPPERS, split_commands

PROTECTED = "main"
HOOKS_PATH = ".githooks"
PUSH_OPTIONS_WITH_VALUE = {"-o", "--push-option", "--repo", "--receive-pack", "--exec"}
CREATE_BRANCH = {"-c", "-C", "-b", "-B", "--create", "--force-create", "--orphan"}
MOVE_OR_COPY_BRANCH = {"-m", "-M", "--move", "-c", "-C", "--copy"}
# With any option outside these, `git branch` lists, deletes or configures branches instead of creating one.
NEW_BRANCH_OPTIONS = {"-f", "--force", "-q", "--quiet", "-t", "--track", "--no-track"}
BRANCH_NAME_CHECK = Path(__file__).resolve().parents[2] / HOOKS_PATH / "branch-name"
# The body of a quoted heredoc is text, such as a commit message, unless it is fed to a shell.
HEREDOC = re.compile(r"^(?P<line>.*<<-?\s*(['\"])(?P<tag>\w+)\2.*)\n(?:.*\n)*?\s*(?P=tag)$", re.MULTILINE)
RAW_DANGER = re.compile(r"\bgit\b.*\bpush\b.*(\bmain\b|--no-verify|--all|--mirror)", re.DOTALL)


class Blocked(Exception):
    pass


class BadBranchName(Blocked):
    pass


def git(directory: str, *args: str) -> str:
    result = subprocess.run(["git", "-C", directory, *args], capture_output=True, text=True, check=False)
    return result.stdout.strip() if result.returncode == 0 else ""


def check_branch_name(directory: str, name: str) -> None:
    if not name or "$" in name or "`" in name:
        return  # only the shell knows the name; pre-push still checks it
    top = git(directory, "rev-parse", "--show-toplevel")
    # Other repositories have their own rules. Look for the file there, but only ever run our own copy.
    if not top or not (Path(top) / HOOKS_PATH / BRANCH_NAME_CHECK.name).exists():
        return
    if git(directory, "rev-parse", "--verify", "--quiet", f"refs/heads/{name}"):
        return
    result = subprocess.run([BRANCH_NAME_CHECK, name], capture_output=True, text=True, check=False)
    if result.returncode != 0:
        raise BadBranchName(result.stderr.strip())


def created_branch(args: list[str]) -> str:
    """The name given to an option such as -c, -b or --create=."""
    for i, arg in enumerate(args):
        option, has_value, value = arg.partition("=")
        if option in CREATE_BRANCH:
            return value if has_value else "".join(args[i + 1 : i + 2])
    return ""


def drop_heredoc_text(command: str) -> str:
    def replace(match: re.Match) -> str:
        fed_to_shell = re.search(r"\b(bash|sh|zsh)\b", match["line"].split("<<")[0])
        return match[0] if fed_to_shell else match["line"]

    return HEREDOC.sub(replace, command)


class Guard:
    """Follows `cd` and branch switches, so `git switch main && git push` is understood."""

    def __init__(self, directory: str):
        self.directory = directory
        self.branch: str | None = None  # set once the command itself switches branch

    def check(self, command: str) -> None:
        try:
            segments = split_commands(drop_heredoc_text(command))
        except ValueError:
            if RAW_DANGER.search(command):
                raise Blocked("the command could not be parsed and may push to main") from None
            return
        for tokens in segments:
            self.check_segment(tokens)

    def check_segment(self, tokens: list[str]) -> None:
        for token in tokens:
            for match in SUBSTITUTION.finditer(token):
                self.check(match[1] or match[2] or "")
        i = 0
        while i < len(tokens) and (
            ASSIGNMENT.match(tokens[i]) or tokens[i] in WRAPPERS | {"env"} or tokens[i].startswith("-")
        ):
            if tokens[i].startswith("GIT_CONFIG"):
                raise Blocked("GIT_CONFIG variables can switch off the pre-push hook")
            i += 1
        if i >= len(tokens):
            return
        program, args = os.path.basename(tokens[i]), tokens[i + 1 :]
        if program == "cd" and args:
            self.directory = os.path.join(self.directory, os.path.expanduser(args[-1]))
            self.branch = None
        elif program in SHELLS and "-c" in args:
            self.check(" ".join(args[args.index("-c") + 1 :][:1]))
        elif program == "gh":
            self.check_gh(args)
        elif program == "git":
            self.check_git(args)

    def check_gh(self, args: list[str]) -> None:
        writes = any(re.match(r"(-X|--method|-f|-F|--field|--raw-field|--input)", a) for a in args)
        if args[:1] == ["api"] and writes and any(f"refs/heads/{PROTECTED}" in a for a in args):
            raise Blocked("this changes main through the GitHub API")

    def check_git(self, args: list[str]) -> None:
        directory = self.directory
        while args and args[0].startswith("-"):
            option = args.pop(0)
            if option in {"-c", "-C", "--git-dir", "--work-tree", "--namespace"} and args:
                value = args.pop(0)
                if option == "-C":
                    directory = os.path.join(directory, value)
                if option == "-c" and value.lower().startswith("core.hookspath"):
                    raise Blocked("this switches off the pre-push hook")
        if not args:
            return
        command, args = args[0], args[1:]
        if command == "config":
            self.check_config(args)
        elif command in {"switch", "checkout"}:
            self.follow_switch(directory, args)
        elif command == "branch":
            self.check_new_branch(directory, args)
        elif command == "worktree" and args[:1] == ["add"]:
            check_branch_name(directory, created_branch(args))
        elif command == "push":
            self.check_push(directory, args)

    def check_config(self, args: list[str]) -> None:
        at = next((i for i, a in enumerate(args) if a.lower() == "core.hookspath"), None)
        if at is None:
            return
        removes = bool({"--unset", "--unset-all", "unset"} & set(args))
        new_value = args[at + 1 : at + 2]
        if removes or (new_value and new_value != [HOOKS_PATH]):
            raise Blocked("this switches off the pre-push hook")

    def check_new_branch(self, directory: str, args: list[str]) -> None:
        options = {a.partition("=")[0] for a in args if a.startswith("-")}
        names = [a for a in args if not a.startswith("-")]
        if not names:
            return
        if options & MOVE_OR_COPY_BRANCH:
            check_branch_name(directory, names[-1])
        elif options <= NEW_BRANCH_OPTIONS:
            check_branch_name(directory, names[0])

    def follow_switch(self, directory: str, args: list[str]) -> None:
        if created := created_branch(args):
            check_branch_name(directory, created)
            self.branch = created
            return
        names = [a for a in args if not a.startswith("-")]
        if names and git(directory, "rev-parse", "--verify", "--quiet", f"refs/heads/{names[0]}"):
            self.branch = names[0]

    def check_push(self, directory: str, args: list[str]) -> None:
        branch = self.branch or git(directory, "branch", "--show-current")
        positional: list[str] = []
        skip = False
        for arg in args:
            if skip:
                skip = False
            elif arg in PUSH_OPTIONS_WITH_VALUE:
                skip = True
            elif arg == "--no-verify":
                raise Blocked("--no-verify skips the pre-push hook")
            elif arg in {"--all", "--branches", "--mirror"}:
                raise Blocked(f"{arg} would also push {PROTECTED}")
            elif not arg.startswith("-"):
                positional.append(arg)

        refspecs = positional[1:]
        if not refspecs:
            # The upstream can be main even when the current branch has another name.
            upstream = "" if self.branch else git(directory, "rev-parse", "--abbrev-ref", "@{push}")
            if branch == PROTECTED or upstream.endswith(f"/{PROTECTED}"):
                raise Blocked(f"this pushes to {PROTECTED}")
        for refspec in refspecs:
            source, _, destination = refspec.lstrip("+").partition(":")
            target = (destination or source).removeprefix("refs/heads/")
            if target in {"HEAD", "@"}:
                target = branch
            if target == PROTECTED or "*" in target:
                raise Blocked(f"this pushes to {PROTECTED}")


def main() -> int:
    try:
        event = json.load(sys.stdin)
        Guard(event.get("cwd") or os.getcwd()).check(event["tool_input"]["command"])
    except BadBranchName as reason:
        print(f"Blocked by guard_main: {reason}", file=sys.stderr)
        return 2
    except Blocked as reason:
        print(
            f"Blocked by guard_main: {reason}. Push a feature branch and open a pull request.",
            file=sys.stderr,
        )
        return 2
    except Exception as error:  # fail closed: a broken guard must not wave commands through
        print(f"Blocked by guard_main: hook error ({type(error).__name__}: {error})", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
