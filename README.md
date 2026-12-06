# ♻️ EYECLASSIFY

**EYECLASSIFY** to inteligentny system wizyjny klasy **Edge AI** wspomagający automatyczną segregację odpadów w czasie rzeczywistym. Aplikacja łączy detekcję obiektów opartą na sieciach neuronowych **YOLO**, fuzję obrazu z wielu kamer, mechanizm **Active Learning** (uczenie na podstawie informacji zwrotnej od użytkowników), zarządzanie energią węzła brzegowego oraz zdalną administrację przez przeglądarkę.

---

## 🚀 Główne funkcjonalności

* **Klasyfikacja odpadów w czasie rzeczywistym:** Rozpoznawanie 7 frakcji odpadów (*Plastik, Szkło, Papier, Metal, Bio, Zmieszane, Bateria*) z podglądem na żywo, ramkami detekcji oraz 10-sekundową stabilizacją wyniku.
* **Fuzja sensoryczna i obsługa Hot-Plug (0 / 1 / 2 kamery):**
  * Automatyczne wykrywanie podłączanych i odłączanych kamer USB w trakcie pracy programu bez konieczności restartu serwera (wsparcie dla **V4L2** na Linuxie oraz **MSMF** na Windowsie).
  * Algorytm `merge_predictions` łączący predykcje z dwóch kamer (uśrednianie pewności dla zgodnych klas lub wybór predykcji o wyższej pewności przy rozbieżności).
* **Active Learning & Feedback Loop:** Zbieranie zdjęć wraz z metadanymi i podziałem na predykcje *potwierdzone*, *poprawione* oraz *niepewne*. Zgromadzony zbiór danych można wyeksportować na pendrive lub pobrać zdalnie jako archiwum `.zip` do ponownego dotrenowania modelu (np. w Roboflow).
* **Zdalna i lokalna aktualizacja modelu AI (OTA / USB):** Możliwość wgrywania nowych wag sieci neuronowej (`.pt`) bezpośrednio z przeglądarki lub importu z pamięci USB oraz przełączania aktywnego modelu w pamięci RAM jednym kliknięciem.
* **Smart Power Management:** Harmonogram nocnego usypiania (`systemctl suspend`) i automatycznego wybudzania sprzętowego o zadanej godzinie za pomocą zegara czasu rzeczywistego płyty głównej (`rtcwake`).
* **Wielowarstwowe zabezpieczenia (Hardening):**
  * Inspekcja bajtkodu plików `.pt` (`zipfile` + `pickletools`) przed załadowaniem do pamięci — ochrona przed wykonaniem złośliwego kodu (*Pickle Exploit*), dowiązaniami symbolicznymi, atakami *Path Traversal* oraz bombami ZIP.
  * Filtracja sprzętowa portów USB w systemie Linux za pomocą usługi **USBGuard** (ochrona przed atakami typu *BadUSB* / emulacją klawiatury HID).
* **Panel Administratora i Statystyki:** Wizualizacja liczby posegregowanych odpadów w ujęciu miesięcznym i rocznym w oparciu o bazę danych **SQLite**.

---

## 🛠️ Stack technologiczny

| Warstwa | Technologie |
| :--- | :--- |
| **Backend & AI** | Python 3.11+, FastAPI, Uvicorn, Ultralytics YOLO, PyTorch, OpenCV (`opencv-python`), SQLite3 |
| **Frontend** | React, Vite, React Router, Recharts |
| **System & Edge (Linux)** | Ubuntu / Debian, Windows 10/11, `systemd`, `rtcwake`, `USBGuard`, Tailscale VPN |

---

## 📂 Struktura projektu

```text
TrashAIApp/
├── backend/
│   ├── app/
│   │   ├── main.py              # Główne API FastAPI, endpointy modeli, feedbacku, statystyk i zasilania
│   │   ├── camera_service.py    # Obsługa kamer USB (Hot-Plug), fuzja predykcji, strumieniowanie MJPEG
│   │   └── yolo_service.py      # Ładowanie wag .pt i inferencja modelu YOLO
│   ├── data/
│   │   ├── waste.db             # Baza danych SQLite ze statystykami segregacji
│   │   └── power_config.json    # Harmonogram uśpienia i wybudzania
│   ├── feedback/                # Zgromadzone zdjęcia i metadane JSON (confirmed / corrected / unsure)
│   └── models/                  # Wewnętrzna baza wag modeli YOLO (.pt)
└── frontend/
    ├── src/
    │   ├── AdminPanel.jsx       # Panel administratora (statystyki, feedback, modele AI, Smart Power)
    │   └── ...                  # Ekran główny użytkownika (podgląd kamery i weryfikacja frakcji)
    └── package.json
```

---

## ⚙️ Instalacja i uruchomienie

### 1. Konfiguracja Backendu (Python / FastAPI)

Przejdź do katalogu `backend`, utwórz wirtualne środowisko i zainstaluj wymagane biblioteki:

```bash
cd TrashAIApp/backend
python3 -m venv .venv
source .venv/bin/activate        # Na Windows: .venv\Scripts\activate

python -m pip install --upgrade pip
python -m pip install fastapi "uvicorn[standard]" python-multipart ultralytics opencv-python numpy
```

> **Uwaga dotycząca starszych kart graficznych NVIDIA (np. GTX 1050 Ti / architektura Pascal `sm_61`):**  
> Najnowsze wydania PyTorch domyślnie wspierają układy od architektury Turing (`sm_75`). W przypadku starszych kart zainstaluj kompilację dla **CUDA 12.6**:
> ```bash
> python -m pip uninstall torch torchvision torchaudio -y
> python -m pip install torch==2.14.1 torchvision --index-url [https://download.pytorch.org/whl/cu126](https://download.pytorch.org/whl/cu126)
> ```

Uruchom serwer backendu z nasłuchem na wszystkich interfejsach sieciowych:

```bash
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```

### 2. Konfiguracja Frontendu (React / Vite)

W drugim oknie terminala przejdź do katalogu `frontend` i zainstaluj zależności:

```bash
cd TrashAIApp/frontend
npm install
```

Utwórz plik `.env` bezpośrednio w katalogu `TrashAIApp/frontend` i wpisz w nim hasło dostępu do Panelu Administratora:

```env
VITE_ADMIN_PASSWORD=twoje_haslo
```

*(Możesz utworzyć plik bezpośrednio z poziomu terminala — na Linuxie: `echo "VITE_ADMIN_PASSWORD=twoje_haslo" > .env`, w Windows PowerShell: `Set-Content -Path .env -Value "VITE_ADMIN_PASSWORD=twoje_haslo"`).*

Następnie uruchom serwer developerski frontendu:

```bash
npm run dev -- --host
```

Aplikacja będzie dostępna lokalnie pod adresem `http://localhost:5173`, a w sieci lokalnej pod adresem `http://<LOKALNE_IP_KOSZA>:5173`.

---

## 🌐 Zdalne połączenie spoza sieci lokalnej (Tailscale)

Frontend automatycznie wykrywa adres hosta na podstawie `window.location.hostname`, dzięki czemu panel administratora (wraz z podglądem z kamery, pobieraniem paczki `.zip` ze zdjęciami oraz zdalnym wgrywaniem nowych modeli `.pt`) działa bez zmian zarówno w sieci lokalnej, jak i przez szyfrowany tunel VPN **Tailscale** — bez konieczności przekierowywania portów na routerze ani posiadania publicznego adresu IP.

## 🌐 Zdalne połączenie spoza sieci lokalnej (Tailscale)

Frontend automatycznie wykrywa adres hosta na podstawie `window.location.hostname`, dzięki czemu panel administratora (wraz z podglądem z kamery, pobieraniem paczki `.zip` ze zdjęciami oraz zdalnym wgrywaniem nowych modeli `.pt`) działa bez zmian zarówno w sieci lokalnej, jak i przez szyfrowany tunel VPN **Tailscale** — bez konieczności przekierowywania portów na routerze ani posiadania publicznego adresu IP.

### 1. Konfiguracja na komputerze z systemem Linux (węzeł kosza)

```bash
# Instalacja i uruchomienie tunelu VPN
curl -fsSL [https://tailscale.com/install.sh](https://tailscale.com/install.sh) | sh
sudo tailscale up

# Odczyt przydzielonego stałego adresu IP (pula 100.x.y.z)
tailscale ip -4
```

Otwórz wyświetlony w terminalu link autoryzacyjny i zaloguj się na swoje konto.

### 2. Konfiguracja na komputerze z systemem Windows (host lub laptop zdalny)

Otwórz **PowerShell** lub **Wiersz polecenia (CMD)** i wykonaj polecenia:

```powershell
# Instalacja klienta Tailscale przez menedżer pakietów winget
winget install --id Tailscale.Tailscale -e

# Połączenie z siecią VPN (otworzy okno logowania w przeglądarce)
tailscale up

# Sprawdzenie statusu połączenia i własnego adresu IP Tailscale
tailscale status
tailscale ip -4
```

*(Zaloguj się na **to samo konto**, które zostało użyte na urządzeniu w koszu).*

### 3. Dostęp do panelu z dowolnego miejsca

Upewnij się, że backend (`--host 0.0.0.0`) oraz frontend (`--host`) są uruchomione, a następnie otwórz w przeglądarce:

```text
http://<ADRES_IP_TAILSCALE>:5173
```

---

## 🔒 Zabezpieczenia środowiska produkcyjnego (Linux i Windows)

### 1. System Linux (węzeł brzegowy)

#### Harmonogram usypiania (`rtcwake` + `systemctl suspend`)
Dodaj uprawnienia `NOPASSWD` dla poleceń zarządzania energią w pliku `sudo visudo` (zastępując `TWOJ_USER` nazwą użytkownika systemu):

```text
TWOJ_USER ALL=(ALL) NOPASSWD: /usr/sbin/rtcwake, /usr/bin/systemctl, /bin/systemctl
```

Wyłącz blokadę ekranu po wybudzeniu, aby po automatycznym starcie o wyznaczonej godzinie interfejs kosza był od razu gotowy do pracy:

```bash
gsettings set org.gnome.desktop.screensaver ubuntu-lock-on-suspend false
gsettings set org.gnome.desktop.screensaver lock-enabled false
gsettings set org.gnome.desktop.session idle-delay 0
```

#### Ochrona portów USB przed BadUSB (`USBGuard`)
Zainstaluj `usbguard` i wygeneruj białą listę dla podłączonych kamer oraz ekranu dotykowego, zezwalając w przyszłości wyłącznie na standardowe nośniki pamięci masowej (`08:*:*`) i blokując nieautoryzowane urządzenia HID/sieciowe (`03:*:*`, `02:*:*`, `e0:*:*`):

```bash
sudo apt update && sudo apt install usbguard -y
sudo usbguard generate-policy > /tmp/rules.conf
echo 'reject with-interface one-of { 03:*:* 02:*:* e0:*:* }' >> /tmp/rules.conf
echo 'allow with-interface one-of { 08:*:* }' >> /tmp/rules.conf
sudo mv /tmp/rules.conf /etc/usbguard/rules.conf
sudo chown root:root /etc/usbguard/rules.conf
sudo chmod 600 /etc/usbguard/rules.conf
sudo systemctl enable --now usbguard
```

---

### 2. System Windows (zabezpieczenie portów sieciowych i USB)

#### Ograniczenie dostępu do portów `8000` i `5173` wyłącznie do sieci Tailscale (Zapora Windows)
Aby serwery uruchomione z flagą `0.0.0.0` nie były widoczne w publicznych lub lokalnych sieciach Wi-Fi, a odpowiadały wyłącznie na połączenia z zaufanej sieci VPN **Tailscale** (`100.64.0.0/10`) oraz lokalnie (`127.0.0.1`), uruchom **PowerShell jako Administrator** i wykonaj:

```powershell
# 1. Zezwolenie na ruch przychodzący do portów 8000 i 5173 wyłącznie z sieci Tailscale (100.64.0.0/10)
New-NetFirewallRule -DisplayName "WasteVisionAI - Allow Tailscale" `
  -Direction Inbound -Protocol TCP -LocalPort 8000,5173 `
  -RemoteAddress 100.64.0.0/10 -Action Allow

# 2. Blokada ruchu przychodzącego do portów 8000 i 5173 ze wszystkich pozostałych adresów IP
New-NetFirewallRule -DisplayName "WasteVisionAI - Block Non-Tailscale" `
  -Direction Inbound -Protocol TCP -LocalPort 8000,5173 `
  -RemoteAddress "0.0.0.0-100.63.255.255","100.128.0.0-255.255.255.255" -Action Block
```

*(W razie potrzeby usunięcia powyższych reguł użyj polecenia: `Remove-NetFirewallRule -DisplayName "WasteVisionAI*"`)*.

#### Blokada nieautoryzowanych nośników pamięci USB (`USBSTOR`)
Aby zablokować podłączanie obcych pendrive'ów na stanowisku z systemem Windows (w **PowerShell jako Administrator**):

```powershell
# Wyłączenie obsługi pamięci masowych USB (4 = Wyłączony)
Set-ItemProperty -Path "HKLM:\SYSTEM\CurrentControlSet\Services\USBSTOR" -Name "Start" -Value 4

# Przywrócenie obsługi pamięci masowych USB (3 = Ręczny / domyślny)
# Set-ItemProperty -Path "HKLM:\SYSTEM\CurrentControlSet\Services\USBSTOR" -Name "Start" -Value 3
```

---

## 📡 Najważniejsze endpointy API

| Metoda | Endpoint | Opis |
| :--- | :--- | :--- |
| `GET` | `/api/admin` | Status systemu, aktywny model i informacje diagnostyczne |
| `GET` | `/api/stats?month=YYYY-MM` | Statystyki posegregowanych odpadów dla wybranego miesiąca lub roku |
| `GET` | `/api/feedback` | Lista zebranych zdjęć i metadanych z podziałem na status weryfikacji |
| `GET` | `/api/feedback/download` | Zdalne pobranie archiwum `.zip` z całym datasetem z przeglądarki |
| `POST` | `/api/feedback/export/usb` | Eksport datasetu na podpięty lokalnie pendrive |
| `GET` | `/api/models/local` | Lista lokalnych wag `.pt` oraz nazwa aktywnego modelu |
| `POST` | `/api/models/upload` | Zdalne wgranie pliku `.pt` z przeglądarki (z walidacją bezpieczeństwa) |
| `POST` | `/api/models/import` | Import zweryfikowanego pliku `.pt` z podpiętego nośnika USB |
| `POST` | `/api/models/active` | Przełączenie aktywnego modelu YOLO w pamięci RAM |
| `POST` | `/api/settings/power` | Zapis godzin automatycznego uśpienia i wybudzenia urządzenia |
| `POST` | `/api/settings/power/test` | Natychmiastowy test uśpienia z automatycznym wybudzeniem po 15 sekundach |