"""The gate that keeps the app from ever writing to Fortnox (ADR 0018).

Fortnox has no read-only scope, so nothing on their side stops a write. This
check reads the code without running it. It catches mistakes, not someone who
hides a call on purpose; the client also refuses at run time.
"""

from __future__ import annotations

import ast
from collections.abc import Iterator
from pathlib import Path

PACKAGE = "src/my_accountant/fortnox/"
CLIENT = f"{PACKAGE}client.py"
AUTH = f"{PACKAGE}auth.py"
CHECKED_DIRS = ("src/", "drift/")
HOST = "fortnox.se"
API_HOST = "api.fortnox.se"
OUR_PACKAGE = "my_accountant"
HTTP_LIBRARIES = frozenset(
    {
        "aiohttp",
        "http",
        "httpcore",
        "httpx",
        "httpx2",
        "pycurl",
        "requests",
        "socket",
        "subprocess",
        "urllib",
        "urllib3",
    }
)
WRITE_METHODS = frozenset({"post", "put", "patch", "delete"})
# Calls that take the method, or a finished request, as an argument.
OPEN_CALLS = frozenset({"request", "stream", "send", "build_request", "urlopen"})


def check_fortnox_read_only(root: Path, files: list[str]) -> list[str]:
    """Report every line that could change something in Fortnox."""
    problems: list[str] = []
    for rel in files:
        if not rel.startswith(CHECKED_DIRS) or not rel.endswith(".py"):
            continue
        tree = ast.parse((root / rel).read_text(encoding="utf-8"), filename=rel)
        for node in ast.walk(tree):
            problems.extend(
                f"{rel}:{getattr(node, 'lineno', 1)}: {problem} (ADR 0018)"
                for problem in _problems(rel, node)
            )
    return problems


def _problems(rel: str, node: ast.AST) -> Iterator[str]:
    inside = rel.startswith(PACKAGE)
    for module in _imported(rel, node):
        top = module.split(".")[0]
        if top != OUR_PACKAGE and "fortnox" in top.lower():
            yield f"'{top}' är en färdig Fortnox-klient som kan skriva"
        if inside and rel not in (CLIENT, AUTH) and top in HTTP_LIBRARIES:
            yield "bara client.py och auth.py får anropa Fortnox"
        if not inside and f"{module}.".startswith(f"{OUR_PACKAGE}.fortnox.auth."):
            yield "inloggningen till Fortnox får bara användas i paketet fortnox"
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        text = node.value.lower()
        if not inside and HOST in text:
            yield "Fortnox får bara anropas från paketet fortnox"
        if rel == AUTH and API_HOST in text:
            yield "auth.py får bara nå Fortnox inloggning, inte dess API"
        if inside and rel != AUTH and text in WRITE_METHODS:
            yield f"'{node.value}' skriver till Fortnox, bara GET är tillåtet"
    if not inside or rel == AUTH or not isinstance(node, ast.Attribute):
        return
    if node.attr in WRITE_METHODS | OPEN_CALLS:
        yield f"'.{node.attr}' kan skriva till Fortnox, bara '.get' är tillåtet"


def _imported(rel: str, node: ast.AST) -> list[str]:
    """Full names of what an import statement brings in."""
    if isinstance(node, ast.Import):
        return [alias.name for alias in node.names]
    if isinstance(node, ast.ImportFrom):
        base = node.module or ""
        if node.level:
            parents = rel.removeprefix("src/").split("/")[: -node.level]
            base = ".".join([*parents, base] if base else parents)
        return [f"{base}.{alias.name}" for alias in node.names]
    return []
