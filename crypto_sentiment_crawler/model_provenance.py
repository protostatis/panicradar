"""Known embedding-model identifiers used for scoring provenance and calibration."""

PREVIOUS_SENTIMENT_MODEL = "all-MiniLM-L6-v2"
CURRENT_SENTIMENT_MODEL = "qwen/qwen3-embedding-8b"
KNOWN_SENTIMENT_MODELS = frozenset(
    {
        PREVIOUS_SENTIMENT_MODEL,
        CURRENT_SENTIMENT_MODEL,
    }
)
