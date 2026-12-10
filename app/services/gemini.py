from collections.abc import Awaitable

import httpx
from google import genai
from google.genai import errors, types

# Transient HTTP statuses that the SDK retries with exponential backoff.
RETRYABLE_STATUS_CODES = [408, 429, 500, 502, 503, 504]


class GeminiError(Exception):
    """Base class for every Gemini failure the application knows how to report."""


class GeminiUnavailableError(GeminiError):
    """Gemini cannot be reached, is overloaded, or is rate limiting us."""


class GeminiTimeoutError(GeminiError):
    """Gemini did not answer within the configured timeout."""


class GeminiRequestError(GeminiError):
    """Gemini rejected the request (invalid key, bad request, unexpected response)."""


def create_gemini_client(api_key: str, timeout_seconds: float, max_attempts: int = 3) -> genai.Client:
    return genai.Client(
        api_key=api_key,
        http_options=types.HttpOptions(
            timeout=int(timeout_seconds * 1000),
            retry_options=types.HttpRetryOptions(
                attempts=max_attempts,
                http_status_codes=RETRYABLE_STATUS_CODES,
            ),
        ),
    )


async def call_gemini[T](request: Awaitable[T]) -> T:
    """Await one Gemini SDK call and translate its failures into GeminiError subclasses."""
    try:
        return await request

    except httpx.TimeoutException as exc:
        raise GeminiTimeoutError("Gemini did not respond within the configured timeout.") from exc

    except httpx.TransportError as exc:
        raise GeminiUnavailableError("Gemini API is unreachable. Check the network connection.") from exc

    except errors.APIError as exc:
        if exc.code in (429, 503):
            raise GeminiUnavailableError(
                f"Gemini API is temporarily unavailable ({exc.code}): {exc.message}"
            ) from exc
        raise GeminiRequestError(f"Gemini API request failed ({exc.code}): {exc.message}") from exc
