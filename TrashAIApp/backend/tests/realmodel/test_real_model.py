"""Testy z PRAWDZIWYM modelem YOLO (yolo11s_1910_1/best.pt).

Wymagają torch + ultralytics. Uruchomienie:
    $env:TRASHAI_REAL_MODEL = "1"
    pytest -m realmodel
"""
import os
import time

import pytest

from fakes import CLASS_NAMES, REAL_WEIGHTS, load_dataset_images

pytestmark = pytest.mark.realmodel

if os.environ.get("TRASHAI_REAL_MODEL") != "1":
    pytest.skip("Ustaw TRASHAI_REAL_MODEL=1, aby użyć prawdziwego modelu", allow_module_level=True)

pytest.importorskip("ultralytics")
pytest.importorskip("torch")

if not REAL_WEIGHTS.exists():
    pytest.skip(f"Brak wag modelu: {REAL_WEIGHTS}", allow_module_level=True)


@pytest.fixture(scope="module")
def real_service():
    import app.yolo_service as ys

    ys.MODEL_PATH = REAL_WEIGHTS
    return ys.YOLOService()


@pytest.fixture(scope="module")
def images():
    imgs = load_dataset_images(limit=10)
    if not imgs:
        pytest.skip("Brak zdjęć z datasetu")
    return imgs


def test_real_weights_pass_security_validation(main_module):
    assert main_module.validate_pt_file(REAL_WEIGHTS) == (True, "OK")


def test_real_model_has_six_classes(real_service):
    assert set(real_service.model.names.values()) == set(CLASS_NAMES.values())


def test_real_model_predicts_dataset_images(real_service, images):
    detected = 0
    for data in images:
        result = real_service.predict(data)
        assert result["image_width"] > 0 and result["image_height"] > 0
        for det in result["detections"]:
            assert det["class"] in CLASS_NAMES.values()
            assert 0.5 <= det["confidence"] <= 1.0
            assert det["x1"] < det["x2"] and det["y1"] < det["y2"]
        detected += bool(result["detections"])
    assert detected >= len(images) // 2, "model nie wykrył nic na większości zdjęć"


def test_real_model_latency(real_service, images):
    real_service.predict(images[0])  # rozgrzewka
    start = time.perf_counter()
    for data in images[:5]:
        real_service.predict(data)
    avg = (time.perf_counter() - start) / min(5, len(images))
    limit = float(os.environ.get("TRASHAI_MAX_INFERENCE_S", "3.0"))
    assert avg < limit, f"średni czas inferencji {avg:.2f}s > {limit}s"
