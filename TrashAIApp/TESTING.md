# Testy TrashAIApp

| Rodzaj | Narzędzie | Gdzie | Liczba |
|---|---|---|---|
| Jednostkowe – backend | pytest + pytest-cov | `backend/tests/unit/` | 100% linii i gałęzi `app/` |
| Integracyjne – API | pytest + FastAPI TestClient | `backend/tests/integration/` | wszystkie endpointy |
| Dymne (smoke) | pytest / Playwright | `backend/tests/smoke/`, `frontend/e2e/smoke.spec.js` | |
| Jednostkowe – frontend | Vitest + Testing Library | `frontend/src/*.test.jsx` | 100% linii, gałęzi i funkcji |
| E2E (cały przepływ) | Playwright | `frontend/e2e/kiosk-flow.spec.js` | |
| Obciążeniowe | Locust | `backend/load/locustfile.py` | 2 scenariusze |
| Prawdziwy model (opcjonalne) | pytest | `backend/tests/realmodel/` | |

Domyślnie testy **nie potrzebują GPU, torcha, kamery ani pliku `models/best.pt`**.
Model YOLO i kamera są podmieniane atrapami z `backend/tests/fakes.py`.
Wszystkie zapisy idą do katalogów tymczasowych, więc prawdziwe `data/` i `waste.db` zostają nietknięte.

## Instalacja (jednorazowo)

```powershell
# backend – Python 3.12 (torch nie ma kół dla 3.14)
cd TrashAIApp\backend
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install -r requirements-test.txt

# frontend
cd ..\frontend
npm install
npx playwright install chromium
```

## Uruchamianie

### Backend (z katalogu `TrashAIApp\backend`)

```powershell
.venv\Scripts\python -m pytest --cov                 # wszystko + raport pokrycia (próg 100%)
.venv\Scripts\python -m pytest -m unit               # tylko jednostkowe
.venv\Scripts\python -m pytest -m integration        # tylko integracyjne
.venv\Scripts\python -m pytest -m smoke              # tylko dymne
.venv\Scripts\python -m pytest --cov --cov-report=html   # raport HTML w htmlcov/
```

Testy dymne na **działającym** serwerze, np. na kiosku po wdrożeniu:

```powershell
$env:TRASHAI_BASE_URL = "http://127.0.0.1:8000"
.venv\Scripts\python -m pytest -m live
```

Testy z **prawdziwym modelem** `TrashAi.v2i.yolov11/yolo11s_1910_1/best.pt` na zdjęciach z datasetu.
Wymagają torcha i ultralytics:

```powershell
.venv\Scripts\python -m pip install torch torchvision ultralytics
$env:TRASHAI_REAL_MODEL = "1"
.venv\Scripts\python -m pytest -m realmodel
```

### Frontend (z katalogu `TrashAIApp\frontend`)

```powershell
npm test                 # testy jednostkowe (Vitest)
npm run test:coverage    # + pokrycie (próg 100%), raport HTML w coverage/
npm run test:smoke       # build produkcyjny + smoke w przeglądarce
npm run test:e2e         # smoke + pełny przepływ E2E (Playwright)
```

Playwright sam uruchamia dwa serwery:
- backend testowy `backend/tests/support/fake_server.py` na porcie 8000: prawdziwe FastAPI, fałszywa kamera, dane w katalogu tymczasowym,
- Vite na porcie 5173.

Do backendu używa Pythona z `backend/.venv`. Inny interpreter wskażesz przez `TRASHAI_PYTHON`.

### Testy obciążeniowe (z katalogu `TrashAIApp\backend`)

```powershell
# 1. serwer (fałszywy model; dodaj --real-model, żeby mierzyć prawdziwą inferencję)
.venv\Scripts\python tests\support\fake_server.py --port 8000

# 2. w drugim terminalu – oba scenariusze, 50 użytkowników, 1 minuta
.venv\Scripts\locust -f load\locustfile.py --headless -u 50 -r 10 -t 1m --host http://127.0.0.1:8000 --csv load\results\run

# pojedyncze scenariusze
.venv\Scripts\locust -f load\locustfile.py --headless -u 50 -r 10 -t 1m --host http://127.0.0.1:8000 KioskPollingUser
.venv\Scripts\locust -f load\locustfile.py --headless -u 5 -r 1 -t 1m --host http://127.0.0.1:8000 PredictUser
```

Scenariusze:
1. **KioskPollingUser** – odwzorowuje kiosk: `GET /api/camera/detections` co 0,5 s, do tego `/api/health` i `/api/camera/status`.
2. **PredictUser** – wysyła na `POST /api/predict` zdjęcia z datasetu (`plastic/`, `glass/`, …).

Locust kończy się kodem wyjścia 1, gdy przekroczony jest któryś z progów.
Progi można nadpisać zmiennymi środowiskowymi:

| Zmienna | Domyślnie |
|---|---|
| `TRASHAI_MAX_FAIL_RATIO` | 0.01 |
| `TRASHAI_P95_POLL_MS` | 200 |
| `TRASHAI_P95_PREDICT_MS` | 2000 |

## Bugi wykryte przez testy

Kod aplikacji nie był zmieniany. Każdy z tych bugów ma dwa testy:
- test obecnego zachowania,
- test `xfail(strict=True)` opisujący zachowanie oczekiwane.

Po naprawie bugu test `xfail` zacznie przechodzić, a pytest to zgłosi (XPASS), więc trzeba wtedy usunąć znacznik `xfail`.

| # | Bug | Test |
|---|---|---|
| 1 | `POST /api/models/active` zawsze zwraca błąd, bo `YOLOService` nie ma metody `load_model`. Przy tym zdążył już zapisać `model_config.json`, więc panel pokazuje nowy model jako aktywny, choć nie został załadowany. | `test_set_active_should_reload_model` |
| 2 | `POST /api/models/active` nie oczyszcza nazwy pliku (path traversal, np. `../plik.pt`). | `test_set_active_rejects_path_traversal` |
| 3 | `POST /api/predict` z plikiem, który nie jest obrazem, zwraca 500 zamiast 400/422. | `test_predict_invalid_image_should_be_client_error` |
| 4 | Pusty plik w `YOLOService.predict` daje `cv2.error`, a nie czytelny `ValueError`. | `test_predict_empty_bytes_should_raise_value_error` |
| 5 | `merge_predictions` przy zgodnej klasie z dwóch kamer gubi bounding box. | `test_merge_same_class_keeps_bounding_box` |
| 6 | `waste.db` jest tworzona względem bieżącego katalogu (CWD). Serwer uruchomiony z innego katalogu ma inną, pustą bazę. | `test_database_path_does_not_depend_on_cwd` |

Inne rzeczy zauważone przy pisaniu testów (bez osobnych testów `xfail`):
- `AdminPanel` ma dwa przyciski eksportu na USB, które robią to samo.
- `/api/stats` ma domyślny miesiąc na sztywno: `"2026-10"`.
- W istniejącym `waste.db` i plikach JSON są klasy w formacie `"{1: 'bio'}"` (pozostałość starego modelu), których statystyki nie liczą.
- Import `app.main` tworzy pusty katalog `backend/models/` (jest w `.gitignore`).
