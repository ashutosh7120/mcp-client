import json
import os
import re
import shlex
import subprocess
from typing import List, Optional

from mcp.server.fastmcp import FastMCP
from dotenv import load_dotenv

load_dotenv()

mcp = FastMCP("git-automation")


def _run(cmd: List[str], cwd: str) -> str:
    result = subprocess.run(
        cmd,
        cwd=cwd,
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        raise RuntimeError(
            f"Command failed: {' '.join(cmd)}\n"
            f"stdout:\n{result.stdout}\n"
            f"stderr:\n{result.stderr}"
        )
    return result.stdout.strip()


def _ensure_repo(repo_path: str) -> None:
    if not repo_path or not os.path.isdir(repo_path):
        raise ValueError("repo_path must be an existing directory")
    git_dir = os.path.join(repo_path, ".git")
    if not os.path.isdir(git_dir):
        raise ValueError("repo_path is not a git repository")


def _get_remote_url(repo_path: str) -> str:
    return _run(["git", "remote", "get-url", "origin"], cwd=repo_path)


def _parse_github_repo(remote_url: str) -> str:
    # Supports: https://github.com/user/repo.git or git@github.com:user/repo.git
    https_match = re.match(r"https://github.com/([^/]+/[^/]+)(\\.git)?$", remote_url)
    if https_match:
        return https_match.group(1)
    ssh_match = re.match(r"git@github.com:([^/]+/[^/]+)(\\.git)?$", remote_url)
    if ssh_match:
        return ssh_match.group(1)
    raise ValueError(f"Unsupported remote URL: {remote_url}")


@mcp.tool()
def repo_status(repo_path: str) -> dict:
    """Get repo status, branch, and remote."""
    _ensure_repo(repo_path)
    branch = _run(["git", "rev-parse", "--abbrev-ref", "HEAD"], cwd=repo_path)
    status = _run(["git", "status", "--porcelain"], cwd=repo_path)
    remote = _get_remote_url(repo_path)
    return {
        "branch": branch,
        "dirty": bool(status),
        "status": status,
        "remote": remote,
    }


@mcp.tool()
def create_branch(repo_path: str, branch_name: str, base: str = "main") -> str:
    """Create and checkout a new branch from base."""
    _ensure_repo(repo_path)
    _run(["git", "fetch", "origin", base], cwd=repo_path)
    _run(["git", "checkout", base], cwd=repo_path)
    _run(["git", "pull", "origin", base], cwd=repo_path)
    _run(["git", "checkout", "-b", branch_name], cwd=repo_path)
    return f"Created branch {branch_name} from {base}"


@mcp.tool()
def apply_patch(repo_path: str, patch: str) -> str:
    """Apply a unified diff patch to the repo."""
    _ensure_repo(repo_path)
    if not patch.strip():
        raise ValueError("patch is empty")
    result = subprocess.run(
        ["git", "apply", "-"],
        cwd=repo_path,
        input=patch,
        text=True,
        capture_output=True,
        check=False,
    )
    if result.returncode != 0:
        raise RuntimeError(
            f"git apply failed:\nstdout:\n{result.stdout}\nstderr:\n{result.stderr}"
        )
    return "Patch applied"


@mcp.tool()
def run_commands(repo_path: str, commands: List[str]) -> dict:
    """Run shell commands (one at a time) in the repo."""
    _ensure_repo(repo_path)
    outputs = []
    for cmd in commands:
        parts = shlex.split(cmd)
        outputs.append(
            {
                "command": cmd,
                "output": _run(parts, cwd=repo_path),
            }
        )
    return {"results": outputs}


@mcp.tool()
def run_commands_capture(repo_path: str, commands: List[str]) -> dict:
    """Run shell commands and capture exit codes and output."""
    _ensure_repo(repo_path)
    results = []
    for cmd in commands:
        parts = shlex.split(cmd)
        proc = subprocess.run(
            parts,
            cwd=repo_path,
            capture_output=True,
            text=True,
            check=False,
        )
        results.append(
            {
                "command": cmd,
                "returncode": proc.returncode,
                "stdout": proc.stdout,
                "stderr": proc.stderr,
            }
        )
    return {"results": results}


@mcp.tool()
def commit_all(repo_path: str, message: str) -> str:
    """Stage all changes and commit."""
    _ensure_repo(repo_path)
    _run(["git", "add", "-A"], cwd=repo_path)
    _run(["git", "commit", "-m", message], cwd=repo_path)
    return "Committed"


@mcp.tool()
def push_branch(repo_path: str, branch_name: str, remote: str = "origin") -> str:
    """Push a branch to remote."""
    _ensure_repo(repo_path)
    _run(["git", "push", "-u", remote, branch_name], cwd=repo_path)
    return f"Pushed {branch_name} to {remote}"


@mcp.tool()
def open_pr(
    repo_path: str,
    title: str,
    body: str,
    base: str = "main",
    head: Optional[str] = None,
) -> dict:
    """Open a GitHub PR using the GITHUB_TOKEN env."""
    _ensure_repo(repo_path)
    token = os.getenv("GITHUB_TOKEN")
    if not token:
        raise ValueError("GITHUB_TOKEN is not set")

    if not head:
        head = _run(["git", "rev-parse", "--abbrev-ref", "HEAD"], cwd=repo_path)

    remote_url = _get_remote_url(repo_path)
    repo = _parse_github_repo(remote_url)

    payload = {
        "title": title,
        "body": body,
        "head": head,
        "base": base,
    }

    import urllib.request

    req = urllib.request.Request(
        f"https://api.github.com/repos/{repo}/pulls",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {token}",
            "User-Agent": "mcp-git-automation/1.0",
        },
        method="POST",
    )
    with urllib.request.urlopen(req) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    return {"url": data.get("html_url"), "number": data.get("number")}


@mcp.tool()
def auto_pr_from_changes(
    repo_path: str,
    branch_name: str,
    commit_message: str,
    pr_title: str,
    pr_body: str,
    base: str = "main",
    check_commands: Optional[List[str]] = None,
) -> dict:
    """Create a branch, run checks, commit, push, and open a PR."""
    _ensure_repo(repo_path)
    create_branch(repo_path, branch_name, base=base)
    if check_commands:
        run_commands(repo_path, check_commands)
    commit_all(repo_path, commit_message)
    push_branch(repo_path, branch_name)
    return open_pr(
        repo_path=repo_path,
        title=pr_title,
        body=pr_body,
        base=base,
        head=branch_name,
    )


if __name__ == "__main__":
    mcp.run()
