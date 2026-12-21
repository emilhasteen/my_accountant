"""Parse spec headers and treat them as the build graph.

A spec is ``specs/<area>/<node>.md`` with a front matter block between two
``---`` lines, plus an acceptance file ``specs/<area>/<node>.feature``.
The header uses a small YAML subset so the tooling needs only the stdlib.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Union  # noqa: UP035 - Python 3.9 needs these at runtime

IDEA = "idé"
DRAFT = "utkast"
READY = "klar för bygg"
BUILT = "byggd"
STATUSES = (IDEA, DRAFT, READY, BUILT)
BASE_KEYS = ("id", "titel", "status")
FULL_KEYS = ("beroenden", "äger", "kontext", "ensam")
ListOrScalar = Union[str, bool, List[str]]  # noqa: UP006, UP007 - runs on Python 3.9 too


class SpecError(Exception):
    """A spec file or the graph as a whole is invalid."""


@dataclass(frozen=True)
class Node:
    id: str
    title: str
    status: str
    depends_on: tuple[str, ...]
    owns: tuple[str, ...]
    context: tuple[str, ...]
    alone: bool
    path: Path
    feature: Path


@dataclass
class Graph:
    nodes: dict[str, Node] = field(default_factory=lambda: {})

    def blockers(self, node: Node) -> list[str]:
        """Dependencies that are not built yet."""
        return [d for d in node.depends_on if d not in self.nodes or self.nodes[d].status != BUILT]

    def ready(self) -> list[Node]:
        """Nodes marked klar för bygg whose dependencies are all built.

        These are the only nodes the loop ever picks.
        """
        return [
            n
            for n in sorted(self.nodes.values(), key=lambda n: n.id)
            if n.status == READY and not self.blockers(n)
        ]


def _scalar(raw: str) -> str | bool:
    value = raw.strip()
    if value in ("true", "false"):
        return value == "true"
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        return value[1:-1]
    return value


def parse_header(text: str, where: str) -> dict[str, ListOrScalar]:
    """Parse the front matter at the top of a spec file."""
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        raise SpecError(f"{where}: saknar header (första raden ska vara ---)")
    try:
        end = lines.index("---", 1)
    except ValueError:
        raise SpecError(f"{where}: headern avslutas aldrig med ---") from None
    data: dict[str, ListOrScalar] = {}
    current: str | None = None
    for number, line in enumerate(lines[1:end], start=2):
        stripped = line.split(" #", 1)[0].rstrip()
        if not stripped.strip() or stripped.lstrip().startswith("#"):
            continue
        item = re.match(r"^\s+-\s+(.*)$", stripped)
        if item:
            target = data.get(current) if current else None
            if not isinstance(target, list):
                raise SpecError(f"{where}:{number}: listpunkt utan nyckel")
            target.append(str(_scalar(item.group(1))))
            continue
        pair = re.match(r"^([^\s:]+):\s*(.*)$", stripped)
        if not pair:
            raise SpecError(f"{where}:{number}: kan inte tolka raden: {line!r}")
        key, rest = pair.group(1), pair.group(2)
        current = key
        if rest == "":
            data[key] = []
        elif rest.startswith("[") and rest.endswith("]"):
            inner = rest[1:-1].strip()
            data[key] = [str(_scalar(v)) for v in inner.split(",")] if inner else []
        else:
            data[key] = _scalar(rest)
    return data


def _as_list(data: dict[str, ListOrScalar], key: str, where: str) -> tuple[str, ...]:
    value = data.get(key, [])
    if not isinstance(value, list):
        raise SpecError(f"{where}: '{key}' ska vara en lista")
    return tuple(value)


def load_node(path: Path, specs_dir: Path) -> Node:
    where = str(path)
    data = parse_header(path.read_text(encoding="utf-8"), where)
    missing = [k for k in BASE_KEYS if k not in data]
    if data.get("status") != IDEA:
        missing += [k for k in FULL_KEYS if k not in data]
    if missing:
        raise SpecError(f"{where}: saknar nycklar: {', '.join(missing)}")
    expected_id = path.relative_to(specs_dir).with_suffix("").as_posix()
    node_id = data["id"]
    if node_id != expected_id:
        raise SpecError(f"{where}: id ska vara '{expected_id}', inte '{node_id}'")
    status = data["status"]
    if status not in STATUSES:
        raise SpecError(f"{where}: okänd status '{status}' (tillåtna: {', '.join(STATUSES)})")
    alone = data.get("ensam", False)
    if not isinstance(alone, bool):
        raise SpecError(f"{where}: 'ensam' ska vara true eller false")
    return Node(
        id=expected_id,
        title=str(data["titel"]),
        status=str(status),
        depends_on=_as_list(data, "beroenden", where),
        owns=_as_list(data, "äger", where),
        context=_as_list(data, "kontext", where),
        alone=alone,
        path=path,
        feature=path.with_suffix(".feature"),
    )


def spec_files(specs_dir: Path) -> list[Path]:
    """Every node spec. README.md files at any level are documentation."""
    return sorted(p for p in specs_dir.rglob("*.md") if p.name != "README.md")


def load_graph(specs_dir: Path) -> Graph:
    graph = Graph()
    for path in spec_files(specs_dir):
        node = load_node(path, specs_dir)
        graph.nodes[node.id] = node
    return graph


def validate(graph: Graph, root: Path) -> list[str]:
    """Return every problem with the graph; an empty list means it is valid."""
    problems: list[str] = []
    for node in graph.nodes.values():
        for dep in node.depends_on:
            if dep not in graph.nodes:
                problems.append(f"{node.id}: beroendet '{dep}' finns inte")
        for ctx in node.context:
            if not (root / ctx).exists():
                problems.append(f"{node.id}: kontextfilen '{ctx}' finns inte")
        if node.status == IDEA:
            continue
        if not node.feature.exists():
            problems.append(f"{node.id}: acceptansfilen {node.feature.name} saknas")
            continue
        if node.status in (READY, BUILT):
            if "Scenario" not in node.feature.read_text(encoding="utf-8"):
                problems.append(f"{node.id}: status {node.status} kräver minst ett scenario")
            if not node.owns:
                problems.append(f"{node.id}: 'äger' är tom")
            if "## Öppna frågor" in node.path.read_text(encoding="utf-8"):
                problems.append(f"{node.id}: status {node.status} men har öppna frågor kvar")
        if node.status == BUILT:
            for dep in graph.blockers(node):
                problems.append(f"{node.id}: är byggd men beroendet '{dep}' är inte byggt")
    cycle = find_cycle(graph)
    if cycle:
        problems.append("cykel i grafen: " + " -> ".join(cycle))
    return problems


def find_cycle(graph: Graph) -> list[str] | None:
    state: dict[str, int] = {}
    stack: list[str] = []

    def visit(node_id: str) -> list[str] | None:
        state[node_id] = 1
        stack.append(node_id)
        for dep in graph.nodes[node_id].depends_on:
            if dep not in graph.nodes:
                continue
            if state.get(dep) == 1:
                return [*stack[stack.index(dep) :], dep]
            if dep not in state:
                found = visit(dep)
                if found:
                    return found
        stack.pop()
        state[node_id] = 2
        return None

    for node_id in sorted(graph.nodes):
        if node_id not in state:
            found = visit(node_id)
            if found:
                return found
    return None


def glob_to_regex(pattern: str) -> re.Pattern[str]:
    """Translate a path glob where ``**`` spans directories and ``*`` does not."""
    out = ""
    i = 0
    while i < len(pattern):
        if pattern.startswith("**/", i):
            out += "(?:.*/)?"
            i += 3
        elif pattern.startswith("**", i):
            out += ".*"
            i += 2
        elif pattern[i] == "*":
            out += "[^/]*"
            i += 1
        elif pattern[i] == "?":
            out += "[^/]"
            i += 1
        else:
            out += re.escape(pattern[i])
            i += 1
    return re.compile(out + r"\Z")


def owns_path(node: Node, rel_path: str) -> bool:
    return any(glob_to_regex(p).match(rel_path) for p in node.owns)


def _static_prefix(pattern: str) -> str:
    cut = len(pattern)
    for ch in "*?[":
        pos = pattern.find(ch)
        if pos != -1:
            cut = min(cut, pos)
    return pattern[:cut]


def overlaps(a: Node, b: Node) -> bool:
    """Conservative check: two globs overlap if one static prefix contains the other."""
    for pa in a.owns:
        for pb in b.owns:
            xa, xb = _static_prefix(pa), _static_prefix(pb)
            if xa.startswith(xb) or xb.startswith(xa):
                return True
    return False


def pick(graph: Graph, count: int, busy: list[Node], among: set[str] | None = None) -> list[Node]:
    """Choose up to ``count`` ready nodes that can run next to ``busy`` nodes.

    A node marked ``ensam`` only runs when nothing else runs, and nothing
    starts while an ``ensam`` node runs. ``among`` limits the choice to the
    named nodes.
    """
    if any(n.alone for n in busy):
        return []
    busy_ids = {n.id for n in busy}
    chosen: list[Node] = []
    for node in graph.ready():
        if len(chosen) >= count or node.id in busy_ids:
            continue
        if among is not None and node.id not in among:
            continue
        if node.alone:
            if not busy and not chosen:
                return [node]
            continue
        if any(overlaps(node, other) for other in [*busy, *chosen]):
            continue
        chosen.append(node)
    return chosen


def slugify(text: str, max_words: int = 6) -> str:
    """A file name from a sentence: lower case, ASCII, words joined by hyphens."""
    table = str.maketrans({"å": "a", "ä": "a", "ö": "o", "é": "e", "ü": "u"})
    words = re.findall(r"[a-z0-9]+", text.lower().translate(table))
    return "-".join(words[:max_words]) or "ide"


def write_idea(specs_dir: Path, area: str, sentence: str) -> Path:
    """Create a spec with status idé that holds only the sentence."""
    base = slugify(sentence)
    path = specs_dir / area / f"{base}.md"
    n = 2
    while path.exists():
        path = specs_dir / area / f"{base}-{n}.md"
        n += 1
    node_id = path.relative_to(specs_dir).with_suffix("").as_posix()
    title = sentence.strip().rstrip(".")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        f"---\nid: {node_id}\ntitel: {title}\nstatus: {IDEA}\n---\n\n# {title}\n\n"
        f"{sentence.strip()}\n",
        encoding="utf-8",
    )
    return path
