"""Claude Code hook entry points.

Both hooks do nothing outside a build run, so ordinary sessions in the repo
are not affected. A build run is a row in the run state whose worktree is
the worktree the hook fires in.

Exit code 2 blocks the tool call (PreToolUse) or the stop (Stop and
SubagentStop), and the text on stderr is shown to Claude.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

from . import korning
from .grind import gate
from .kontroller import SHARED_FILES
from .spec import load_graph, owns_path

EDIT_TOOLS = ("Edit", "Write", "MultiEdit", "NotebookEdit")
BLOCK = 2


def _read_input() -> dict[str, Any]:
    raw = sys.stdin.read()
    if not raw.strip():
        return {}
    data: object = json.loads(raw)
    return data if isinstance(data, dict) else {}  # type: ignore[return-value]


def _cwd(data: dict[str, Any]) -> Path:
    cwd = data.get("cwd")
    return Path(cwd) if isinstance(cwd, str) else Path.cwd()


def edit_verdict(root: Path, phase: str, node_id: str, rel: str, exists: bool) -> str | None:
    """Return why an edit is refused during a build run, or None to allow it."""
    if rel.startswith("../"):
        return f"{rel}: ligger utanför nodens worktree."
    graph = load_graph(root / "specs")
    node = graph.nodes.get(node_id)
    if node is None:
        return f"Noden {node_id} finns inte i specs/."
    rule_node_owns = rel.startswith("regelverk/") and owns_path(node, rel)
    if (rel.startswith(("specs/", "regelverk/")) and not rule_node_owns) or rel == "CLAUDE.md":
        return (
            f"{rel}: specar, regelverk och CLAUDE.md är låsta under ett byggvarv. "
            "Föreslå ändringen i PR-beskrivningen så blir den en egen spec-PR."
        )
    if rel.startswith(".claude/"):
        return f"{rel}: byggloopens egna filer ändras inte under ett byggvarv."
    if rel.startswith("docs/adr/"):
        return None if not exists else f"{rel}: en ADR ändras aldrig. Skriv en ny som ersätter den."
    if phase not in ("tester", "implementation"):
        return f"Noden {node_id} är i fas '{phase}' och tar inte emot ändringar nu."
    if rel not in SHARED_FILES and not owns_path(node, rel):
        return f"{rel}: ligger utanför {node_id}:s 'äger'. Två loopar får aldrig röra samma filer."
    is_test = rel.startswith("tests/")
    if phase == "tester" and not is_test and rel not in SHARED_FILES:
        return (
            f"{rel}: fas tester. Skriv testerna först; implementationen kommer efter godkännandet."
        )
    if phase == "implementation" and is_test:
        return f"{rel}: testerna är godkända och låsta. Ändra koden, inte testet."
    return None


def pre_tool_use() -> int:
    data = _read_input()
    if data.get("tool_name") not in EDIT_TOOLS:
        return 0
    tool_input = data.get("tool_input")
    if not isinstance(tool_input, dict):
        return 0
    params: dict[str, Any] = tool_input  # type: ignore[assignment]
    target = params.get("file_path") or params.get("notebook_path")
    if not isinstance(target, str):
        return 0
    path = Path(target)
    path = path if path.is_absolute() else _cwd(data) / path
    start = path.parent
    while not start.exists() and start != start.parent:
        start = start.parent
    try:
        root = korning.worktree_root(start)
        conn = korning.connect(korning.db_path(root))
    except Exception:  # outside git: nothing to guard
        return 0
    run = korning.run_for_worktree(conn, root)
    if run is None:
        return 0
    try:
        rel = path.resolve().relative_to(root).as_posix()
    except ValueError:
        rel = "../" + path.name
    reason = edit_verdict(root, run.phase, run.node, rel, path.exists())
    if reason is None:
        return 0
    print(reason, file=sys.stderr)
    return BLOCK


def stop() -> int:
    data = _read_input()
    try:
        root = korning.worktree_root(_cwd(data))
        conn = korning.connect(korning.db_path(root))
    except Exception:  # outside git: nothing to guard
        return 0
    run = korning.run_for_worktree(conn, root)
    if run is None or run.phase not in ("tester", "implementation"):
        return 0
    passed, text = gate(root)
    if passed:
        return 0
    after = korning.get_run(conn, run.node)
    if after is not None and after.phase == "fast":
        # Third red round: let the agent stop so the loop can ask Emil.
        return 0
    print(text, file=sys.stderr)
    return BLOCK
