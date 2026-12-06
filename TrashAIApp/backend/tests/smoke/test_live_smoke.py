"""Testy dymne na DZIAŁAJĄCYM serwerze (np. po wdrożeniu na kiosk).

Uruchomienie:
    $env:TRASHAI_BASE_URL = "http://127.0.0.1:8000"
    pytest -m live
"""
import os

import httpx
import pytest

from fakes import make_jpeg

pytestmark = pytest.mark.live

BASE_URL = os.environ.get("TRASHAI_BASE_URL")


@pytest.fixture(scope="module")
def http():
    if not BASE_URL:
        pytest.skip("Ustaw TRASHAI_BASE_URL, aby uruchomić testy na żywym serwerze")
    with httpx.Client(base_url=BASE_URL, timeout=30) as session:
        yield session


@pytest.mark.parametrize(
    "path", ["/", "/api/health", "/api/admin", "/api/camera/status", "/api/camera/detections",
             "/api/settings/power", "/api/models/local"]
)
def test_live_endpoint(http, path):
    response = http.get(path)
    assert response.status_code == 200, response.text


def test_live_health(http):
    assert http.get("/api/health").json()["status"] == "ok"


def test_live_predict(http):
    response = http.post("/api/predict", files={"file": ("a.jpg", make_jpeg(320, 320), "image/jpeg")})
    assert response.status_code == 200
    assert "detections" in response.json()


def test_live_camera_stream_sends_jpeg(http):
    with http.stream("GET", "/api/camera/stream") as response:
        assert response.status_code == 200
        chunk = next(response.iter_bytes())
        assert b"--frame" in chunk
