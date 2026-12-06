"""Uruchamia prawdziwą aplikację FastAPI z fałszywą kamerą (i domyślnie fałszywym modelem).

Służy do testów E2E (Playwright) i obciążeniowych (Locust) bez GPU, bez kamery
i bez ryzyka nadpisania prawdziwych danych - wszystko ląduje w katalogu tymczasowym.

    .venv\\Scripts\\python tests\\support\\fake_server.py --port 8000
    .venv\\Scripts\\python tests\\support\\fake_server.py --real-model   # prawdziwe best.pt do /api/predict
"""
from __future__ import annotations

import argparse
import os
import sys
import tempfile
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(BACKEND_DIR))
sys.path.insert(0, str(BACKEND_DIR / "tests"))

from fakes import (  # noqa: E402
    REAL_WEIGHTS,
    FakeCamera,
    install_fake_ml_modules,
    load_dataset_images,
    make_jpeg,
    storage_overrides,
)


def build_app(real_model: bool, workdir: Path):
    if real_model:
        import app.yolo_service as yolo_service

        yolo_service.MODEL_PATH = REAL_WEIGHTS
    else:
        install_fake_ml_modules()

    os.chdir(workdir)  # waste.db powstaje w katalogu tymczasowym
    import app.dataset_service as dataset_service
    import app.main as main

    for obj, attr, value in storage_overrides(main, dataset_service, workdir):
        setattr(obj, attr, value)

    images = load_dataset_images(limit=1)
    frame = images[0] if images and images[0][:2] == b"\xff\xd8" else make_jpeg(640, 640, (40, 160, 90))
    main.camera = FakeCamera(
        frame=frame,
        clean_frame=frame,
        detections=[{"class": "plastic", "confidence": 0.91, "x1": 10.0, "y1": 20.0, "x2": 300.0, "y2": 400.0}],
        status={"mode": "single", "camera_count": 1},
    )

    async def no_power_management():
        return None

    main.power_management_loop = no_power_management
    return main.app


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--real-model", action="store_true", help="użyj prawdziwych wag YOLO do /api/predict")
    parser.add_argument("--workdir", help="katalog na dane (domyślnie nowy katalog tymczasowy)")
    args = parser.parse_args()

    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")

    workdir = Path(args.workdir or tempfile.mkdtemp(prefix="trashai-fake-server-"))
    workdir.mkdir(parents=True, exist_ok=True)
    print(f"[fake_server] dane w: {workdir}", flush=True)
    app = build_app(args.real_model, workdir)

    import uvicorn

    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
