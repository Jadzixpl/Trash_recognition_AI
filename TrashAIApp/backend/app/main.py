import time

from contextlib import asynccontextmanager

from fastapi import FastAPI, UploadFile, File
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse

from app.yolo_service import YOLOService
from app.camera_service import CameraService


# =========================
# SERWISY
# =========================

yolo = YOLOService()

camera = CameraService(
    yolo_service=yolo,
    camera_index=1
)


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