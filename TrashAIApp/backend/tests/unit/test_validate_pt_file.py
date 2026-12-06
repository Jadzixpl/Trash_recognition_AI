"""Testy walidatora plików modeli .pt (ochrona przed złośliwym pickle)."""
import pickle
from collections import OrderedDict
from pathlib import Path

import pytest

from fakes import MALICIOUS_GLOBAL_PICKLE, make_pt_zip, malicious_stack_global_pickle


@pytest.fixture
def validate(main_module):
    return main_module.validate_pt_file


def test_valid_model_passes(validate, tmp_path):
    assert validate(make_pt_zip(tmp_path / "ok.pt")) == (True, "OK")


def test_valid_model_with_safe_globals_and_many_strings(validate, tmp_path):
    payload = {
        "od2": pickle.dumps(OrderedDict(a="1", b="2", c="3"), protocol=2),  # GLOBAL collections
        "od4": pickle.dumps(OrderedDict(a="1", b="2", c="3"), protocol=4),  # STACK_GLOBAL + >4 stringi
    }
    for name, data in payload.items():
        assert validate(make_pt_zip(tmp_path / f"{name}.pt", data)) == (True, "OK"), name


def test_multiple_pickles_all_checked(validate, tmp_path):
    path = make_pt_zip(
        tmp_path / "multi.pt",
        extra_members={"archive/extra/data.pkl": MALICIOUS_GLOBAL_PICKLE},
    )
    ok, msg = validate(path)
    assert not ok and "os" in msg


def test_rejects_symlink(validate, tmp_path, monkeypatch):
    path = make_pt_zip(tmp_path / "link.pt")
    monkeypatch.setattr(Path, "is_symlink", lambda self: True)
    ok, msg = validate(path)
    assert not ok and "symlink" in msg


def test_rejects_directory(validate, tmp_path):
    ok, msg = validate(tmp_path)
    assert not ok and "nie jest poprawnym plikiem" in msg


def test_rejects_missing_file(validate, tmp_path):
    ok, _ = validate(tmp_path / "brak.pt")
    assert not ok


def test_rejects_too_small(validate, tmp_path):
    path = tmp_path / "small.pt"
    path.write_bytes(b"x" * 100)
    ok, msg = validate(path)
    assert not ok and "rozmiar" in msg


def test_rejects_too_big(validate, tmp_path, main_module, monkeypatch):
    path = make_pt_zip(tmp_path / "big.pt")
    monkeypatch.setattr(main_module, "MAX_MODEL_SIZE_BYTES", 1500)
    ok, msg = validate(path)
    assert not ok and "500 MB" in msg


def test_rejects_non_zip(validate, tmp_path):
    path = tmp_path / "fake.pt"
    path.write_bytes(b"\x80\x02" + b"A" * 2000)
    ok, msg = validate(path)
    assert not ok and "nagłówka" in msg


def test_rejects_zip_without_data_pkl(validate, tmp_path):
    path = make_pt_zip(tmp_path / "nopkl.pt", member=None)
    ok, msg = validate(path)
    assert not ok and "data.pkl" in msg


def test_rejects_zip_bomb_pickle(validate, tmp_path, main_module, monkeypatch):
    path = make_pt_zip(tmp_path / "bomb.pt")
    monkeypatch.setattr(main_module, "MAX_PICKLE_SIZE_BYTES", 5)
    ok, msg = validate(path)
    assert not ok and "bomba ZIP" in msg


def test_blocks_global_os_system(validate, tmp_path):
    ok, msg = validate(make_pt_zip(tmp_path / "evil0.pt", MALICIOUS_GLOBAL_PICKLE))
    assert not ok
    assert "moduł: os" in msg


def test_blocks_stack_global_subprocess(validate, tmp_path):
    ok, msg = validate(make_pt_zip(tmp_path / "evil4.pt", malicious_stack_global_pickle()))
    assert not ok
    assert "subprocess" in msg


@pytest.mark.parametrize("module", ["builtins", "posix", "nt", "shutil", "socket", "sys"])
def test_blocks_other_forbidden_modules(validate, tmp_path, module):
    data = f"c{module}\nanything\n.".encode()
    ok, _ = validate(make_pt_zip(tmp_path / f"{module}.pt", data))
    assert not ok


def test_corrupted_pickle_reports_error(validate, tmp_path):
    ok, msg = validate(make_pt_zip(tmp_path / "broken.pt", b"\xff\xfe garbage"))
    assert not ok
    assert msg.startswith("Błąd weryfikacji pliku modelu")
