#!/usr/bin/env python3
"""PreToolUse hook: stop Bash commands that could reach a real AWS account.

.claude/settings.json already points every command at the local stack. This hook blocks
the ways around that. It is a guard rail against mistakes, not a security boundary: use
a dedicated dev account or a limited role for real protection.

Exit code 2 blocks the command and shows stderr to Claude.
"""

import json
import os
import re
import shlex
import sys
from urllib.parse import urlsplit

LOCAL_HOSTS = {"localhost", "127.0.0.1", "host.docker.internal", "floci", "kb-shim"}
HARMLESS_VARS = {"AWS_REGION", "AWS_DEFAULT_REGION", "AWS_PAGER", "AWS_DEFAULT_OUTPUT"}
DUMMY_CREDENTIAL_VARS = {"AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY"}
CDK_WRITES = {"deploy", "destroy", "bootstrap", "import", "rollback", "watch", "gc", "refactor"}
AWS_SIGN_IN = {"configure", "login", "sso", "signup"}
WRAPPERS = {
    "sudo",
    "time",
    "nohup",
    "command",
    "exec",
    "xargs",
    "npx",
    "uvx",
    "uv",
    "run",
    "then",
    "do",
    "else",
    "!",
    "{",
}
SHELLS = {"bash", "sh", "zsh"}
NETWORK_TOOLS = {"curl", "wget", "http", "https"}

ASSIGNMENT = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)=(.*)$", re.DOTALL)
SUBSTITUTION = re.compile(r"\$\((.*)\)|`([^`]*)`", re.DOTALL)
# Used only when a command cannot be parsed, so it errs towards blocking.
RAW_DANGER = re.compile(
    r"--profile\b|\bAWS_PROFILE\b|unset\s+AWS_|env\s+-[iu]\b|\.aws/credentials|amazonaws\.com"
    r"|profile_name|\bcdk(@\S+)?\s+(deploy|destroy|bootstrap|import|rollback|watch)\b"
)


class Blocked(Exception):
    pass


def is_local_url(url: str) -> bool:
    parts = urlsplit(url)
    return parts.scheme in {"http", "https"} and parts.hostname in LOCAL_HOSTS


def check_assignment(name: str, value: str) -> None:
    if not name.startswith("AWS_") or name in HARMLESS_VARS:
        return
    if name.startswith("AWS_ENDPOINT_URL") and is_local_url(value):
        return
    if name in DUMMY_CREDENTIAL_VARS and value == "test":
        return
    raise Blocked(f"{name} may only be set to local values")


def split_commands(command: str) -> list[list[str]]:
    lexer = shlex.shlex(command, posix=True, punctuation_chars=";&|()`\n")
    lexer.whitespace = " \t\r"
    lexer.whitespace_split = True
    lexer.commenters = ""
    segments: list[list[str]] = [[]]
    for token in lexer:
        if token and set(token) <= set(";&|()`\n"):
            segments.append([])
        else:
            segments[-1].append(token)
    return [s for s in segments if s]


def check_aws_cli(args: list[str]) -> None:
    words = [a for a in args if not a.startswith("-")]
    if words and words[0] in AWS_SIGN_IN:
        raise Blocked(f"'aws {words[0]}' changes or uses real credentials")
    for i, arg in enumerate(args):
        if arg == "--profile" or arg.startswith("--profile="):
            raise Blocked("--profile selects real credentials")
        if arg.startswith("--endpoint-url"):
            url = arg.partition("=")[2] or (args[i + 1] if i + 1 < len(args) else "")
            if not is_local_url(url):
                raise Blocked("--endpoint-url must be local")


def check_segment(tokens: list[str], endpoint: str) -> None:
    for token in tokens:
        for match in SUBSTITUTION.finditer(token):
            check_command(match.group(1) or match.group(2) or "", endpoint)

    i = 0
    while i < len(tokens):
        token = tokens[i]
        assignment = ASSIGNMENT.match(token)
        if assignment:
            name, value = assignment.groups()
            check_assignment(name, value)
            if name == "AWS_ENDPOINT_URL":
                endpoint = value
        elif token == "env":  # noqa: S105
            following = tokens[i + 1 :]
            if following and following[0] in {"-i", "-", "--ignore-environment"}:
                raise Blocked("'env -i' removes the local AWS settings")
            if any(a.startswith(("AWS_", "-uAWS_", "--unset=AWS_")) and "=" not in a[4:] for a in following):
                raise Blocked("this removes a local AWS setting")
        elif token not in WRAPPERS and not token.startswith("-"):
            break
        i += 1
    if i >= len(tokens):
        return

    program, args = os.path.basename(tokens[i]), tokens[i + 1 :]

    if program in {"export", "declare", "typeset"}:
        for arg in args:
            if found := ASSIGNMENT.match(arg):
                check_assignment(*found.groups())
    elif program == "unset":
        if any(a.startswith("AWS_") for a in args):
            raise Blocked("this removes a local AWS setting")
    elif program == "aws":
        check_aws_cli(args)
        if not is_local_url(endpoint) and not any(a.startswith("--endpoint-url") for a in args):
            raise Blocked(
                "AWS_ENDPOINT_URL is not set to the local stack (restart Claude Code to load settings)"
            )
    elif program == "cdk" or program.startswith("aws-cdk"):
        if CDK_WRITES & set(args):
            raise Blocked("use 'make local-deploy', or ask the user to run 'make aws-deploy'")
        if "diff" in args and not is_local_url(endpoint):
            raise Blocked("AWS_ENDPOINT_URL is not set to the local stack")
    elif program in SHELLS and "-c" in args:
        check_command(" ".join(args[args.index("-c") + 1 :][:1]), endpoint)
    elif program in NETWORK_TOOLS and any("amazonaws.com" in a for a in args):
        raise Blocked("this calls a real AWS endpoint")
    elif program.startswith("python") and any("profile_name" in a or "amazonaws.com" in a for a in args):
        raise Blocked("this Python code selects a real profile or endpoint")

    if program not in {"git", "grep", "rg", "echo"} and any(re.search(r"\.aws/credentials", a) for a in args):
        raise Blocked("this reads real AWS credentials")


def check_command(command: str, endpoint: str) -> None:
    try:
        segments = split_commands(command)
    except ValueError:
        if RAW_DANGER.search(command):
            raise Blocked("the command could not be parsed and mentions real AWS access") from None
        return
    for tokens in segments:
        check_segment(tokens, endpoint)


def main() -> int:
    try:
        command = json.load(sys.stdin)["tool_input"]["command"]
        check_command(command, os.environ.get("AWS_ENDPOINT_URL", ""))
    except Blocked as reason:
        print(f"Blocked by guard_aws: {reason}. Work against the local stack.", file=sys.stderr)
        return 2
    except Exception as error:  # fail closed: a broken guard must not wave commands through
        print(f"Blocked by guard_aws: hook error ({type(error).__name__}: {error})", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
