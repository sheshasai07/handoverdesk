"""CORS preflight contracts without opening any database connection."""

from fastapi.testclient import TestClient

from main import create_app


def test_render_login_preflight_is_allowed(monkeypatch):
    monkeypatch.delenv("APP_ENV", raising=False)
    monkeypatch.delenv("FRONTEND_ORIGINS", raising=False)
    monkeypatch.delenv("CORS_ORIGINS", raising=False)
    origin = "https://handdesk-1.onrender.com"

    response = TestClient(create_app()).options(
        "/api/v1/auth/login",
        headers={
            "Origin": origin,
            "Access-Control-Request-Method": "POST",
        },
    )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == origin


def test_localhost_login_preflight_is_allowed_without_development_mode(monkeypatch):
    monkeypatch.delenv("APP_ENV", raising=False)
    origin = "http://localhost:5173"

    response = TestClient(create_app()).options(
        "/api/v1/auth/login",
        headers={"Origin": origin, "Access-Control-Request-Method": "POST"},
    )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == origin


def test_configured_origins_allow_any_method_and_header(monkeypatch):
    monkeypatch.setenv(
        "CORS_ORIGINS", " https://first.example/ , https://second.example/// ",
    )
    origin = "https://second.example"

    response = TestClient(create_app()).options(
        "/api/v1/auth/login",
        headers={
            "Origin": origin,
            "Access-Control-Request-Method": "PUT",
            "Access-Control-Request-Headers": "X-Client-Trace",
        },
    )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == origin
    assert "PUT" in response.headers["access-control-allow-methods"]
    assert "x-client-trace" in response.headers["access-control-allow-headers"].lower()
    assert response.headers["access-control-allow-credentials"] == "true"
