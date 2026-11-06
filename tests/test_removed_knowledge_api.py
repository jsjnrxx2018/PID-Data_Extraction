"""Legacy conversation and knowledge endpoints are no longer public."""

import pytest

from fastapi.testclient import TestClient

from src import server


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("post", "/api/knowledge/reindex"),
        ("post", "/api/upload"),
        ("post", "/api/chat"),
        ("get", "/api/download/legacy-session"),
    ],
)
def test_removed_legacy_endpoints_are_not_public(method: str, path: str):
    paths = server.app.openapi()["paths"]
    assert path not in paths
    assert getattr(TestClient(server.app), method)(path).status_code == 404

