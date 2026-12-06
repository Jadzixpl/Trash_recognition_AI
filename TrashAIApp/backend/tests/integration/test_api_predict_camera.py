"""Integracja: /api/predict oraz endpointy kamery (prawdziwy YOLOService z fałszywym modelem)."""
import pytest
from fastapi.testclient import TestClient

from fakes import make_jpeg


# ------------------------------------------------------------ predict ----
def test_predict_returns_detections(client):
    response = client.post("/api/predict", files={"file": ("bottle.jpg", make_jpeg(320, 240), "image/jpeg")})
    assert response.status_code == 200
    body = response.json()
    assert body["image_width"] == 320
    assert body["image_height"] == 240
    assert body["detections"] == [
        {"class": "plastic", "confidence": 0.91, "x1": 10.0, "y1": 20.0, "x2": 110.0, "y2": 220.0}
    ]


def test_predict_without_file_is_422(client):
    assert client.post("/api/predict").status_code == 422


@pytest.fixture
def lenient_client(client, app_env):
    return TestClient(app_env.main.app, raise_server_exceptions=False)


def test_predict_invalid_image_currently_500(lenient_client):
    response = lenient_client.post("/api/predict", files={"file": ("x.jpg", b"not an image", "image/jpeg")})
    assert response.status_code == 500


@pytest.mark.xfail(strict=True, reason="BUG: nieczytelny obraz powinien zwracać 400/422, a zwraca 500")
def test_predict_invalid_image_should_be_client_error(lenient_client):
    response = lenient_client.post("/api/predict", files={"file": ("x.jpg", b"not an image", "image/jpeg")})
    assert response.status_code in (400, 422)


# ------------------------------------------------------------- camera ----
def test_camera_detections(client):
    body = client.get("/api/camera/detections").json()
    assert [d["class"] for d in body["detections"]] == ["plastic", "glass"]


def test_camera_status(client, app_env):
    app_env.camera.status = {"mode": "duo", "camera_count": 2}
    assert client.get("/api/camera/status").json() == {"mode": "duo", "camera_count": 2}


def test_camera_stream_headers_and_first_frame(client, app_env, monkeypatch):
    def finite_stream():
        yield b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" + app_env.camera.get_frame() + b"\r\n"

    monkeypatch.setattr(app_env.main, "generate_camera_stream", finite_stream)
    response = client.get("/api/camera/stream")
    assert response.status_code == 200
    assert response.headers["content-type"] == "multipart/x-mixed-replace; boundary=frame"
    assert response.content.startswith(b"--frame\r\nContent-Type: image/jpeg")


def test_correct_requires_class(client):
    assert client.post("/api/camera/correct", json={}).json() == {
        "success": False, "message": "Nie wybrano klasy."
    }


def test_correct_without_frame(client, app_env):
    app_env.camera.clean_frame = None
    body = client.post("/api/camera/correct", json={"selected_class": "glass"}).json()
    assert body == {"success": False, "message": "Brak dostępnej klatki z kamery."}


def test_correct_saves_feedback(client, app_env):
    body = client.post("/api/camera/correct", json={"selected_class": "metal"}).json()
    assert body["success"] is True
    assert body["selected_class"] == "metal"
    assert (app_env.feedback / "corrected" / "images" / f"{body['filename']}.jpg").exists()


def test_confirm_without_frame(client, app_env):
    app_env.camera.clean_frame = None
    assert client.post("/api/camera/confirm").json()["message"] == "Brak dostępnej klatki z kamery."


def test_confirm_without_detections(client, app_env):
    app_env.camera.detections = []
    assert client.post("/api/camera/confirm").json() == {
        "success": False, "message": "Brak wykrytych obiektów."
    }


def test_confirm_picks_most_confident_detection(client, app_env):
    app_env.camera.detections = [
        {"class": "glass", "confidence": 0.4},
        {"class": "battery", "confidence": 0.8},
    ]
    body = client.post("/api/camera/confirm").json()
    assert body["success"] is True
    assert body["selected_class"] == "battery"


def test_unsure_saves_photo(client, app_env):
    assert client.post("/api/camera/unsure").json() == {"success": True, "message": "Zdjęcie zapisane."}
    assert len(list((app_env.feedback / "unsure").glob("*.jpg"))) == 1


def test_unsure_without_frame(client, app_env):
    app_env.camera.clean_frame = None
    assert client.post("/api/camera/unsure").json() == {
        "success": False, "message": "Nie udało się zapisać zdjęcia."
    }


def test_lifespan_starts_and_stops_camera(app_env, monkeypatch):
    started = []

    async def fake_loop():
        started.append(True)

    monkeypatch.setattr(app_env.main, "power_management_loop", fake_loop)
    with TestClient(app_env.main.app) as test_client:
        assert app_env.camera.started
        test_client.get("/")
    assert app_env.camera.stopped
    assert started == [True]


def test_cors_allows_frontend_origin(client):
    response = client.options(
        "/api/health",
        headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "GET"},
    )
    assert response.headers["access-control-allow-origin"] == "http://localhost:5173"


def test_cors_rejects_unknown_origin(client):
    response = client.get("/api/health", headers={"Origin": "http://evil.example"})
    assert "access-control-allow-origin" not in response.headers
