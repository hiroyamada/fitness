from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from overload_api.serve import create_app


def _web(tmp_path: Path) -> Path:
    (tmp_path / "_expo" / "static" / "js").mkdir(parents=True)
    (tmp_path / "index.html").write_text("<html>shell</html>")
    (tmp_path / "_expo" / "static" / "js" / "app-abc.js").write_text("console.log(1)")
    return tmp_path


def test_api_is_under_api_prefix(tmp_path: Path) -> None:
    with TestClient(create_app(_web(tmp_path))) as c:
        assert c.get("/api/health").json() == {"status": "ok"}
        assert c.get("/api/exercises").status_code == 200
        assert c.get("/health").json() == {"status": "ok", "web": "yes"}


def test_client_routes_fall_back_to_the_shell(tmp_path: Path) -> None:
    with TestClient(create_app(_web(tmp_path))) as c:
        for path in ["/", "/program", "/profile", "/session/123"]:
            r = c.get(path)
            assert r.status_code == 200, path
            assert r.text == "<html>shell</html>"
            assert r.headers["cache-control"] == "no-cache"
        js = c.get("/_expo/static/js/app-abc.js")
        assert js.text == "console.log(1)"
        assert "cache-control" not in js.headers


def test_without_a_web_build_only_the_api_is_served(tmp_path: Path) -> None:
    with TestClient(create_app(tmp_path / "missing")) as c:
        assert c.get("/api/health").status_code == 200
        assert c.get("/program").status_code == 404


def test_login_applies_under_the_api_prefix(tmp_path: Path, monkeypatch: Any) -> None:
    monkeypatch.setenv("OVERLOAD_PASSWORD", "pw")
    with TestClient(create_app(_web(tmp_path))) as c:
        assert c.get("/program").status_code == 200  # the web shell itself is public
        assert c.get("/api/profile").status_code == 401
        assert c.post("/api/auth/login", json={"password": "pw"}).status_code == 200
        assert c.get("/api/profile").status_code == 200
