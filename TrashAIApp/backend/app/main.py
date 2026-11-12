import time
import sqlite3
from pathlib import Path
import json
from datetime import datetime, timedelta
import uuid
import shutil
import sys
import os
import asyncio
import subprocess
from contextlib import asynccontextmanager
from fastapi import FastAPI, UploadFile, File
from pydantic import BaseModel
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse, FileResponse
from fastapi.staticfiles import StaticFiles
from app.yolo_service import YOLOService
from app.camera_service import CameraService
from app.dataset_service import DatasetService
yolo = YOLOService()
camera = CameraService(
    yolo_service=yolo
)
dataset = DatasetService()
class CorrectionRequest(BaseModel):
    selected_class: str
class FeedbackRequest(BaseModel):
    selected_class: str | None = None
@asynccontextmanager
async def lifespan(app: FastAPI):
    camera.start()
    power_task = asyncio.create_task(power_management_loop())
    yield
    power_task.cancel()
    camera.stop()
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
app.mount("/api/static/feedback", StaticFiles(directory=str(FEEDBACK_DIR)), name="feedback_images")
def save_feedback(
    feedback_type,
    image_bytes,
    selected_class,
    detections
):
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
    save_to_db(selected_class=selected_class, feedback_type=feedback_type)
    image_path = (
        images_dir /
        f"{filename}.jpg"
    )
    json_path = (
        labels_dir /
        f"{filename}.json"
    )
    with open(
        image_path,
        "wb"
    ) as file:
        file.write(
            image_bytes
        )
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
def get_usb_path() -> Path | None:
    """
    Automatycznie wykrywa podpięty pendrive na systemach Windows i Linux.
    """
    if sys.platform.startswith("win"):
        import ctypes
        bitmask = ctypes.windll.kernel32.GetLogicalDrives()
        for letter_code in range(26):
            if bitmask & (1 << letter_code):
                drive_letter = f"{chr(65 + letter_code)}:\\"
                if drive_letter.upper().startswith("C"):
                    continue
                drive_type = ctypes.windll.kernel32.GetDriveTypeW(drive_letter)
                if drive_type == 2:
                    return Path(drive_letter)
        return None
    else:
        media_base = Path("/media")
        if media_base.exists():
            for user_dir in media_base.iterdir():
                if user_dir.is_dir():
                    for mount in user_dir.iterdir():
                        if mount.is_dir() and os.path.ismount(mount):
                            return mount
        run_media = Path("/run/media")
        if run_media.exists():
            for user_dir in run_media.iterdir():
                if user_dir.is_dir():
                    for mount in user_dir.iterdir():
                        if mount.is_dir() and os.path.ismount(mount):
                            return mount
        mnt_base = Path("/mnt")
        if mnt_base.exists():
            for mount in mnt_base.iterdir():
                if mount.is_dir() and os.path.ismount(mount):
                    return mount
        return None
def get_dir_size(path: Path) -> int:
    """Oblicza łączny rozmiar folderu w bajtach."""
    total = 0
    if not path.exists():
        return 0
    for p in path.rglob('*'):
        if p.is_file():
            total += p.stat().st_size
    return total
POWER_CONFIG_FILE = BASE_DIR / "data" / "power_config.json"
class PowerSettings(BaseModel):
    sleep_time: str
    wake_time: str
@app.post("/api/settings/power")
def set_power_schedule(settings: PowerSettings):
    """Zapisuje harmonogram zasilania do pliku json."""
    with open(POWER_CONFIG_FILE, "w", encoding="utf-8") as f:
        json.dump({"sleep_time": settings.sleep_time, "wake_time": settings.wake_time}, f)
    return {"success": True, "message": "Harmonogram zapisany"}
@app.get("/api/settings/power")
def get_power_schedule():
    """Pobiera obecny harmonogram."""
    if POWER_CONFIG_FILE.exists():
        with open(POWER_CONFIG_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    return {"sleep_time": "23:00", "wake_time": "06:00"}
def trigger_sleep_until(seconds: int):
    """Ustawia budzik sprzętowy RTC i usypia system przez systemd."""
    # 1. Nastawiamy budzik w układzie RTC płyty głównej bez usypiania (-m no)
    subprocess.run(["sudo", "rtcwake", "-m", "no", "-s", str(seconds)], check=True)
    # 2. Usypiamy system natywnym menedżerem zasilania
    subprocess.Popen(["sudo", "systemctl", "suspend"])
async def power_management_loop():
    """Pętla w tle. Co 30 sekund sprawdza, czy wybiła godzina uśpienia."""
    while True:
        try:
            if POWER_CONFIG_FILE.exists():
                with open(POWER_CONFIG_FILE, "r", encoding="utf-8") as f:
                    config = json.load(f)
                teraz = datetime.now()
                aktualna_godzina = teraz.strftime("%H:%M")
                if aktualna_godzina == config.get("sleep_time"):
                    wake_hour, wake_minute = map(int, config.get("wake_time").split(":"))
                    czas_pobudki = teraz.replace(hour=wake_hour, minute=wake_minute, second=0)
                    if czas_pobudki <= teraz:
                        czas_pobudki += timedelta(days=1)
                    sekundy_do_pobudki = int((czas_pobudki - teraz).total_seconds())
                    print(f"[{aktualna_godzina}] Rozpoczynam uśpienie. Pobudka za {sekundy_do_pobudki} s.")
                    trigger_sleep_until(sekundy_do_pobudki)
                    await asyncio.sleep(65)
        except Exception as e:
            print(f"Błąd w pętli zasilania: {e}")
        await asyncio.sleep(15)

@app.post("/api/feedback/export/usb")
def export_feedback_to_usb():
    """
    Szuka pendriva, weryfikuje wolną przestrzeń i pakuje pliki bezpośrednio na nośnik.
    """
    usb_path = get_usb_path()
    if not usb_path:
        return {
            "success": False,
            "message": "Nie wykryto zewnętrznego pendrive'a. Upewnij się, że jest wpięty do portu USB."
        }
    dir_size_bytes = get_dir_size(FEEDBACK_DIR)
    if dir_size_bytes == 0:
        return {
            "success": False,
            "message": "Baza danych (folder feedback) jest pusta. Brak plików do zgrania."
        }
    required_mb = dir_size_bytes / (1024 * 1024)
    try:
        usage = shutil.disk_usage(usb_path)
        free_space_mb = usage.free / (1024 * 1024)
    except Exception as e:
        return {
            "success": False,
            "message": f"Nie udało się odczytać pojemności dysku USB: {e}"
        }
    if free_space_mb < required_mb:
        return {
            "success": False,
            "message": f"Brak miejsca na pendrivie ({usb_path}). Wymagane co najmniej: {required_mb:.1f} MB, wolne miejsce: {free_space_mb:.1f} MB."
        }
    try:
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        zip_filename = f"waste_dataset_{timestamp}"
        zip_target_path = usb_path / zip_filename
        created_zip_path = shutil.make_archive(str(zip_target_path), 'zip', str(FEEDBACK_DIR))
        actual_zip_mb = Path(created_zip_path).stat().st_size / (1024 * 1024)
        return {
            "success": True,
            "message": f"Dataset pomyślnie zapisany na dysku {usb_path}.\nRozmiar skompresowany: {actual_zip_mb:.1f} MB.\nPozostałe wolne miejsce: {(free_space_mb - actual_zip_mb):.1f} MB."
        }
    except Exception as e:
        return {
            "success": False,
            "message": f"Błąd podczas tworzenia pliku na nośniku USB: {e}"
        }
MODELS_DIR = BASE_DIR / "models"
MODELS_DIR.mkdir(parents=True, exist_ok=True)
MODEL_CONFIG_FILE = BASE_DIR / "data" / "model_config.json"
class ModelImportRequest(BaseModel):
    source_path: str
    filename: str
class ModelActiveRequest(BaseModel):
    filename: str
@app.get("/api/models/local")
def get_local_models():
    """Zwraca listę modeli zapisanych na dysku komputera wewn. kosza."""
    models = [f.name for f in MODELS_DIR.glob("*.pt")]
    active_model = "Brak"
    if MODEL_CONFIG_FILE.exists():
        with open(MODEL_CONFIG_FILE, "r", encoding="utf-8") as f:
            active_model = json.load(f).get("active_model", "Brak")
    return {"models": models, "active": active_model}
@app.get("/api/models/usb")
def scan_usb_for_models():
    """Szuka plików .pt na wszystkich wpiętych nośnikach USB."""
    usb_path = get_usb_path()
    if not usb_path:
        return {"success": False, "message": "Nie wykryto pendrive'a."}
    try:
        pt_files = list(usb_path.rglob("*.pt"))
        models_on_usb = [{"filename": f.name, "path": str(f)} for f in pt_files]
        return {"success": True, "models": models_on_usb, "usb_path": str(usb_path)}
    except Exception as e:
        return {"success": False, "message": f"Błąd skanowania USB: {e}"}
@app.post("/api/models/import")
def import_model_from_usb(req: ModelImportRequest):
    """Kopiuje plik z pendrive'a do wewnętrznego folderu /models."""
    try:
        source_file = Path(req.source_path)
        if not source_file.exists():
            return {"success": False, "message": "Plik źródłowy nie istnieje (pendrive wyjęty?)."}
        target_file = MODELS_DIR / req.filename
        shutil.copy2(source_file, target_file)
        return {"success": True, "message": f"Pomyślnie zaimportowano model {req.filename}"}
    except Exception as e:
        return {"success": False, "message": f"Błąd kopiowania: {e}"}
@app.post("/api/models/active")
def set_active_model(req: ModelActiveRequest):
    """Zmienia aktywny model i 'prosi' YOLO o jego przeładowanie."""
    target_file = MODELS_DIR / req.filename
    if not target_file.exists():
         return {"success": False, "message": "Ten model nie istnieje na dysku."}
    try:
        with open(MODEL_CONFIG_FILE, "w", encoding="utf-8") as f:
            json.dump({"active_model": req.filename}, f)
        yolo.load_model(str(target_file))
        return {"success": True, "message": f"Model zmieniony na: {req.filename}. Kamera działa z nowymi wagami!"}
    except Exception as e:
        return {"success": False, "message": f"Błąd ładowania modelu do pamięci: {e}"}
@app.delete("/api/feedback")
def clear_feedback():
    """
    Trwale usuwa wszystkie zdjęcia i etykiety, po czym odtwarza puste foldery.
    """
    try:
        if FEEDBACK_DIR.exists():
            shutil.rmtree(FEEDBACK_DIR)
        (FEEDBACK_DIR / "confirmed" / "images").mkdir(parents=True, exist_ok=True)
        (FEEDBACK_DIR / "confirmed" / "labels").mkdir(parents=True, exist_ok=True)
        (FEEDBACK_DIR / "corrected" / "images").mkdir(parents=True, exist_ok=True)
        (FEEDBACK_DIR / "corrected" / "labels").mkdir(parents=True, exist_ok=True)
        (FEEDBACK_DIR / "unsure").mkdir(parents=True, exist_ok=True)
        return {"success": True, "message": "Wszystkie zdjęcia zostały pomyślnie usunięte."}
    except Exception as e:
        return {"success": False, "message": f"Błąd podczas usuwania plików: {e}"}
def init_db():
    conn = sqlite3.connect("waste.db")
    cursor = conn.cursor()
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            class TEXT,
            action TEXT,
            time DATETIME
        )
    ''')
    conn.commit()
    conn.close()
init_db()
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
@app.get("/")
def root():
    return {
        "message": "TrashAI API działa!"
    }
@app.get("/api/admin")
def admin_panel():
    return {
        "success": True,
        "message": "Panel administratora działa.",
        "system": "WasteVisionAI",
        "model": "YOLO11s",
        "status": "online"
    }
@app.get("/api/health")
def health():
    return {
        "status": "ok",
        "device": yolo.device
    }
@app.post("/api/predict")
async def predict(
    file: UploadFile = File(...)
):
    image_bytes = await file.read()
    result = yolo.predict(image_bytes)
    return result
@app.get("/api/camera/detections")
def camera_detections():
    return {
        "detections":
            camera.get_detections()
    }
@app.get("/api/camera/status")
def camera_status():
    return camera.get_camera_status()
def save_to_db(selected_class: str, feedback_type: str):
    """Pomocnicza funkcja do zapisu zdarzenia w bazie SQLite"""
    try:
        conn = sqlite3.connect("waste.db")
        cursor = conn.cursor()
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                class TEXT,
                action TEXT,
                time DATETIME
            )
        ''')
        teraz = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        cursor.execute(
            "INSERT INTO history (class, action, time) VALUES (?, ?, ?)",
            (selected_class, feedback_type, teraz)
        )
        conn.commit()
        conn.close()
    except Exception as e:
        print(f"Błąd zapisu do bazy SQLite: {e}")
@app.post("/api/camera/correct")
def correct_detection(request: FeedbackRequest):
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
@app.get("/api/stats")
def get_monthly_stats(month: str = "2026-10"):
    names = {
        "plastic": "Plastik",
        "glass": "Szkło",
        "paper": "Papier",
        "metal": "Metal",
        "bio": "Bio",
        "mixed": "Zmieszane",
        "battery": "Bateria"
    }
    colors = {
        "Plastik": "#facc15",
        "Szkło": "#4ade80",
        "Papier": "#60a5fa",
        "Metal": "#f87171",
        "Bio": "#8B4513",
        "Zmieszane": "#9ca3af",
        "Bateria": "#000000"
    }
    try:
        conn = sqlite3.connect("waste.db")
        cursor = conn.cursor()
        query_pattern = f"{month}%"
        cursor.execute('''
            SELECT class, COUNT(*) as amount
            FROM history
            WHERE time LIKE ?
            GROUP BY class
        ''', (query_pattern,))
        rows = cursor.fetchall()
        conn.close()
        zliczone = {row[0]: row[1] for row in rows}
        stats_data = []
        for key_id, name_pl in names.items():
            amount = zliczone.get(key_id, 0) + zliczone.get(name_pl, 0)
            stats_data.append({
                "name": name_pl,
                "amount": amount,
                "color": colors[name_pl]
            })
        return stats_data
    except Exception as e:
        print(f"Błąd pobierania statystyk: {e}")
        return []
@app.get("/api/feedback")
def get_feedback_list():
    feedback_data = []
    categories = ["confirmed", "corrected", "unsure"]
    for category in categories:
        category_dir = FEEDBACK_DIR / category
        images_dir = category_dir / "images"
        labels_dir = category_dir / "labels"
        search_dir = images_dir if images_dir.exists() else category_dir
        if not search_dir.exists():
            continue
        for img_path in search_dir.glob("*.jpg"):
            try:
                base_name = img_path.stem
                json_path = labels_dir / f"{base_name}.json" if labels_dir.exists() else category_dir / f"{base_name}.json"
                metadata = {}
                if json_path.exists():
                    with open(json_path, "r", encoding="utf-8") as f:
                        metadata = json.load(f)
                else:
                    metadata = {
                        "selected_class": "Nieznana (Unsure)",
                        "timestamp": base_name.split("_")[0] if "_" in base_name else "Brak daty"
                    }
                if images_dir.exists():
                    image_url = f"/api/static/feedback/{category}/images/{img_path.name}"
                else:
                    image_url = f"/api/static/feedback/{category}/{img_path.name}"
                feedback_data.append({
                    "id": base_name,
                    "type": category,
                    "image_url": image_url,
                    "metadata": metadata
                })
            except Exception as e:
                print(f"Błąd przetwarzania pliku {img_path}: {e}")
    feedback_data.sort(key=lambda x: x["metadata"].get("timestamp", ""), reverse=True)
    return feedback_data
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
