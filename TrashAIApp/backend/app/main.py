import os
os.environ["OPENCV_LOG_LEVEL"] = "ERROR"
import time
import sqlite3
from pathlib import Path
import json
from datetime import datetime, timedelta
import uuid
import shutil
import sys
import asyncio
import subprocess
import tempfile
import zipfile
import pickletools
from contextlib import asynccontextmanager
import ast
import re
from fastapi import FastAPI, UploadFile, File, BackgroundTasks, HTTPException
from pydantic import BaseModel
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse, FileResponse
from fastapi.staticfiles import StaticFiles
from app.yolo_service import YOLOService
from app.camera_service import CameraService
from app.dataset_service import DatasetService
import cv2
try:
    cv2.utils.logging.setLogLevel(cv2.utils.logging.LOG_LEVEL_ERROR)
except AttributeError:
    pass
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
DATA_DIR = BASE_DIR / "data"
DB_PATH = DATA_DIR / "waste.db"

def get_db_connection() -> sqlite3.Connection:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
    return conn
LEGACY_DICT_PATTERN = re.compile(r"^\{\s*\d+\s*:\s*['\"]?([^'\"\}]+)['\"]?\s*\}$")

def normalize_class_name(raw_value) -> str:
    """Zamienia słowniki (np. {1: 'bio'} lub \"{1: 'bio'}\") oraz wielkie litery na czysty tekst 'bio'."""
    if raw_value is None:
        return ""

    if isinstance(raw_value, dict):
        raw_value = next(iter(raw_value.values()), "")

    text = str(raw_value).strip()
    if not text:
        return ""

    if text.startswith("{") and text.endswith("}"):
        try:
            parsed = ast.literal_eval(text)
            if isinstance(parsed, dict) and parsed:
                return str(next(iter(parsed.values()))).strip().lower()
        except (ValueError, SyntaxError):
            match = LEGACY_DICT_PATTERN.match(text)
            if match:
                return match.group(1).strip().lower()

    return text.lower()

MAX_MODEL_SIZE_BYTES = 500 * 1024 * 1024
MAX_PREDICT_IMAGE_BYTES = 20 * 1024 * 1024
MAX_PICKLE_SIZE_BYTES = 50 * 1024 * 1024
FORBIDDEN_PICKLE_MODULES = {
    "os", "posix", "nt", "subprocess", "sys",
    "builtins", "shutil", "socket", "pty", "commands"
}
app.mount("/api/static/feedback", StaticFiles(directory=str(FEEDBACK_DIR)), name="feedback_images")
def save_feedback(
    feedback_type,
    image_bytes,
    selected_class,
    detections
):
    clean_class = normalize_class_name(selected_class)
    clean_detections = [
        {**det, "class": normalize_class_name(det.get("class"))}
        if isinstance(det, dict) else det
        for det in (detections or [])
    ]

    target_dir = FEEDBACK_DIR / feedback_type
    images_dir = target_dir / "images"
    labels_dir = target_dir / "labels"
    images_dir.mkdir(parents=True, exist_ok=True)
    labels_dir.mkdir(parents=True, exist_ok=True)

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    unique_id = uuid.uuid4().hex[:8]
    filename = f"{timestamp}_{unique_id}"

    save_to_db(selected_class=clean_class, feedback_type=feedback_type)

    image_path = images_dir / f"{filename}.jpg"
    json_path = labels_dir / f"{filename}.json"

    with open(image_path, "wb") as file:
        file.write(image_bytes)

    metadata = {
        "feedback_type": feedback_type,
        "selected_class": clean_class,
        "timestamp": timestamp,
        "model_detections": clean_detections
    }
    with open(json_path, "w", encoding="utf-8") as file:
        json.dump(metadata, file, ensure_ascii=False, indent=4)

    print(f"Zapisano feedback: {feedback_type} | {clean_class}")
    return {
        "success": True,
        "message": "Zdjęcie zapisane.",
        "filename": filename,
        "selected_class": clean_class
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
def validate_pt_file(file_path: Path) -> tuple[bool, str]:
    """Weryfikuje integralność i bezpieczeństwo pliku modelu PyTorch (.pt)."""
    if file_path.is_symlink():
        return False, "Odrzucono: plik jest dowiązaniem symbolicznym (symlink)."

    if not file_path.is_file():
        return False, "Odrzucono: wskazany obiekt nie jest poprawnym plikiem."

    file_size = file_path.stat().st_size
    if file_size < 1024 or file_size > MAX_MODEL_SIZE_BYTES:
        return False, "Odrzucono: nieprawidłowy rozmiar pliku modelu (limit 500 MB)."

    # Nowoczesne modele PyTorch / Ultralytics YOLO są archiwami ZIP
    if not zipfile.is_zipfile(file_path):
        return False, "Odrzucono: plik nie posiada nagłówka archiwum PyTorch (.pt)."

    try:
        with zipfile.ZipFile(file_path, "r") as archive:
            pkl_members = [name for name in archive.namelist() if name.endswith("data.pkl")]
            if not pkl_members:
                return False, "Odrzucono: brak struktury wag data.pkl wewnątrz archiwum."

            for pkl_name in pkl_members:
                info = archive.getinfo(pkl_name)
                if info.file_size > MAX_PICKLE_SIZE_BYTES:
                    return False, "Odrzucono: podejrzany rozmiar metadanych (możliwa bomba ZIP)."

                pkl_bytes = archive.read(pkl_name)
                recent_strings = []

                # Inspekcja instrukcji pickle bez uruchamiania kodu
                for opcode, arg, _ in pickletools.genops(pkl_bytes):
                    if opcode.name in ("SHORT_BINUNICODE", "BINUNICODE", "UNICODE"):
                        recent_strings.append(str(arg))
                        if len(recent_strings) > 4:
                            recent_strings.pop(0)
                    elif opcode.name == "GLOBAL" and isinstance(arg, str):
                        module_name = arg.split()[0].split(".")[0]
                        if module_name in FORBIDDEN_PICKLE_MODULES:
                            return False, f"Zablokowano złośliwy kod w modelu (moduł: {module_name})."
                    elif opcode.name == "STACK_GLOBAL":
                        for s in recent_strings:
                            if s.split(".")[0] in FORBIDDEN_PICKLE_MODULES:
                                return False, f"Zablokowano złośliwy kod w modelu (moduł: {s})."

        return True, "OK"
    except Exception as e:
        return False, f"Błąd weryfikacji pliku modelu: {e}"

@app.get("/api/models/usb")
def scan_usb_for_models():
    """Szuka zweryfikowanych plików .pt na wpiętym nośniku USB."""
    usb_path = get_usb_path()
    if not usb_path:
        return {"success": False, "message": "Nie wykryto pendrive'a."}

    try:
        models_on_usb = []
        rejected_count = 0

        for f in usb_path.rglob("*.pt"):
            is_valid, _ = validate_pt_file(f)
            if is_valid:
                models_on_usb.append({"filename": f.name, "path": str(f)})
            else:
                rejected_count += 1

        msg = ""
        if rejected_count > 0:
            msg = f"Pominięto {rejected_count} plik(ów), które nie przeszły kontroli bezpieczeństwa."

        return {
            "success": True,
            "models": models_on_usb,
            "usb_path": str(usb_path),
            "warning": msg
        }
    except Exception as e:
        return {"success": False, "message": f"Błąd skanowania USB: {e}"}
    
@app.post("/api/models/import")
def import_model_from_usb(req: ModelImportRequest):
    """Kopiuje zweryfikowany model z pendrive'a do folderu /models."""
    usb_path = get_usb_path()
    if not usb_path:
        return {"success": False, "message": "Pendrive nie jest podłączony."}

    try:
        source_file = Path(req.source_path).resolve()
        usb_root = usb_path.resolve()

        # Ochrona przed Path Traversal — plik musi znajdować się fizycznie na pendrivie
        if not source_file.is_relative_to(usb_root):
            return {"success": False, "message": "Odrzucono: niedozwolona ścieżka źródłowa spoza USB."}

        if not source_file.exists():
            return {"success": False, "message": "Plik źródłowy nie istnieje."}

        # Pełna walidacja struktury i bezpieczeństwa wag przed skopiowaniem
        is_valid, reason = validate_pt_file(source_file)
        if not is_valid:
            return {"success": False, "message": reason}

        safe_filename = Path(req.filename).name
        target_file = MODELS_DIR / safe_filename
        shutil.copy2(source_file, target_file)

        return {"success": True, "message": f"Pomyślnie zweryfikowano i zaimportowano model {safe_filename}"}
    except Exception as e:
        return {"success": False, "message": f"Błąd importu: {e}"}
    
@app.post("/api/models/active")
def set_active_model(req: ModelActiveRequest):
    """Waliduje nazwę pliku, ładuje wagi do pamięci YOLO i zapisuje konfigurację."""
    raw_name = req.filename.strip()

    if not raw_name or "/" in raw_name or "\\" in raw_name or raw_name in {".", ".."}:
        return {"success": False, "message": "Odrzucono: nieprawidłowa nazwa pliku modelu."}

    safe_filename = Path(raw_name).name
    if safe_filename != raw_name or not safe_filename.lower().endswith(".pt"):
        return {"success": False, "message": "Odrzucono: dozwolone są wyłącznie pliki .pt z katalogu models."}

    models_root = MODELS_DIR.resolve()
    candidate_path = MODELS_DIR / safe_filename

    if candidate_path.is_symlink():
        return {"success": False, "message": "Odrzucono: plik modelu nie może być dowiązaniem symbolicznym."}

    target_file = candidate_path.resolve()
    if target_file.parent != models_root or not target_file.is_file():
        return {"success": False, "message": "Ten model nie istnieje w katalogu models."}

    is_valid, reason = validate_pt_file(target_file)
    if not is_valid:
        return {"success": False, "message": reason}

    try:
        yolo.load_model(str(target_file))

        MODEL_CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
        with open(MODEL_CONFIG_FILE, "w", encoding="utf-8") as f:
            json.dump({"active_model": safe_filename}, f, ensure_ascii=False, indent=2)

        return {
            "success": True,
            "message": f"Model zmieniony na: {safe_filename}. Kamera działa z nowymi wagami!"
        }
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
    conn = get_db_connection()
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
async def predict(file: UploadFile = File(...)):
    try:
        # 1. Wstępna weryfikacja nagłówka Content-Type (jeśli klient go przesłał)
        if (
            file.content_type
            and not file.content_type.startswith("image/")
            and file.content_type != "application/octet-stream"
        ):
            raise HTTPException(
                status_code=400,
                detail=f"Nieprawidłowy typ pliku ({file.content_type}). Wymagany jest obraz."
            )

        image_bytes = await file.read()

        # 2. Sprawdzenie, czy plik nie jest pusty ani zbyt duży
        if not image_bytes:
            raise HTTPException(
                status_code=400,
                detail="Przesłany plik jest pusty."
            )

        if len(image_bytes) > MAX_PREDICT_IMAGE_BYTES:
            raise HTTPException(
                status_code=400,
                detail="Przesłany obraz przekracza maksymalny rozmiar 20 MB."
            )

        # 3. Dekodowanie i predykcja — przechwycenie błędów nieprawidłowego formatu obrazu
        try:
            result = yolo.predict(image_bytes)
        except (ValueError, cv2.error):
            raise HTTPException(
                status_code=422,
                detail="Nie udało się zdekodować pliku jako poprawnego obrazu."
            )

        return result
    finally:
        await file.close()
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
        clean_class = normalize_class_name(selected_class)
        conn = get_db_connection()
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
            (clean_class, feedback_type, teraz)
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
def get_monthly_stats(month: str | None = None):
    target_month = month.strip() if month and month.strip() else datetime.now().strftime("%Y-%m")

    if not re.fullmatch(r"\d{4}(-\d{2})?", target_month):
        raise HTTPException(
            status_code=400,
            detail="Nieprawidłowy format parametru month. Użyj YYYY-MM (np. 2026-12) lub YYYY."
        )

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
        conn = get_db_connection()
        cursor = conn.cursor()
        query_pattern = f"{target_month}%"
        cursor.execute('''
            SELECT class, COUNT(*) as amount
            FROM history
            WHERE time LIKE ?
            GROUP BY class
        ''', (query_pattern,))
        rows = cursor.fetchall()
        conn.close()

        zliczone = {}
        for row in rows:
            clean_key = normalize_class_name(row[0])
            zliczone[clean_key] = zliczone.get(clean_key, 0) + row[1]

        stats_data = []
        for key_id, name_pl in names.items():
            amount = zliczone.get(key_id, 0) + zliczone.get(name_pl.lower(), 0)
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

def _cleanup_temp_dir(temp_dir: str):
    """Usuwa folder tymczasowy po zakończeniu pobierania pliku przez klienta."""
    shutil.rmtree(temp_dir, ignore_errors=True)


@app.get("/api/feedback/download")
def download_feedback_zip(background_tasks: BackgroundTasks):
    """Pakuje folder feedback do archiwum ZIP i wysyła bezpośrednio do przeglądarki."""
    if get_dir_size(FEEDBACK_DIR) == 0:
        raise HTTPException(
            status_code=404,
            detail="Baza zdjęć (folder feedback) jest pusta. Brak plików do pobrania."
        )

    try:
        temp_dir = tempfile.mkdtemp()
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        zip_base_name = f"waste_dataset_{timestamp}"
        zip_target = Path(temp_dir) / zip_base_name

        created_zip_path = shutil.make_archive(str(zip_target), "zip", str(FEEDBACK_DIR))

        # Zaplanuj usunięcie pliku tymczasowego z dysku kosza zaraz po wysłaniu
        background_tasks.add_task(_cleanup_temp_dir, temp_dir)

        return FileResponse(
            path=created_zip_path,
            filename=f"{zip_base_name}.zip",
            media_type="application/zip"
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Błąd tworzenia archiwum ZIP: {e}")

@app.post("/api/models/upload")
def upload_model_remote(file: UploadFile = File(...)):
    """Odbiera plik .pt z przeglądarki, waliduje w pliku tymczasowym i zapisuje w /models."""
    if not file.filename or not file.filename.lower().endswith(".pt"):
        return {
            "success": False,
            "message": "Nieprawidłowy format pliku. Wybierz plik z rozszerzeniem .pt"
        }

    temp_path = None
    try:
        safe_filename = Path(file.filename).name

        with tempfile.NamedTemporaryFile(delete=False, suffix=".pt") as tmp:
            temp_path = Path(tmp.name)
            shutil.copyfileobj(file.file, tmp)

        is_valid, reason = validate_pt_file(temp_path)
        if not is_valid:
            temp_path.unlink(missing_ok=True)
            return {"success": False, "message": reason}

        target_path = MODELS_DIR / safe_filename
        shutil.move(str(temp_path), str(target_path))

        return {
            "success": True,
            "message": f"Model {safe_filename} przeszedł weryfikację bezpieczeństwa i został zapisany!"
        }
    except Exception as e:
        if temp_path and temp_path.exists():
            temp_path.unlink(missing_ok=True)
        return {"success": False, "message": f"Błąd zapisu modelu: {e}"}
    finally:
        file.file.close()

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
