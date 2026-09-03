from pathlib import Path

import cv2
import numpy as np
import torch
from ultralytics import YOLO


# =========================
# ŚCIEŻKA MODELU
# =========================

BASE_DIR = Path(__file__).resolve().parent.parent

MODEL_PATH = BASE_DIR / "models" / "best.pt"


class YOLOService:

    def __init__(self):

        self.device = "cuda:0" if torch.cuda.is_available() else "cpu"

        print(f"Uruchamianie YOLO na: {self.device}")

        if torch.cuda.is_available():
            print(f"GPU: {torch.cuda.get_device_name(0)}")

        self.model = YOLO(str(MODEL_PATH))

        self.model.to(self.device)

        print("Model YOLO załadowany.")


    # =========================
    # PREDYKCJA Z FRAME
    # =========================

    def predict_frame(self, frame):

        results = self.model.predict(
            source=frame,
            imgsz=704,
            conf=0.50,
            device=self.device,
            verbose=False
        )

        result = results[0]

        detections = []

        for box in result.boxes:

            class_id = int(box.cls[0])
            confidence = float(box.conf[0])

            x1, y1, x2, y2 = box.xyxy[0].tolist()

            detections.append({
                "class_id": class_id,
                "class_name": self.model.names[class_id],
                "confidence": round(confidence, 4),

                "box": {
                    "x1": round(x1, 2),
                    "y1": round(y1, 2),
                    "x2": round(x2, 2),
                    "y2": round(y2, 2)
                }
            })

        return result, detections


    # =========================
    # PREDYKCJA Z UPLOADU
    # =========================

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