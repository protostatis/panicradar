"""Known sentiment-model identifiers used for scoring provenance and calibration."""

from typing import Optional

PREVIOUS_SENTIMENT_MODEL = "all-MiniLM-L6-v2"
CURRENT_SENTIMENT_MODEL = "qwen/qwen3-embedding-8b"
JEV_MODEL_PREFIX = "typesafe/jev"

KNOWN_SENTIMENT_MODELS = frozenset(
    {
        PREVIOUS_SENTIMENT_MODEL,
        CURRENT_SENTIMENT_MODEL,
    }
)


def is_jev_model(model_id: Optional[str]) -> bool:
    """Return True if ``model_id`` identifies a TypeSafe Jev decision model."""
    lowered = (model_id or "").strip().lower().lstrip("~")
    return lowered.startswith(JEV_MODEL_PREFIX) or "jev" in lowered


def is_known_sentiment_model(model_id: Optional[str]) -> bool:
    """Return True for any recognized embedding or decision sentiment model."""
    if not model_id:
        return False
    return model_id in KNOWN_SENTIMENT_MODELS or is_jev_model(model_id)
