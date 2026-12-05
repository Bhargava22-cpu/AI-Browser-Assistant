"""Shared model clients and structured-response parsing for all services."""
import json
import os
from google import genai
from google.genai import errors, types
from langchain_google_genai import ChatGoogleGenerativeAI

from app.config import settings


def api_key() -> str:
    key = os.getenv("GEMINI_API_KEY")
    if not key:
        raise EnvironmentError("Set GEMINI_API_KEY on the backend before running a command")
    return key


_client = None


class LLMRequestError(ValueError):
    """Provider/quota errors must not be treated as missing form facts."""


def get_client():
    global _client
    if _client is None:
        _client = genai.Client(api_key=api_key(), vertexai=False,
            http_options=types.HttpOptions(timeout=60000, retry_options=types.HttpRetryOptions(attempts=1)))
    return _client


async def close_clients():
    global _client
    client, _client = _client, None
    if client is not None:
        await client.aio.aclose()
        client.close()


def chat_model():
    return ChatGoogleGenerativeAI(api_key=api_key(), model=settings.model, vertexai=False,
                                 temperature=1.0, max_tokens=4096, timeout=60, max_retries=0)


def _json_config(system):
    return types.GenerateContentConfig(system_instruction=system, response_mime_type="application/json",
                                       temperature=1.0, max_output_tokens=4096)


def _model_error(exc):
    if exc.code == 429:
        return LLMRequestError("Gemini quota exceeded. Wait and try again, or check your project's quota in AI Studio.")
    return LLMRequestError(f"Gemini request failed (HTTP {exc.code}). Check your API key, model access and AI Studio project.")


def generate_json(system, prompt):
    try:
        response = get_client().models.generate_content(model=settings.model, contents=prompt, config=_json_config(system))
        return parse_json_response(response.text or "")
    except errors.APIError as exc:
        raise _model_error(exc) from exc


async def generate_json_async(system, prompt):
    try:
        response = await get_client().aio.models.generate_content(model=settings.model, contents=prompt, config=_json_config(system))
        return parse_json_response(response.text or "")
    except errors.APIError as exc:
        raise _model_error(exc) from exc


def parse_json_response(raw: str) -> dict:
    raw = raw.strip()
    if raw.startswith("```"):
        raw = raw.split("```")[1].removeprefix("json").strip()
    value = json.loads(raw, strict=False)
    if not isinstance(value, dict):
        raise ValueError("Expected a JSON object from the model")
    return value
