import httpx
import pytest
from google.genai import errors

from app.services.gemini import (
    GeminiRequestError,
    GeminiTimeoutError,
    GeminiUnavailableError,
)
from app.services.llm_service import EMPTY_ANSWER, LLMService
from tests.fakes import FakeGeminiModels, make_fake_client

pytestmark = pytest.mark.anyio


def make_service(models: FakeGeminiModels) -> LLMService:
    return LLMService(client=make_fake_client(models), model="gemini-3.5-flash")


def api_error(code: int) -> errors.APIError:
    return errors.APIError(code, {"error": {"code": code, "message": "boom", "status": "ERR"}})


async def test_generate_returns_stripped_text() -> None:
    models = FakeGeminiModels(answer="  hello  ")

    assert await make_service(models).generate("prompt") == "hello"
    assert models.generate_calls == [{"model": "gemini-3.5-flash", "contents": "prompt"}]


async def test_generate_returns_fallback_when_text_is_empty() -> None:
    assert await make_service(FakeGeminiModels(answer=None)).generate("prompt") == EMPTY_ANSWER


async def test_generate_maps_timeout() -> None:
    with pytest.raises(GeminiTimeoutError):
        await make_service(FakeGeminiModels(error=httpx.ReadTimeout("slow"))).generate("prompt")


async def test_generate_maps_connection_error() -> None:
    with pytest.raises(GeminiUnavailableError):
        await make_service(FakeGeminiModels(error=httpx.ConnectError("offline"))).generate("prompt")


@pytest.mark.parametrize("code", [429, 503])
async def test_generate_maps_overload_to_unavailable(code: int) -> None:
    with pytest.raises(GeminiUnavailableError):
        await make_service(FakeGeminiModels(error=api_error(code))).generate("prompt")


@pytest.mark.parametrize("code", [400, 401, 500])
async def test_generate_maps_other_api_errors_to_request_error(code: int) -> None:
    with pytest.raises(GeminiRequestError):
        await make_service(FakeGeminiModels(error=api_error(code))).generate("prompt")
