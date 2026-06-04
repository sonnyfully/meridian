from __future__ import annotations

from pm_options_api.deps import _default_cors_origins


def test_default_cors_origins_include_common_local_frontend_ports(monkeypatch) -> None:
    monkeypatch.setenv("MERIDIAN_API_CORS_ORIGINS", "http://127.0.0.1:3000,http://localhost:3000")

    origins = _default_cors_origins()

    assert "http://127.0.0.1:3000" in origins
    assert "http://localhost:3000" in origins
    assert "http://127.0.0.1:3001" in origins
    assert "http://localhost:3001" in origins
