from pathlib import Path
from datetime import datetime
import json


# =========================
# ŚCIEŻKI
# =========================

BASE_DIR = Path(__file__).resolve().parent.parent

DATA_DIR = BASE_DIR / "data"

IMAGES_DIR = DATA_DIR / "corrections" / "images"

LABELS_DIR = DATA_DIR / "corrections" / "labels"


class DatasetService:

    def __init__(self):

        # Tworzenie folderów,
        # jeśli jeszcze nie istnieją

        IMAGES_DIR.mkdir(
            parents=True,
            exist_ok=True
        )

        LABELS_DIR.mkdir(
            parents=True,
            exist_ok=True
        )

        print("DatasetService uruchomiony.")


    # =========================
    # ZAPIS KOREKTY
    # =========================

    def save_correction(
        self,
        image_bytes: bytes,
        selected_class: str,
        detections: list
    ):

        # Unikalna nazwa na podstawie czasu

        timestamp = datetime.now().strftime(
            "%Y-%m-%d_%H-%M-%S_%f"
        )

        image_filename = f"{timestamp}.jpg"

        json_filename = f"{timestamp}.json"


        # Ścieżki

        image_path = (
            IMAGES_DIR /
            image_filename
        )

        json_path = (
            LABELS_DIR /
            json_filename
        )


        # =========================
        # ZAPIS ZDJĘCIA
        # =========================

        with open(
            image_path,
            "wb"
        ) as image_file:

            image_file.write(
                image_bytes
            )


        # =========================
        # DANE KOREKTY
        # =========================

        correction_data = {

            "image": image_filename,

            "selected_class":
                selected_class,

            "source":
                "user_correction",

            "created_at":
                datetime.now().isoformat(),

            "model_detections":
                detections
        }


        # =========================
        # ZAPIS JSON
        # =========================

        with open(
            json_path,
            "w",
            encoding="utf-8"
        ) as json_file:

            json.dump(
                correction_data,
                json_file,
                ensure_ascii=False,
                indent=4
            )


        print(
            f"Zapisano korektę: "
            f"{image_filename}"
        )


        return {

            "success": True,

            "image":
                image_filename,

            "label":
                selected_class
        }