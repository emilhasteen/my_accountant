"""Command line for the build loop: ``python3 tools/bygg.py <kommando>``."""

from __future__ import annotations

import argparse
import re
import sqlite3
import subprocess
import sys
from pathlib import Path

from . import hooks, korning
from .grind import gate
from .spec import (
    BUILT,
    STATUSES,
    Graph,
    Node,
    SpecError,
    load_graph,
    pick,
    validate,
    write_idea,
)


def _root() -> Path:
    return korning.worktree_root(Path.cwd())


def _graph(root: Path) -> Graph:
    return load_graph(root / "specs")


def _conn(root: Path) -> sqlite3.Connection:
    return korning.connect(korning.db_path(root))


def cmd_status(_: argparse.Namespace) -> int:
    root = _root()
    graph = _graph(root)
    conn = _conn(root)
    runs = {r.node: r for r in korning.active_runs(conn)}
    ready = {n.id for n in graph.ready()}
    for status in STATUSES:
        nodes = sorted((n for n in graph.nodes.values() if n.status == status), key=lambda n: n.id)
        print(f"\n{status} ({len(nodes)})")
        for node in nodes:
            notes: list[str] = []
            run = runs.get(node.id)
            if run:
                notes.append(f"körs: fas {run.phase}, varv {run.rounds}/{korning.MAX_ROUNDS}")
            elif node.id in ready:
                notes.append("redo att byggas")
            blockers = graph.blockers(node)
            if blockers and status != BUILT:
                notes.append("väntar på " + ", ".join(blockers))
            if node.alone:
                notes.append("ensam")
            suffix = f"  [{'; '.join(notes)}]" if notes else ""
            print(f"  {node.id:44} {node.title}{suffix}")
    built = sum(1 for n in graph.nodes.values() if n.status == BUILT)
    print(f"\n{built} av {len(graph.nodes)} noder byggda, {len(ready)} redo att byggas.")
    costs = korning.cost_per_node(conn)
    if costs:
        total = sum(c[2] for c in costs)
        mean = total / len(costs)
        print(f"Kostnad hittills: {total:.2f} USD, snitt {mean:.2f} USD per nod. Dyrast:")
        for node_id, tokens, usd in costs[:5]:
            hint = "  <- kandidat att dela upp" if usd > 2 * mean and len(costs) > 2 else ""
            print(f"  {node_id:42} {tokens:>10} tokens {usd:8.2f} USD{hint}")
    return 0


def cmd_ide(args: argparse.Namespace) -> int:
    """Create one spec with status idé per non-empty line on stdin."""
    root = _root()
    lines = [ln.strip().lstrip("-*0123456789.) ").strip() for ln in sys.stdin.read().splitlines()]
    for sentence in (ln for ln in lines if ln):
        path = write_idea(root / "specs", args.omrade, sentence)
        print(path.relative_to(root).as_posix())
    return 0


def cmd_kontrollera(_: argparse.Namespace) -> int:
    root = _root()
    try:
        problems = validate(_graph(root), root)
    except SpecError as err:
        problems = [str(err)]
    for p in problems:
        print(p)
    if not problems:
        print("Grafen är giltig.")
    return 1 if problems else 0


def _busy_nodes(graph: Graph, runs: list[korning.Run]) -> list[Node]:
    return [graph.nodes[r.node] for r in runs if r.node in graph.nodes]


def cmd_nasta(args: argparse.Namespace) -> int:
    root = _root()
    graph = _graph(root)
    busy = _busy_nodes(graph, korning.active_runs(_conn(root)))
    for node in pick(graph, args.antal, busy):
        print(node.id)
    return 0


def cmd_reservera(args: argparse.Namespace) -> int:
    root = _root()
    graph = _graph(root)

    def choose(runs: list[korning.Run]) -> list[str]:
        busy = _busy_nodes(graph, runs)
        if args.noder:
            return [n.id for n in pick(graph, len(args.noder), busy, set(args.noder))]
        return [n.id for n in pick(graph, args.antal, busy)]

    got = korning.reserve(_conn(root), choose)
    for node_id in got:
        print(node_id)
    if not got:
        print("Ingen nod kunde reserveras.", file=sys.stderr)
        return 1
    return 0


def _git(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", *args], cwd=root, capture_output=True, text=True)


def cmd_starta(args: argparse.Namespace) -> int:
    """Attach the current worktree to a reserved node.

    Every phase runs in a fresh worktree, so the work lives on the remote
    branch ``bygg/<nod>``. If it exists, the worktree is moved to it.
    """
    root = _root()
    conn = _conn(root)
    run = korning.get_run(conn, args.nod)
    if run is None or run.phase not in korning.ACTIVE_PHASES:
        print(f"{args.nod} är inte reserverad. Kör reservera först.", file=sys.stderr)
        return 1
    branch = f"bygg/{args.nod}"
    if _git(root, "fetch", "origin", branch).returncode == 0:
        if _git(root, "status", "--porcelain").stdout.strip():
            print("Worktreen har ocommittade ändringar. Avbryter.", file=sys.stderr)
            return 1
        _git(root, "reset", "--hard", "FETCH_HEAD")
        origin = f"fortsätter från origin/{branch}"
    else:
        _git(root, "fetch", "origin", "main")
        _git(root, "reset", "--hard", "origin/main")
        origin = "ny gren från origin/main"
    korning.attach(conn, args.nod, root, branch)
    print(f"{args.nod}: fas {run.phase}, varv {run.rounds}, {origin}.")
    print(f"Pusha med: git push origin HEAD:refs/heads/{branch}")
    return 0


def cmd_fas(args: argparse.Namespace) -> int:
    korning.set_phase(_conn(_root()), args.nod, args.fas)
    return 0


def cmd_grind(_: argparse.Namespace) -> int:
    passed, text = gate(Path.cwd())
    print(text)
    return 0 if passed else 1


def cmd_varv(args: argparse.Namespace) -> int:
    run = korning.add_round(_conn(_root()), args.nod)
    print(f"{run.node}: varv {run.rounds} av {korning.MAX_ROUNDS}, fas {run.phase}.")
    return 0


def cmd_byggd(args: argparse.Namespace) -> int:
    root = _root()
    node = _graph(root).nodes.get(args.nod)
    if node is None:
        print(f"Noden {args.nod} finns inte.", file=sys.stderr)
        return 1
    text = node.path.read_text(encoding="utf-8")
    updated = re.sub(r"(?m)^status:.*$", f"status: {BUILT}", text, count=1)
    node.path.write_text(updated, encoding="utf-8")
    korning.set_phase(_conn(root), args.nod, "byggd")
    print(f"{args.nod}: status {BUILT} i {node.path.relative_to(root)}.")
    return 0


def cmd_slapp(args: argparse.Namespace) -> int:
    korning.release(_conn(_root()), args.nod)
    return 0


def cmd_kostnad(args: argparse.Namespace) -> int:
    korning.record_cost(
        _conn(_root()), args.nod, args.agent, args.modell, args.tokens_in, args.tokens_ut, args.usd
    )
    return 0


def cmd_hook(args: argparse.Namespace) -> int:
    return hooks.pre_tool_use() if args.namn == "pretooluse" else hooks.stop()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="bygg", description="Byggloopens verktyg.")
    sub = parser.add_subparsers(dest="kommando", required=True)
    sub.add_parser("status", help="visa grafen, körningar och kostnad").set_defaults(f=cmd_status)
    sub.add_parser("kontrollera", help="validera specgrafen").set_defaults(f=cmd_kontrollera)
    p = sub.add_parser("nasta", help="visa nästa noder som kan byggas")
    p.add_argument("--antal", type=int, default=1)
    p.set_defaults(f=cmd_nasta)
    p = sub.add_parser("reservera", help="reservera noder atomärt")
    p.add_argument("noder", nargs="*")
    p.add_argument("--antal", type=int, default=1)
    p.set_defaults(f=cmd_reservera)
    p = sub.add_parser("starta", help="koppla en reserverad nod till aktuell worktree")
    p.add_argument("nod")
    p.set_defaults(f=cmd_starta)
    p = sub.add_parser("fas", help="byt fas för en nod")
    p.add_argument("nod")
    p.add_argument("fas", choices=korning.PHASES)
    p.set_defaults(f=cmd_fas)
    sub.add_parser("grind", help="kör make gate och spara resultatet").set_defaults(f=cmd_grind)
    p = sub.add_parser("varv", help="räkna ett misslyckat varv, t.ex. underkänd granskning")
    p.add_argument("nod")
    p.set_defaults(f=cmd_varv)
    p = sub.add_parser("byggd", help="sätt status byggd i nodens spec")
    p.add_argument("nod")
    p.set_defaults(f=cmd_byggd)
    p = sub.add_parser("ide", help="skapa en idé-spec per rad på stdin")
    p.add_argument("--omrade", default="ideer", help="mapp under specs/, t.ex. mcp")
    p.set_defaults(f=cmd_ide)
    p = sub.add_parser("slapp", help="släpp en reservation")
    p.add_argument("nod")
    p.set_defaults(f=cmd_slapp)
    p = sub.add_parser("kostnad", help="spara tokens och kostnad för en nod")
    p.add_argument("nod")
    p.add_argument("--agent", required=True)
    p.add_argument("--modell")
    p.add_argument("--tokens-in", type=int, default=0)
    p.add_argument("--tokens-ut", type=int, default=0)
    p.add_argument("--usd", type=float, default=0.0)
    p.set_defaults(f=cmd_kostnad)
    p = sub.add_parser("hook", help="ingång för Claude Code-hooks")
    p.add_argument("namn", choices=("pretooluse", "stop"))
    p.set_defaults(f=cmd_hook)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return int(args.f(args))
