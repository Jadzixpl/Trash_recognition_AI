import json

import pytest

import app.dataset_service as ds


@pytest.fixture
def service(tmp_path, monkeypatch):
    data = tmp_path / "data"
    monkeypatch.setattr(ds, "DATA_DIR", data)
    monkeypatch.setattr(ds, "IMAGES_DIR", data / "corrections" / "images")
    monkeypatch.setattr(ds, "LABELS_DIR", data / "corrections" / "labels")
    return ds.DatasetService()


def test_init_creates_directories(service):
    assert ds.IMAGES_DIR.is_dir()
    assert ds.LABELS_DIR.is_dir()


def test_save_correction_writes_image_and_label(service):
    detections = [{"class": "glass", "confidence": 0.7}]
    result = service.save_correction(b"jpeg-bytes", "plastic", detections)

    assert result["success"] is True
    assert result["label"] == "plastic"
    image_path = ds.IMAGES_DIR / result["image"]
    assert image_path.read_bytes() == b"jpeg-bytes"

    label_path = ds.LABELS_DIR / result["image"].replace(".jpg", ".json")
    label = json.loads(label_path.read_text(encoding="utf-8"))
    assert label["image"] == result["image"]
    assert label["selected_class"] == "plastic"
    assert label["source"] == "user_correction"
    assert label["model_detections"] == detections
    assert "created_at" in label


def test_save_unsure_none(service, capsys):
    assert service.save_unsure(None) is False
    assert "Brak klatki" in capsys.readouterr().out


def test_save_unsure_empty(service, capsys):
    assert service.save_unsure(b"") is False
    assert "Pusta klatka" in capsys.readouterr().out


def test_save_unsure_writes_file(service):
    assert service.save_unsure(b"abc") is True
    files = list((ds.DATA_DIR / "feedback" / "unsure").glob("*.jpg"))
    assert len(files) == 1
    assert files[0].read_bytes() == b"abc"


def test_save_unsure_handles_write_error(service, monkeypatch, capsys):
    def broken_open(*args, **kwargs):
        raise OSError("dysk pełny")

    monkeypatch.setattr(ds, "open", broken_open, raising=False)
    assert service.save_unsure(b"abc") is False
    assert "dysk pełny" in capsys.readouterr().out
