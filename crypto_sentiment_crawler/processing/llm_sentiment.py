"""Optional structured LLM sentiment & market-relevance scorer via OpenRouter."""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass

import httpx

from ..logging_config import logger

SYSTEM_PROMPT = """You classify crypto market sentiment for a single Reddit post.
Return ONLY a strict JSON object with these exact keys:
{
  "sentiment_score": <float -1.0 (panic) to +1.0 (euphoria), 0.0 neutral>,
  "is_market_relevant": <boolean>,
  "has_fear_signal": <boolean>,
  "has_euphoria_signal": <boolean>,
  "reason": "<brief rationale, <=120 chars>"
}

Rules:
1. is_market_relevant:
   - true for crypto prices, macro, regulation, adoption, sentiment, or trading.
   - false for personal tech support, wallet migration help, lost device/seed,
     locked exchange account, KYC/tax help, or scam recovery.
2. Sarcasm & irony:
   - Detect bear-market sarcasm. Example: "Been investing in this coin called
     USDC and it's going great" is bearish (negative score), NOT bullish.
3. Pro-crypto arguments referencing negative events:
   - Do NOT score bearish just because "cyberattack", "hack", "bank failure",
     or "collapse" appear.
   - If the author argues those events are a bull case for Bitcoin/crypto,
     score it bullish (positive).
4. Pure trivia, price-format observations, or neutral Q&A score near 0.0.
5. has_fear_signal is true only for genuine market fear, panic selling, or
   capitulation despair.
6. has_euphoria_signal is true only for FOMO, moon/lambo euphoria, or greed.
"""

_FENCE_RE = re.compile(r"^```(?:json)?\s*|\s*```$", re.IGNORECASE)


@dataclass(frozen=True)
class LLMSentimentResult:
    """Validated structured output from the LLM sentiment classifier."""

    sentiment_score: float
    is_market_relevant: bool
    has_fear_signal: bool
    has_euphoria_signal: bool
    reason: str
    model_id: str


def _parse_bool(value: object, field: str) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in ("true", "1", "yes"):
            return True
        if lowered in ("false", "0", "no"):
            return False
    raise ValueError(f"Invalid boolean for {field!r}: {value!r}")


def _extract_json_object(raw_text: str) -> dict:
    cleaned = _FENCE_RE.sub("", raw_text.strip()).strip()
    try:
        parsed = json.loads(cleaned)
    except json.JSONDecodeError:
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start == -1 or end <= start:
            raise ValueError(f"No JSON object found in LLM response: {raw_text[:200]!r}")
        parsed = json.loads(cleaned[start : end + 1])
    if not isinstance(parsed, dict):
        raise ValueError(f"Expected JSON object from LLM, got {type(parsed).__name__}")
    return parsed


class OpenRouterLLMSentimentScorer:
    """Scores Reddit posts via OpenRouter /api/v1/chat/completions with strict JSON."""

    BASE_URL = "https://openrouter.ai/api/v1/chat/completions"

    def __init__(
        self,
        model: str = "openai/gpt-4o-mini",
        api_key: str | None = None,
        timeout: float = 20.0,
        max_retries: int = 2,
    ) -> None:
        self.model = model.strip()
        self.api_key = api_key or os.environ.get("OPENROUTER_API_KEY", "")
        if not self.api_key:
            raise ValueError(
                "OPENROUTER_API_KEY is required for OpenRouterLLMSentimentScorer"
            )
        self.timeout = timeout
        self.max_retries = max(1, max_retries)

    @property
    def model_id(self) -> str:
        return f"llm/{self.model}"

    def _build_user_prompt(self, title: str, content: str, source: str) -> str:
        title_trimmed = (title or "").strip()[:300]
        content_trimmed = (content or "").strip()[:2000]
        src = (source or "unknown").strip()
        return (
            f"Source: {src}\n"
            f"Title: {title_trimmed}\n"
            f"Body & Comments Excerpt:\n{content_trimmed}"
        )

    def _parse_response_content(self, content: str) -> LLMSentimentResult:
        data = _extract_json_object(content)
        if "sentiment_score" not in data or "is_market_relevant" not in data:
            raise ValueError(f"Missing required keys in LLM JSON: {list(data.keys())}")
        try:
            raw_score = float(data["sentiment_score"])
        except (TypeError, ValueError) as exc:
            raise ValueError(f"Invalid sentiment_score: {data['sentiment_score']!r}") from exc
        if raw_score != raw_score:  # NaN guard
            raise ValueError("sentiment_score is NaN")
        clamped_score = max(-1.0, min(1.0, raw_score))
        is_relevant = _parse_bool(data["is_market_relevant"], "is_market_relevant")
        has_fear = _parse_bool(data.get("has_fear_signal", False), "has_fear_signal")
        has_euphoria = _parse_bool(
            data.get("has_euphoria_signal", False), "has_euphoria_signal"
        )
        reason = str(data.get("reason", "")).strip()[:120]
        return LLMSentimentResult(
            sentiment_score=clamped_score,
            is_market_relevant=is_relevant,
            has_fear_signal=has_fear,
            has_euphoria_signal=has_euphoria,
            reason=reason,
            model_id=self.model_id,
        )

    def score_post(
        self, title: str, content: str, source: str = ""
    ) -> LLMSentimentResult:
        """Call OpenRouter chat completions and return a validated LLMSentimentResult."""
        payload = {
            "model": self.model,
            "temperature": 0.0,
            "max_tokens": 180,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {
                    "role": "user",
                    "content": self._build_user_prompt(title, content, source),
                },
            ],
        }
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
            "HTTP-Referer": "https://panicradar.ai",
            "X-Title": "PanicRadar",
        }

        last_err: Exception | None = None
        for attempt in range(1, self.max_retries + 1):
            try:
                with httpx.Client(timeout=self.timeout) as client:
                    response = client.post(self.BASE_URL, json=payload, headers=headers)
                    response.raise_for_status()
                    body = response.json()
                message = body["choices"][0]["message"]["content"]
                return self._parse_response_content(message)
            except Exception as exc:
                last_err = exc
                logger.warning(
                    "LLM sentiment attempt %d/%d failed for model=%s: %s",
                    attempt,
                    self.max_retries,
                    self.model,
                    exc,
                )
        raise RuntimeError(
            f"LLM sentiment scoring failed after {self.max_retries} attempts: {last_err}"
        ) from last_err
