"""Repository checks that keep specs, context files and code in step."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

from .spec import BUILT, Graph, glob_to_regex, owns_path

CLAUDE_MD_BUDGET = 100
CONTEXT_BUDGET = 200
CONTEXT_DIRS = ("docs", "regelverk", "specs", ".claude")
CODE_DIRS = ("src", "tests", "tools")
SHARED_FILES = (
    "pyproject.toml",
    "uv.lock",
    ".gitignore",
    "README.md",
    "Makefile",
    "tests/conftest.py",
)
PROTECTED_DIRS = ("specs/", "regelverk/")


def repo_files(root: Path) -> list[str]:
    out = subprocess.run(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard"],
        cwd=root,
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    return sorted({line for line in out.splitlines() if line and (root / line).exists()})


def check_sizes(root: Path, files: list[str]) -> list[str]:
    """Context files have a line budget so they split instead of growing."""
    problems: list[str] = []
    for rel in files:
        if rel == "CLAUDE.md":
            budget = CLAUDE_MD_BUDGET
        elif rel.split("/", 1)[0] in CONTEXT_DIRS and rel.endswith((".md", ".feature")):
            budget = CONTEXT_BUDGET
        else:
            continue
        count = len((root / rel).read_text(encoding="utf-8").splitlines())
        if count > budget:
            problems.append(f"{rel}: {count} rader, budget {budget}. Dela upp filen.")
    return problems


def check_drift(root: Path, graph: Graph, files: list[str]) -> list[str]:
    """No orphan code, and every finished node has its files and tests."""
    problems: list[str] = []
    nodes = list(graph.nodes.values())
    for rel in files:
        if rel.split("/", 1)[0] not in CODE_DIRS or rel in SHARED_FILES:
            continue
        if not any(owns_path(n, rel) for n in nodes):
            problems.append(f"{rel}: hör inte till någon nod (lägg till i en specs 'äger')")
    for node in nodes:
        if node.status != BUILT:
            continue
        owned = [f for f in files if owns_path(node, f)]
        for pattern in node.owns:
            if not any(owns_path_single(pattern, f) for f in owned):
                problems.append(f"{node.id}: är byggd men '{pattern}' matchar ingen fil")
        feature = node.feature.relative_to(root).as_posix()
        tests = [f for f in owned if f.startswith("tests/")]
        if not any(feature in (root / t).read_text(encoding="utf-8") for t in tests):
            problems.append(f"{node.id}: är byggd men inget test under tests/ binder {feature}")
    return problems


def owns_path_single(pattern: str, rel: str) -> bool:
    return glob_to_regex(pattern).match(rel) is not None


def current_branch(root: Path) -> str:
    head_ref = os.environ.get("GITHUB_HEAD_REF")
    if head_ref:
        return head_ref
    return subprocess.run(
        ["git", "rev-parse", "--abbrev-ref", "HEAD"],
        cwd=root,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()


def _git(root: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=root, capture_output=True, text=True, check=True
    ).stdout


def check_build_diff(root: Path, graph: Graph, base: str, node_id: str | None = None) -> list[str]:
    """On a ``bygg/<node>`` branch the builder may not move the goalposts.

    Specs may change only in the node's own status line, rule files only when
    the node owns them (the regelverk nodes), files
    outside the node's owned paths may not change, and ADRs may only be added.
    """
    if node_id is None:
        branch = current_branch(root)
        if not branch.startswith("bygg/"):
            return []
        node_id = branch.removeprefix("bygg/")
    node = graph.nodes.get(node_id)
    if node is None:
        return [f"noden {node_id} finns inte i specs/"]
    problems: list[str] = []
    # Compare the merge base with the working tree, so uncommitted work counts too.
    fork = _git(root, "merge-base", base, "HEAD").strip()
    changes = _git(root, "diff", "--name-status", fork).splitlines()
    own_spec = node.path.relative_to(root).as_posix()
    for line in changes:
        parts = line.split("\t")
        status, rel = parts[0], parts[-1]
        if rel == own_spec:
            diff = _git(root, "diff", "--unified=0", fork, "--", rel)
            body = [
                d for d in diff.splitlines() if d[:1] in "+-" and not d.startswith(("+++", "---"))
            ]
            if any(not d[1:].startswith("status:") for d in body):
                problems.append(f"{rel}: byggvarvet får bara ändra status-raden")
        elif rel.startswith("regelverk/") and owns_path(node, rel):
            continue
        elif rel.startswith(PROTECTED_DIRS):
            problems.append(f"{rel}: specar och regelverk ändras i en egen spec-PR")
        elif rel.startswith("docs/adr/"):
            if not status.startswith("A"):
                problems.append(f"{rel}: en ADR ändras aldrig, skriv en ny som ersätter den")
        elif rel not in SHARED_FILES and not owns_path(node, rel):
            problems.append(f"{rel}: ligger utanför nodens 'äger'")
    return problems
