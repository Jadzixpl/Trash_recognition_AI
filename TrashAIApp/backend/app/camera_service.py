import cv2
import threading
import time
import numpy as np
import sys
def scan_for_cameras(max_to_test=3):
    """Skanuje system w poszukiwaniu dostępnych kamer i je inicjalizuje."""
    connected_cameras = []
    is_windows = sys.platform.startswith('win')
    for i in range(max_to_test):
        if is_windows:
            cap = cv2.VideoCapture(i, cv2.CAP_DSHOW)
        else:
            cap = cv2.VideoCapture(i)
        if cap.isOpened():
            ret, frame = cap.read()
            if ret and frame is not None and frame.size > 0:
                print(f"✅ Wykryto i podłączono kamerę na porcie: {i}")
                cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
                cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
                connected_cameras.append(cap)
            else:
                cap.release()
        else:
            cap.release()
    if len(connected_cameras) == 0:
        print("⚠️ UWAGA: Nie wykryto żadnej podłączonej kamery!")
    elif len(connected_cameras) == 1:
        print("ℹ️ Działam w trybie pojedynczej kamery.")
    else:
        connected_cameras = connected_cameras[:2]
        print("🚀 Działam w trybie Dual-Camera (Fuzja sensoryczna) - Wyświetlam obraz z głównej!")
    return connected_cameras
def merge_predictions(detections_cam1, detections_cam2):
    """Fuzja dwóch niezależnych list predykcji."""
    if not detections_cam1 and not detections_cam2:
        return []
    if not detections_cam1: return detections_cam2
    if not detections_cam2: return detections_cam1
    best_cam1 = max(detections_cam1, key=lambda x: x['confidence'])
    best_cam2 = max(detections_cam2, key=lambda x: x['confidence'])
    if best_cam1['class'] == best_cam2['class']:
        avg_conf = (best_cam1['confidence'] + best_cam2['confidence']) / 2.0
        return [{"class": best_cam1['class'], "confidence": avg_conf}]
    else:
        if best_cam1['confidence'] > best_cam2['confidence']:
            return [best_cam1]
        else:
            return [best_cam2]
class CameraService:
    def __init__(self, yolo_service):
        self.yolo_service = yolo_service
        self.caps = []
        self.running = False
        self.thread = None
        self.latest_frame = None
        self.latest_clean_frame = None
        self.latest_detections = []
        self.last_detection_time = None
        self.detection_active_seconds = 10
        self.lock = threading.Lock()
    def start(self):
        if self.running:
            return
        print("Uruchamianie serwisu kamer...")
        self.caps = scan_for_cameras()
        self.running = True
        self.thread = threading.Thread(target=self._camera_loop, daemon=True)
        self.thread.start()
        print("Pętla wizyjna działa w tle.")
    def _crop_to_square(self, frame):
        """Centruje i ucina obraz do kwadratu. Odporne na puste klatki."""
        if frame is None or getattr(frame, 'size', 0) == 0:
            return None
        h, w = frame.shape[:2]
        size = min(h, w)
        if size <= 0:
            return None
        x1 = (w - size) // 2
        y1 = (h - size) // 2
        return frame[y1:y1 + size, x1:x1 + size]
    def _camera_loop(self):
        while self.running:
            try:
                if len(self.caps) == 0:
                    empty_frame = np.zeros((480, 640, 3), dtype=np.uint8)
                    cv2.putText(empty_frame, "Brak Kamery", (200, 240), cv2.FONT_HERSHEY_SIMPLEX, 1, (255,255,255), 2)
                    success, buffer = cv2.imencode(".jpg", empty_frame)
                    if success:
                        with self.lock:
                            self.latest_frame = buffer.tobytes()
                            self.latest_clean_frame = buffer.tobytes()
                            self.latest_detections = []
                    time.sleep(1)
                    continue
                elif len(self.caps) == 1:
                    ret, frame = self.caps[0].read()
                    if not ret or frame is None or frame.size == 0:
                        time.sleep(0.05)
                        continue
                    square_frame = self._crop_to_square(frame)
                    if square_frame is None:
                        continue
                    clean_frame = square_frame.copy()
                    result, raw_detections = self.yolo_service.predict_frame(square_frame)
                    final_image = result.plot()
                else:
                    ret1, frame1 = self.caps[0].read()
                    ret2, frame2 = self.caps[1].read()
                    if not ret1 or frame1 is None or frame1.size == 0:
                        time.sleep(0.05)
                        continue
                    if not ret2 or frame2 is None or frame2.size == 0:
                        time.sleep(0.05)
                        continue
                    sq1 = self._crop_to_square(frame1)
                    sq2 = self._crop_to_square(frame2)
                    if sq1 is None or sq2 is None:
                        continue
                    res1, det1 = self.yolo_service.predict_frame(sq1)
                    res2, det2 = self.yolo_service.predict_frame(sq2)
                    raw_detections = merge_predictions(det1, det2)
                    final_image = res1.plot()
                    clean_frame = sq1.copy()
                current_time = time.time()
                if len(raw_detections) > 0:
                    self.last_detection_time = current_time
                    stable_detections = raw_detections.copy()
                else:
                    if self.last_detection_time is not None:
                        time_since = current_time - self.last_detection_time
                        if time_since < self.detection_active_seconds:
                            with self.lock:
                                stable_detections = self.latest_detections.copy()
                        else:
                            stable_detections = []
                            self.last_detection_time = None
                    else:
                        stable_detections = []
                if final_image is not None and final_image.size > 0:
                    success, buffer = cv2.imencode(".jpg", final_image, [cv2.IMWRITE_JPEG_QUALITY, 85])
                    success_clean, clean_buffer = cv2.imencode(".jpg", clean_frame, [cv2.IMWRITE_JPEG_QUALITY, 95])
                    if success and success_clean:
                        with self.lock:
                            self.latest_frame = buffer.tobytes()
                            self.latest_clean_frame = clean_buffer.tobytes()
                            self.latest_detections = stable_detections
            except Exception as error:
                print(f"Błąd w pętli kamery: {error}")
                time.sleep(0.1)
    def get_frame(self):
        with self.lock:
            return self.latest_frame
    def get_clean_frame(self):
        with self.lock:
            return self.latest_clean_frame
    def get_detections(self):
        with self.lock:
            return self.latest_detections.copy()
    def stop(self):
        print("Zatrzymywanie kamer...")
        self.running = False
        if self.thread:
            self.thread.join(timeout=2)
        for cap in self.caps:
            cap.release()
        print("Kamery zwolnione.")
