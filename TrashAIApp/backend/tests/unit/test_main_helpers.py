"""Testy jednostkowe funkcji pomocniczych z app/main.py."""
import asyncio
import json
import sqlite3
import types
from datetime import datetime
from pathlib import Path

import pytest

from fakes import FakeCamera


@pytest.fixture
def m(app_env):
    return app_env.main


def db_rows(path="waste.db"):
    conn = sqlite3.connect(path)
    try:
        return conn.execute("SELECT class, action, time FROM history").fetchall()
    finally:
        conn.close()


# ------------------------------------------------------------- SQLite ----
def test_init_db_creates_history_table(m, tmp_path):
    m.init_db()
    m.init_db()  # idempotentne
    conn = sqlite3.connect(tmp_path / "waste.db")
    cols = [row[1] for row in conn.execute("PRAGMA table_info(history)")]
    conn.close()
    assert cols == ["id", "class", "action", "time"]


def test_save_to_db_inserts_row(m):
    m.save_to_db("plastic", "confirmed")
    rows = db_rows()
    assert len(rows) == 1
    cls, action, when = rows[0]
    assert (cls, action) == ("plastic", "confirmed")
    datetime.strptime(when, "%Y-%m-%d %H:%M:%S")


def test_save_to_db_swallows_errors(m, monkeypatch, capsys):
    def broken_connect(*a, **k):
        raise sqlite3.OperationalError("baza zablokowana")

    monkeypatch.setattr(m.sqlite3, "connect", broken_connect)
    m.save_to_db("plastic", "confirmed")
    assert "baza zablokowana" in capsys.readouterr().out


@pytest.mark.xfail(strict=True, reason="BUG: waste.db jest tworzona względem bieżącego katalogu (CWD), a nie katalogu backendu")
def test_database_path_does_not_depend_on_cwd(m, tmp_path):
    m.save_to_db("plastic", "confirmed")
    assert not (tmp_path / "waste.db").exists()


# ------------------------------------------------------ save_feedback ----
def test_save_feedback_writes_image_json_and_db(m, app_env):
    detections = [{"class": "plastic", "confidence": 0.9}]
    result = m.save_feedback("confirmed", b"JPEG", "plastic", detections)

    assert result["success"] is True
    assert result["message"] == "Zdjęcie zapisane."
    assert result["selected_class"] == "plastic"
    name = result["filename"]
    timestamp, unique = name.rsplit("_", 1)
    datetime.strptime(timestamp, "%Y%m%d_%H%M%S")
    assert len(unique) == 8

    image = app_env.feedback / "confirmed" / "images" / f"{name}.jpg"
    label = app_env.feedback / "confirmed" / "labels" / f"{name}.json"
    assert image.read_bytes() == b"JPEG"
    meta = json.loads(label.read_text(encoding="utf-8"))
    assert meta == {
        "feedback_type": "confirmed",
        "selected_class": "plastic",
        "timestamp": timestamp,
        "model_detections": detections,
    }
    assert db_rows()[0][:2] == ("plastic", "confirmed")


def test_save_feedback_unique_names(m):
    a = m.save_feedback("corrected", b"1", "glass", [])
    b = m.save_feedback("corrected", b"2", "glass", [])
    assert a["filename"] != b["filename"]


# ------------------------------------------------------- get_dir_size ----
def test_get_dir_size_missing(m, tmp_path):
    assert m.get_dir_size(tmp_path / "brak") == 0


def test_get_dir_size_counts_files_recursively(m, tmp_path):
    root = tmp_path / "dir"
    (root / "sub").mkdir(parents=True)
    (root / "a.bin").write_bytes(b"x" * 10)
    (root / "sub" / "b.bin").write_bytes(b"y" * 5)
    assert m.get_dir_size(root) == 15


def test_cleanup_temp_dir(m, tmp_path):
    target = tmp_path / "tmpzip"
    (target / "x").mkdir(parents=True)
    m._cleanup_temp_dir(str(target))
    assert not target.exists()
    m._cleanup_temp_dir(str(target))  # brak błędu, gdy już nie istnieje


# -------------------------------------------------------- get_usb_path ----
@pytest.fixture
def real_get_usb_path(app_env):
    # app_env podmienia get_usb_path - tutaj testujemy oryginał.
    return app_env.original_get_usb_path


class FakeKernel32:
    def __init__(self, bitmask, types_by_letter):
        self.bitmask = bitmask
        self.types_by_letter = types_by_letter
        self.queried = []

    def GetLogicalDrives(self):
        return self.bitmask

    def GetDriveTypeW(self, drive):
        self.queried.append(drive)
        return self.types_by_letter.get(drive[0], 3)


def _install_windll(monkeypatch, kernel32):
    import ctypes

    monkeypatch.setattr(ctypes, "windll", types.SimpleNamespace(kernel32=kernel32), raising=False)


def _bits(*letters):
    return sum(1 << (ord(letter) - 65) for letter in letters)


def test_usb_windows_finds_removable_drive(main_module, real_get_usb_path, monkeypatch):
    monkeypatch.setattr(main_module.sys, "platform", "win32")
    kernel32 = FakeKernel32(_bits("C", "D", "E"), {"D": 3, "E": 2})
    _install_windll(monkeypatch, kernel32)
    assert real_get_usb_path() == Path("E:\\")
    assert kernel32.queried == ["D:\\", "E:\\"]  # C: pomijany


def test_usb_windows_none(main_module, real_get_usb_path, monkeypatch):
    monkeypatch.setattr(main_module.sys, "platform", "win32")
    _install_windll(monkeypatch, FakeKernel32(_bits("C", "D"), {"D": 3}))
    assert real_get_usb_path() is None


@pytest.fixture
def linux_fs(main_module, monkeypatch, tmp_path):
    """Mapuje /media, /run/media i /mnt na katalogi w tmp_path."""
    monkeypatch.setattr(main_module.sys, "platform", "linux")
    roots = {
        "/media": tmp_path / "media",
        "/run/media": tmp_path / "run_media",
        "/mnt": tmp_path / "mnt",
    }
    real_path = Path
    monkeypatch.setattr(main_module, "Path", lambda p: roots.get(p, real_path(p)))
    monkeypatch.setattr(main_module.os.path, "ismount", lambda p: real_path(p).name.startswith("usb"))
    return roots


def test_usb_linux_media(linux_fs, real_get_usb_path):
    (linux_fs["/media"] / "a_plik").parent.mkdir(parents=True)
    (linux_fs["/media"] / "a_plik").write_text("x")
    (linux_fs["/media"] / "jan" / "a_zwykly").mkdir(parents=True)
    (linux_fs["/media"] / "jan" / "a_plik.txt").write_text("x")
    (linux_fs["/media"] / "jan" / "usb1").mkdir()
    assert real_get_usb_path() == linux_fs["/media"] / "jan" / "usb1"


def test_usb_linux_run_media(linux_fs, real_get_usb_path):
    (linux_fs["/media"] / "jan").mkdir(parents=True)  # brak punktów montowania
    (linux_fs["/run/media"] / "a_plik").parent.mkdir(parents=True)
    (linux_fs["/run/media"] / "a_plik").write_text("x")
    (linux_fs["/run/media"] / "jan" / "a_zwykly").mkdir(parents=True)
    (linux_fs["/run/media"] / "jan" / "usb_kingston").mkdir()
    assert real_get_usb_path() == linux_fs["/run/media"] / "jan" / "usb_kingston"


def test_usb_linux_mnt(linux_fs, real_get_usb_path):
    (linux_fs["/run/media"] / "jan").mkdir(parents=True)
    (linux_fs["/mnt"] / "a_zwykly").mkdir(parents=True)
    (linux_fs["/mnt"] / "a_plik").write_text("x")
    (linux_fs["/mnt"] / "usbdisk").mkdir()
    assert real_get_usb_path() == linux_fs["/mnt"] / "usbdisk"


def test_usb_linux_nothing_mounted(linux_fs, real_get_usb_path):
    (linux_fs["/mnt"] / "a_zwykly").mkdir(parents=True)
    assert real_get_usb_path() is None


def test_usb_linux_no_directories(linux_fs, real_get_usb_path):
    assert real_get_usb_path() is None


# ------------------------------------------------------ power management ----
def test_trigger_sleep_until(m, monkeypatch):
    calls = []
    monkeypatch.setattr(m.subprocess, "run", lambda args, check: calls.append(("run", args, check)))
    monkeypatch.setattr(m.subprocess, "Popen", lambda args: calls.append(("popen", args)))
    m.trigger_sleep_until(3600)
    assert calls == [
        ("run", ["sudo", "rtcwake", "-m", "no", "-s", "3600"], True),
        ("popen", ["sudo", "systemctl", "suspend"]),
    ]


def run_power_loop(m, monkeypatch, now, max_sleeps=1):
    """Uruchamia nieskończoną pętlę zasilania do `max_sleeps` wywołań asyncio.sleep."""
    sleeps, triggered = [], []

    async def fake_sleep(seconds):
        sleeps.append(seconds)
        if len(sleeps) >= max_sleeps:
            raise asyncio.CancelledError

    monkeypatch.setattr(m.asyncio, "sleep", fake_sleep)
    monkeypatch.setattr(m, "datetime", types.SimpleNamespace(now=lambda: now))
    monkeypatch.setattr(m, "trigger_sleep_until", lambda s: triggered.append(s))
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(m.power_management_loop())
    return sleeps, triggered


def write_power(m, sleep_time, wake_time):
    m.POWER_CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
    m.POWER_CONFIG_FILE.write_text(json.dumps({"sleep_time": sleep_time, "wake_time": wake_time}))


def test_power_loop_without_config(m, monkeypatch):
    sleeps, triggered = run_power_loop(m, monkeypatch, datetime(2026, 12, 1, 23, 0))
    assert sleeps == [15]
    assert triggered == []


def test_power_loop_not_yet_time(m, monkeypatch):
    write_power(m, "23:00", "06:00")
    sleeps, triggered = run_power_loop(m, monkeypatch, datetime(2026, 12, 1, 22, 59))
    assert sleeps == [15]
    assert triggered == []


def test_power_loop_sleeps_until_next_day(m, monkeypatch, capsys):
    write_power(m, "23:00", "06:00")
    sleeps, triggered = run_power_loop(m, monkeypatch, datetime(2026, 12, 1, 23, 0, 0), max_sleeps=2)
    assert triggered == [7 * 3600]
    assert sleeps == [65, 15]
    assert "Rozpoczynam uśpienie" in capsys.readouterr().out


def test_power_loop_wakes_same_day(m, monkeypatch):
    write_power(m, "01:30", "06:00")
    _, triggered = run_power_loop(m, monkeypatch, datetime(2026, 12, 1, 1, 30, 0), max_sleeps=2)
    assert triggered == [4 * 3600 + 30 * 60]


def test_power_loop_survives_errors(m, monkeypatch, capsys):
    m.POWER_CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
    m.POWER_CONFIG_FILE.write_text("{to nie json")
    sleeps, _ = run_power_loop(m, monkeypatch, datetime(2026, 12, 1, 23, 0))
    assert sleeps == [15]
    assert "Błąd w pętli zasilania" in capsys.readouterr().out


# ------------------------------------------------------ camera stream ----
def test_generate_camera_stream_skips_missing_frames(m, monkeypatch):
    frames = iter([None, b"FRAME1", b"FRAME2"])
    camera = FakeCamera()
    camera.get_frame = lambda: next(frames)
    monkeypatch.setattr(m, "camera", camera)
    sleeps = []
    monkeypatch.setattr(m.time, "sleep", lambda s: sleeps.append(s))

    stream = m.generate_camera_stream()
    assert next(stream) == b"--frame\r\nContent-Type: image/jpeg\r\n\r\nFRAME1\r\n"
    assert next(stream) == b"--frame\r\nContent-Type: image/jpeg\r\n\r\nFRAME2\r\n"
    assert sleeps == [0.03, 0.03]
