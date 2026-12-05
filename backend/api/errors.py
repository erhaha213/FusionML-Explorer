"""Map domain exceptions to HTTP responses with a uniform body: {"error": {"type", "message"}}.

| Exception | HTTP status | Meaning |
|---|---|---|
| NuclideNotFoundError, CatalogLookupError | 404 | unknown nuclide, particle or reaction |
| ConservationError, UnsupportedCalculationError | 422 | the request is valid JSON but physically or scientifically unsupported |
| DataUnavailableError, ModelUnavailableError | 503 | a required data file or the trained model is missing; nothing is fabricated |
| DataIntegrityError | 500 | a data file is present but corrupt |
| RequestValidationError | 422 | the request body or query fails schema validation (`details` lists each field) |
| no such path or file | 404 | type `NotFound` |
| wrong HTTP method | 405 | type `MethodNotAllowed`; the `Allow` header lists the accepted methods |
| any other exception | 500 | type `InternalError`; the traceback goes to the server log, never to the client |
"""

from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from backend.errors import (
    CatalogLookupError,
    ConservationError,
    DataIntegrityError,
    DataUnavailableError,
    FusionMLError,
    ModelUnavailableError,
    NuclideNotFoundError,
    UnsupportedCalculationError,
)
from backend.utils.logging_config import get_logger

log = get_logger("errors")
_HTTP_TYPES = {404: "NotFound", 405: "MethodNotAllowed"}

_STATUS: list[tuple[type[Exception], int]] = [
    (NuclideNotFoundError, 404),
    (CatalogLookupError, 404),
    (ConservationError, 422),
    (UnsupportedCalculationError, 422),
    (DataUnavailableError, 503),
    (ModelUnavailableError, 503),
    (DataIntegrityError, 500),
]


def _status_for(exc: Exception) -> int:
    return next((code for cls, code in _STATUS if isinstance(exc, cls)), 500)


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(FusionMLError)
    async def _handle(_: Request, exc: FusionMLError) -> JSONResponse:
        return JSONResponse(status_code=_status_for(exc), content={"error": {"type": type(exc).__name__, "message": str(exc)}})

    @app.exception_handler(RequestValidationError)
    async def _validation(_: Request, exc: RequestValidationError) -> JSONResponse:
        details = [{"location": ".".join(str(p) for p in e["loc"]), "message": e["msg"]} for e in exc.errors()]
        message = "; ".join(f"{d['location']}: {d['message']}" for d in details)
        return JSONResponse(status_code=422, content={"error": {"type": "ValidationError", "message": message, "details": details}})

    @app.exception_handler(StarletteHTTPException)
    async def _http(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        if exc.status_code == 404:
            message = f"Nothing at {request.url.path}. The API is under /api; its documentation is at /docs."
        elif exc.status_code == 405:
            allowed = (exc.headers or {}).get("Allow")
            message = f"{request.method} is not allowed for {request.url.path}" + (f"; use {allowed}" if allowed else "")
        else:
            message = str(exc.detail)
        body = {"error": {"type": _HTTP_TYPES.get(exc.status_code, "HTTPError"), "message": message}}
        return JSONResponse(status_code=exc.status_code, content=body, headers=exc.headers)

    @app.exception_handler(Exception)
    async def _unexpected(request: Request, exc: Exception) -> JSONResponse:
        log.error("Unhandled error for %s %s", request.method, request.url.path, exc_info=exc)
        body = {"error": {"type": "InternalError", "message": "Unexpected server error; the details are in the server log."}}
        return JSONResponse(status_code=500, content=body)
