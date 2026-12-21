"""Tests for the /api/news/rss daily briefing feed."""

import json
import xml.etree.ElementTree as ET

from fastapi import FastAPI
from fastapi.testclient import TestClient

from crypto_sentiment_crawler.dashboard import routes

app = FastAPI()
app.include_router(routes.router)
client = TestClient(app)


def test_news_rss_returns_valid_escaped_xml(tmp_path, monkeypatch):
    trending_path = tmp_path / "trending_today.json"
    payload = {
        "date": "2026-12-21",
        "generated_at": "2026-12-21T13:00:00Z",
        "sources_browsed": 12,
        "pages_visited": 34,
        "summary": "BTC & ETH volatility climbs as fear < 25 persists.",
        "top_3_hooks": ["BTC fear spikes while spot holds key support."],
        "market_context": {
            "btc_price": "$46,853",
            "btc_price_direction": "up",
        },
        "signals": [
            {
                "headline": "BTC & ETH spot flows diverge <sharply>",
                "source": "r/Bitcoin",
                "surprise_score": "high",
                "why_interesting": "Contrarian risk indicator — watch liquidity & funding.",
                "source_url": "https://example.com/story?a=1&b=2",
                "timestamp": "2026-12-21T12:30:00Z",
            },
            {
                "headline": "Altcoin funding turns negative",
                "source": "CoinDesk",
                "surprise_score": "medium",
                "why_interesting": "Perp funding flipped negative across major venues.",
            },
        ],
    }
    trending_path.write_text(json.dumps(payload))
    monkeypatch.setattr(routes, "TRENDING_PATH", str(trending_path))

    response = client.get("/api/news/rss")
    assert response.status_code == 200
    assert "application/rss+xml" in response.headers["content-type"]

    root = ET.fromstring(response.content)
    assert root.tag == "rss"
    channel = root.find("channel")
    assert channel is not None
    assert channel.findtext("link") == "https://panicradar.ai/news"
    assert "BTC & ETH" in (channel.findtext("description") or "")

    items = channel.findall("item")
    assert len(items) == 2
    assert items[0].findtext("title") == "BTC & ETH spot flows diverge <sharply>"
    assert items[0].findtext("link") == "https://example.com/story?a=1&b=2"
    assert "Contrarian risk indicator" in (items[0].findtext("description") or "")
    assert "Source: r/Bitcoin" in (items[0].findtext("description") or "")
    assert items[1].findtext("link") == "https://panicradar.ai/news"


def test_news_rss_returns_404_when_trending_file_missing(tmp_path, monkeypatch):
    monkeypatch.setattr(routes, "TRENDING_PATH", str(tmp_path / "missing.json"))
    response = client.get("/api/news/rss")
    assert response.status_code == 404
