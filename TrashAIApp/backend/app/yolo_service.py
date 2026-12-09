import json
import threading
from pathlib import Path
import cv2
import numpy as np
import torch
from ultralytics import YOLO

BASE_DIR = Path(__file__).resolve().parent.parent
MODELS_DIR = BASE_DIR / "models"
DEFAULT_MODEL_PATH = MODELS_DIR / "best.pt"
MODEL_CONFIG_FILE = BASE_DIR / "data" / "model_config.json"


class YOLOService:
    def __init__(self, model_path: str | Path | None = None):
        self._lock = threading.Lock()
        self.device = "cuda:0" if torch.cuda.is_available() else "cpu"
        print(f"Uruchamianie YOLO na: {self.device}")
        if torch.cuda.is_available():
            print(f"GPU: {torch.cuda.get_device_name(0)}")

        initial_path = self._resolve_initial_model(model_path)
        self.model = None
        self.current_model_path = None
        self.load_model(str(initial_path))

    def _resolve_initial_model(self, model_path: str | Path | None) -> Path:
        if model_path is not None:
            return Path(model_path)

        if MODEL_CONFIG_FILE.exists():
            try:
                with open(MODEL_CONFIG_FILE, "r", encoding="utf-8") as f:
                    cfg = json.load(f)
                saved_name = cfg.get("active_model")
                if saved_name:
                    saved_path = MODELS_DIR / Path(saved_name).name
                    if saved_path.is_file():
                        return saved_path
            except Exception as e:
                print(f"⚠️ Błąd odczytu model_config.json ({e}), ładuję domyślny model.")

        return DEFAULT_MODEL_PATH

    def load_model(self, model_path: str):
        path = Path(model_path)
        if not path.is_file():
            raise FileNotFoundError(f"Nie znaleziono pliku modelu: {path}")

        new_model = YOLO(str(path))
        new_model.to(self.device)

        with self._lock:
            old_model = self.model
            self.model = new_model
            self.current_model_path = path

        del old_model
        if torch.cuda.is_available():
            torch.cuda.empty_cache()

        print(f"Model YOLO załadowany: {path.name} ({self.device})")

    def predict_frame(self, frame):
        with self._lock:
            results = self.model.predict(
                source=frame,
                imgsz=704,
                conf=0.50,
                device=self.device,
                verbose=False
            )
            names = self.model.names

        result = results[0]
        detections = []
        for box in result.boxes:
            class_id = int(box.cls[0])
            confidence = float(box.conf[0])
            x1, y1, x2, y2 = box.xyxy[0].tolist()

            raw_label = names[class_id] if isinstance(names, (dict, list)) else str(names)
            if isinstance(raw_label, dict):
                raw_label = next(iter(raw_label.values()), "")
            clean_label = str(raw_label).strip().lower()

            detections.append({
                "class": clean_label,
                "confidence": confidence,
                "x1": x1,
                "y1": y1,
                "x2": x2,
                "y2": y2
            })
        return result, detections

    def predict(self, image_bytes: bytes):
        np_image = np.frombuffer(
            image_bytes,
            np.uint8
        )
        frame = cv2.imdecode(
            np_image,
            cv2.IMREAD_COLOR
        )
        if frame is None:
            raise ValueError(
                "Nie udało się odczytać obrazu."
            )
        result, detections = self.predict_frame(frame)
        return {
            "image_width": frame.shape[1],
            "image_height": frame.shape[0],
            "detections": detections
        }