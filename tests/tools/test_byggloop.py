"""Acceptance tests for the build loop, bound to specs/grund/byggloop.feature."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field
from pathlib import Path

import pytest
from byggloop import korning
from byggloop.fortnox import check_fortnox_read_only
from byggloop.hooks import edit_verdict
from byggloop.kontroller import check_drift, check_sizes
from byggloop.spec import BUILT, READY, Graph, Node, load_graph, pick, validate, write_idea
from pytest_bdd import given, parsers, scenarios, then, when

scenarios("grund/byggloop.feature")


def write_node(
    specs: Path,
    node_id: str,
    status: str = READY,
    deps: tuple[str, ...] = (),
    owns: tuple[str, ...] | None = None,
    alone: bool = False,
) -> None:
    path = specs / f"{node_id}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    owned = owns or (f"src/{node_id}/**",)
    header = [
        "---",
        f"id: {node_id}",
        f"titel: Nod {node_id}",
        f"status: {status}",
        f"beroenden: [{', '.join(deps)}]",
        "äger:",
        *[f"  - {o}" for o in owned],
        "kontext: []",
        f"ensam: {'true' if alone else 'false'}",
        "---",
        "",
        f"# {node_id}",
    ]
    path.write_text("\n".join(header) + "\n", encoding="utf-8")
    path.with_suffix(".feature").write_text(
        "# language: sv\nEgenskap: x\n  Scenario: y\n", encoding="utf-8"
    )


@dataclass
class Ctx:
    root: Path
    busy: list[Node] = field(default_factory=lambda: [])
    chosen: list[str] = field(default_factory=lambda: [])
    problems: list[str] = field(default_factory=lambda: [])
    files: list[str] = field(default_factory=lambda: [])
    node: str = ""
    phase: str = ""
    verdict: str | None = None
    first: list[str] = field(default_factory=lambda: [])
    second: list[str] = field(default_factory=lambda: [])

    @property
    def specs(self) -> Path:
        return self.root / "specs"

    def graph(self) -> Graph:
        return load_graph(self.specs)

    def conn(self) -> sqlite3.Connection:
        return korning.connect(self.root / ".bygg" / "körning.db")


@pytest.fixture
def ctx(tmp_path: Path) -> Ctx:
    (tmp_path / "specs").mkdir()
    return Ctx(root=tmp_path)


@given(
    parsers.parse(
        'en graf där "{a}" är byggd, "{b}" är klar för bygg och beror på "{a2}", '
        'och "{c}" är klar för bygg och beror på "{b2}"'
    )
)
def chain(ctx: Ctx, a: str, b: str, c: str) -> None:
    specs = ctx.specs
    write_node(specs, a, BUILT)
    write_node(specs, b, deps=(a,))
    write_node(specs, c, deps=(b,))


@given(parsers.parse('en graf där "{a}" beror på "{b}" och "{b2}" beror på "{a2}"'))
def cycle(ctx: Ctx, a: str, b: str) -> None:
    specs = ctx.specs
    write_node(specs, a, deps=(b,))
    write_node(specs, b, deps=(a,))


@given(parsers.parse('två noder klara för bygg som båda äger "{prefix}"'))
def overlapping(ctx: Ctx, prefix: str) -> None:
    specs = ctx.specs
    write_node(specs, "x", owns=(f"{prefix}x.py",))
    write_node(specs, "y", owns=(f"{prefix}**",))


@given(parsers.parse('en nod "{alone}" märkt ensam och en nod "{other}", båda klara för bygg'))
def alone_and_other(ctx: Ctx, alone: str, other: str) -> None:
    specs = ctx.specs
    write_node(specs, alone, alone=True)
    write_node(specs, other)


@given(parsers.parse('att "{node}" redan körs'))
def already_running(ctx: Ctx, node: str) -> None:
    ctx.busy = [ctx.graph().nodes[node]]


@given(parsers.parse('en nod "{node}" klar för bygg utan beroenden'))
@given(parsers.parse('en reserverad nod "{node}"'))
def single(ctx: Ctx, node: str) -> None:
    specs = ctx.specs
    write_node(specs, node)
    ctx.node = node


@when(parsers.parse("loopen väljer {count:d} noder"))
def choose(ctx: Ctx, count: int) -> None:
    ctx.chosen = [n.id for n in pick(ctx.graph(), count, ctx.busy)]


@when("grafen kontrolleras")
def check_graph(ctx: Ctx) -> None:
    ctx.problems = validate(ctx.graph(), ctx.root)


@when("två loopar reserverar en nod var")
def two_loops(ctx: Ctx) -> None:
    graph = ctx.graph()

    def choose_one(runs: list[korning.Run]) -> list[str]:
        busy = [graph.nodes[r.node] for r in runs]
        return [n.id for n in pick(graph, 1, busy)]

    ctx.first = korning.reserve(ctx.conn(), choose_one)
    ctx.second = korning.reserve(ctx.conn(), choose_one)


@given(parsers.parse('ett byggvarv för noden "{node}" i fas "{phase}"'))
def build_round(ctx: Ctx, node: str, phase: str) -> None:
    specs = ctx.specs
    write_node(specs, node, owns=("src/my_accountant/ledger/money.py", "tests/ledger/**"))
    ctx.node = node
    ctx.phase = phase


@when(parsers.parse('byggaren försöker ändra "{rel}"'))
def try_edit(ctx: Ctx, rel: str) -> None:
    ctx.verdict = edit_verdict(ctx.root, ctx.phase, ctx.node, rel, exists=True)


@when(parsers.parse("grinden är röd {times:d} gånger"))
def red_gate(ctx: Ctx, times: int) -> None:
    conn = ctx.conn()
    korning.reserve(conn, lambda _: [ctx.node])
    for _ in range(times):
        korning.record_gate(conn, ctx.node, passed=False)


@given(parsers.parse('en kontextfil "{rel}" med {lines:d} rader'))
@given(parsers.parse('filen "{rel}" som ingen nod äger'))
def a_file(ctx: Ctx, rel: str, lines: int = 1) -> None:
    path = ctx.root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("rad\n" * lines, encoding="utf-8")
    ctx.files = [rel]


@when("storleksbudgeten kontrolleras")
def sizes(ctx: Ctx) -> None:
    ctx.problems = check_sizes(ctx.root, ctx.files)


@when("driften kontrolleras")
def drift(ctx: Ctx) -> None:
    ctx.problems = check_drift(ctx.root, Graph(), ctx.files)


@then(parsers.parse('väljs bara "{node}"'))
def only(ctx: Ctx, node: str) -> None:
    assert ctx.chosen == [node]


@then(parsers.parse("väljs {count:d} nod"))
def count_chosen(ctx: Ctx, count: int) -> None:
    assert len(ctx.chosen) == count


@then("väljs ingen nod")
def none_chosen(ctx: Ctx) -> None:
    assert ctx.chosen == []


@then(parsers.parse('får bara den första loopen "{node}"'))
def first_wins(ctx: Ctx, node: str) -> None:
    assert ctx.first == [node]
    assert ctx.second == []


@then("stoppas ändringen")
def blocked(ctx: Ctx) -> None:
    assert ctx.verdict is not None


@then(parsers.parse('är noden i fas "{phase}" och loopen frågar dig'))
def stuck(ctx: Ctx, phase: str) -> None:
    run = korning.get_run(ctx.conn(), ctx.node)
    assert run is not None
    assert run.phase == phase
    assert run.rounds == korning.MAX_ROUNDS


@then(parsers.parse('rapporteras "{rel}"'))
def reported(ctx: Ctx, rel: str) -> None:
    assert any(rel in p for p in ctx.problems)


@given(parsers.parse('en nod "{a}" med status "{sa}" och en nod "{b}" med status "{sb}"'))
def two_statuses(ctx: Ctx, a: str, sa: str, b: str, sb: str) -> None:
    write_node(ctx.specs, a, sa)
    write_node(ctx.specs, b, sb)


@given(parsers.parse('en nod "{node}" med status "{status}" som har öppna frågor'))
def open_questions(ctx: Ctx, node: str, status: str) -> None:
    write_node(ctx.specs, node, status)
    path = ctx.specs / f"{node}.md"
    path.write_text(path.read_text(encoding="utf-8") + "\n## Öppna frågor\n\n1. ?\n")


@given(parsers.parse('raderna "{first}" och "{second}"'))
def idea_lines(ctx: Ctx, first: str, second: str) -> None:
    ctx.files = [first, second]


@when(parsers.parse('idéerna läggs till i området "{area}"'))
def add_ideas(ctx: Ctx, area: str) -> None:
    for line in ctx.files:
        write_idea(ctx.specs, area, line)


@then(parsers.parse('finns {count:d} specar med status "{status}" i "{folder}"'))
def specs_with_status(ctx: Ctx, count: int, status: str, folder: str) -> None:
    area = folder.removeprefix("specs/")
    nodes = [n for n in ctx.graph().nodes.values() if n.id.startswith(area + "/")]
    assert len(nodes) == count
    assert all(n.status == status for n in nodes)


@then("grafen är giltig")
def graph_valid(ctx: Ctx) -> None:
    assert validate(ctx.graph(), ctx.root) == []


@given(parsers.re(r'filen "(?P<rel>[^"]+)" med koden "(?P<code>.+)"'))
def file_with_code(ctx: Ctx, rel: str, code: str) -> None:
    path = ctx.root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(code + "\n", encoding="utf-8")
    ctx.files = [rel]


@when("läsningen från Fortnox kontrolleras")
def fortnox_read_only(ctx: Ctx) -> None:
    ctx.problems = check_fortnox_read_only(ctx.root, ctx.files)


@then("rapporteras inget")
def nothing_reported(ctx: Ctx) -> None:
    assert ctx.problems == []
