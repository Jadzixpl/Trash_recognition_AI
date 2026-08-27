from ultralytics import YOLO
from pathlib import Path
import shutil

# ==========================================
# KONFIGURACJA
# ==========================================

MODEL_PATH = r"C:\Users\Jadzia\Documents\GitHub\Trash_recognition_AI\runs\detect\runs\waste\yolo11s_version_2_4000-2\weights\best.pt"

INPUT_DIR = "unlabeled"
OUTPUT_DIR = "auto_labeled"

CONFIDENCE = 0.55
IMAGE_SIZE = 704
DEVICE = 0


# ==========================================
# FUNKCJA GŁÓWNA
# ==========================================

def main():

    input_dir = Path(INPUT_DIR)
    output_dir = Path(OUTPUT_DIR)

    # --------------------------------------
    # STRUKTURA FOLDERÓW WYJŚCIOWYCH
    # --------------------------------------

    labeled_dir = output_dir / "labeled"
    labeled_images_dir = labeled_dir / "images"
    labeled_labels_dir = labeled_dir / "labels"

    unlabeled_dir = output_dir / "unlabeled"

    labeled_images_dir.mkdir(
        parents=True,
        exist_ok=True
    )

    labeled_labels_dir.mkdir(
        parents=True,
        exist_ok=True
    )

    unlabeled_dir.mkdir(
        parents=True,
        exist_ok=True
    )

    # ==========================================
    # WCZYTANIE MODELU
    # ==========================================

    print("Ładowanie modelu...")
    model = YOLO(MODEL_PATH)

    # ==========================================
    # PREDYKCJA
    # ==========================================

    print("Rozpoczynam auto-labeling...")
    print()

    results = model.predict(
        source=str(input_dir),
        conf=CONFIDENCE,
        imgsz=IMAGE_SIZE,
        device=DEVICE,
        save=False
    )

    detected = 0
    no_detection = 0
    total = 0

    # ==========================================
    # PRZETWARZANIE WYNIKÓW
    # ==========================================

    for result in results:

        total += 1

        image_path = Path(result.path)

        # ======================================
        # NIC NIE WYKRYTO
        # ======================================

        if len(result.boxes) == 0:

            no_detection += 1

            destination_image = (
                unlabeled_dir / image_path.name
            )

            shutil.copy2(
                image_path,
                destination_image
            )

            print(
                f"[BRAK DETEKCJI] "
                f"{image_path.name}"
            )

            continue

        # ======================================
        # PRZYGOTOWANIE ŚCIEŻEK
        # ======================================

        destination_image = (
            labeled_images_dir / image_path.name
        )

        label_path = (
            labeled_labels_dir /
            f"{image_path.stem}.txt"
        )

        # ======================================
        # WYMIARY ORYGINALNEGO ZDJĘCIA
        # ======================================

        image_width = result.orig_shape[1]
        image_height = result.orig_shape[0]

        valid_boxes = 0
        clipped_boxes = 0

        # ======================================
        # ZAPIS ANOTACJI
        # ======================================

        with open(
            label_path,
            "w",
            encoding="utf-8"
        ) as f:

            for box in result.boxes:

                # ----------------------------------
                # ID KLASY
                # ----------------------------------

                class_id = int(box.cls[0])

                # ----------------------------------
                # BOX W PIXELACH
                # ----------------------------------

                x1, y1, x2, y2 = (
                    box.xyxy[0].tolist()
                )

                original_x1 = x1
                original_y1 = y1
                original_x2 = x2
                original_y2 = y2

                # ----------------------------------
                # PRZYCIĘCIE BOXA DO ZDJĘCIA
                # ----------------------------------

                x1 = max(
                    0,
                    min(x1, image_width)
                )

                y1 = max(
                    0,
                    min(y1, image_height)
                )

                x2 = max(
                    0,
                    min(x2, image_width)
                )

                y2 = max(
                    0,
                    min(y2, image_height)
                )

                # ----------------------------------
                # SPRAWDZENIE, CZY BOX JEST POPRAWNY
                # ----------------------------------

                if x2 <= x1 or y2 <= y1:

                    print(
                        f"    [POMINIĘTO BOX] "
                        f"{image_path.name} "
                        f"- box poza zdjęciem"
                    )

                    continue

                # ----------------------------------
                # SPRAWDZENIE, CZY BOX ZOSTAŁ
                # PRZYCIĘTY
                # ----------------------------------

                if (
                    x1 != original_x1
                    or y1 != original_y1
                    or x2 != original_x2
                    or y2 != original_y2
                ):

                    clipped_boxes += 1

                # ----------------------------------
                # KONWERSJA DO FORMATU YOLO
                # ----------------------------------

                x_center = (
                    (x1 + x2) / 2
                ) / image_width

                y_center = (
                    (y1 + y2) / 2
                ) / image_height

                width = (
                    x2 - x1
                ) / image_width

                height = (
                    y2 - y1
                ) / image_height

                # ----------------------------------
                # DODATKOWE ZABEZPIECZENIE 0-1
                # ----------------------------------

                x_center = max(
                    0.0,
                    min(x_center, 1.0)
                )

                y_center = max(
                    0.0,
                    min(y_center, 1.0)
                )

                width = max(
                    0.0,
                    min(width, 1.0)
                )

                height = max(
                    0.0,
                    min(height, 1.0)
                )

                # ----------------------------------
                # OSTATECZNE SPRAWDZENIE
                # ----------------------------------

                if width <= 0 or height <= 0:

                    print(
                        f"    [POMINIĘTO BOX] "
                        f"{image_path.name} "
                        f"- zerowy rozmiar"
                    )

                    continue

                # ----------------------------------
                # ZAPIS POPRAWNEGO BOXA
                # ----------------------------------

                f.write(
                    f"{class_id} "
                    f"{x_center:.6f} "
                    f"{y_center:.6f} "
                    f"{width:.6f} "
                    f"{height:.6f}\n"
                )

                valid_boxes += 1

        # ======================================
        # JEŚLI NIE ZOSTAŁ ŻADEN POPRAWNY BOX
        # ======================================

        if valid_boxes == 0:

            # Usuwamy pusty plik .txt
            label_path.unlink(
                missing_ok=True
            )

            # Zdjęcie trafia do unlabeled
            destination_unlabeled = (
                unlabeled_dir / image_path.name
            )

            shutil.copy2(
                image_path,
                destination_unlabeled
            )

            no_detection += 1

            print(
                f"[BRAK POPRAWNYCH BOXÓW] "
                f"{image_path.name}"
            )

            continue

        # ======================================
        # ZAPISUJEMY ZDJĘCIE DO LABELED
        # ======================================

        shutil.copy2(
            image_path,
            destination_image
        )

        detected += 1

        # ======================================
        # INFORMACJA
        # ======================================

        if clipped_boxes > 0:

            print(
                f"[WYKRYTO: {valid_boxes:2d}] "
                f"{image_path.name} "
                f"(przycięto boxów: {clipped_boxes})"
            )

        else:

            print(
                f"[WYKRYTO: {valid_boxes:2d}] "
                f"{image_path.name}"
            )

    # ==========================================
    # PODSUMOWANIE
    # ==========================================

    print()
    print("========================================")
    print("       AUTO-LABELING ZAKOŃCZONE")
    print("========================================")

    print(
        f"Wszystkich zdjęć:        {total}"
    )

    print(
        f"Z poprawnym wykryciem:   {detected}"
    )

    print(
        f"Bez poprawnego wykrycia: {no_detection}"
    )

    print(
        f"Spodziewane razem:       "
        f"{detected + no_detection}"
    )

    print()
    print("WYNIK:")

    print(
        f"Labeled images:          "
        f"{labeled_images_dir}"
    )

    print(
        f"Labeled annotations:     "
        f"{labeled_labels_dir}"
    )

    print(
        f"Unlabeled images:        "
        f"{unlabeled_dir}"
    )

    print("========================================")

    # ==========================================
    # KONTROLA
    # ==========================================

    if detected + no_detection != total:

        print()
        print(
            "!!! UWAGA: LICZBY SIĘ NIE ZGADZAJĄ !!!"
        )

    else:

        print()
        print(
            "OK - wszystkie zdjęcia zostały "
            "przetworzone."
        )


# ==========================================
# START PROGRAMU
# ==========================================

if __name__ == "__main__":
    main()

