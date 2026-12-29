"""``make gate``: every check in one place, with short output.

Only the names of failing steps and the first lines of each error are
printed (at most about 40 lines). The full log goes to ``.bygg/grind.log``
in the current worktree, for the agent to read only when it needs to.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from . import korning
from .fortnox import check_fortnox_read_only
from .kontroller import check_build_diff, check_drift, check_sizes, repo_files
from .spec import SpecError, load_graph, validate

MAX_LINES = 40
LINES_PER_FAILURE = 8


@dataclass(frozen=True)
class StepResult:
    name: str
    ok: bool
    output: str


def _python_step(name: str, check: Callable[[], list[str]]) -> StepResult:
    try:
        problems = check()
    except SpecError as err:
        problems = [str(err)]
    except subprocess.CalledProcessError as err:
        problems = [f"{' '.join(err.cmd)} misslyckades: {(err.stderr or '').strip()[:200]}"]
    return StepResult(name, not problems, "\n".join(problems))


def _tool_step(name: str, args: list[str], root: Path) -> StepResult:
    if shutil.which("uv") is None:
        return StepResult(name, False, "uv saknas: installera https://docs.astral.sh/uv/")
    proc = subprocess.run(
        ["uv", "run", "--locked", "--quiet", *args],
        cwd=root,
        capture_output=True,
        text=True,
    )
    return StepResult(name, proc.returncode == 0, (proc.stdout + proc.stderr).strip())


def _has_python_tests(root: Path) -> bool:
    return any((root / "tests").rglob("test_*.py"))


def run_gate(
    root: Path, base: str | None, expect_red_tests: bool = False, node_id: str | None = None
) -> list[StepResult]:
    """Run every check. In phase ``tester`` the new tests must fail, because
    the implementation does not exist yet; a green suite then means the tests
    test nothing new."""
    specs = root / "specs"
    results: list[StepResult] = []
    files = repo_files(root)
    try:
        graph = load_graph(specs)
    except SpecError as err:
        graph = None
        results.append(StepResult("specgraf", False, str(err)))
    if graph is not None:
        loaded = graph
        results.append(_python_step("specgraf", lambda: validate(loaded, root)))
        results.append(_python_step("drift", lambda: check_drift(root, loaded, files)))
        if base:
            results.append(
                _python_step("diffvakt", lambda: check_build_diff(root, loaded, base, node_id))
            )
    results.append(
        _python_step("fortnox bara läsning", lambda: check_fortnox_read_only(root, files))
    )
    results.append(_python_step("storleksbudget", lambda: check_sizes(root, files)))
    results.append(_tool_step("ruff", ["ruff", "check", "."], root))
    results.append(_tool_step("ruff format", ["ruff", "format", "--check", "."], root))
    if expect_red_tests:
        # The tests import code that does not exist yet; pyright runs in implementation.
        results.append(StepResult("pyright (hoppas över i fas tester)", True, ""))
    else:
        results.append(_tool_step("pyright", ["pyright"], root))
    if _has_python_tests(root):
        tests = _tool_step("pytest", ["pytest", "-q", "-p", "no:cacheprovider"], root)
        if expect_red_tests:
            note = "Fas tester: testerna ska vara röda tills implementationen finns."
            tests = StepResult("pytest (ska vara röd)", not tests.ok, f"{note}\n{tests.output}")
        results.append(tests)
    return results


def summarize(results: list[StepResult]) -> str:
    lines: list[str] = []
    failed = [r for r in results if not r.ok]
    for r in results:
        lines.append(f"{'✓' if r.ok else '✗'} {r.name}")
    for r in failed:
        lines.append(f"--- {r.name} ---")
        lines.extend(r.output.splitlines()[:LINES_PER_FAILURE])
    if failed:
        lines.append(f"Grinden är röd ({len(failed)} steg). Hela loggen: .bygg/grind.log")
    else:
        lines.append("Grinden är grön.")
    if len(lines) > MAX_LINES:
        lines = [*lines[: MAX_LINES - 1], "… (avkortat, se .bygg/grind.log)"]
    return "\n".join(lines)


def write_log(root: Path, results: list[StepResult]) -> Path:
    log = root / ".bygg" / "grind.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    parts = [f"==== {r.name}: {'ok' if r.ok else 'FEL'} ====\n{r.output}\n" for r in results]
    log.write_text("\n".join(parts), encoding="utf-8")
    return log


def gate(start: Path, record: bool = True) -> tuple[bool, str]:
    """Run the gate in the worktree that contains ``start``.

    When the worktree belongs to an active build run, the result is stored in
    the run state, and a red gate costs one round.
    """
    root = korning.worktree_root(start)
    base = os.environ.get("BYGG_BAS")
    if base is None and root != korning.main_checkout(start).resolve():
        base = "origin/main"
    conn = korning.connect(korning.db_path(root))
    run = korning.run_for_worktree(conn, root)
    expect_red = run is not None and run.phase == "tester"
    results = run_gate(root, base, expect_red_tests=expect_red, node_id=run.node if run else None)
    write_log(root, results)
    passed = all(r.ok for r in results)
    text = summarize(results)
    if record and run is not None:
        after = korning.record_gate(conn, run.node, passed)
        if not passed:
            text += f"\nNod {after.node}: varv {after.rounds} av {korning.MAX_ROUNDS}."
    return passed, text
