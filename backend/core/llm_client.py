"""LLM client wrapper supporting offline Mock Mode and server-side Google Gemini API."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass

import httpx

from backend.config import Settings

GEMINI_MODELS_URL = "https://generativelanguage.googleapis.com/v1beta/models"
FALLBACK_FLASH_MODELS = (
    "gemini-flash-latest",
    "gemini-3.8-flash",
    "gemini-3.6-flash",
    "gemini-3.5-flash",
    "gemini-3.5-flash-lite",
    "gemini-2.5-flash-lite",
    "gemini-2.5-flash",
)
_EXCLUDED_MODEL_PARTS = ("tts", "image", "audio", "robotics", "embedding", "aqa", "imagen", "veo")

# Cache resolved model per (configured_model, key_fingerprint) so 404 discovery runs at most once.
_MODEL_RESOLUTION_CACHE: dict[tuple[str, str], str] = {}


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


def _normalize_model_name(raw_model: str) -> str:
    cleaned = (raw_model or "").strip()
    if cleaned.startswith("models/"):
        cleaned = cleaned[len("models/") :]
    return cleaned or "gemini-flash-latest"


def _key_fingerprint(api_key: str) -> str:
    return hashlib.sha256(api_key.encode("utf-8")).hexdigest()[:12]


def _extract_safe_error_message(resp: httpx.Response) -> str:
    try:
        err = resp.json().get("error", {})
        msg = str(err.get("message", "") or "").strip()
    except (ValueError, AttributeError):
        msg = ""
    if not msg:
        return f"Gemini API returned error status {resp.status_code}."
    sanitized = re.sub(r"AIza[0-9A-Za-z_-]{10,}", "[REDACTED]", msg)
    return f"Gemini API error ({resp.status_code}): {sanitized[:220]}"


def _discover_flash_candidates(
    client: httpx.Client,
    headers: dict[str, str],
    failed_model: str,
    prefer_lite: bool = False,
) -> list[str]:
    """Query Google's /v1beta/models endpoint to find active generateContent Flash models for this key."""
    available: list[str] = []
    try:
        resp = client.get(GEMINI_MODELS_URL, headers=headers)
        if resp.status_code == 200:
            for item in resp.json().get("models", []) or []:
                methods = item.get("supportedGenerationMethods") or []
                if "generateContent" not in methods:
                    continue
                name = _normalize_model_name(str(item.get("name", "")))
                lower = name.lower()
                if name == failed_model or any(bad in lower for bad in _EXCLUDED_MODEL_PARTS):
                    continue
                available.append(name)
    except httpx.HTTPError:
        available = []

    if not available:
        fallback = [m for m in FALLBACK_FLASH_MODELS if m != failed_model]
        if prefer_lite:
            fallback.sort(key=lambda m: 0 if "lite" in m.lower() else 1)
        return fallback

    ordered: list[str] = []
    if prefer_lite:
        lite_models = sorted((m for m in available if "lite" in m.lower()), reverse=True)
        ordered.extend(lite_models)

    for preferred in FALLBACK_FLASH_MODELS:
        if preferred in available and preferred not in ordered:
            ordered.append(preferred)

    # Next prefer any other flash text model returned by Google, newest name first.
    other_flash = sorted(
        (m for m in available if "flash" in m.lower() and m not in ordered),
        reverse=True,
    )
    ordered.extend(other_flash)

    # Final fallback: any other gemini text model returned by Google.
    other_gemini = sorted(
        (m for m in available if "gemini" in m.lower() and m not in ordered),
        reverse=True,
    )
    ordered.extend(other_gemini)
    return ordered[:4]


def _post_generate_content(
    client: httpx.Client,
    model_name: str,
    headers: dict[str, str],
    payload: dict,
) -> httpx.Response:
    url = f"{GEMINI_MODELS_URL}/{model_name}:generateContent"
    return client.post(url, headers=headers, json=payload)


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

    configured_model = _normalize_model_name(settings.gemini_model)
    cache_key = (configured_model, _key_fingerprint(settings.gemini_api_key))
    active_model = _MODEL_RESOLUTION_CACHE.get(cache_key, configured_model)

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
            "maxOutputTokens": 1500,
            "responseMimeType": "application/json",
        },
    }

    timeout = httpx.Timeout(connect=10.0, read=25.0, write=10.0, pool=10.0)
    try:
        with httpx.Client(timeout=timeout) as client:
            resp: httpx.Response | None = None
            timed_out = False
            try:
                resp = _post_generate_content(client, active_model, headers, payload)
            except httpx.TimeoutException:
                timed_out = True

            needs_fallback = timed_out or (resp is not None and resp.status_code in {404, 500, 502, 503, 504})
            if needs_fallback:
                original_status = resp.status_code if resp is not None else 504
                if original_status == 404 or timed_out:
                    _MODEL_RESOLUTION_CACHE.pop(cache_key, None)
                candidates = _discover_flash_candidates(
                    client,
                    headers,
                    active_model,
                    prefer_lite=(timed_out or original_status >= 500),
                )
                for candidate in candidates:
                    try:
                        trial = _post_generate_content(client, candidate, headers, payload)
                    except httpx.TimeoutException:
                        continue
                    if trial.status_code < 400:
                        resp = trial
                        if original_status == 404 or timed_out:
                            _MODEL_RESOLUTION_CACHE[cache_key] = candidate
                        break
                    if trial.status_code not in {404, 500, 502, 503, 504}:
                        resp = trial
                        break

            if resp is None:
                raise RuntimeError("Gemini API timed out across available Flash models. Please retry or use Step/Mock mode.")
    except httpx.HTTPError as exc:
        raise RuntimeError(f"Could not reach Gemini API: {exc.__class__.__name__}") from exc

    if resp.status_code == 429:
        raise RuntimeError("Gemini API free-tier rate limit reached. Please retry in a minute or switch to Mock Mode.")
    if resp.status_code >= 400:
        raise RuntimeError(_extract_safe_error_message(resp))

    body = resp.json()
    try:
        text = body["candidates"][0]["content"]["parts"][0]["text"]
    except (KeyError, IndexError, TypeError) as exc:
        raise RuntimeError("Unexpected response format from Gemini API.") from exc

    try:
        parsed = json.loads(_strip_json_fences(text))
    except json.JSONDecodeError as exc:
        raise RuntimeError("Gemini response was not valid JSON.") from exc

    if isinstance(parsed, list) and len(parsed) == 1 and isinstance(parsed[0], dict):
        parsed = parsed[0]
    if not isinstance(parsed, dict):
        raise RuntimeError("Gemini response JSON must be an object.")

    usage = body.get("usageMetadata", {}) or {}
    return LLMResult(
        data=parsed,
        api_calls=1,
        input_tokens=int(usage.get("promptTokenCount", 0) or 0),
        output_tokens=int(usage.get("candidatesTokenCount", 0) or 0),
    )
