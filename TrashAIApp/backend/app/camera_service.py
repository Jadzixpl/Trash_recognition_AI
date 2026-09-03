import cv2
import threading
import time


class CameraService:

    def __init__(self, yolo_service, camera_index=1):

        self.yolo_service = yolo_service
        self.camera_index = camera_index

        self.cap = None
        self.running = False
        self.thread = None

        self.latest_frame = None
        self.latest_detections = []

        self.lock = threading.Lock()

    # =========================
    # START KAMERY
    # =========================

    def start(self):

        if self.running:
            return

        print(f"Uruchamianie kamery: {self.camera_index}")

        self.cap = cv2.VideoCapture(
            self.camera_index,
            cv2.CAP_DSHOW
        )

        if not self.cap.isOpened():

            print("Nie udało się otworzyć kamery.")
            return

        # Rozdzielczość kamery
        self.cap.set(
            cv2.CAP_PROP_FRAME_WIDTH,
            1280
        )

        self.cap.set(
            cv2.CAP_PROP_FRAME_HEIGHT,
            720
        )

        self.running = True

        self.thread = threading.Thread(
            target=self._camera_loop,
            daemon=True
        )

        self.thread.start()

        print("Kamera uruchomiona.")

    # =========================
    # PĘTLA KAMERY
    # =========================

    def _camera_loop(self):

        while self.running:

            ret, frame = self.cap.read()

            if not ret:

                print("Nie udało się odczytać klatki.")

                time.sleep(0.1)

                continue

            # =====================================
            # TEST 2 — CENTRALNE PRZYCIECIE DO KWADRATU
            # =====================================

            h, w = frame.shape[:2]

            size = min(h, w)

            x1 = (w - size) // 2
            y1 = (h - size) // 2

            square_frame = frame[
                y1:y1 + size,
                x1:x1 + size
            ]

            # =====================================
            # YOLO
            # =====================================

            result, detections = self.yolo_service.predict_frame(
                square_frame
            )

            # =====================================
            # RYSOWANIE DETEKCJI
            # =====================================

            annotated_frame = result.plot()

            # =====================================
            # JPEG
            # =====================================

            success, buffer = cv2.imencode(
                ".jpg",
                annotated_frame,
                [
                    cv2.IMWRITE_JPEG_QUALITY,
                    85
                ]
            )

            if not success:
                continue

            jpeg_bytes = buffer.tobytes()

            # =====================================
            # ZAPIS OSTATNIEJ KLATKI
            # =====================================

            with self.lock:

                self.latest_frame = jpeg_bytes

                self.latest_detections = detections

    # =========================
    # POBRANIE KLATKI
    # =========================

    def get_frame(self):

        with self.lock:

            return self.latest_frame

    # =========================
    # POBRANIE DETEKCJI
    # =========================

    def get_detections(self):

        with self.lock:

            return self.latest_detections

    # =========================
    # STOP KAMERY
    # =========================

    def stop(self):

        print("Zatrzymywanie kamery.")

        self.running = False

        if self.thread:

            self.thread.join(
                timeout=2
            )

        if self.cap:

            self.cap.release()

        print("Kamera zatrzymana.")