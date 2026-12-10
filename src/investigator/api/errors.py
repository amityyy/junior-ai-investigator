"""Turn every failure into the shared :class:`ErrorEnvelope` with a request ID."""

from __future__ import annotations

import logging
from collections.abc import Iterable, Mapping
from typing import Any, cast

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from investigator.api.request_context import REQUEST_ID_HEADER, current_request_id
from investigator.contracts.errors import ErrorBody, ErrorCode, ErrorEnvelope, FieldIssue

logger = logging.getLogger("investigator.api")

_DEFAULT_MESSAGES: dict[ErrorCode, str] = {
    ErrorCode.INVALID_REQUEST: "The request is not valid. Check the highlighted fields.",
    ErrorCode.NOT_FOUND: "The requested resource was not found.",
    ErrorCode.METHOD_NOT_ALLOWED: "This endpoint does not support that method.",
    ErrorCode.PAYLOAD_TOO_LARGE: "The request is larger than this endpoint accepts.",
    ErrorCode.UPLOAD_REJECTED: "The file was not accepted. Check its type, size and contents.",
    ErrorCode.STALE_ASSESSMENT: "The case changed since you opened it. Refresh and try again.",
    ErrorCode.REVIEW_BLOCKED: "A safety limit blocks this decision. Nothing was saved.",
    ErrorCode.ASSESSMENTS_NOT_READY: (
        "No assessment batch is loaded. Prepare or load the assessments, then reload."
    ),
    ErrorCode.REFERRALS_UNAVAILABLE: (
        "The referral file could not be loaded. Check INVESTIGATOR_REFERRALS_CSV, then reload."
    ),
    ErrorCode.LIVE_AI_UNAVAILABLE: "Live AI is not configured on the backend.",
    ErrorCode.UPSTREAM_TIMEOUT: "The AI service took too long to respond. Try again.",
    ErrorCode.INVALID_MODEL_OUTPUT: "The AI response failed validation and was not shown.",
    ErrorCode.INTERNAL_ERROR: "Something went wrong on the server.",
}

# Only transient upstream failures are worth retrying unchanged.
_RETRYABLE = frozenset({ErrorCode.UPSTREAM_TIMEOUT, ErrorCode.INVALID_MODEL_OUTPUT})

_STATUS_BY_CODE: dict[ErrorCode, int] = {
    ErrorCode.INVALID_REQUEST: 422,
    ErrorCode.NOT_FOUND: 404,
    ErrorCode.METHOD_NOT_ALLOWED: 405,
    ErrorCode.PAYLOAD_TOO_LARGE: 413,
    ErrorCode.UPLOAD_REJECTED: 422,
    ErrorCode.STALE_ASSESSMENT: 409,
    ErrorCode.REVIEW_BLOCKED: 409,
    ErrorCode.ASSESSMENTS_NOT_READY: 503,
    ErrorCode.REFERRALS_UNAVAILABLE: 503,
    ErrorCode.LIVE_AI_UNAVAILABLE: 503,
    ErrorCode.UPSTREAM_TIMEOUT: 504,
    ErrorCode.INVALID_MODEL_OUTPUT: 502,
    ErrorCode.INTERNAL_ERROR: 500,
}

# Framework errors (unknown route, wrong method, body too large) mapped to our codes.
_CODE_BY_HTTP_STATUS: dict[int, ErrorCode] = {
    404: ErrorCode.NOT_FOUND,
    405: ErrorCode.METHOD_NOT_ALLOWED,
    413: ErrorCode.PAYLOAD_TOO_LARGE,
}


class ApiError(Exception):
    """Raise from routes and services to return a documented error to the browser."""

    def __init__(
        self,
        code: ErrorCode,
        message: str | None = None,
        *,
        details: Mapping[str, str] | None = None,
    ) -> None:
        self.code = code
        self.status_code = _STATUS_BY_CODE[code]
        self.message = message or _DEFAULT_MESSAGES[code]
        self.details = dict(details or {})
        super().__init__(self.message)


def error_response(
    request: Request,
    code: ErrorCode,
    message: str | None = None,
    *,
    field_issues: Iterable[FieldIssue] = (),
    details: Mapping[str, str] | None = None,
) -> JSONResponse:
    request_id = current_request_id(request)
    envelope = ErrorEnvelope(
        error=ErrorBody(
            code=code,
            message=message or _DEFAULT_MESSAGES[code],
            request_id=request_id,
            retryable=code in _RETRYABLE,
            field_issues=list(field_issues),
            details=dict(details or {}),
        )
    )
    return JSONResponse(
        status_code=_STATUS_BY_CODE[code],
        content=envelope.model_dump(mode="json"),
        headers={REQUEST_ID_HEADER: request_id},
    )


async def _api_error_handler(request: Request, exc: Exception) -> JSONResponse:
    api_error = cast(ApiError, exc)
    return error_response(request, api_error.code, api_error.message, details=api_error.details)


async def _http_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    status = cast(StarletteHTTPException, exc).status_code
    code = _CODE_BY_HTTP_STATUS.get(status)
    if code is None:
        code = ErrorCode.INTERNAL_ERROR if status >= 500 else ErrorCode.INVALID_REQUEST
    return error_response(request, code)


async def _validation_error_handler(request: Request, exc: Exception) -> JSONResponse:
    issues = [_field_issue(error) for error in cast(RequestValidationError, exc).errors()]
    return error_response(request, ErrorCode.INVALID_REQUEST, field_issues=issues)


async def _unhandled_error_handler(request: Request, exc: Exception) -> JSONResponse:
    # Log the traceback server-side; the client only gets a generic message and request ID.
    logger.error(
        "unhandled error",
        exc_info=(type(exc), exc, exc.__traceback__),
        extra={"error_code": ErrorCode.INTERNAL_ERROR.value},
    )
    return error_response(request, ErrorCode.INTERNAL_ERROR)


def _field_issue(error: Mapping[str, Any]) -> FieldIssue:
    location = ".".join(str(part) for part in error.get("loc", ())) or "request"
    message = str(error.get("msg") or "Invalid value")
    return FieldIssue(location=location[:200], message=message[:300])


def install_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(ApiError, _api_error_handler)
    app.add_exception_handler(StarletteHTTPException, _http_exception_handler)
    app.add_exception_handler(RequestValidationError, _validation_error_handler)
    app.add_exception_handler(Exception, _unhandled_error_handler)


def error_responses(*codes: ErrorCode) -> dict[int | str, dict[str, Any]]:
    """OpenAPI ``responses`` for a route: the listed errors plus 422 and 500."""
    documented = {ErrorCode.INVALID_REQUEST, ErrorCode.INTERNAL_ERROR, *codes}
    by_status: dict[int, list[str]] = {}
    for code in sorted(documented, key=lambda item: (_STATUS_BY_CODE[item], item.value)):
        by_status.setdefault(_STATUS_BY_CODE[code], []).append(code.value)
    return {
        status: {"model": ErrorEnvelope, "description": "Error codes: " + ", ".join(values)}
        for status, values in by_status.items()
    }
