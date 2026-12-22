"""Every error is a problem document (RFC 9457): a code for programs, Swedish for people."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Protocol, cast, runtime_checkable
from uuid import uuid4

import psycopg
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import DataError
from starlette.exceptions import HTTPException

_log = logging.getLogger(__name__)

_UNSTORABLE = (
    psycopg.DataError,  # NUL, stopped before it is sent
    psycopg.errors.CharacterNotInRepertoire,
    psycopg.errors.UntranslatableCharacter,
    psycopg.errors.NumericValueOutOfRange,
)

_HTTP_ERRORS = {
    400: ("INVALID_REQUEST", "anropet går inte att läsa"),
    404: ("NOT_FOUND", "adressen finns inte"),
    405: ("METHOD_NOT_ALLOWED", "adressen stöder inte metoden"),
}


class ApiError(Exception):
    def __init__(
        self, status: int, code: str, detail: str, headers: Mapping[str, str] | None = None
    ) -> None:
        super().__init__(detail)
        self.status = status
        self.code = code
        self.detail = detail
        self.headers = headers


def problem(
    status: int,
    code: str,
    detail: str,
    headers: Mapping[str, str] | None = None,
    **extra: object,
) -> JSONResponse:
    content = {"status": status, "code": code, "detail": detail, **extra}
    return JSONResponse(content, status, headers, media_type="application/problem+json")


def install(app: FastAPI) -> None:
    app.add_exception_handler(ApiError, _api_error)
    app.add_exception_handler(HTTPException, _http_error)
    app.add_exception_handler(RequestValidationError, _invalid_request)
    app.add_exception_handler(ValueError, _refused)
    app.add_exception_handler(LookupError, _missing)
    app.add_exception_handler(DataError, _unstorable)
    app.add_exception_handler(Exception, _unexpected)


def _api_error(request: Request, exc: Exception) -> JSONResponse:
    error = cast(ApiError, exc)
    return problem(error.status, error.code, error.detail, error.headers)


def _http_error(request: Request, exc: Exception) -> JSONResponse:
    error = cast(HTTPException, exc)
    code, detail = _HTTP_ERRORS.get(error.status_code, ("HTTP_ERROR", "anropet gick inte"))
    return problem(error.status_code, code, detail, error.headers)


def _invalid_request(request: Request, exc: Exception) -> JSONResponse:
    """Say what is wrong and where, but do not repeat what was sent."""
    errors = [
        {
            "code": str(error["type"]).upper(),
            "message": error["msg"],
            "field": ".".join(str(part) for part in error["loc"]),
        }
        for error in cast(RequestValidationError, exc).errors()
    ]
    return problem(422, "INVALID_REQUEST", "anropet har fel innehåll", errors=errors)


def _refused(request: Request, exc: Exception) -> JSONResponse:
    """What the core refuses, with every reason. Any other ``ValueError`` is a bug."""
    reasons: object = getattr(exc, "errors", None) or (getattr(exc, "error", None),)
    if not isinstance(reasons, tuple):
        return _unexpected(request, exc)
    found = [r for r in cast("tuple[object, ...]", reasons) if isinstance(r, _Reason)]
    if not found:
        return _unexpected(request, exc)
    errors = [{"code": str(reason.code), "message": reason.message} for reason in found]
    return problem(422, "REFUSED", str(exc), errors=errors)


@runtime_checkable
class _Reason(Protocol):
    """An error from the core, such as ``CaseError`` or ``PeriodError``."""

    @property
    def code(self) -> str: ...
    @property
    def message(self) -> str: ...


def _missing(request: Request, exc: Exception) -> JSONResponse:
    """What the core cannot find. Its subclasses ``KeyError`` and ``IndexError`` are bugs."""
    if type(exc) is not LookupError:
        return _unexpected(request, exc)
    return problem(404, "NOT_FOUND", str(exc))


def _unstorable(request: Request, exc: Exception) -> JSONResponse:
    """A value from the caller that no column can hold. Any other data error is a bug."""
    if type(cast(DataError, exc).orig) not in _UNSTORABLE:
        return _unexpected(request, exc)
    return problem(422, "INVALID_REQUEST", "anropet har ett värde som inte går att spara")


def _unexpected(request: Request, exc: Exception) -> JSONResponse:
    error_id = uuid4().hex
    _log.error("unexpected error %s", error_id, exc_info=exc)
    detail = f"något gick fel, sök efter {error_id} i loggen"
    return problem(500, "UNEXPECTED", detail, id=error_id)
