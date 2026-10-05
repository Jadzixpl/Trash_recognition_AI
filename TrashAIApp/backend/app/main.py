import time

from pathlib import Path
import json
from datetime import datetime
import uuid

from contextlib import asynccontextmanager

from fastapi import FastAPI, UploadFile, File
from pydantic import BaseModel
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse

from app.yolo_service import YOLOService
from app.camera_service import CameraService
from app.dataset_service import DatasetService


# =========================
# SERWISY
# =========================

yolo = YOLOService()

camera = CameraService(
    yolo_service=yolo,
    camera_index=0
)

dataset = DatasetService()

class CorrectionRequest(BaseModel):
    selected_class: str


class FeedbackRequest(BaseModel):
    selected_class: str | None = None


# =========================
# LIFESPAN
# =========================

@asynccontextmanager
async def lifespan(app: FastAPI):

    # START APLIKACJI
    camera.start()

    yield

    # STOP APLIKACJI
    camera.stop()


# =========================
# FASTAPI
# =========================

app = FastAPI(
    title="TrashAI API",
    version="1.0.0",
    lifespan=lifespan
)


BASE_DIR = Path(__file__).resolve().parent.parent

FEEDBACK_DIR = (
    BASE_DIR /
    "data" /
    "feedback"
)


def save_feedback(
    feedback_type,
    image_bytes,
    selected_class,
    detections
):

    # =========================
    # FOLDER GŁÓWNY
    # =========================

    target_dir = (
        FEEDBACK_DIR /
        feedback_type
    )


    images_dir = (
        target_dir /
        "images"
    )


    labels_dir = (
        target_dir /
        "labels"
    )


    images_dir.mkdir(
        parents=True,
        exist_ok=True
    )


    labels_dir.mkdir(
        parents=True,
        exist_ok=True
    )


    # =========================
    # UNIKALNA NAZWA
    # =========================

    timestamp = (
        datetime.now().strftime(
            "%Y%m%d_%H%M%S"
        )
    )


    unique_id = (
        uuid.uuid4().hex[:8]
    )


    filename = (
        f"{timestamp}_{unique_id}"
    )


    image_path = (
        images_dir /
        f"{filename}.jpg"
    )


    json_path = (
        labels_dir /
        f"{filename}.json"
    )


    # =========================
    # ZAPIS ZDJĘCIA
    # =========================

    with open(
        image_path,
        "wb"
    ) as file:

        file.write(
            image_bytes
        )


    # =========================
    # ZAPIS METADANYCH
    # =========================

    metadata = {

        "feedback_type":
            feedback_type,

        "selected_class":
            selected_class,

        "timestamp":
            timestamp,

        "model_detections":
            detections

    }


    with open(
        json_path,
        "w",
        encoding="utf-8"
    ) as file:

        json.dump(
            metadata,
            file,
            ensure_ascii=False,
            indent=4
        )


    print(
        f"Zapisano feedback: "
        f"{feedback_type} | "
        f"{selected_class}"
    )


    return {

        "success": True,

        "message":
            "Zdjęcie zapisane.",

        "filename":
            filename,

        "selected_class":
            selected_class

    }
# =========================
# CORS
# =========================

app.add_middleware(
    CORSMiddleware,

    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173"
    ],

    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# =========================
# ROOT
# =========================

@app.get("/")
def root():

    return {
        "message": "TrashAI API działa!"
    }


# =========================
# HEALTH
# =========================

@app.get("/api/health")
def health():

    return {
        "status": "ok",
        "device": yolo.device
    }


# =========================
# UPLOAD IMAGE
# =========================

@app.post("/api/predict")
async def predict(
    file: UploadFile = File(...)
):

    image_bytes = await file.read()

    result = yolo.predict(image_bytes)

    return result


# =========================
# LIVE DETECTIONS
# =========================

@app.get("/api/camera/detections")
def camera_detections():

    return {
        "detections":
            camera.get_detections()
    }

# =========================
# KOREKTA UŻYTKOWNIKA
# =========================

@app.post("/api/camera/correct")
def correct_detection(
    request: FeedbackRequest
):

    if request.selected_class is None:

        return {
            "success": False,
            "message": "Nie wybrano klasy."
        }

    clean_frame = camera.get_clean_frame()
    detections = camera.get_detections()

    if clean_frame is None:

        return {
            "success": False,
            "message": "Brak dostępnej klatki z kamery."
        }

    return save_feedback(
        feedback_type="corrected",
        image_bytes=clean_frame,
        selected_class=request.selected_class,
        detections=detections
    )

@app.post("/api/camera/confirm")
def confirm_detection():

    clean_frame = camera.get_clean_frame()
    detections = camera.get_detections()

    if clean_frame is None:

        return {
            "success": False,
            "message": "Brak dostępnej klatki z kamery."
        }

    if len(detections) == 0:

        return {
            "success": False,
            "message": "Brak wykrytych obiektów."
        }

    # Na razie bierzemy najsilniejszą detekcję
    best_detection = max(
        detections,
        key=lambda detection: detection["confidence"]
    )

    selected_class = best_detection["class"]

    return save_feedback(
        feedback_type="confirmed",
        image_bytes=clean_frame,
        selected_class=selected_class,
        detections=detections
    )

@app.post("/api/camera/unsure")
def camera_unsure():

    success = dataset.save_unsure(
        camera.get_clean_frame()
    )

    if not success:

        return {
            "success": False,
            "message": "Nie udało się zapisać zdjęcia."
        }

    return {
        "success": True,
        "message": "Zdjęcie zapisane."
    }
# =========================
# MJPEG STREAM
# =========================

def generate_camera_stream():

    while True:

        frame = camera.get_frame()

        if frame is not None:

            yield (
                b"--frame\r\n"
                b"Content-Type: image/jpeg\r\n\r\n"
                + frame +
                b"\r\n"
            )

        time.sleep(0.03)


@app.get("/api/camera/stream")
def camera_stream():

    return StreamingResponse(
        generate_camera_stream(),
        media_type=(
            "multipart/x-mixed-replace; "
            "boundary=frame"
        )
    )