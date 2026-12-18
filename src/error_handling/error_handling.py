import json
import logging
import uuid
from http import HTTPStatus

from fastapi import HTTPException, status
from pydantic import BaseModel
from starlette.responses import JSONResponse
from fastapi.exceptions import RequestValidationError


def as_http_exception(exception: Exception) -> HTTPException:
    if isinstance(exception, HTTPException):
        return exception
    logging.exception("Unexpected exception while processing your request.")
    return HTTPException(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        detail=(
            "Unexpected exception while processing your request. Please contact the maintainers: "
            f"{exception}"
        ),
    )


class ErrorSchema(BaseModel):
    detail: str
    reference: str


MAX_LOGGED_BODY_CHARACTERS = 1000


async def _get_body_content(request) -> str:
    """A short summary of the request body for the log: at most MAX_LOGGED_BODY_CHARACTERS of it,
    and never the bytes of an uploaded file."""
    if request.headers.get("content-type", "").startswith("multipart/"):
        return f"<multipart body, {request.headers.get('content-length', 'unknown')} bytes>"

    body = getattr(request, "_body", None)
    if body is None:
        try:
            body = await request.body()
        except RuntimeError:
            # The request body stream may already be consumed by the request handler.
            # In that case FastAPI/Starlette raises RuntimeError when attempting to read it again.
            return "<Data Stream with unknown content>"

    if not body:
        return ""
    text = body.decode("utf-8", errors="replace") if isinstance(body, bytes) else str(body)
    if len(text) > MAX_LOGGED_BODY_CHARACTERS:
        return f"{text[:MAX_LOGGED_BODY_CHARACTERS]}... <{len(text)} characters in total>"
    return text


async def http_exception_handler(request, exc):
    reference = uuid.uuid4().hex
    error = ErrorSchema(detail=exc.detail, reference=reference)
    content = error.dict()

    log_level = logging.DEBUG
    if exc.status_code >= HTTPStatus.INTERNAL_SERVER_ERROR:
        log_level = logging.WARNING
    # Only read the body and build the message when it is logged: it is dropped otherwise
    if logging.getLogger().isEnabledFor(log_level):
        if exc.status_code == HTTPStatus.REQUEST_ENTITY_TOO_LARGE:
            body_content = "<body too large>"  # reading it again would raise the same error
        else:
            body_content = await _get_body_content(request)
        log_message = json.dumps(
            {
                "reference": reference,
                "exception": f"{str(exc)!r}",
                "method": request.scope["method"],
                "path": request.scope["path"],
                "body": body_content,
            }
        )
        logging.log(log_level, log_message)
    return JSONResponse(content, status_code=exc.status_code)


async def unhandled_exception_handler(request, exc: Exception):
    """Every error that no other handler answers: a 500 as JSON with a reference, like the
    other errors, so a user's report can be found in the log. The response does not contain
    the error itself: it can contain internal details."""
    reference = uuid.uuid4().hex
    logging.error(
        json.dumps(
            {
                "reference": reference,
                "exception": f"{exc!r}",
                "method": request.scope["method"],
                "path": request.scope["path"],
            }
        ),
        exc_info=exc,
    )
    error = ErrorSchema(
        detail="Unexpected error while processing your request. If it persists, please "
        "contact the maintainers and mention the reference.",
        reference=reference,
    )
    return JSONResponse(error.dict(), status_code=HTTPStatus.INTERNAL_SERVER_ERROR)


async def validation_exception_handler(request, exc: RequestValidationError):
    reference = uuid.uuid4().hex

    # Only read the body and build the message when it is logged: it is dropped otherwise
    if logging.getLogger().isEnabledFor(logging.DEBUG):
        log_message = {
            "reference": reference,
            "exception": str(exc),
            "method": request.scope["method"],
            "path": request.scope["path"],
            "body": await _get_body_content(request),
        }
        logging.debug(str(log_message))

    content = {
        "detail": exc.errors(),
        "reference": reference,
    }

    return JSONResponse(content, status_code=422)
