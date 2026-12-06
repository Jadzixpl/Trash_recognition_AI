import types

import numpy as np
import pytest

from fakes import FakeYOLO, make_image, make_jpeg

import app.yolo_service as ys


@pytest.fixture
def service():
    return ys.YOLOService()


def test_init_uses_cpu_when_cuda_unavailable(service):
    assert service.device == "cpu"
    assert isinstance(service.model, FakeYOLO)
    assert service.model.path == str(ys.MODEL_PATH)
    assert service.model.device == "cpu"


def test_init_uses_gpu_when_cuda_available(monkeypatch, capsys):
    fake_cuda = types.SimpleNamespace(is_available=lambda: True, get_device_name=lambda i: "RTX Test")
    monkeypatch.setattr(ys.torch, "cuda", fake_cuda)
    service = ys.YOLOService()
    assert service.device == "cuda:0"
    assert service.model.device == "cuda:0"
    assert "RTX Test" in capsys.readouterr().out


def test_model_path_points_to_models_best_pt():
    assert ys.MODEL_PATH.name == "best.pt"
    assert ys.MODEL_PATH.parent.name == "models"


def test_predict_frame_maps_boxes_to_detections(service):
    service.model.boxes_spec = [
        (5, 0.91, (1.0, 2.0, 3.0, 4.0)),
        (2, 0.6, (5.0, 6.0, 7.0, 8.0)),
    ]
    frame = make_image()
    result, detections = service.predict_frame(frame)

    assert detections == [
        {"class": "plastic", "confidence": 0.91, "x1": 1.0, "y1": 2.0, "x2": 3.0, "y2": 4.0},
        {"class": "glass", "confidence": 0.6, "x1": 5.0, "y1": 6.0, "x2": 7.0, "y2": 8.0},
    ]
    assert result.boxes and len(result.boxes) == 2
    call = service.model.calls[-1]
    assert call == {"imgsz": 704, "conf": 0.50, "device": "cpu", "verbose": False}


def test_predict_frame_without_boxes(service):
    service.model.boxes_spec = []
    _, detections = service.predict_frame(make_image())
    assert detections == []


def test_predict_decodes_bytes_and_reports_size(service):
    result = service.predict(make_jpeg(80, 60))
    assert result["image_width"] == 80
    assert result["image_height"] == 60
    assert result["detections"][0]["class"] == "plastic"


@pytest.mark.parametrize("payload", [b"to nie jest obraz", np.zeros(10, dtype=np.uint8).tobytes()])
def test_predict_rejects_invalid_image(service, payload):
    with pytest.raises(ValueError, match="Nie udało się odczytać obrazu"):
        service.predict(payload)


def test_predict_empty_bytes_raises_cv2_error(service):
    """Obecne zachowanie: pusty plik nie daje ValueError, tylko wyjątek OpenCV."""
    import cv2

    with pytest.raises(cv2.error):
        service.predict(b"")


@pytest.mark.xfail(strict=True, reason="BUG: pusty plik powinien dawać czytelny ValueError, a daje cv2.error")
def test_predict_empty_bytes_should_raise_value_error(service):
    with pytest.raises(ValueError):
        service.predict(b"")
