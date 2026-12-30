"""The connection to Fortnox, which is only ever read (ADR 0018)."""

from __future__ import annotations

from my_accountant.api.errors import ApiError


class FortnoxError(ApiError):
    """Why something could not be read. ``detail`` says in Swedish what to do about it."""


def not_connected() -> FortnoxError:
    return FortnoxError(
        409,
        "NOT_CONNECTED",
        "bolaget är inte kopplat till Fortnox. Koppla det med koppla_fortnox och bekräfta sedan",
    )


def consent_revoked() -> FortnoxError:
    return FortnoxError(
        409,
        "CONSENT_REVOKED",
        "Fortnox släpper inte in appen i bolaget längre. Koppla bolaget igen med koppla_fortnox",
    )


def license_missing() -> FortnoxError:
    return FortnoxError(
        409,
        "LICENSE_MISSING",
        "bolaget saknar en licens i Fortnox. Kontrollera att det har en licens för integrationer"
        " och för bokföring, och försök sedan igen",
    )


def unavailable() -> FortnoxError:
    return FortnoxError(503, "FORTNOX_UNAVAILABLE", "Fortnox svarar inte som det ska. Försök igen")


def refused(status: int) -> FortnoxError:
    return FortnoxError(
        502,
        "FORTNOX_REFUSED",
        f"Fortnox godtog inte frågan (svar {status}). Händer det igen är det ett fel i appen som"
        " behöver rättas",
    )


def not_configured(missing: tuple[str, ...]) -> FortnoxError:
    return FortnoxError(
        503, "NOT_CONFIGURED", f"servern saknar inställningen {' och '.join(missing)}"
    )


def wrong_key() -> FortnoxError:
    return FortnoxError(
        503,
        "NOT_CONFIGURED",
        "Fortnox godtog inte appens nyckel. Kontrollera FORTNOX_CLIENT_ID och"
        " FORTNOX_CLIENT_SECRET på servern",
    )
