"""Shared model clients and structured-response parsing for all services."""
import json
import os
from functools import lru_cache

from groq import AsyncGroq, Groq

from app.config import settings


def api_key() -> str:
    key = os.getenv("GROQ_API_KEY")
    if not key:
        raise EnvironmentError("Set GROQ_API_KEY in .env before running a command")
    return key


@lru_cache
def get_sync_client() -> Groq:
    return Groq(api_key=api_key(), timeout=60, max_retries=1)


@lru_cache
def get_async_client() -> AsyncGroq:
    return AsyncGroq(api_key=api_key(), timeout=60, max_retries=1)


def get_text_model() -> str:
    return settings.model


def parse_json_response(raw: str) -> dict:
    raw = raw.strip()
    if raw.startswith("```"):
        raw = raw.split("```")[1].removeprefix("json").strip()
    value = json.loads(raw, strict=False)
    if not isinstance(value, dict):
        raise ValueError("Expected a JSON object from the model")
    return value
