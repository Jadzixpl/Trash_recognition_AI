"""Integracja: harmonogram zasilania i zarządzanie modelami (.pt)."""
import json

import pytest

from fakes import MALICIOUS_GLOBAL_PICKLE, make_pt_zip


# ---------------------------------------------------------- power ----
def test_power_settings_default(client):
    assert client.get("/api/settings/power").json() == {"sleep_time": "23:00", "wake_time": "06:00"}


def test_power_settings_roundtrip(client, app_env):
    body = client.post("/api/settings/power", json={"sleep_time": "22:15", "wake_time": "05:45"}).json()
    assert body == {"success": True, "message": "Harmonogram zapisany"}
    assert client.get("/api/settings/power").json() == {"sleep_time": "22:15", "wake_time": "05:45"}
    assert json.loads(app_env.main.POWER_CONFIG_FILE.read_text())["sleep_time"] == "22:15"


def test_power_settings_validation(client):
    assert client.post("/api/settings/power", json={"sleep_time": "22:00"}).status_code == 422


# ---------------------------------------------------- local models ----
def test_local_models_empty(client):
    assert client.get("/api/models/local").json() == {"models": [], "active": "Brak"}


def test_local_models_lists_pt_and_active(client, app_env):
    make_pt_zip(app_env.models / "a.pt")
    (app_env.models / "notes.txt").write_text("x")
    app_env.main.MODEL_CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
    app_env.main.MODEL_CONFIG_FILE.write_text(json.dumps({"active_model": "a.pt"}))
    assert client.get("/api/models/local").json() == {"models": ["a.pt"], "active": "a.pt"}


def test_local_models_config_without_key(client, app_env):
    app_env.main.MODEL_CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
    app_env.main.MODEL_CONFIG_FILE.write_text("{}")
    assert client.get("/api/models/local").json()["active"] == "Brak"


# ---------------------------------------------------------- upload ----
def upload(client, name, data):
    return client.post("/api/models/upload", files={"file": (name, data, "application/octet-stream")}).json()


def test_upload_rejects_wrong_extension(client):
    body = upload(client, "model.onnx", b"x")
    assert body["success"] is False and ".pt" in body["message"]


def test_upload_valid_model(client, app_env, tmp_path):
    data = make_pt_zip(tmp_path / "src.pt").read_bytes()
    body = upload(client, "../../nowy.PT", data)
    assert body["success"] is True, body
    assert (app_env.models / "nowy.PT").read_bytes() == data
    assert not (app_env.root.parent / "nowy.PT").exists()


def test_upload_rejects_malicious_model(client, app_env, tmp_path, monkeypatch):
    temp_files = []
    real_ntf = app_env.main.tempfile.NamedTemporaryFile

    def tracking_ntf(**kwargs):
        handle = real_ntf(**kwargs)
        temp_files.append(handle.name)
        return handle

    monkeypatch.setattr(app_env.main.tempfile, "NamedTemporaryFile", tracking_ntf)
    data = make_pt_zip(tmp_path / "evil.pt", MALICIOUS_GLOBAL_PICKLE).read_bytes()
    body = upload(client, "evil.pt", data)
    assert body["success"] is False and "złośliwy" in body["message"]
    assert list(app_env.models.glob("*.pt")) == []
    assert temp_files and not any(__import__("os").path.exists(p) for p in temp_files)


def test_upload_move_error_cleans_temp(client, app_env, tmp_path, monkeypatch):
    def broken(*a, **k):
        raise OSError("dysk tylko do odczytu")

    monkeypatch.setattr(app_env.main.shutil, "move", broken)
    body = upload(client, "m.pt", make_pt_zip(tmp_path / "m.pt").read_bytes())
    assert body["success"] is False and "dysk tylko do odczytu" in body["message"]


def test_upload_tempfile_error(client, app_env, monkeypatch):
    def broken(**kwargs):
        raise OSError("brak /tmp")

    monkeypatch.setattr(app_env.main.tempfile, "NamedTemporaryFile", broken)
    body = upload(client, "m.pt", b"x")
    assert body["success"] is False and "brak /tmp" in body["message"]


# ------------------------------------------------------------- USB ----
def test_usb_models_without_pendrive(client):
    assert client.get("/api/models/usb").json() == {"success": False, "message": "Nie wykryto pendrive'a."}


def test_usb_models_lists_only_valid(client, plug_usb):
    make_pt_zip(plug_usb / "dobry.pt")
    make_pt_zip(plug_usb / "folder" / "zly.pt", MALICIOUS_GLOBAL_PICKLE)
    body = client.get("/api/models/usb").json()
    assert body["success"] is True
    assert [m["filename"] for m in body["models"]] == ["dobry.pt"]
    assert body["usb_path"] == str(plug_usb)
    assert "Pominięto 1" in body["warning"]


def test_usb_models_no_warning_when_all_valid(client, plug_usb):
    make_pt_zip(plug_usb / "dobry.pt")
    assert client.get("/api/models/usb").json()["warning"] == ""


def test_usb_models_scan_error(client, app_env, plug_usb, monkeypatch):
    make_pt_zip(plug_usb / "dobry.pt")

    def broken(path):
        raise OSError("błąd odczytu")

    monkeypatch.setattr(app_env.main, "validate_pt_file", broken)
    body = client.get("/api/models/usb").json()
    assert body["success"] is False and "błąd odczytu" in body["message"]


# ---------------------------------------------------------- import ----
def import_model(client, source, filename="model.pt"):
    return client.post("/api/models/import", json={"source_path": str(source), "filename": filename}).json()


def test_import_without_pendrive(client, tmp_path):
    assert import_model(client, tmp_path / "x.pt")["message"] == "Pendrive nie jest podłączony."


def test_import_rejects_path_outside_usb(client, plug_usb, tmp_path):
    outside = make_pt_zip(tmp_path / "outside.pt")
    body = import_model(client, plug_usb / ".." / "outside.pt")
    assert body["success"] is False and "spoza USB" in body["message"]
    assert outside.exists()


def test_import_missing_file(client, plug_usb):
    assert import_model(client, plug_usb / "brak.pt")["message"] == "Plik źródłowy nie istnieje."


def test_import_invalid_model(client, plug_usb):
    make_pt_zip(plug_usb / "zly.pt", MALICIOUS_GLOBAL_PICKLE)
    body = import_model(client, plug_usb / "zly.pt")
    assert body["success"] is False and "złośliwy" in body["message"]


def test_import_valid_model_sanitizes_name(client, app_env, plug_usb):
    make_pt_zip(plug_usb / "dobry.pt")
    body = import_model(client, plug_usb / "dobry.pt", filename="../../hack.pt")
    assert body["success"] is True
    assert (app_env.models / "hack.pt").exists()


def test_import_copy_error(client, app_env, plug_usb, monkeypatch):
    make_pt_zip(plug_usb / "dobry.pt")

    def broken(*a, **k):
        raise OSError("kopiowanie przerwane")

    monkeypatch.setattr(app_env.main.shutil, "copy2", broken)
    body = import_model(client, plug_usb / "dobry.pt")
    assert body["success"] is False and "kopiowanie przerwane" in body["message"]


# ---------------------------------------------------------- active ----
def test_set_active_missing_model(client):
    body = client.post("/api/models/active", json={"filename": "brak.pt"}).json()
    assert body == {"success": False, "message": "Ten model nie istnieje na dysku."}


def test_set_active_current_behaviour(client, app_env):
    """Obecnie: konfiguracja jest zapisywana, ale przeładowanie zawsze się wywraca."""
    make_pt_zip(app_env.models / "nowy.pt")
    body = client.post("/api/models/active", json={"filename": "nowy.pt"}).json()
    assert body["success"] is False
    assert "load_model" in body["message"]
    assert client.get("/api/models/local").json()["active"] == "nowy.pt"


def test_set_active_success_path_with_reloadable_service(client, app_env, monkeypatch):
    """Kontrakt endpointu, gdy serwis YOLO potrafi przeładować wagi (np. po naprawie bugu)."""
    loaded = []
    monkeypatch.setattr(app_env.main.yolo, "load_model", loaded.append, raising=False)
    make_pt_zip(app_env.models / "nowy.pt")
    body = client.post("/api/models/active", json={"filename": "nowy.pt"}).json()
    assert body["success"] is True and "nowy.pt" in body["message"]
    assert loaded == [str(app_env.models / "nowy.pt")]
    assert client.get("/api/models/local").json()["active"] == "nowy.pt"


@pytest.mark.xfail(strict=True, reason="BUG: YOLOService nie ma metody load_model - zmiana modelu nigdy się nie udaje")
def test_set_active_should_reload_model(client, app_env):
    make_pt_zip(app_env.models / "nowy.pt")
    body = client.post("/api/models/active", json={"filename": "nowy.pt"}).json()
    assert body["success"] is True


@pytest.mark.xfail(strict=True, reason="BUG: /api/models/active nie oczyszcza nazwy pliku (path traversal)")
def test_set_active_rejects_path_traversal(client, app_env):
    make_pt_zip(app_env.root / "poza_katalogiem.pt")
    client.post("/api/models/active", json={"filename": "../poza_katalogiem.pt"})
    assert not app_env.main.MODEL_CONFIG_FILE.exists()
