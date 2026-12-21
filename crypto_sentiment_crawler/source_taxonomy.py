"""Canonical taxonomy distinguishing market-discussion from non-market Reddit sources."""

from typing import Optional

# Exchange customer-support, scam-report, wallet-help, tax, beginner Q&A, meta,
# and dev/mining subreddits whose negative posts reflect account/product issues
# rather than market-wide price panic.
NON_MARKET_REDDIT_SOURCES: frozenset[str] = frozenset(
    {
        "reddit_coinbase",
        "reddit_binance",
        "reddit_cryptoscams",
        "reddit_cryptotax",
        "reddit_bitcoinbeginners",
        "reddit_cryptocurrencymeta",
        "reddit_cryptotechnology",
        "reddit_ledgerwallet",
        "reddit_metamask",
        "reddit_trezor",
        "reddit_trustwallet",
        "reddit_kraken",
        "reddit_kucoin",
        "reddit_gemini",
        "reddit_robinhood",
        "reddit_ethdev",
        "reddit_bitcoinmining",
    }
)

# Substring guards applied to the subreddit portion (after "reddit_") so
# dynamically discovered support/scam/wallet/tax venues are excluded consistently.
NON_MARKET_SUBREDDIT_SUBSTRINGS: tuple[str, ...] = (
    "scam",
    "support",
    "help",
    "wallet",
    "tax",
    "beginner",
    "meta",
    "mining",
    "jobs",
)


def is_market_reddit_source(source: Optional[str]) -> bool:
    """Return True if ``source`` is a market-discussion Reddit subreddit."""
    s = (source or "").strip().lower()
    if not s.startswith("reddit_"):
        return False
    if s in NON_MARKET_REDDIT_SOURCES:
        return False
    sub = s.removeprefix("reddit_")
    return not any(token in sub for token in NON_MARKET_SUBREDDIT_SUBSTRINGS)


def sql_market_reddit_filter(column: str = "sr.source") -> str:
    """Return a SQLite boolean expression matching ``is_market_reddit_source``.

    Expects ``column`` to be a trusted SQL identifier (e.g. ``"sr.source"``).
    """
    excluded_list = ", ".join(f"'{src}'" for src in sorted(NON_MARKET_REDDIT_SOURCES))
    substring_clauses = " AND ".join(
        f"LOWER(SUBSTR(TRIM({column}), 8)) NOT LIKE '%{token}%'"
        for token in NON_MARKET_SUBREDDIT_SUBSTRINGS
    )
    return (
        f"(LOWER(TRIM({column})) LIKE 'reddit_%' "
        f"AND LOWER(TRIM({column})) NOT IN ({excluded_list}) "
        f"AND {substring_clauses})"
    )
