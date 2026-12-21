"""Run state for the build loop in a git-ignored SQLite file.

The file only exists to resume an interrupted run and to measure cost per
node. It can be deleted at any time without losing anything that matters:
specs and git remain the truth.
"""

from __future__ import annotations

import sqlite3
import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

MAX_ROUNDS = 3
PHASES = ("tester", "godkännande", "implementation", "granskning", "fast", "byggd")
ACTIVE_PHASES = ("tester", "godkännande", "implementation", "granskning", "fast")

SCHEMA = """
CREATE TABLE IF NOT EXISTS korning (
    nod TEXT PRIMARY KEY,
    fas TEXT NOT NULL,
    varv INTEGER NOT NULL DEFAULT 0,
    worktree TEXT,
    gren TEXT,
    senaste_grind TEXT,
    startad TEXT NOT NULL DEFAULT (datetime('now')),
    uppdaterad TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS kostnad (
    id INTEGER PRIMARY KEY,
    nod TEXT NOT NULL,
    agent TEXT NOT NULL,
    modell TEXT,
    tokens_in INTEGER NOT NULL DEFAULT 0,
    tokens_ut INTEGER NOT NULL DEFAULT 0,
    usd REAL NOT NULL DEFAULT 0,
    tid TEXT NOT NULL DEFAULT (datetime('now'))
);
"""


@dataclass(frozen=True)
class Run:
    node: str
    phase: str
    rounds: int
    worktree: str | None
    branch: str | None
    last_gate: str | None


def main_checkout(start: Path) -> Path:
    """The main checkout, also when ``start`` is inside a linked worktree."""
    common = subprocess.run(
        ["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
        cwd=start,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    return Path(common).parent


def worktree_root(start: Path) -> Path:
    top = subprocess.run(
        ["git", "rev-parse", "--show-toplevel"],
        cwd=start,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    return Path(top).resolve()


def db_path(start: Path) -> Path:
    return main_checkout(start) / ".bygg" / "körning.db"


def connect(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=30, isolation_level=None)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.executescript(SCHEMA)
    return conn


def _row(row: tuple[str, str, int, str | None, str | None, str | None]) -> Run:
    return Run(row[0], row[1], row[2], row[3], row[4], row[5])


_COLUMNS = "nod, fas, varv, worktree, gren, senaste_grind"


def active_runs(conn: sqlite3.Connection) -> list[Run]:
    marks = ",".join("?" * len(ACTIVE_PHASES))
    rows = conn.execute(
        f"SELECT {_COLUMNS} FROM korning WHERE fas IN ({marks}) ORDER BY nod",
        ACTIVE_PHASES,
    ).fetchall()
    return [_row(r) for r in rows]


def get_run(conn: sqlite3.Connection, node: str) -> Run | None:
    row = conn.execute(f"SELECT {_COLUMNS} FROM korning WHERE nod = ?", (node,)).fetchone()
    return _row(row) if row else None


def run_for_worktree(conn: sqlite3.Connection, worktree: Path) -> Run | None:
    marks = ",".join("?" * len(ACTIVE_PHASES))
    row = conn.execute(
        f"SELECT {_COLUMNS} FROM korning WHERE worktree = ? AND fas IN ({marks})",
        (str(worktree.resolve()), *ACTIVE_PHASES),
    ).fetchone()
    return _row(row) if row else None


def reserve(conn: sqlite3.Connection, choose: Callable[[list[Run]], list[str]]) -> list[str]:
    """Atomically pick and reserve nodes.

    ``choose`` gets the active runs and returns node ids to take. It runs
    inside a write transaction, so two loops can never take the same node or
    two overlapping nodes.
    """
    conn.execute("BEGIN IMMEDIATE")
    try:
        got = [n for n in choose(active_runs(conn)) if not _is_active(conn, n)]
        for node in got:
            conn.execute(
                "INSERT INTO korning (nod, fas, varv) VALUES (?, 'tester', 0) "
                "ON CONFLICT(nod) DO UPDATE SET fas='tester', varv=0, worktree=NULL, "
                "gren=NULL, senaste_grind=NULL, uppdaterad=datetime('now')",
                (node,),
            )
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    return got


def _is_active(conn: sqlite3.Connection, node: str) -> bool:
    run = get_run(conn, node)
    return run is not None and run.phase in ACTIVE_PHASES


def attach(conn: sqlite3.Connection, node: str, worktree: Path, branch: str) -> None:
    conn.execute(
        "UPDATE korning SET worktree = ?, gren = ?, uppdaterad = datetime('now') WHERE nod = ?",
        (str(worktree.resolve()), branch, node),
    )


def set_phase(conn: sqlite3.Connection, node: str, phase: str) -> None:
    if phase not in PHASES:
        raise ValueError(f"okänd fas '{phase}' (tillåtna: {', '.join(PHASES)})")
    conn.execute(
        "UPDATE korning SET fas = ?, uppdaterad = datetime('now') WHERE nod = ?",
        (phase, node),
    )


def record_gate(conn: sqlite3.Connection, node: str, passed: bool) -> Run:
    """Store a gate result. A red gate costs one round; the third red round
    moves the node to phase ``fast`` so the loop stops and asks."""
    if passed:
        conn.execute(
            "UPDATE korning SET senaste_grind = 'grön', uppdaterad = datetime('now') WHERE nod = ?",
            (node,),
        )
    else:
        conn.execute(
            "UPDATE korning SET senaste_grind = 'röd', varv = varv + 1, "
            "fas = CASE WHEN varv + 1 >= ? THEN 'fast' ELSE fas END, "
            "uppdaterad = datetime('now') WHERE nod = ?",
            (MAX_ROUNDS, node),
        )
    run = get_run(conn, node)
    assert run is not None
    return run


def add_round(conn: sqlite3.Connection, node: str) -> Run:
    """Count a round that failed for another reason, such as a rejected review."""
    conn.execute(
        "UPDATE korning SET varv = varv + 1, "
        "fas = CASE WHEN varv + 1 >= ? THEN 'fast' ELSE fas END, "
        "uppdaterad = datetime('now') WHERE nod = ?",
        (MAX_ROUNDS, node),
    )
    run = get_run(conn, node)
    assert run is not None
    return run


def release(conn: sqlite3.Connection, node: str) -> None:
    conn.execute("DELETE FROM korning WHERE nod = ?", (node,))


def record_cost(
    conn: sqlite3.Connection,
    node: str,
    agent: str,
    model: str | None,
    tokens_in: int,
    tokens_out: int,
    usd: float,
) -> None:
    conn.execute(
        "INSERT INTO kostnad (nod, agent, modell, tokens_in, tokens_ut, usd) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (node, agent, model, tokens_in, tokens_out, usd),
    )


def cost_per_node(conn: sqlite3.Connection) -> list[tuple[str, int, float]]:
    rows = conn.execute(
        "SELECT nod, SUM(tokens_in + tokens_ut), SUM(usd) FROM kostnad "
        "GROUP BY nod ORDER BY SUM(usd) DESC"
    ).fetchall()
    return [(str(r[0]), int(r[1]), float(r[2])) for r in rows]
