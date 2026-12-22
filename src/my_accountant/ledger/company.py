"""What kind of business the books belong to."""

from __future__ import annotations

from enum import StrEnum


class CompanyForm(StrEnum):
    AB = "AB"
    """Aktiebolag, a limited company."""
    EF = "EF"
    """Enskild firma, a sole trader."""
