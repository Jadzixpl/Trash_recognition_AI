"""Wspólne atrapy (fakes) używane przez testy, serwer testowy i testy obciążeniowe.

Najważniejsze: aplikacja przy imporcie ładuje model YOLO (torch + ultralytics).
`install_fake_ml_modules()` podstawia lekkie moduły zastępcze, dzięki czemu
testy działają bez GPU, bez torcha i bez pliku models/best.pt.
"""
from __future__ import annotations

import io
import pickle
import sys
import types
import zipfile
from pathlib import Path

import cv2
import numpy as np

BACKEND_DIR = Path(__file__).resolve().parent.parent
PROJECT_ROOT = BACKEND_DIR.parent.parent
REAL_WEIGHTS = PROJECT_ROOT / "TrashAi.v2i.yolov11" / "yolo11s_1910_1" / "best.pt"
DATASET_DIRS = [PROJECT_ROOT / name for name in ("plastic", "glass", "paper", "metal", "bio", "battery")]

CLASS_NAMES = {0: "battery", 1: "bio", 2: "glass", 3: "metal", 4: "paper", 5: "plastic"}

# (class_id, confidence, (x1, y1, x2, y2))
DEFAULT_BOXES = [(5, 0.91, (10.0, 20.0, 110.0, 220.0))]


# ---------------------------------------------------------------- YOLO ----
class FakeRow:
    def __init__(self, values):
        self._values = list(values)

    def tolist(self):
        return list(self._values)


class FakeBox:
    def __init__(self, cls_id, conf, xyxy):
        self.cls = [cls_id]
        self.conf = [conf]
        self.xyxy = [FakeRow(xyxy)]


class FakeResult:
    def __init__(self, source, boxes, plot_image="source"):
        self.boxes = boxes
        self._source = source
        self._plot_image = plot_image

    def plot(self):
        if isinstance(self._plot_image, str) and self._plot_image == "source":
            return np.array(self._source, copy=True)
        return self._plot_image


class FakeYOLO:
    """Zastępuje ultralytics.YOLO - zwraca z góry zadane detekcje."""

    names = dict(CLASS_NAMES)

    def __init__(self, path=None):
        self.path = path
        self.device = None
        self.boxes_spec = list(DEFAULT_BOXES)
        self.calls = []

    def to(self, device):
        self.device = device
        return self

    def predict(self, source=None, **kwargs):
        self.calls.append(kwargs)
        boxes = [FakeBox(*spec) for spec in self.boxes_spec]
        return [FakeResult(source, boxes)]


def install_fake_ml_modules():
    """Rejestruje w sys.modules fałszywe `ultralytics` i `torch`."""
    ultralytics = types.ModuleType("ultralytics")
    ultralytics.YOLO = FakeYOLO
    torch = types.ModuleType("torch")
    torch.cuda = types.SimpleNamespace(
        is_available=lambda: False,
        get_device_name=lambda index=0: "Fake GPU",
    )
    sys.modules["ultralytics"] = ultralytics
    sys.modules["torch"] = torch


# -------------------------------------------------------------- camera ----
class FakeCap:
    """Zastępuje cv2.VideoCapture."""

    def __init__(self, frames=None, opened=True, default=None):
        self.frames = list(frames or [])
        self.opened = opened
        self.default = default
        self.released = False
        self.props = {}

    def isOpened(self):
        return self.opened

    def read(self):
        frame = self.frames.pop(0) if self.frames else self.default
        if frame is None:
            return False, None
        return True, frame

    def set(self, prop, value):
        self.props[prop] = value
        return True

    def release(self):
        self.released = True


class FakeCamera:
    """Zastępuje CameraService w aplikacji FastAPI."""

    def __init__(self, frame=None, clean_frame=None, detections=None, status=None):
        self.frame = frame
        self.clean_frame = clean_frame
        self.detections = list(detections or [])
        self.status = status or {"mode": "single", "camera_count": 1}
        self.started = False
        self.stopped = False

    def start(self):
        self.started = True

    def stop(self):
        self.stopped = True

    def get_frame(self):
        return self.frame

    def get_clean_frame(self):
        return self.clean_frame

    def get_detections(self):
        return list(self.detections)

    def get_camera_status(self):
        return dict(self.status)


class FakeThread:
    def __init__(self, target=None, daemon=None):
        self.target = target
        self.daemon = daemon
        self.started = False
        self.joined_with = None

    def start(self):
        self.started = True

    def join(self, timeout=None):
        self.joined_with = timeout


# -------------------------------------------------------------- images ----
def make_image(width=64, height=48, color=(0, 128, 255)):
    image = np.zeros((height, width, 3), dtype=np.uint8)
    image[:] = color
    return image


def make_jpeg(width=64, height=48, color=(0, 128, 255)) -> bytes:
    ok, buffer = cv2.imencode(".jpg", make_image(width, height, color))
    assert ok
    return buffer.tobytes()


def load_dataset_images(limit=50):
    """Zwraca listę bajtów prawdziwych zdjęć z datasetu (może być pusta)."""
    images = []
    for directory in DATASET_DIRS:
        if not directory.is_dir():
            continue
        for path in sorted(directory.iterdir()):
            if path.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp"):
                images.append(path.read_bytes())
                if len(images) >= limit:
                    return images
    return images


# ------------------------------------------------------- .pt archives ----
def make_pt_zip(path: Path, pickle_bytes: bytes | None = None, *, member="archive/data.pkl",
                padding=2048, extra_members=None) -> Path:
    """Tworzy plik imitujący archiwum PyTorch (.pt = ZIP z data.pkl)."""
    if pickle_bytes is None:
        pickle_bytes = pickle.dumps({"model": "weights", "epoch": 1}, protocol=2)
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_STORED) as archive:
        if member:
            archive.writestr(member, pickle_bytes)
        archive.writestr("archive/data/0", b"\0" * padding)
        for name, data in (extra_members or {}).items():
            archive.writestr(name, data)
    return path


# Pickle z opcode GLOBAL (protokół 0) wywołujący os.system - klasyczny złośliwy model.
MALICIOUS_GLOBAL_PICKLE = b"cos\nsystem\n(S'echo pwned'\ntR."


def malicious_stack_global_pickle() -> bytes:
    """Pickle z opcode STACK_GLOBAL (protokół 4) odwołujący się do subprocess.Popen."""
    import subprocess

    data = pickle.dumps(subprocess.Popen, protocol=4)
    assert b"subprocess" in data
    return data


def build_zip_bytes(path: Path) -> bytes:
    return path.read_bytes()


def zip_namelist(data: bytes):
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        return archive.namelist()


# ------------------------------------------------------ app storage ----
def storage_overrides(main_module, dataset_module, root: Path):
    """Lista (obiekt, atrybut, wartość) przekierowująca zapis aplikacji do `root`."""
    data = root / "data"
    feedback = data / "feedback"
    models = root / "models"
    feedback.mkdir(parents=True, exist_ok=True)
    models.mkdir(parents=True, exist_ok=True)
    overrides = [
        (main_module, "FEEDBACK_DIR", feedback),
        (main_module, "MODELS_DIR", models),
        (main_module, "POWER_CONFIG_FILE", data / "power_config.json"),
        (main_module, "MODEL_CONFIG_FILE", data / "model_config.json"),
        (dataset_module, "DATA_DIR", data),
        (dataset_module, "IMAGES_DIR", data / "corrections" / "images"),
        (dataset_module, "LABELS_DIR", data / "corrections" / "labels"),
    ]
    # Montowanie /api/static/feedback jest związane z prawdziwym katalogiem przy imporcie,
    # więc przekierowujemy też instancję StaticFiles.
    for route in main_module.app.routes:
        if getattr(route, "name", None) == "feedback_images":
            overrides.append((route.app, "directory", str(feedback)))
            overrides.append((route.app, "all_directories", [str(feedback)]))
    return overrides
