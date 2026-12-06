"""Integracja: cały cykl życia feedbacku - zapis, lista, statystyki, eksport, usuwanie."""
import io
import json
import sqlite3
import zipfile
from collections import namedtuple
from datetime import datetime
from pathlib import Path

import pytest


def stats_by_name(response):
    return {item["name"]: item["amount"] for item in response.json()}


def test_full_feedback_lifecycle(client, app_env, plug_usb, monkeypatch):
    main = app_env.main

    # 1. Użytkownicy kiosku: potwierdzenie, korekta, "nie jestem pewien"
    assert client.post("/api/camera/confirm").json()["selected_class"] == "plastic"
    assert client.post("/api/camera/correct", json={"selected_class": "glass"}).json()["success"]
    assert client.post("/api/camera/unsure").json()["success"]

    # 2. Panel admina widzi 3 wpisy
    items = client.get("/api/feedback").json()
    assert sorted(i["type"] for i in items) == ["confirmed", "corrected", "unsure"]
    timestamps = [i["metadata"]["timestamp"] for i in items]
    assert timestamps == sorted(timestamps, reverse=True)

    # 3. Każde zdjęcie jest serwowane statycznie
    for item in items:
        image = client.get(item["image_url"])
        assert image.status_code == 200, item["image_url"]
        assert image.content[:2] == b"\xff\xd8"

    # 4. Statystyki bieżącego miesiąca
    month = datetime.now().strftime("%Y-%m")
    stats = stats_by_name(client.get(f"/api/stats?month={month}"))
    assert stats["Plastik"] == 1
    assert stats["Szkło"] == 1
    assert sum(stats.values()) == 2  # "unsure" nie trafia do bazy

    # 5. Pobranie ZIP; katalog tymczasowy jest sprzątany po wysłaniu
    created_temp = []
    real_mkdtemp = main.tempfile.mkdtemp
    monkeypatch.setattr(main.tempfile, "mkdtemp", lambda: created_temp.append(real_mkdtemp()) or created_temp[-1])
    response = client.get("/api/feedback/download")
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/zip"
    assert "waste_dataset_" in response.headers["content-disposition"]
    names = zipfile.ZipFile(io.BytesIO(response.content)).namelist()
    assert any(n.startswith("confirmed/images/") for n in names)
    assert any(n.startswith("unsure/") for n in names)
    assert created_temp and not Path(created_temp[0]).exists()

    # 6. Eksport na pendrive
    body = client.post("/api/feedback/export/usb").json()
    assert body["success"] is True, body
    zips = list(plug_usb.glob("waste_dataset_*.zip"))
    assert len(zips) == 1 and zipfile.is_zipfile(zips[0])

    # 7. Wyczyszczenie bazy zdjęć
    assert client.delete("/api/feedback").json()["success"] is True
    assert client.get("/api/feedback").json() == []
    for sub in ("confirmed/images", "confirmed/labels", "corrected/images", "corrected/labels", "unsure"):
        assert (app_env.feedback / sub).is_dir()
    assert client.get("/api/feedback/download").status_code == 404


# ---------------------------------------------------------- /api/feedback ----
def test_feedback_list_handles_legacy_layouts(client, app_env, capsys):
    fb = app_env.feedback
    (fb / "unsure").mkdir(parents=True)
    (fb / "unsure" / "20260101_120000_abc.jpg").write_bytes(b"\xff\xd8")
    (fb / "unsure" / "bezdaty.jpg").write_bytes(b"\xff\xd8")
    # zdjęcie z JSON-em obok (brak podkatalogów images/labels)
    (fb / "unsure" / "20260102_120000_x.jpg").write_bytes(b"\xff\xd8")
    (fb / "unsure" / "20260102_120000_x.json").write_text(
        json.dumps({"selected_class": "bio", "timestamp": "20260102_120000"}), encoding="utf-8"
    )
    # images bez labels -> json szukany w katalogu kategorii
    (fb / "corrected" / "images").mkdir(parents=True)
    (fb / "corrected" / "images" / "20260103_000000_y.jpg").write_bytes(b"\xff\xd8")
    # uszkodzony JSON -> wpis pominięty, bez wywracania endpointu
    (fb / "confirmed" / "images").mkdir(parents=True)
    (fb / "confirmed" / "labels").mkdir(parents=True)
    (fb / "confirmed" / "images" / "zly.jpg").write_bytes(b"\xff\xd8")
    (fb / "confirmed" / "labels" / "zly.json").write_text("{zepsuty", encoding="utf-8")

    items = {i["id"]: i for i in client.get("/api/feedback").json()}

    assert "zly" not in items
    assert "Błąd przetwarzania pliku" in capsys.readouterr().out
    assert items["20260101_120000_abc"]["metadata"] == {
        "selected_class": "Nieznana (Unsure)", "timestamp": "20260101"
    }
    assert items["20260101_120000_abc"]["image_url"] == "/api/static/feedback/unsure/20260101_120000_abc.jpg"
    assert items["bezdaty"]["metadata"]["timestamp"] == "Brak daty"
    assert items["20260102_120000_x"]["metadata"]["selected_class"] == "bio"
    assert items["20260103_000000_y"]["image_url"] == "/api/static/feedback/corrected/images/20260103_000000_y.jpg"
    assert items["20260103_000000_y"]["metadata"]["selected_class"] == "Nieznana (Unsure)"


def test_feedback_list_empty(client):
    assert client.get("/api/feedback").json() == []


# ------------------------------------------------------------ /api/stats ----
def seed_history(rows):
    conn = sqlite3.connect("waste.db")
    conn.execute("CREATE TABLE IF NOT EXISTS history (id INTEGER PRIMARY KEY AUTOINCREMENT, class TEXT, action TEXT, time DATETIME)")
    conn.executemany("INSERT INTO history (class, action, time) VALUES (?, ?, ?)", rows)
    conn.commit()
    conn.close()


def test_stats_counts_english_and_polish_names_and_filters_by_month(client):
    seed_history([
        ("plastic", "confirmed", "2026-10-01 10:00:00"),
        ("Plastik", "corrected", "2026-10-02 10:00:00"),
        ("battery", "confirmed", "2026-10-03 10:00:00"),
        ("mixed", "corrected", "2026-10-04 10:00:00"),
        ("glass", "confirmed", "2026-11-01 10:00:00"),
        ("{1: 'bio'}", "confirmed", "2026-10-05 10:00:00"),  # śmieci ze starego modelu
    ])
    body = client.get("/api/stats?month=2026-10").json()
    assert [i["name"] for i in body] == ["Plastik", "Szkło", "Papier", "Metal", "Bio", "Zmieszane", "Bateria"]
    stats = {i["name"]: i["amount"] for i in body}
    assert stats == {"Plastik": 2, "Szkło": 0, "Papier": 0, "Metal": 0, "Bio": 0, "Zmieszane": 1, "Bateria": 1}
    assert {i["name"]: i["color"] for i in body}["Bateria"] == "#000000"

    yearly = stats_by_name(client.get("/api/stats?month=2026"))
    assert yearly["Szkło"] == 1 and yearly["Plastik"] == 2


def test_stats_default_month(client):
    seed_history([("paper", "confirmed", "2026-10-15 08:00:00")])
    assert stats_by_name(client.get("/api/stats"))["Papier"] == 1


def test_stats_without_database_returns_empty_list(client, tmp_path):
    (tmp_path / "waste.db").unlink(missing_ok=True)
    assert client.get("/api/stats?month=2026-10").json() == []


# ------------------------------------------------------- ZIP / USB errors ----
def test_download_zip_error_is_500(client, app_env, monkeypatch):
    app_env.main.save_feedback("confirmed", b"x", "plastic", [])

    def broken(*a, **k):
        raise OSError("brak miejsca")

    monkeypatch.setattr(app_env.main.shutil, "make_archive", broken)
    response = client.get("/api/feedback/download")
    assert response.status_code == 500
    assert "brak miejsca" in response.json()["detail"]


def test_export_usb_without_pendrive(client):
    body = client.post("/api/feedback/export/usb").json()
    assert body["success"] is False and "Nie wykryto" in body["message"]


def test_export_usb_empty_feedback(client, plug_usb):
    body = client.post("/api/feedback/export/usb").json()
    assert body["success"] is False and "pusta" in body["message"]


@pytest.fixture
def some_feedback(app_env):
    app_env.main.save_feedback("confirmed", b"x" * 2048, "plastic", [])


def test_export_usb_disk_usage_error(client, app_env, plug_usb, some_feedback, monkeypatch):
    def broken(path):
        raise OSError("nośnik odłączony")

    monkeypatch.setattr(app_env.main.shutil, "disk_usage", broken)
    body = client.post("/api/feedback/export/usb").json()
    assert body["success"] is False and "nośnik odłączony" in body["message"]


def test_export_usb_not_enough_space(client, app_env, plug_usb, some_feedback, monkeypatch):
    usage = namedtuple("usage", "total used free")
    monkeypatch.setattr(app_env.main.shutil, "disk_usage", lambda p: usage(10, 10, 0))
    body = client.post("/api/feedback/export/usb").json()
    assert body["success"] is False and "Brak miejsca" in body["message"]


def test_export_usb_archive_error(client, app_env, plug_usb, some_feedback, monkeypatch):
    def broken(*a, **k):
        raise OSError("tylko do odczytu")

    monkeypatch.setattr(app_env.main.shutil, "make_archive", broken)
    body = client.post("/api/feedback/export/usb").json()
    assert body["success"] is False and "tylko do odczytu" in body["message"]


# ------------------------------------------------------------ DELETE ----
def test_clear_feedback_when_directory_missing(client, app_env):
    assert not (app_env.feedback / "confirmed").exists()
    app_env.feedback.rmdir()
    assert client.delete("/api/feedback").json()["success"] is True
    assert (app_env.feedback / "unsure").is_dir()


def test_clear_feedback_error(client, app_env, monkeypatch):
    def broken(path):
        raise PermissionError("plik w użyciu")

    monkeypatch.setattr(app_env.main.shutil, "rmtree", broken)
    body = client.delete("/api/feedback").json()
    assert body["success"] is False and "plik w użyciu" in body["message"]
