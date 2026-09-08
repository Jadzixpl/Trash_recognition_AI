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
        self.latest_clean_frame = None
        self.latest_detections = []

        # =========================
        # STABILIZACJA DETEKCJI
        # =========================

        self.last_detection_time = None

        # Po wykryciu odpadu aplikacja
        # pozostaje aktywna przez 10 sekund
        self.detection_active_seconds = 10

        self.lock = threading.Lock()


    # =========================
    # START KAMERY
    # =========================

    def start(self):

        if self.running:
            return

        print(
            f"Uruchamianie kamery: {self.camera_index}"
        )

        self.cap = cv2.VideoCapture(
            self.camera_index,
            cv2.CAP_DSHOW
        )

        if not self.cap.isOpened():

            print(
                "Nie udało się otworzyć kamery."
            )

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

        print(
            "Kamera uruchomiona."
        )


    # =========================
    # PĘTLA KAMERY
    # =========================

    def _camera_loop(self):

        while self.running:

            try:

                ret, frame = self.cap.read()


                if not ret:

                    print(
                        "Nie udało się odczytać klatki."
                    )

                    time.sleep(0.1)

                    continue


                # =====================================
                # CENTRALNE PRZYCIĘCIE DO KWADRATU
                # =====================================

                h, w = frame.shape[:2]

                size = min(
                    h,
                    w
                )


                x1 = (
                    w - size
                ) // 2


                y1 = (
                    h - size
                ) // 2


                square_frame = frame[
                    y1:y1 + size,
                    x1:x1 + size
                ]


                # =====================================
                # CZYSTA KLATKA
                # =====================================

                clean_frame = (
                    square_frame.copy()
                )


                # =====================================
                # YOLO
                # =====================================

                result, detections = (
                    self.yolo_service.predict_frame(
                        square_frame
                    )
                )


                # =====================================
                # STABILIZACJA DETEKCJI
                # =====================================

                current_time = time.time()


                if len(detections) > 0:

                    # Kamera aktualnie widzi odpad

                    self.last_detection_time = (
                        current_time
                    )

                    stable_detections = (
                        detections.copy()
                    )


                else:

                    # Kamera chwilowo nie widzi odpadu

                    if (
                        self.last_detection_time
                        is not None
                    ):

                        time_since_detection = (
                            current_time
                            -
                            self.last_detection_time
                        )


                        # Przez 10 sekund
                        # utrzymujemy poprzednią detekcję

                        if (
                            time_since_detection
                            <
                            self.detection_active_seconds
                        ):

                            with self.lock:

                                stable_detections = (
                                    self.latest_detections.copy()
                                )


                        else:

                            # Minęło 10 sekund
                            # bez wykrycia odpadu

                            stable_detections = []

                            self.last_detection_time = (
                                None
                            )


                    else:

                        stable_detections = []


                # =====================================
                # RYSOWANIE BOXÓW
                # =====================================

                annotated_frame = (
                    result.plot()
                )


                # =====================================
                # JPEG Z BOXAMI
                # =====================================

                success, buffer = (
                    cv2.imencode(
                        ".jpg",
                        annotated_frame,
                        [
                            cv2.IMWRITE_JPEG_QUALITY,
                            85
                        ]
                    )
                )


                if not success:

                    print(
                        "Nie udało się zakodować "
                        "klatki z detekcją."
                    )

                    continue


                jpeg_bytes = (
                    buffer.tobytes()
                )


                # =====================================
                # JPEG CZYSTEJ KLATKI
                # =====================================

                success_clean, clean_buffer = (
                    cv2.imencode(
                        ".jpg",
                        clean_frame,
                        [
                            cv2.IMWRITE_JPEG_QUALITY,
                            95
                        ]
                    )
                )


                if not success_clean:

                    print(
                        "Nie udało się zakodować "
                        "czystej klatki."
                    )

                    continue


                clean_jpeg_bytes = (
                    clean_buffer.tobytes()
                )


                # =====================================
                # ZAPIS WSPÓLNYCH DANYCH
                # =====================================

                with self.lock:

                    # Obraz z boxami

                    self.latest_frame = (
                        jpeg_bytes
                    )


                    # Czysty obraz

                    self.latest_clean_frame = (
                        clean_jpeg_bytes
                    )


                    # Stabilne detekcje

                    self.latest_detections = (
                        stable_detections
                    )


            except Exception as error:

                print(
                    f"Błąd w pętli kamery: {error}"
                )

                time.sleep(0.1)


    # =========================
    # POBRANIE KLATKI Z BOXAMI
    # =========================

    def get_frame(self):

        with self.lock:

            return (
                self.latest_frame
            )


    # =========================
    # POBRANIE CZYSTEJ KLATKI
    # =========================

    def get_clean_frame(self):

        with self.lock:

            return (
                self.latest_clean_frame
            )


    # =========================
    # POBRANIE DETEKCJI
    # =========================

    def get_detections(self):

        with self.lock:

            return (
                self.latest_detections.copy()
            )


    # =========================
    # STOP KAMERY
    # =========================

    def stop(self):

        print(
            "Zatrzymywanie kamery."
        )

        self.running = False


        if self.thread:

            self.thread.join(
                timeout=2
            )


        if self.cap:

            self.cap.release()


        print(
            "Kamera zatrzymana."
        )