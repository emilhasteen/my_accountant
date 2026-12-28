"""Rule packages: the parameters of the law as versioned data (ADR 0004).

A package is a TOML file in ``packages/`` that applies to financial years starting on or
after its first day. A file that has been used is never changed; a correction or a new law
is a new file. The format is::

    version = "2026.1"
    first_day = 2026-01-01

    ["R-BFL-08"]
    source = "BFL 7 kap. 2 §"
    applies_to = "AB och EF, båda bokföringsmetoderna"
    parameters."bevarandetid" = { value = 7, unit = "år" }
"""

from __future__ import annotations

import tomllib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from enum import StrEnum
from functools import cache
from pathlib import Path
from types import MappingProxyType
from typing import Any

from my_accountant.ledger.money import Money
from my_accountant.ledger.periods import FinancialYear

_PACKAGES = Path(__file__).parent / "packages"


class RuleErrorCode(StrEnum):
    NO_RULE_PACKAGE = "NO_RULE_PACKAGE"
    UNKNOWN_RULE = "UNKNOWN_RULE"
    UNKNOWN_PARAMETER = "UNKNOWN_PARAMETER"
    DEFERRAL_NOT_ALLOWED = "DEFERRAL_NOT_ALLOWED"


class RuleError(ValueError):
    """Why the rules give no answer. The message is in Swedish."""

    def __init__(self, code: RuleErrorCode, message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True, slots=True)
class MonthDay:
    """A day that comes back every year."""

    month: int
    day: int

    def __post_init__(self) -> None:
        date(2024, self.month, self.day)  # raises ValueError if there is no such day


type ParameterValue = int | Money | MonthDay


@dataclass(frozen=True, slots=True)
class Parameter:
    value: ParameterValue
    unit: str


@dataclass(frozen=True, slots=True)
class Rule:
    id: str
    source: str
    applies_to: str
    parameters: Mapping[str, Parameter]

    def integer(self, name: str) -> int:
        return self._value(name, int)

    def money(self, name: str) -> Money:
        return self._value(name, Money)

    def month_day(self, name: str) -> MonthDay:
        return self._value(name, MonthDay)

    def _value[T: ParameterValue](self, name: str, kind: type[T]) -> T:
        parameter = self.parameters.get(name)
        if parameter is None or not isinstance(parameter.value, kind):
            raise RuleError(
                RuleErrorCode.UNKNOWN_PARAMETER,
                f"regeln {self.id} har ingen parameter {name} av typen {kind.__name__}",
            )
        return parameter.value


@dataclass(frozen=True, slots=True)
class RulePackage:
    version: str
    first_day: date
    """The first day a financial year can start on for the package to apply to it."""
    rules: Mapping[str, Rule]

    def rule(self, rule_id: str) -> Rule:
        if rule_id not in self.rules:
            raise RuleError(
                RuleErrorCode.UNKNOWN_RULE,
                f"regeln {rule_id} finns inte i regelpaketet {self.version}",
            )
        return self.rules[rule_id]


def package_for(
    financial_year: FinancialYear, packages: Sequence[RulePackage] | None = None
) -> RulePackage:
    """The newest package that applies to the year. Never a neighbouring one."""
    candidates = _shipped_packages() if packages is None else packages
    applicable = [p for p in candidates if p.first_day <= financial_year.start]
    if not applicable:
        raise RuleError(
            RuleErrorCode.NO_RULE_PACKAGE,
            f"det finns inget regelpaket för räkenskapsåret som börjar {financial_year.start}",
        )
    return max(applicable, key=_age)


def load_packages(directory: Path | None = None) -> tuple[RulePackage, ...]:
    """Read every package in the directory, oldest first. Default: those of the app."""
    if directory is None:
        return _shipped_packages()
    return tuple(sorted(map(_read, directory.glob("*.toml")), key=_age))


@cache
def _shipped_packages() -> tuple[RulePackage, ...]:
    return load_packages(_PACKAGES)


def _age(package: RulePackage) -> tuple[date, list[int]]:
    return package.first_day, [int(part) for part in package.version.split(".")]


def _read(path: Path) -> RulePackage:
    content = tomllib.loads(path.read_text(encoding="utf-8"))
    version: str = content.pop("version")
    first_day: date = content.pop("first_day")
    rules = {rule_id: _rule(rule_id, table) for rule_id, table in content.items()}
    return RulePackage(version, first_day, MappingProxyType(rules))


def _rule(rule_id: str, table: Mapping[str, Any]) -> Rule:
    parameters = {
        name: Parameter(_parameter_value(entry["value"], entry["unit"]), entry["unit"])
        for name, entry in table.get("parameters", {}).items()
    }
    return Rule(rule_id, table["source"], table["applies_to"], MappingProxyType(parameters))


def _parameter_value(value: object, unit: str) -> ParameterValue:
    match unit, value:
        case "månad-dag", str():
            month, day = value.split("-")
            return MonthDay(int(month), int(day))
        case "kr", int():
            return Money(value * 100)
        case _, int() if unit != "månad-dag":
            return value
        case _:
            raise ValueError(f"okänt värde i ett regelpaket: {value!r} ({unit})")
