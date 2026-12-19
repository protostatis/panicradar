"""Tests for the committed CPM replay / model-portfolio research artifacts.

These tests use only the Python standard library so they run in the normal
backend CI environment without pyarrow/torch.
"""

import importlib.util
import json
import re
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPLAY_DIR = ROOT / "scripts" / "cpm_replay"
OUT_DIR = REPLAY_DIR / "out"
PUBLIC_REPLAY = ROOT / "dashboard-frontend" / "public" / "replay"


def _load(name: str) -> dict:
    return json.loads((OUT_DIR / name).read_text())


def _weights_ok(weights: list[float], tol: float = 0.02) -> bool:
    return (
        len(weights) == 3
        and all(isinstance(x, (int, float)) and -1e-6 <= x <= 1.0 + 1e-6 for x in weights)
        and abs(sum(weights) - 1.0) <= tol
    )


def test_main_replay_data_contract():
    data = _load("cpm_replay_data.json")
    frames = data["frames"]
    assert len(frames) == 552
    assert frames[0]["d"] == "2016-05-26"
    assert frames[-1]["d"] == "2026-12-17"

    dates = [date.fromisoformat(f["d"]) for f in frames]
    assert all((dates[i] - dates[i - 1]).days == 7 for i in range(1, len(dates)))

    for frame in frames:
        for key in ("ai", "static", "equal", "mom", "btc", "eth"):
            assert frame["eq"][key] > 0
        assert _weights_ok(frame["w"])

    # Guard the known full-period replay values against accidental data drift.
    assert abs(frames[-1]["eq"]["ai"] - 101697.8) < 0.5
    assert abs(frames[-1]["eq"]["mom"] - 439412.22) < 0.5
    assert len(data["seeds"]) == 8


def test_early_macro_challenger_contract():
    main = _load("cpm_replay_data.json")
    ch = _load("ppo_macro_wf_early_replay_data.json")
    frames = ch["frames"]
    meta = ch["meta"]

    assert meta["label"] == "Macro Allocator"
    assert meta["range"] == ["2016-05-26", "2026-12-17"]
    assert meta["weeks"] == 552
    assert len(frames) == 552
    assert [f["d"] for f in frames] == [f["d"] for f in main["frames"]]

    assert len(meta["seed_ids"]) == 8
    assert set(ch["seeds"]) == set(meta["seed_ids"])
    for sid, seed in ch["seeds"].items():
        assert len(seed["eq"]) == 552, sid
        assert len(seed["w"]) == 552, sid
        assert abs(seed["eq"][0] - 1000.0) <= 2.0, sid
        assert _weights_ok(seed["w"][-1])

    for frame in frames:
        assert _weights_ok(frame["w"])
        assert frame["eq"] > 0
    assert abs(frames[0]["eq"] - 1000.0) <= 0.01
    assert abs(frames[-1]["eq"] - 157121.97) < 1.0

    # 2016-2018 is a declared static 60/30/10 warmup: both lines coincide
    # through the 2018-12-27 decision frame before Macro Allocator diverges.
    for i in range(136):
        assert abs(frames[i]["eq"] - main["frames"][i]["eq"]["static"]) < 0.05, i
    assert abs(frames[-1]["eq"] - main["frames"][-1]["eq"]["static"]) > 1000


def test_public_replay_html_embeds_current_challenger():
    html = (PUBLIC_REPLAY / "index.html").read_text()
    assert "__DATA__" not in html
    for label in ("Adaptive Core", "Macro Allocator", "Fixed Mix 60/30/10", "algorithms.html"):
        assert label in html
    assert '<meta name="robots" content="noindex, nofollow" />' in html
    assert "Research backtest only" in html
    assert "Final backtest allocation" in html
    assert "not live signals or investment advice" in html
    assert "1wk momentum*" in html

    match = re.search(
        r'<script id="data" type="application/json">(.*?)</script>', html, re.S
    )
    assert match, "embedded replay data script missing"
    data = json.loads(match.group(1))
    assert len(data["frames"]) == 552
    challenger = data["challenger"]
    assert challenger["label"] == "Macro Allocator"
    assert len(challenger["frames"]) == 552
    assert abs(challenger["frames"][-1]["eq"] - 157121.97) < 1.0


def test_algorithms_paper_contains_core_mechanics():
    html = (PUBLIC_REPLAY / "algorithms.html").read_text()
    assert "How the Strategies Work" in html
    assert "Adaptive Core" in html and "Macro Allocator" in html
    assert "Fixed Mix 60/30/10" in html
    # The custom GA fitness (the "loss") and PPO explainer content should ship.
    assert "fitness" in html.lower()
    assert "inverse-product" in html.lower() or "concentration penalty" in html.lower()
    assert "Clipped PPO update" in html
    assert "Schulman et al." in html
    assert "katex" in html.lower()
    assert "__DATA__" not in html
    assert '<meta name="robots" content="noindex, nofollow" />' in html
    assert "action-ensemble" in html.lower()
    assert "fonts.googleapis.com" not in html
    assert "fonts.gstatic.com" not in html
    assert html.count('integrity="sha384-') == 3
    for digest in (
        "Wsr4Nh3yrvMf2KCebJchRJoVo1gTU6kcP05uRSh5NV3sj9+a8IomuJoQzf3sMq4T",
        "+W9OcrYK2/bD7BmUAk+xeFAyKp0QjyRQUCxeU31dfyTt/FrPsUgaBTLLkVf33qWt",
        "hCXGrW6PitJEwbkoStFjeJxv+fSOOQKOPbJxSfM6G5sWZjAyWhXiTIIAmQqnlLlh",
    ):
        assert digest in html
    assert "onload=" not in html
    assert "onclick=" not in html
    assert 'src="algorithms.js"' in html
    paper_js = (PUBLIC_REPLAY / "algorithms.js").read_text()
    assert "renderMathInElement" in paper_js
    assert "window.print" in paper_js
    # Print must still bind if KaTeX fails partway through rendering.
    assert paper_js.index("window.print") < paper_js.rindex("renderMathInElement")
    assert "catch (error)" in paper_js
    assert len(html) > 20000


def test_frontend_routes_and_pages_present():
    app = (ROOT / "dashboard-frontend" / "src" / "App.jsx").read_text()
    header = (ROOT / "dashboard-frontend" / "src" / "components" / "Header.jsx").read_text()
    assert 'path="/portfolio"' in app
    assert 'path="/portfolio/full"' in app
    assert 'path="/portfolio/replay"' in app
    assert "/portfolio" in header
    for name in ("ModelPortfolio.jsx", "ModelPortfolioFull.jsx", "PortfolioReplay.jsx"):
        assert (ROOT / "dashboard-frontend" / "src" / "pages" / name).exists()


def _portfolio_builder():
    spec = importlib.util.spec_from_file_location(
        "build_portfolio_models", REPLAY_DIR / "build_portfolio_models.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_portfolio_catalog_matches_reviewed_replay():
    catalog = json.loads((PUBLIC_REPLAY / "portfolio_models.json").read_text())
    replay = _load("cpm_replay_data.json")
    frames = replay["frames"]
    challenger = replay["challenger"]
    assert catalog["schema"] == "panicradar.portfolio_models.v1"
    assert catalog["as_of"] == frames[-1]["d"]
    assert catalog["provenance"]["source"] == "scripts/cpm_replay/out/cpm_replay_data.json"
    assert len(catalog["provenance"]["source_sha256"]) == 64

    models = {model["id"]: model for model in catalog["models"]}
    assert set(models) == {"adaptive_core", "macro_allocator"}
    adaptive = models["adaptive_core"]
    assert adaptive["variant"] == "cpm_ga_lstm"
    assert len(adaptive["frames"]) == len(frames) == 552
    assert [f["date"] for f in adaptive["frames"]] == [f["d"] for f in frames]
    assert [f["weights"] for f in adaptive["frames"]] == [f["w"] for f in frames]
    assert [f["equity"] for f in adaptive["frames"]] == [f["eq"]["ai"] for f in frames]
    assert abs(adaptive["metrics"]["final_value"] - frames[-1]["eq"]["ai"]) < 0.01

    macro = models["macro_allocator"]
    assert macro["variant"] == "ppo_macro_wf_early"
    assert macro["status"] == "owner_override_experimental_paper"
    assert macro["status_label"] == "Experimental paper"
    assert "gates not passed" not in macro["status_label"].lower()
    assert macro["promotion"]["gate_decision"] == "do_not_promote"
    assert macro["promotion"]["operational_activation"] == "disabled"
    assert (ROOT / "docs" / "PORTFOLIO_PROMOTION_OVERRIDE.md").is_file()
    assert len(macro["frames"]) == len(challenger["frames"]) == 552
    assert [f["date"] for f in macro["frames"]] == [f["d"] for f in challenger["frames"]]
    assert [f["weights"] for f in macro["frames"]] == [f["w"] for f in challenger["frames"]]
    assert abs(macro["metrics"]["final_value"] - challenger["frames"][-1]["eq"]) < 0.01
    assert abs(macro["active_metrics"]["final_value"] - 14663.16) < 0.05
    assert macro["window"]["warmup_end"] == "2018-12-20"
    assert macro["window"]["active_start"] == "2018-12-27"
    by_date = {f["date"]: f for f in macro["frames"]}
    assert by_date["2018-12-20"]["weights"] == [0.6, 0.3, 0.1]
    assert by_date["2018-12-27"]["weights"] == challenger["frames"][
        [f["d"] for f in challenger["frames"]].index("2018-12-27")
    ]["w"]

    benchmarks = {b["id"]: b for b in catalog["benchmarks"]}
    assert benchmarks["static"]["label"] == "Fixed Mix 60/30/10"
    assert [f["equity"] for f in benchmarks["static"]["frames"]] == [
        f["eq"]["static"] for f in frames
    ]
    assert abs(benchmarks["static"]["metrics"]["final_value"] - 146393.72) < 0.05


def test_portfolio_catalog_is_reproducible_and_rejects_wrong_variants():
    builder = _portfolio_builder()
    source = REPLAY_DIR / "out" / "cpm_replay_data.json"
    catalog = json.loads((PUBLIC_REPLAY / "portfolio_models.json").read_text())
    assert builder.build_catalog_from_path(source) == catalog

    replay = _load("cpm_replay_data.json")
    replay["challenger"]["meta"]["model"] = "ppo_v0"
    try:
        builder.build_catalog(replay, source_path="test.json")
    except ValueError as exc:
        assert "unsupported challenger model variant" in str(exc)
    else:
        raise AssertionError("wrong challenger variant should be rejected")

    replay = _load("cpm_replay_data.json")
    replay["challenger"]["frames"] = replay["challenger"]["frames"][1:]
    try:
        builder.build_catalog(replay, source_path="test.json")
    except ValueError as exc:
        assert "full main replay timeline" in str(exc)
    else:
        raise AssertionError("partial challenger timeline should be rejected")

    replay = _load("cpm_replay_data.json")
    reduced = {key: value for key, value in replay.items() if key != "challenger"}
    adaptive_only = builder.build_catalog(reduced, source_path="test.json")
    assert [model["id"] for model in adaptive_only["models"]] == ["adaptive_core"]

    replay = _load("cpm_replay_data.json")
    replay["frames"][10]["w"] = [float("nan"), 0.5, 0.5]
    try:
        builder.build_catalog(replay, source_path="test.json")
    except ValueError:
        pass
    else:
        raise AssertionError("non-finite weight should be rejected")


def test_portfolio_page_uses_replay_artifact_not_mock_values():
    page = (ROOT / "dashboard-frontend" / "src" / "pages" / "ModelPortfolio.jsx").read_text()
    assert "PORTFOLIO_MODELS_URL" in page
    assert "parsePortfolioModels" in page
    for fabricated in ("HOLD BTC", "SOL", "15% cash", "panic score"):
        assert fabricated not in page
    assert "/portfolio/full" in page


def test_portfolio_seo_is_research_historical_and_noindex():
    routes = (ROOT / "dashboard-frontend" / "src" / "content" / "seoRoutes.js").read_text()
    assert "Historical Model Portfolio — Replay Backtests" in routes
    assert "15% cash as market panic" not in routes.split("path: '/portfolio'")[1].split("path: '/portfolio/replay'")[0]
    for page in ("ModelPortfolio.jsx", "ModelPortfolioFull.jsx", "PortfolioReplay.jsx"):
        text = (ROOT / "dashboard-frontend" / "src" / "pages" / page).read_text()
        assert "noindex: true" in text, page


def test_adaptive_core_research_blog_route_and_content():
    routes = (ROOT / "dashboard-frontend" / "src" / "content" / "seoRoutes.js").read_text()
    post = (ROOT / "dashboard-frontend" / "src" / "pages" / "BlogPost.jsx").read_text()
    listing = (ROOT / "dashboard-frontend" / "src" / "pages" / "Blog.jsx").read_text()
    assert "/blog/adaptive-core-research" in routes
    assert "adaptive-core-research" in listing
    start = post.index("'adaptive-core-research': {")
    end = post.index("'introducing-model-portfolio': {", start)
    entry = post[start:end]
    assert "cpm_ga_lstm" in entry
    assert "101,698" in entry
    assert "cash cushion" in entry.lower()
    assert "not a live trading signal" in entry.lower()
    assert "do_not_promote" in entry
    assert "static Fixed Mix 60/30/10 warmup" in entry
    assert "participates in major upswings" in entry
