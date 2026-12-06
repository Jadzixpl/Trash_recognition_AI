"""Konfiguracja testów backendu TrashAI.

`app/main.py` przy imporcie ładuje model YOLO, tworzy bazę SQLite w bieżącym
katalogu i montuje katalog feedbacku. Dlatego:
  * przed importem podstawiamy fałszywe `torch`/`ultralytics` (chyba że TRASHAI_REAL_MODEL=1),
  * import wykonujemy w katalogu tymczasowym,
  * każdy test pracuje w swoim tmp_path (cwd + katalogi danych przekierowane).
"""
from __future__ import annotations

import os
import types
from pathlib import Path

import pytest

from fakes import (
    REAL_WEIGHTS,
    FakeCamera,
    install_fake_ml_modules,
    make_jpeg,
    storage_overrides,
)

REAL_MODEL = os.environ.get("TRASHAI_REAL_MODEL") == "1"

if not REAL_MODEL:
    install_fake_ml_modules()


def pytest_collection_modifyitems(config, items):
    """Marker nadawany automatycznie na podstawie katalogu testu."""
    for item in items:
        parts = Path(str(item.fspath)).parts
        for marker in ("unit", "integration", "smoke", "realmodel"):
            if marker in parts:
                item.add_marker(getattr(pytest.mark, marker))


@pytest.fixture(scope="session")
def main_module(tmp_path_factory):
    """Importuje app.main w izolowanym katalogu (waste.db nie trafia do repo)."""
    import app.yolo_service as yolo_service

    if REAL_MODEL:
        yolo_service.MODEL_PATH = REAL_WEIGHTS

    old_cwd = os.getcwd()
    os.chdir(tmp_path_factory.mktemp("import_cwd"))
    try:
        import app.main as main
    finally:
        os.chdir(old_cwd)
    return main


@pytest.fixture(autouse=True)
def _isolated_cwd(tmp_path, monkeypatch):
    """SQLite używa ścieżki względnej 'waste.db' - każdy test ma własny katalog."""
    monkeypatch.chdir(tmp_path)


@pytest.fixture
def jpeg_bytes():
    return make_jpeg(64, 48)


@pytest.fixture
def app_env(main_module, tmp_path, monkeypatch, jpeg_bytes):
    """Aplikacja z danymi w tmp_path i fałszywą kamerą."""
    import app.dataset_service as dataset_service

    for obj, attr, value in storage_overrides(main_module, dataset_service, tmp_path):
        monkeypatch.setattr(obj, attr, value)

    camera = FakeCamera(
        frame=jpeg_bytes,
        clean_frame=jpeg_bytes,
        detections=[
            {"class": "plastic", "confidence": 0.91, "x1": 1.0, "y1": 2.0, "x2": 3.0, "y2": 4.0},
            {"class": "glass", "confidence": 0.55, "x1": 1.0, "y1": 2.0, "x2": 3.0, "y2": 4.0},
        ],
    )
    monkeypatch.setattr(main_module, "camera", camera)

    original_get_usb_path = main_module.get_usb_path
    usb_dir = tmp_path / "usb"
    usb_dir.mkdir()
    usb_state = {"path": None}
    monkeypatch.setattr(main_module, "get_usb_path", lambda: usb_state["path"])

    data_dir = tmp_path / "data"
    return types.SimpleNamespace(
        main=main_module,
        dataset=dataset_service,
        camera=camera,
        root=tmp_path,
        data=data_dir,
        feedback=data_dir / "feedback",
        models=tmp_path / "models",
        usb_dir=usb_dir,
        usb_state=usb_state,
        original_get_usb_path=original_get_usb_path,
    )


@pytest.fixture
def plug_usb(app_env):
    """Symuluje wpięty pendrive (katalog tmp_path/usb)."""
    app_env.usb_state["path"] = app_env.usb_dir
    return app_env.usb_dir


@pytest.fixture
def client(app_env, monkeypatch):
    """TestClient z uruchomionym lifespan (kamera i pętla zasilania podmienione)."""
    from fastapi.testclient import TestClient

    async def _no_power_loop():
        return None

    monkeypatch.setattr(app_env.main, "power_management_loop", _no_power_loop)
    with TestClient(app_env.main.app) as test_client:
        yield test_client
