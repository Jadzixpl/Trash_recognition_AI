import io

import numpy as np
import pytest

import app.camera_service as cs
from fakes import FakeCap, FakeThread, make_image


# ------------------------------------------------------------ helpers ----
class FakeClock:
    """Zastępuje moduł `time` w camera_service: sleep przesuwa zegar."""

    def __init__(self, start=0.0):
        self.now = start
        self.sleeps = []

    def monotonic(self):
        return self.now

    def time(self):
        return self.now

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.now += seconds


class ScriptedYolo:
    """predict_frame zwraca kolejne wpisy ze skryptu (lub rzuca wyjątek)."""

    def __init__(self, script, plot_image="frame"):
        self.script = list(script)
        self.plot_image = plot_image
        self.frames = []

    def predict_frame(self, frame):
        self.frames.append(frame)
        item = self.script.pop(0) if self.script else []
        if isinstance(item, Exception):
            raise item
        plot = np.array(frame, copy=True) if self.plot_image == "frame" else self.plot_image

        class _Result:
            def plot(self_inner):
                return plot

        return _Result(), item


def run_loop(service, frame_script, clock=None):
    """Uruchamia _camera_loop; kolejne wywołania _read_available_frames zwracają
    wpisy ze skryptu, a po jego wyczerpaniu pętla jest zatrzymywana."""
    script = list(frame_script)
    clock = clock or FakeClock()

    def fake_read():
        if script:
            return script.pop(0)
        service.running = False
        return []

    service._read_available_frames = fake_read
    if "_discover_cameras" not in vars(service):
        # nigdy nie dotykamy prawdziwych kamer w testach
        service._discover_cameras = lambda: None
    service.running = True
    cs_time = cs.time
    cs.time = clock
    try:
        service._camera_loop()
    finally:
        cs.time = cs_time
    return clock


DET_PLASTIC = {"class": "plastic", "confidence": 0.9, "x1": 0, "y1": 0, "x2": 1, "y2": 1}
DET_GLASS = {"class": "glass", "confidence": 0.8, "x1": 0, "y1": 0, "x2": 1, "y2": 1}


# ------------------------------------------- available_camera_indices ----
def test_available_indices_non_linux(monkeypatch):
    monkeypatch.setattr(cs.sys, "platform", "win32")
    assert list(cs.available_camera_indices(3)) == [0, 1, 2]


def test_available_indices_linux_uses_dev_video(monkeypatch):
    monkeypatch.setattr(cs.sys, "platform", "linux")
    monkeypatch.setattr(
        cs.glob, "glob",
        lambda pattern: ["/dev/video10", "/dev/video2", "/dev/video0", "/dev/video1x", "/dev/video3"],
    )
    assert cs.available_camera_indices(3) == [0, 2, 3]


# ----------------------------------------------- open_camera_on_index ----
@pytest.fixture
def capture_factory(monkeypatch):
    created = []

    def install(cap):
        def factory(*args):
            created.append(args)
            return cap

        monkeypatch.setattr(cs.cv2, "VideoCapture", factory)
        return created

    return install


def test_open_camera_windows_success(monkeypatch, capture_factory):
    monkeypatch.setattr(cs.sys, "platform", "win32")
    cap = FakeCap(frames=[make_image()])
    created = capture_factory(cap)
    assert cs.open_camera_on_index(1) is cap
    assert created == [(1, cs.cv2.CAP_MSMF)]
    assert cap.props == {cs.cv2.CAP_PROP_FRAME_WIDTH: 1280, cs.cv2.CAP_PROP_FRAME_HEIGHT: 720}
    assert not cap.released


def test_open_camera_other_os(monkeypatch, capture_factory):
    monkeypatch.setattr(cs.sys, "platform", "darwin")
    cap = FakeCap(frames=[make_image()])
    created = capture_factory(cap)
    assert cs.open_camera_on_index(0) is cap
    assert created == [(0,)]


@pytest.mark.parametrize(
    "cap",
    [
        FakeCap(opened=False),
        FakeCap(frames=[None]),
        FakeCap(frames=[np.zeros((0, 0, 3), dtype=np.uint8)]),
    ],
    ids=["not-opened", "read-failed", "empty-frame"],
)
def test_open_camera_failure_releases(monkeypatch, capture_factory, cap):
    monkeypatch.setattr(cs.sys, "platform", "win32")
    capture_factory(cap)
    assert cs.open_camera_on_index(0) is None
    assert cap.released


def test_open_camera_linux_missing_device(monkeypatch, capture_factory):
    monkeypatch.setattr(cs.sys, "platform", "linux")
    monkeypatch.setattr(cs.os.path, "exists", lambda p: False)
    created = capture_factory(FakeCap())
    assert cs.open_camera_on_index(0) is None
    assert created == []


def test_open_camera_linux_skips_metadata_node(monkeypatch, capture_factory):
    monkeypatch.setattr(cs.sys, "platform", "linux")
    monkeypatch.setattr(cs.os.path, "exists", lambda p: True)
    monkeypatch.setattr(cs, "open", lambda *a, **k: io.StringIO("1\n"), raising=False)
    created = capture_factory(FakeCap())
    assert cs.open_camera_on_index(1) is None
    assert created == []


@pytest.mark.parametrize("sys_index_exists", [True, False])
def test_open_camera_linux_success(monkeypatch, capture_factory, sys_index_exists):
    monkeypatch.setattr(cs.sys, "platform", "linux")
    monkeypatch.setattr(
        cs.os.path, "exists",
        lambda p: p.startswith("/dev/") or sys_index_exists,
    )
    monkeypatch.setattr(cs, "open", lambda *a, **k: io.StringIO("0\n"), raising=False)
    cap = FakeCap(frames=[make_image()])
    created = capture_factory(cap)
    assert cs.open_camera_on_index(0) is cap
    assert created == [(0, cs.cv2.CAP_V4L2)]


# --------------------------------------------------- scan_for_cameras ----
@pytest.mark.parametrize(
    "available, expected_indices, message",
    [
        ({}, [], "Brak podłączonych kamer"),
        ({2: "cap2"}, [2], "pojedynczej kamery"),
        ({0: "cap0", 1: None, 2: "cap2", 3: "cap3"}, [0, 2], "Dual-Camera"),
    ],
)
def test_scan_for_cameras(monkeypatch, capsys, available, expected_indices, message):
    opened = []
    monkeypatch.setattr(cs, "available_camera_indices", lambda n: range(n))

    def fake_open(index):
        opened.append(index)
        return available.get(index)

    monkeypatch.setattr(cs, "open_camera_on_index", fake_open)
    result = cs.scan_for_cameras(4)
    assert [index for index, _ in result] == expected_indices
    assert message in capsys.readouterr().out
    if len(expected_indices) == 2:
        assert opened == [0, 1, 2]  # przerwanie po dwóch kamerach


# -------------------------------------------------- merge_predictions ----
def test_merge_both_empty():
    assert cs.merge_predictions([], []) == []


def test_merge_only_second():
    assert cs.merge_predictions([], [DET_GLASS]) == [DET_GLASS]


def test_merge_only_first():
    assert cs.merge_predictions([DET_GLASS], []) == [DET_GLASS]


def test_merge_same_class_averages_confidence():
    a = dict(DET_PLASTIC, confidence=0.9)
    b = dict(DET_PLASTIC, confidence=0.7)
    low = dict(DET_GLASS, confidence=0.1)
    merged = cs.merge_predictions([low, a], [b])
    assert merged == [{"class": "plastic", "confidence": pytest.approx(0.8)}]


def test_merge_different_class_first_wins():
    assert cs.merge_predictions([DET_PLASTIC], [DET_GLASS]) == [DET_PLASTIC]


def test_merge_different_class_second_wins_and_tie_goes_to_second():
    better = dict(DET_GLASS, confidence=0.95)
    assert cs.merge_predictions([DET_PLASTIC], [better]) == [better]
    tie = dict(DET_GLASS, confidence=DET_PLASTIC["confidence"])
    assert cs.merge_predictions([DET_PLASTIC], [tie]) == [tie]


@pytest.mark.xfail(strict=True, reason="BUG: przy zgodnej klasie z 2 kamer gubiony jest bounding box")
def test_merge_same_class_keeps_bounding_box():
    merged = cs.merge_predictions([DET_PLASTIC], [dict(DET_PLASTIC, confidence=0.5)])
    assert "x1" in merged[0]


# ------------------------------------------------------ CameraService ----
@pytest.fixture
def service():
    return cs.CameraService(yolo_service=ScriptedYolo([]))


def test_initial_state(service):
    assert service.camera_mode == "no_camera"
    assert service.get_camera_status() == {"mode": "no_camera", "camera_count": 0}
    assert service.get_frame() is None
    assert service.get_clean_frame() is None
    assert service.get_detections() == []
    assert service.detection_active_seconds == 10


@pytest.mark.parametrize("count, mode", [(1, "single"), (2, "duo"), (3, "duo")])
def test_camera_mode_and_status(service, count, mode):
    service.caps = [(i, FakeCap()) for i in range(count)]
    assert service.camera_mode == mode
    assert service.get_camera_status() == {"mode": mode, "camera_count": count}


def test_get_detections_returns_copy(service):
    service.latest_detections = [DET_PLASTIC]
    copy = service.get_detections()
    copy.append(DET_GLASS)
    assert service.latest_detections == [DET_PLASTIC]


def test_start_scans_and_starts_thread(service, monkeypatch):
    caps = [(0, FakeCap())]
    monkeypatch.setattr(cs, "scan_for_cameras", lambda: caps)
    monkeypatch.setattr(cs.threading, "Thread", FakeThread)
    service.start()
    assert service.running is True
    assert service.caps is caps
    assert service.thread.started and service.thread.daemon
    assert service.thread.target == service._camera_loop


def test_start_is_idempotent(service, monkeypatch):
    calls = []
    monkeypatch.setattr(cs, "scan_for_cameras", lambda: calls.append(1) or [])
    monkeypatch.setattr(cs.threading, "Thread", FakeThread)
    service.start()
    service.start()
    assert calls == [1]


def test_stop_releases_everything(service):
    cap = FakeCap()
    service.caps = [(0, cap)]
    service._read_failures = {0: 3}
    service.thread = FakeThread()
    service.running = True
    service.stop()
    assert service.running is False
    assert service.thread.joined_with == 2
    assert cap.released
    assert service.caps == []
    assert service._read_failures == {}


def test_stop_without_thread(service):
    service.stop()
    assert service.caps == []


def test_discover_does_nothing_when_full(service, monkeypatch):
    monkeypatch.setattr(cs, "available_camera_indices", lambda n: pytest.fail("nie powinno skanować"))
    service.caps = [(0, FakeCap()), (1, FakeCap())]
    service._discover_cameras()


def test_discover_adds_new_cameras_up_to_limit(service, monkeypatch, capsys):
    service.caps = [(0, FakeCap())]
    opened = []
    monkeypatch.setattr(cs, "available_camera_indices", lambda n: range(n))

    def fake_open(index):
        opened.append(index)
        return FakeCap() if index == 2 else None

    monkeypatch.setattr(cs, "open_camera_on_index", fake_open)
    service._discover_cameras()
    assert [i for i, _ in service.caps] == [0, 2]
    assert service._read_failures[2] == 0
    assert opened == [1, 2]  # 0 pominięta (aktywna), 3 pominięta (limit)
    assert "port 2" in capsys.readouterr().out


def test_discover_single_camera_keeps_scanning(service, monkeypatch):
    opened = []
    monkeypatch.setattr(cs, "available_camera_indices", lambda n: range(n))

    def fake_open(index):
        opened.append(index)
        return FakeCap() if index == 1 else None

    monkeypatch.setattr(cs, "open_camera_on_index", fake_open)
    service._discover_cameras()
    assert [i for i, _ in service.caps] == [1]
    assert opened == [0, 1, 2, 3]
    assert service.camera_mode == "single"


def test_discover_when_nothing_found(service, monkeypatch):
    monkeypatch.setattr(cs, "available_camera_indices", lambda n: range(n))
    monkeypatch.setattr(cs, "open_camera_on_index", lambda i: None)
    service._discover_cameras()
    assert service.caps == []


def test_read_frames_success_resets_failures(service):
    frame = make_image()
    service.caps = [(0, FakeCap(default=frame))]
    service._read_failures = {0: 3}
    frames = service._read_available_frames()
    assert len(frames) == 1 and frames[0] is frame
    assert service._read_failures[0] == 0


def test_read_frames_counts_failures_and_drops_camera(service, capsys):
    bad = FakeCap(frames=[np.zeros((0, 0, 3), dtype=np.uint8)])
    good = FakeCap(default=make_image())
    service.caps = [(0, bad), (1, good)]

    assert len(service._read_available_frames()) == 1
    assert service._read_failures[0] == 1
    assert len(service.caps) == 2

    for _ in range(cs.CameraService.CAMERA_READ_FAILURE_LIMIT - 1):
        service._read_available_frames()

    assert bad.released
    assert 0 not in service._read_failures
    assert [i for i, _ in service.caps] == [1]
    out = capsys.readouterr().out
    assert "Utracono kamerę na porcie 0" in out
    assert "Zmieniono tryb kamer: single" in out


@pytest.mark.parametrize(
    "frame, expected_shape",
    [
        (np.zeros((480, 640, 3), dtype=np.uint8), (480, 480, 3)),
        (np.zeros((640, 480, 3), dtype=np.uint8), (480, 480, 3)),
        (np.zeros((100, 100), dtype=np.uint8), (100, 100)),
    ],
)
def test_crop_to_square(service, frame, expected_shape):
    assert service._crop_to_square(frame).shape == expected_shape


def test_crop_to_square_centers_crop(service):
    frame = np.zeros((2, 4), dtype=np.uint8)
    frame[:, 1:3] = 7
    assert (service._crop_to_square(frame) == 7).all()


@pytest.mark.parametrize("frame", [None, np.zeros((0, 5, 3), dtype=np.uint8), "nie-tablica"])
def test_crop_to_square_invalid(service, frame):
    assert service._crop_to_square(frame) is None


def test_crop_to_square_non_positive_size(service):
    class Weird:
        size = 1
        shape = (0, 10)

    assert service._crop_to_square(Weird()) is None


# -------------------------------------------------------- _camera_loop ----
def test_loop_no_camera_shows_placeholder(service):
    clock = FakeClock()

    def stop_after_sleep(seconds):
        clock.now += seconds
        service.running = False

    clock.sleep = stop_after_sleep
    service.latest_detections = [DET_PLASTIC]
    run_loop(service, [], clock)
    assert service.get_frame()[:2] == b"\xff\xd8"  # JPEG
    assert service.get_clean_frame() == service.get_frame()
    assert service.get_detections() == []


def test_loop_no_camera_encode_failure(service, monkeypatch):
    clock = FakeClock()

    def stop_after_sleep(seconds):
        service.running = False

    clock.sleep = stop_after_sleep
    monkeypatch.setattr(cs.cv2, "imencode", lambda *a, **k: (False, None))
    run_loop(service, [], clock)
    assert service.get_frame() is None


def test_loop_rescans_cameras_periodically(service):
    clock = FakeClock()
    discovered = []
    sleeps = []

    def fake_sleep(seconds):
        sleeps.append(seconds)
        clock.now += seconds
        if len(sleeps) >= 3:
            service.running = False

    clock.sleep = fake_sleep
    service._discover_cameras = lambda: discovered.append(clock.now)
    run_loop(service, [], clock)
    assert discovered == [2.0]


def test_loop_single_camera_detection(service):
    service.caps = [(0, FakeCap())]
    service.yolo_service = ScriptedYolo([[DET_PLASTIC]])
    run_loop(service, [[make_image(64, 48)]])
    assert service.get_detections() == [DET_PLASTIC]
    assert service.last_detection_time is not None
    assert service.get_frame()[:2] == b"\xff\xd8"
    assert service.get_clean_frame()[:2] == b"\xff\xd8"
    assert service.yolo_service.frames[0].shape[:2] == (48, 48)


def test_loop_dual_camera_merges(service):
    service.caps = [(0, FakeCap()), (1, FakeCap())]
    service.yolo_service = ScriptedYolo([[DET_PLASTIC], [dict(DET_PLASTIC, confidence=0.5)]])
    run_loop(service, [[make_image(), make_image()]])
    assert service.get_detections() == [{"class": "plastic", "confidence": pytest.approx(0.7)}]
    assert len(service.yolo_service.frames) == 2


def test_loop_no_frames_waits(service):
    service.caps = [(0, FakeCap())]
    clock = run_loop(service, [[]])
    assert 0.05 in clock.sleeps


def test_loop_skips_uncroppable_frames(service):
    service.caps = [(0, FakeCap())]
    run_loop(service, [[np.zeros((0, 5, 3), dtype=np.uint8)]])
    assert service.yolo_service.frames == []


def test_loop_sticky_detections_then_expire(service):
    service.caps = [(0, FakeCap())]
    service.yolo_service = ScriptedYolo([[DET_PLASTIC], [], [], []])
    clock = FakeClock()
    frames = [[make_image()] for _ in range(4)]
    original_predict = service.yolo_service.predict_frame
    timeline = iter([0.0, 5.0, 11.0, 12.0])

    def predict_with_time(frame):
        clock.now = next(timeline)
        return original_predict(frame)

    service.yolo_service.predict_frame = predict_with_time
    snapshots = []

    def read():
        snapshots.append(service.get_detections())
        if frames:
            return frames.pop(0)
        service.running = False
        return []

    service._read_available_frames = read
    service._discover_cameras = lambda: None
    service.running = True
    saved_time, cs.time = cs.time, clock
    try:
        service._camera_loop()
    finally:
        cs.time = saved_time
    # po 1. klatce: detekcja; po 2. (5 s): nadal "przyklejona"; po 3. (11 s): wygasła; po 4.: pusto
    assert snapshots[1] == [DET_PLASTIC]
    assert snapshots[2] == [DET_PLASTIC]
    assert snapshots[3] == []
    assert snapshots[4] == []
    assert service.last_detection_time is None


def test_loop_plot_returns_empty_image_keeps_old_frame(service):
    service.caps = [(0, FakeCap())]
    service.yolo_service = ScriptedYolo([[DET_PLASTIC]], plot_image=np.zeros((0, 0, 3), dtype=np.uint8))
    run_loop(service, [[make_image()]])
    assert service.get_frame() is None
    service.yolo_service = ScriptedYolo([[DET_PLASTIC]], plot_image=None)
    run_loop(service, [[make_image()]])
    assert service.get_frame() is None


def test_loop_encode_failure_keeps_old_frame(service, monkeypatch):
    service.caps = [(0, FakeCap())]
    service.yolo_service = ScriptedYolo([[DET_PLASTIC]])
    monkeypatch.setattr(cs.cv2, "imencode", lambda *a, **k: (False, None))
    run_loop(service, [[make_image()]])
    assert service.get_frame() is None


def test_loop_survives_exceptions(service, capsys):
    service.caps = [(0, FakeCap())]
    service.yolo_service = ScriptedYolo([RuntimeError("GPU padło"), [DET_GLASS]])
    clock = run_loop(service, [[make_image()], [make_image()]])
    assert "GPU padło" in capsys.readouterr().out
    assert 0.1 in clock.sleeps
    assert service.get_detections() == [DET_GLASS]
