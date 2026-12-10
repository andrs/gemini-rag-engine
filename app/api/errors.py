import logging

from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse

from app.services.gemini import GeminiError, GeminiTimeoutError, GeminiUnavailableError

logger = logging.getLogger(__name__)


def gemini_status_code(exc: GeminiError) -> int:
    if isinstance(exc, GeminiTimeoutError):
        return status.HTTP_504_GATEWAY_TIMEOUT
    if isinstance(exc, GeminiUnavailableError):
        return status.HTTP_503_SERVICE_UNAVAILABLE
    return status.HTTP_502_BAD_GATEWAY


async def handle_gemini_error(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, GeminiError)
    logger.warning("Gemini error on %s %s: %s", request.method, request.url.path, exc)
    return JSONResponse(status_code=gemini_status_code(exc), content={"detail": str(exc)})


def register_exception_handlers(app: FastAPI) -> None:
    """Map Gemini failures to HTTP responses in one place instead of in every route."""
    app.add_exception_handler(GeminiError, handle_gemini_error)
