"""Tests for the local Reddit cookie solver's restrictive export filter."""

import threading
from http.server import ThreadingHTTPServer
from types import SimpleNamespace

import httpx

from scripts.reddit_cookie_solver import RedditCookieSolver, make_handler


def test_solver_exports_only_allowlisted_reddit_cookies() -> None:
    cookies = RedditCookieSolver._select_cookies(
        [
            {"name": "loid", "value": "safe", "domain": ".reddit.com"},
            {"name": "token_v2", "value": "sensitive", "domain": ".reddit.com"},
            {"name": "loid", "value": "wrong-domain", "domain": ".example.com"},
            {"name": "loid", "value": "", "domain": ".reddit.com"},
        ],
        {"loid"},
    )

    assert cookies == [
        {
            "name": "loid",
            "value": "safe",
            "domain": ".reddit.com",
            "path": "/",
            "secure": False,
            "http_only": False,
        }
    ]


def test_solver_requires_a_token_before_exporting_cookies() -> None:
    class FakeSolver:
        calls = 0

        def solve(self, _url: str) -> list[dict]:
            self.calls += 1
            return [{"name": "loid", "value": "test", "domain": ".reddit.com"}]

    solver = FakeSolver()
    server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(solver, "t" * 32))
    server_thread = threading.Thread(target=server.serve_forever, daemon=True)
    server_thread.start()
    endpoint = f"http://127.0.0.1:{server.server_port}/solve"

    try:
        denied = httpx.post(endpoint, json={"url": "https://old.reddit.com/r/bitcoin/new/"})
        allowed = httpx.post(
            endpoint,
            json={"url": "https://old.reddit.com/r/bitcoin/new/"},
            headers={"X-Reddit-Solver-Token": "t" * 32},
        )
    finally:
        server.shutdown()
        server.server_close()
        server_thread.join()

    assert denied.status_code == 401
    assert allowed.status_code == 200
    assert solver.calls == 1


def test_solver_verify_checks_the_token_without_solving() -> None:
    class FakeSolver:
        calls = 0

        def solve(self, _url: str) -> list[dict]:
            self.calls += 1
            return []

    solver = FakeSolver()
    server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(solver, "t" * 32))
    server_thread = threading.Thread(target=server.serve_forever, daemon=True)
    server_thread.start()
    endpoint = f"http://127.0.0.1:{server.server_port}/verify"

    try:
        denied = httpx.get(endpoint)
        allowed = httpx.get(endpoint, headers={"X-Reddit-Solver-Token": "t" * 32})
    finally:
        server.shutdown()
        server.server_close()
        server_thread.join()

    assert denied.status_code == 401
    assert allowed.status_code == 200
    assert allowed.json() == {"ok": True}
    assert solver.calls == 0


def test_solver_launches_headlessly_by_default(monkeypatch) -> None:
    solver = RedditCookieSolver("reddit-crawler", 9444, {"reddit_session"})
    launch_calls: list[tuple[str, ...]] = []

    def fake_run(*args: str, **_kwargs) -> SimpleNamespace:
        launch_calls.append(args)
        if args[0] == "cookies":
            return SimpleNamespace(
                stdout='[{"name":"reddit_session","value":"test","domain":".reddit.com"}]'
            )
        return SimpleNamespace(stdout="")

    monkeypatch.setattr(solver, "_run", fake_run)
    monkeypatch.setattr(
        "scripts.reddit_cookie_solver.subprocess.run",
        lambda *_args, **_kwargs: SimpleNamespace(returncode=0, stdout="", stderr=""),
    )

    cookies = solver.solve("https://old.reddit.com/r/Bitcoin/new/")

    assert [cookie["name"] for cookie in cookies] == ["reddit_session", "redesign_optout"]
    assert cookies[1]["domain"] == ".reddit.com"
    assert launch_calls[0] == (
        "launch",
        "--profile",
        "reddit-crawler",
        "--headless",
        "--stealth",
        "https://old.reddit.com/r/Bitcoin/new/",
    )
    assert launch_calls[1] == ("wait", "--timeout", "15")


def test_solver_cleanup_failure_does_not_mask_solve_error(monkeypatch) -> None:
    solver = RedditCookieSolver("reddit-crawler", 9444, {"reddit_session"})

    def fake_run(*_args: str, **_kwargs):
        raise RuntimeError("launch failed")

    def failing_cleanup(*_args, **_kwargs):
        raise TimeoutError("cleanup timed out")

    monkeypatch.setattr(solver, "_run", fake_run)
    monkeypatch.setattr(
        "scripts.reddit_cookie_solver.subprocess.run",
        failing_cleanup,
    )

    import pytest

    with pytest.raises(RuntimeError, match="launch failed"):
        solver.solve("https://old.reddit.com/r/Bitcoin/new/")


def test_unchained_env_adds_usr_sbin_and_strips_tokens(monkeypatch) -> None:
    from scripts.reddit_cookie_solver import unchained_env

    monkeypatch.setenv("PATH", "/usr/bin:/bin")
    monkeypatch.setenv("REDDIT_COOKIE_SOLVER_TOKEN", "secret-solver-token")
    monkeypatch.setenv("UNBROWSER_COOKIE_SERVICE_TOKEN", "secret-service-token")
    env = unchained_env()
    assert env["PATH"].endswith("/usr/sbin")
    assert "REDDIT_COOKIE_SOLVER_TOKEN" not in env
    assert "UNBROWSER_COOKIE_SERVICE_TOKEN" not in env
