"""OpenRouter Decisions API scorer powered by TypeSafe's Jev System One model."""

from __future__ import annotations

import os
from dataclasses import dataclass

import httpx

from ..logging_config import logger

SENTIMENT_RUBRIC: list[str] = [
    "Extreme panic, capitulation, or severe bearish despair",
    "Bearish, pessimistic, skeptical, or sarcastically down on crypto",
    "Neutral, factual trivia, or non-directional discussion",
    "Bullish, optimistic, or arguing a pro-crypto catalyst",
    "Extreme euphoria, FOMO, or moon-talk greed",
]

DECISION_QUESTIONS: dict = {
    "is_market_relevant": {
        "type": "noul",
        "instructions": (
            "Is this post about crypto market prices, macro, adoption, "
            "regulation, trading, market sentiment, or major industry/protocol "
            "security news?"
        ),
        "criteria": {
            "true": (
                "Discusses crypto price action, macro, market mood, investing, "
                "adoption, regulation, trading, or major exchange/protocol/"
                "ecosystem-wide hacks or security breaches affecting market "
                "confidence."
            ),
            "false": (
                "An individual's personal tech support, wallet migration "
                "trouble, lost personal device/seed phrase, locked personal "
                "exchange account, KYC/tax help, or personal scam recovery."
            ),
        },
    },
    "sentiment": {
        "type": "score",
        "instructions": (
            "What is the author's true crypto market sentiment? Detect "
            "bear-market sarcasm (for example, praising stablecoins like USDC "
            "for not dropping is bearish, not bullish). Do NOT score bearish "
            "just because words like cyberattack, hack, or bank failure appear "
            "if the author argues they are a bull case for Bitcoin or crypto. "
            "Pure trivia or neutral questions should be Neutral."
        ),
        "criteria": SENTIMENT_RUBRIC,
    },
    "has_fear_signal": {
        "type": "noul",
        "instructions": (
            "Does this post express genuine crypto market fear, panic selling, "
            "capitulation, or financial-loss despair?"
        ),
        "criteria": {
            "true": (
                "Expresses genuine fear of further price drops, panic selling, "
                "capitulation, or despair over market losses."
            ),
            "false": (
                "No genuine market fear or panic (neutral, bullish, trivia, "
                "or purely personal tech support)."
            ),
        },
    },
    "has_euphoria_signal": {
        "type": "noul",
        "instructions": (
            "Does this post express strong crypto FOMO, moon/lambo euphoria, "
            "or extreme greed?"
        ),
        "criteria": {
            "true": (
                "Expresses strong FOMO, guaranteed gains, moon-talk, or "
                "extreme greed."
            ),
            "false": "No euphoria or FOMO.",
        },
    },
}


@dataclass(frozen=True)
class JevSentimentResult:
    """Calibrated decision output returned by OpenRouter /api/v1/decisions."""

    sentiment_score: float
    market_relevance_prob: float
    is_market_relevant: bool
    fear_prob: float
    euphoria_prob: float
    has_fear_signal: bool
    has_euphoria_signal: bool
    confidence: float
    resolved_model: str
    cost_usd: float | None = None


def _expected_sentiment_from_answer(answer: dict) -> tuple[float, float]:
    """Map Jev's 5-tier score distribution (0..4) smoothly onto [-1.0, +1.0]."""
    probs = answer.get("probabilities")
    expected_tier: float | None = None
    if isinstance(probs, dict) and probs:
        total_p = 0.0
        weighted = 0.0
        for key, raw_p in probs.items():
            try:
                tier = int(key)
                prob = float(raw_p)
            except (TypeError, ValueError):
                continue
            if prob < 0 or prob != prob:
                continue
            weighted += tier * prob
            total_p += prob
        if total_p > 0:
            expected_tier = weighted / total_p

    if expected_tier is None:
        raw_score = answer.get("score")
        if raw_score is None:
            raise ValueError(f"Missing sentiment score in Jev answer: {answer!r}")
        expected_tier = float(raw_score)

    normalized = (expected_tier - 2.0) / 2.0
    clamped = max(-1.0, min(1.0, normalized))
    raw_conf = answer.get("confidence", 1.0)
    try:
        confidence = max(0.0, min(1.0, float(raw_conf)))
    except (TypeError, ValueError):
        confidence = 1.0
    return round(clamped, 4), confidence


def _noul_prob(answers: dict, key: str, default: float = 0.0) -> float:
    entry = answers.get(key)
    if not isinstance(entry, dict) or "noul" not in entry:
        return default
    val = float(entry["noul"])
    if val != val:
        return default
    return max(0.0, min(1.0, val))


class OpenRouterJevSentimentScorer:
    """Scores Reddit posts using TypeSafe's Jev via OpenRouter Decisions API."""

    BASE_URL = "https://openrouter.ai/api/v1/decisions"

    def __init__(
        self,
        model: str = "~typesafe/jev-latest",
        api_key: str | None = None,
        relevance_threshold: float = 0.5,
        fear_threshold: float = 0.5,
        euphoria_threshold: float = 0.5,
        timeout: float = 20.0,
        max_retries: int = 2,
    ) -> None:
        self.model = model.strip()
        self.api_key = api_key or os.environ.get("OPENROUTER_API_KEY", "")
        if not self.api_key:
            raise ValueError(
                "OPENROUTER_API_KEY is required for OpenRouterJevSentimentScorer"
            )
        self.relevance_threshold = relevance_threshold
        self.fear_threshold = fear_threshold
        self.euphoria_threshold = euphoria_threshold
        self.timeout = timeout
        self.max_retries = max(1, max_retries)

    def _parse_response(self, body: dict) -> JevSentimentResult:
        answers = body.get("answers")
        if not isinstance(answers, dict) or "sentiment" not in answers:
            raise ValueError(f"Unexpected Decisions API payload: {list(body.keys())}")

        sentiment_score, confidence = _expected_sentiment_from_answer(
            answers["sentiment"]
        )
        rel_prob = _noul_prob(answers, "is_market_relevant", default=1.0)
        fear_prob = _noul_prob(answers, "has_fear_signal", default=0.0)
        euph_prob = _noul_prob(answers, "has_euphoria_signal", default=0.0)

        resolved_model = str(body.get("model") or self.model).strip()
        usage = body.get("usage")
        cost_usd = None
        if isinstance(usage, dict) and usage.get("cost") is not None:
            try:
                cost_usd = float(usage["cost"])
            except (TypeError, ValueError):
                cost_usd = None

        return JevSentimentResult(
            sentiment_score=sentiment_score,
            market_relevance_prob=round(rel_prob, 4),
            is_market_relevant=rel_prob >= self.relevance_threshold,
            fear_prob=round(fear_prob, 4),
            euphoria_prob=round(euph_prob, 4),
            has_fear_signal=fear_prob >= self.fear_threshold,
            has_euphoria_signal=euph_prob >= self.euphoria_threshold,
            confidence=confidence,
            resolved_model=resolved_model,
            cost_usd=cost_usd,
        )

    def score_post(
        self, title: str, content: str, source: str = ""
    ) -> JevSentimentResult:
        """Evaluate a Reddit post with Jev's typed decision primitives."""
        payload = {
            "model": self.model,
            "state": {
                "source": (source or "unknown").strip(),
                "title": (title or "").strip()[:300],
                "body_and_comments": (content or "").strip()[:2000],
            },
            "questions": DECISION_QUESTIONS,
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
                return self._parse_response(body)
            except Exception as exc:
                last_err = exc
                logger.warning(
                    "Jev decision attempt %d/%d failed for model=%s: %s",
                    attempt,
                    self.max_retries,
                    self.model,
                    exc,
                )
        raise RuntimeError(
            f"Jev decision scoring failed after {self.max_retries} attempts: {last_err}"
        ) from last_err
