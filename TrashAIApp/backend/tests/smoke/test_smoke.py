"""Testy dymne: czy aplikacja wstaje (lifespan) i odpowiada na kluczowe endpointy."""
import pytest

from fakes import make_jpeg

ENDPOINTS = {
    "/": {"message"},
    "/api/health": {"status", "device"},
    "/api/admin": {"success", "system", "model", "status"},
    "/api/camera/status": {"mode", "camera_count"},
    "/api/camera/detections": {"detections"},
    "/api/settings/power": {"sleep_time", "wake_time"},
    "/api/models/local": {"models", "active"},
}


@pytest.mark.parametrize("path, keys", ENDPOINTS.items(), ids=list(ENDPOINTS))
def test_endpoint_responds(client, path, keys):
    response = client.get(path)
    assert response.status_code == 200
    assert keys <= set(response.json())


def test_health_is_ok(client):
    assert client.get("/api/health").json() == {"status": "ok", "device": "cpu"}


def test_admin_reports_online(client):
    assert client.get("/api/admin").json()["status"] == "online"


def test_predict_smoke(client):
    response = client.post("/api/predict", files={"file": ("a.jpg", make_jpeg(), "image/jpeg")})
    assert response.status_code == 200
    assert "detections" in response.json()


def test_openapi_lists_all_routes(client):
    paths = set(client.get("/openapi.json").json()["paths"])
    expected = {
        "/api/predict", "/api/camera/confirm", "/api/camera/correct", "/api/camera/unsure",
        "/api/feedback", "/api/feedback/download", "/api/feedback/export/usb", "/api/stats",
        "/api/models/upload", "/api/models/import", "/api/models/active", "/api/models/usb",
    }
    assert expected <= paths
