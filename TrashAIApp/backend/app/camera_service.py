import os
os.environ.setdefault("OPENCV_LOG_LEVEL", "ERROR")
import cv2
import threading
import time
import numpy as np
import sys
import glob

def available_camera_indices(max_to_test=4):
    if sys.platform.startswith("linux"):
        device_paths = glob.glob("/dev/video[0-9]*")
        indices = sorted(
            int(path.removeprefix("/dev/video"))
            for path in device_paths
            if path.removeprefix("/dev/video").isdigit()
        )
        return indices[:max_to_test]
    return range(max_to_test)


def open_camera_on_index(index: int):
    """Otwiera kamerę za pomocą indeksu liczbowego dopasowanego do systemu operacyjnego."""
    if sys.platform.startswith("linux"):
        device_path = f"/dev/video{index}"
        if not os.path.exists(device_path):
            return None

        # Pomijamy węzły metadanych (index != 0) tworzone przez sterownik UVC na Linuxie
        sys_index_path = f"/sys/class/video4linux/video{index}/index"
        if os.path.exists(sys_index_path):
            with open(sys_index_path, "r", encoding="utf-8") as f:
                if f.read().strip() != "0":
                    return None

        cap = cv2.VideoCapture(index, cv2.CAP_V4L2)
    elif sys.platform.startswith("win"):
        cap = cv2.VideoCapture(index, cv2.CAP_MSMF)
        if not cap.isOpened():
            cap.release()
            cap = cv2.VideoCapture(index, cv2.CAP_DSHOW)
    else:
        cap = cv2.VideoCapture(index)

    if cap.isOpened():
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
        cap.set(cv2.CAP_PROP_CONVERT_RGB, 1)

        ret, frame = cap.read()
        if ret and isinstance(frame, np.ndarray) and frame.size > 0 and frame.ndim >= 2:
            return cap

    cap.release()
    return None

def scan_for_cameras(max_to_test=4):
    connected = []
    for i in available_camera_indices(max_to_test):
        cap = open_camera_on_index(i)
        if cap is not None:
            print(f"✅ Wykryto i podłączono kamerę na porcie: {i}")
            connected.append((i, cap))
            if len(connected) == 2:
                break

    if len(connected) == 0:
        print("⚠️ Brak podłączonych kamer. Oczekiwanie na podpięcie USB...")
    elif len(connected) == 1:
        print("ℹ️ Tryb pojedynczej kamery.")
    else:
        print("🚀 Tryb Dual-Camera (Fuzja sensoryczna) aktywny!")
        
    return connected

def merge_predictions(detections_cam1, detections_cam2):
    if not detections_cam1 and not detections_cam2:
        return []
    if not detections_cam1:
        return detections_cam2
    if not detections_cam2:
        return detections_cam1

    best_cam1 = max(detections_cam1, key=lambda x: x["confidence"])
    best_cam2 = max(detections_cam2, key=lambda x: x["confidence"])

    if best_cam1["class"] == best_cam2["class"]:
        avg_conf = (best_cam1["confidence"] + best_cam2["confidence"]) / 2.0
        merged = best_cam1.copy()
        merged["confidence"] = avg_conf
        return [merged]

    return [best_cam1] if best_cam1["confidence"] > best_cam2["confidence"] else [best_cam2]


class CameraService:
    MAX_CAMERA_INDEX = 4
    MAX_CAMERAS = 2
    CAMERA_SCAN_INTERVAL = 2.0
    CAMERA_READ_FAILURE_LIMIT = 5

    def __init__(self, yolo_service):
        self.yolo_service = yolo_service
        self.caps = []
        self._read_failures = {}
        self.running = False
        self.thread = None
        self.latest_frame = None
        self.latest_clean_frame = None
        self.latest_detections = []
        self.last_detection_time = None
        self.detection_active_seconds = 10
        self.lock = threading.Lock()

    @property
    def camera_mode(self):
        if not self.caps:
            return "no_camera"
        return "duo" if len(self.caps) > 1 else "single"

    def start(self):
        if self.running:
            return
        print("Uruchamianie serwisu kamer...")
        self.caps = scan_for_cameras()
        self.running = True
        self.thread = threading.Thread(target=self._camera_loop, daemon=True)
        self.thread.start()
        print("Pętla wizyjna działa w tle.")

    def _discover_cameras(self):
        if len(self.caps) >= self.MAX_CAMERAS:
            return

        active_indices = {index for index, _ in self.caps}
        for index in available_camera_indices(self.MAX_CAMERA_INDEX):
            if index in active_indices:
                continue

            cap = open_camera_on_index(index)
            if cap is not None:
                self.caps.append((index, cap))
                self._read_failures[index] = 0
                active_indices.add(index)
                print(f"➕ Wykryto kamerę podczas pracy (port {index}). Tryb: {self.camera_mode}.")
                if len(self.caps) >= self.MAX_CAMERAS:
                    return

    def _normalize_frame(self, frame):
        """Ujednolica format klatki do ciągłego w pamięci obrazu BGR (uint8)."""
        if not isinstance(frame, np.ndarray) or frame.size == 0:
            return None

        frame = np.ascontiguousarray(frame, dtype=np.uint8)

        if frame.ndim == 2:
            if frame.shape[0] < 2 or frame.shape[1] < 2:
                return None
            return np.ascontiguousarray(cv2.cvtColor(frame, cv2.COLOR_GRAY2BGR))

        if frame.ndim != 3 or frame.shape[0] < 2 or frame.shape[1] < 2:
            return None

        channels = frame.shape[2]
        if channels == 3:
            return frame
        if channels == 2:
            return np.ascontiguousarray(cv2.cvtColor(frame, cv2.COLOR_YUV2BGR_YUY2))
        if channels == 4:
            return np.ascontiguousarray(cv2.cvtColor(frame, cv2.COLOR_BGRA2BGR))

        return None

    def _read_available_frames(self):
        """Odczytuje ramki z kamer, normalizuje ich format i reaguje na fizyczne odłączenie."""
        frames = []
        active_caps = []

        for index, cap in self.caps:
            ret, raw_frame = cap.read()
            frame = self._normalize_frame(raw_frame) if ret else None

            if frame is not None:
                self._read_failures[index] = 0
                frames.append(frame)
                active_caps.append((index, cap))
                continue

            failures = self._read_failures.get(index, 0) + 1
            self._read_failures[index] = failures

            if failures >= self.CAMERA_READ_FAILURE_LIMIT:
                print(f"➖ Utracono kamerę na porcie {index}.")
                cap.release()
                self._read_failures.pop(index, None)
            else:
                active_caps.append((index, cap))

        if len(active_caps) != len(self.caps):
            self.caps = active_caps
            print(f"Zmieniono tryb kamer: {self.camera_mode}.")

        return frames

    def _crop_to_square(self, frame):
        """Przycina klatkę do kwadratu i zwraca ciągłą kopię w pamięci."""
        frame = self._normalize_frame(frame)
        if frame is None:
            return None

        h, w = frame.shape[:2]
        size = min(h, w)
        if size <= 0:
            return None

        x1 = (w - size) // 2
        y1 = (h - size) // 2
        cropped = frame[y1:y1 + size, x1:x1 + size]
        return np.ascontiguousarray(cropped, dtype=np.uint8)

    def _camera_loop(self):
        next_camera_scan = time.monotonic() + self.CAMERA_SCAN_INTERVAL
        
        while self.running:
            try:
                if time.monotonic() >= next_camera_scan:
                    self._discover_cameras()
                    next_camera_scan = time.monotonic() + self.CAMERA_SCAN_INTERVAL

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

                frames = self._read_available_frames()
                if not frames:
                    time.sleep(0.05)
                    continue

                square_frames = [self._crop_to_square(frame) for frame in frames]
                square_frames = [frame for frame in square_frames if frame is not None]
                if not square_frames:
                    continue

                clean_frame = np.ascontiguousarray(square_frames[0], dtype=np.uint8)
                result1, detections1 = self.yolo_service.predict_frame(square_frames[0])
                final_image = np.ascontiguousarray(result1.plot(), dtype=np.uint8)
                raw_detections = detections1

                if len(square_frames) > 1:
                    result2, detections2 = self.yolo_service.predict_frame(square_frames[1])
                    raw_detections = merge_predictions(detections1, detections2)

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

    def get_camera_status(self):
        camera_count = len(self.caps)
        if camera_count == 0:
            mode = "no_camera"
        elif camera_count == 1:
            mode = "single"
        else:
            mode = "duo"
        return {
            "mode": mode,
            "camera_count": camera_count,
        }

    def stop(self):
        print("Zatrzymywanie kamer...")
        self.running = False
        if self.thread:
            self.thread.join(timeout=2)
        for cap in self.caps:
            cap[1].release()
        self.caps = []
        self._read_failures.clear()
        print("Kamery zwolnione.")