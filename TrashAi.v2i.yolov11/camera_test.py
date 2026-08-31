import cv2
from ultralytics import YOLO


# =========================
# MODEL
# =========================

MODEL_PATH = r"C:\Users\Jadzia\Documents\GitHub\Trash_recognition_AI\runs\detect\runs\waste\yolo11s_version_3_6000\weights\best.pt"

model = YOLO(MODEL_PATH)


# =========================
# KAMERA
# =========================

cap = cv2.VideoCapture(1)

if not cap.isOpened():
    print("Nie udało się otworzyć kamery.")
    exit()


print("Kamera uruchomiona.")
print("Naciśnij Q, aby zakończyć.")


# =========================
# PĘTLA
# =========================

while True:

    ret, frame = cap.read()

    if not ret:
        print("Nie udało się odczytać klatki.")
        break

    # YOLO
    results = model.predict(
        source=frame,
        conf=0.50,
        imgsz=704,
        device=0,
        verbose=False
    )

    # Rysowanie bounding boxów
    annotated_frame = results[0].plot()

    # Wyświetlenie obrazu
    cv2.imshow(
        "TrashAI - kamera",
        annotated_frame
    )

    # Q = zakończ
    if cv2.waitKey(1) & 0xFF == ord("q"):
        break


# =========================
# SPRZĄTANIE
# =========================

cap.release()
cv2.destroyAllWindows()