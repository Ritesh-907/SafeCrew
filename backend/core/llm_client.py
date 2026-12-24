"""LLM client wrapper supporting offline Mock Mode and server-side Google Gemini API."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass

import httpx

from backend.config import Settings


@dataclass(frozen=True)
class LLMResult:
    data: dict
    api_calls: int
    input_tokens: int
    output_tokens: int


def _strip_json_fences(raw_text: str) -> str:
    text = raw_text.strip()
    match = re.match(r"^```(?:json)?\s*(.*?)\s*```$", text, flags=re.DOTALL | re.IGNORECASE)
    if match:
        return match.group(1).strip()
    return text


def call_gemini_json(
    system_prompt: str,
    user_prompt: str,
    settings: Settings,
) -> LLMResult:
    """Call Google Gemini generateContent API using server-side GEMINI_API_KEY only."""
    if not settings.gemini_api_key:
        raise ValueError(
            "GEMINI_API_KEY is not configured on the server. Use Mock Mode or set GEMINI_API_KEY."
        )

    url = f"https://generativelanguage.googleapis.com/v1beta/models/{settings.gemini_model}:generateContent"
    headers = {
        "Content-Type": "application/json",
        # Pass API key in header rather than URL query string so it never leaks in logs.
        "x-goog-api-key": settings.gemini_api_key,
    }
    payload = {
        "system_instruction": {"parts": [{"text": system_prompt}]},
        "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
        "generationConfig": {
            "temperature": 0.2,
            "responseMimeType": "application/json",
        },
    }

    try:
        with httpx.Client(timeout=25.0) as client:
            resp = client.post(url, headers=headers, json=payload)
    except httpx.HTTPError as exc:
        raise RuntimeError(f"Could not reach Gemini API: {exc.__class__.__name__}") from exc

    if resp.status_code == 429:
        raise RuntimeError("Gemini API free-tier rate limit reached. Please retry in a minute or switch to Mock Mode.")
    if resp.status_code >= 400:
        raise RuntimeError(f"Gemini API returned error status {resp.status_code}.")

    body = resp.json()
    try:
        text = body["candidates"][0]["content"]["parts"][0]["text"]
    except (KeyError, IndexError, TypeError) as exc:
        raise RuntimeError("Unexpected response format from Gemini API.") from exc

    try:
        parsed = json.loads(_strip_json_fences(text))
    except json.JSONDecodeError as exc:
        raise RuntimeError("Gemini response was not valid JSON.") from exc

    if not isinstance(parsed, dict):
        raise RuntimeError("Gemini response JSON must be an object.")

    usage = body.get("usageMetadata", {}) or {}
    return LLMResult(
        data=parsed,
        api_calls=1,
        input_tokens=int(usage.get("promptTokenCount", 0) or 0),
        output_tokens=int(usage.get("candidatesTokenCount", 0) or 0),
    )
